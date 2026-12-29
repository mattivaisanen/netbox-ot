"""
Adds NetBox objects from inside the steps (steps/), so nobody has to leave
a step because something is missing.

Everything added here is an ordinary NetBox object: it follows the user's
permissions, is in the change log, and stays when the plugin is removed.
What NetBox insists on but nobody at the machine knows, such as a device
type, is set to "Unknown" to fill in later.

A refusal is raised as Refused with a message for the row it is about.
"""
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils.text import slugify
from django.utils.translation import gettext as _

from dcim.choices import InterfaceTypeChoices
from dcim.models import Device, DeviceRole, DeviceType, Interface, Location, Manufacturer
from ipam.models import VRF, IPAddress, Prefix
from tenancy.models import Contact, ContactAssignment
from virtualization.models import VMInterface

from . import addresses, lookup, starters
from .models import OTSystem, Protocol, Zone

UNKNOWN = 'Unknown'

#: Interface that a typed address goes on, per side.
INTERFACE_NAMES = {addresses.PLANT: 'Plant network', addresses.INSIDE: 'Machine network'}


class Refused(Exception):
    """Something can't be added or changed. The message is for the person typing."""


def _reason(error):
    """A ValidationError as one sentence or a few, with the field names NetBox uses."""
    if not hasattr(error, 'message_dict'):
        return ' '.join(error.messages)
    return ' '.join(
        message if name == '__all__' else f'{name.replace("_", " ").capitalize()}: {message}'
        for name, messages in error.message_dict.items() for message in messages
    )


def free_slug(model, name, **within):
    """A slug for `name` that no other object (within the same parent, for locations) has."""
    base = slugify(name)[:90] or 'x'
    slug, number = base, 1
    while model.objects.filter(slug=slug, **within).exists():
        number += 1
        slug = f'{base}-{number}'
    return slug


class Additions:
    """Adds and changes objects for one user, at one site and location."""

    def __init__(self, user, site, location=None):
        self.user = user
        self.site = site
        self.location = location

    # -- saving ---------------------------------------------------------------

    def may(self, action, model):
        """Does the user have the permission at all? Constraints are checked on saving."""
        return self.user.has_perm(f'{model._meta.app_label}.{action}_{model._meta.model_name}')

    def save(self, obj):
        """Check and save a new or changed object, within the user's permissions."""
        action = 'change' if obj.pk else 'add'
        permission = f'{obj._meta.app_label}.{action}_{obj._meta.model_name}'
        kind = obj._meta.verbose_name
        # With an object, this checks what is in the database now, before the change.
        if not self.user.has_perm(permission, obj if obj.pk else None):
            raise Refused(
                _('You do not have permission to change the {kind} {name}.').format(kind=kind, name=obj) if obj.pk else
                _('{name} is not in NetBox, and you do not have permission to add a {kind}.').format(
                    name=obj, kind=kind,
                )
            )
        try:
            obj.full_clean()
        except ValidationError as error:
            raise Refused(_reason(error))
        obj.save()
        self.check(permission, obj)
        return obj

    def check(self, permission, obj):
        """Refuse a result outside the constraints on the user's permission."""
        if not self.user.has_perm(permission, obj):
            raise Refused(_('You do not have permission to save {name}.').format(name=obj))

    # -- small lists ------------------------------------------------------------

    def _by_name(self, model, name, **fields):
        name = str(name).strip()
        found = model.objects.filter(Q(name__iexact=name)).first()
        return found or self.save(model(name=name, slug=free_slug(model, name), **fields))

    def role(self, name):
        return self._by_name(DeviceRole, name or UNKNOWN)

    def protocol(self, name, carried_by=''):
        return self._by_name(Protocol, name, **({'carried_by': carried_by} if carried_by else {}))

    def contact(self, name):
        name = name.strip()
        return Contact.objects.restrict(self.user, 'view').filter(name__iexact=name).first() \
            or self.save(Contact(name=name))

    def assign_contact(self, obj, role, name):
        """Give `obj` a contact, unless it has the same one in that role already."""
        contact = self.contact(name)
        if not obj.contacts.filter(role=role, contact=contact).exists():
            self.save(ContactAssignment(object=obj, role=role, contact=contact))

    def zone(self, choice):
        """
        The Zone for a steps.rows.ZoneChoice, or None. Picking a starter zone makes
        the whole starter set, so paths between the zones can be worked out.
        """
        if choice.starter:
            for zone in starters.missing_zones():
                self.save(zone)
            return Zone.objects.get(name=choice.starter)
        if choice.new_name:
            return Zone.objects.filter(name__iexact=choice.new_name).first() \
                or self.save(Zone(name=choice.new_name, level=choice.new_level))
        return choice.zone

    # -- devices ----------------------------------------------------------------

    def device(self, name, role='', location=None):
        """A new device. Its type is Unknown until someone knows it."""
        maker = Manufacturer.objects.filter(slug='unknown').first() \
            or self.save(Manufacturer(name=UNKNOWN, slug='unknown'))
        device_type = DeviceType.objects.filter(manufacturer=maker, slug='unknown').first() \
            or self.save(DeviceType(manufacturer=maker, model=UNKNOWN, slug='unknown'))
        return self.save(Device(
            name=name, site=self.site, location=location, role=self.role(role), device_type=device_type,
        ))

    def find_or_add_device(self, name, role=''):
        """The device with this name, at the site if there are several, or a new one at the site."""
        found = [member for member in lookup.find_members(name, self.site, self.user) if isinstance(member, Device)]
        if len(found) > 1:
            raise Refused(_('NetBox has several devices named {name}.').format(name=name))
        return found[0] if found else self.device(name, role)

    def set_role(self, member, name):
        """Give a device or VM the role typed, when that is another one."""
        if name and (member.role is None or member.role.name.casefold() != name.casefold()):
            member.snapshot()
            member.role = self.role(name)
            self.save(member)

    # -- networks and addresses ---------------------------------------------------

    def internal_vrf(self, system):
        """The system's own network, made the first time an address inside the machine is given."""
        if system.internal_network is None:
            system.snapshot()
            system.internal_network = self.save(VRF(
                name=f'{system} internal'[:100],
                description=_('Internal network of {system}').format(system=system)[:200],
            ))
            self.save(system)
        return system.internal_network

    def prefix(self, network, vrf):
        """The network, made when it is new. A plant network is the site's, a machine's own is where it stands."""
        scope = self.location if vrf is not None and self.location else self.site
        return Prefix.objects.filter(vrf=vrf, prefix=str(network)).first() \
            or self.save(Prefix(prefix=str(network), vrf=vrf, scope=scope))

    def put_in_zone(self, prefix, zone):
        zone.snapshot()
        zone.prefixes.add(prefix)
        # A zone keeps its prefixes in a table of its own; save() puts the change in the change log.
        self.save(zone)

    def set_address(self, member, side, text, network, vrf, current=None):
        """
        Give a device or VM the address typed, on `network`. `current` is the
        address it replaces, or None.
        """
        address, _mask = addresses.parse_address(text)
        wanted = f'{address}/{network.prefixlen}'
        if current is not None:
            if current.address.ip != address or current.address.prefixlen != network.prefixlen:
                current.snapshot()
                current.address = wanted
                self.save(current)
            return
        found = IPAddress.objects.filter(vrf=vrf, address__net_host=str(address)).first()
        if found is not None and found.assigned_object is not None:
            owner = found.assigned_object.parent_object
            if owner == member:
                return
            raise Refused(_('{address} is already assigned to {owner}.').format(address=address, owner=owner))
        ip = found or IPAddress(address=wanted, vrf=vrf)
        if found is not None:
            ip.snapshot()
        ip.assigned_object = self._interface(member, side)
        self.save(ip)
        self._set_primary(member, ip)

    def remove_address(self, member, ip):
        """Take an address off a device or VM. The address itself stays in NetBox."""
        field = f'primary_ip{ip.family}'
        if getattr(member, f'{field}_id') == ip.pk:
            member.snapshot()
            setattr(member, field, None)
            self.save(member)
        # Fetched again: an address remembers what it was primary for.
        ip = IPAddress.objects.get(pk=ip.pk)
        ip.snapshot()
        ip.assigned_object = None
        self.save(ip)

    def _interface(self, member, side):
        model, owner = (Interface, 'device') if isinstance(member, Device) else (VMInterface, 'virtual_machine')
        found = model.objects.filter(**{owner: member}, name=INTERFACE_NAMES[side]).first()
        if found is not None:
            return found
        fields = {'type': InterfaceTypeChoices.TYPE_OTHER} if model is Interface else {}
        return self.save(model(**{owner: member}, name=INTERFACE_NAMES[side], **fields))

    def _set_primary(self, member, ip):
        """An address on the plant network is how a device is reached, so NetBox shows it as primary."""
        field = f'primary_ip{ip.family}'
        if ip.vrf_id is None and getattr(member, f'{field}_id') is None and self.may('change', type(member)):
            member.snapshot()
            setattr(member, field, ip)
            self.save(member)

    # -- places and systems ---------------------------------------------------------

    def new_location(self, name, parent=None):
        return Location(
            name=name, slug=free_slug(Location, name, site=self.site, parent=parent), site=self.site, parent=parent,
        )

    def system(self, name):
        return self.save(OTSystem(name=name, site=self.site))
