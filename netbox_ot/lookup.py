"""
Finds NetBox objects by the names people type in the steps (steps/), and
suggests names while they type. Only what the user may view is found.
"""
from dcim.models import Device, DeviceRole, Location
from ipam.models import Prefix
from tenancy.models import Contact
from virtualization.models import VirtualMachine

from . import addresses, starters
from .models import DataFlow, OTSystem, Protocol, Zone

#: Suggestions shown at once.
LIMIT = 20

#: Model names an object reference can start with; see reference().
REFERENCES = {
    'device': Device, 'virtualmachine': VirtualMachine, 'otsystem': OTSystem, 'zone': Zone, 'prefix': Prefix,
}


def reference(obj):
    """An object as text for a hidden field: "device:12"."""
    return f'{obj._meta.model_name}:{obj.pk}'


def dereference(text, user):
    """The object behind reference() text, or None."""
    name, _separator, pk = text.partition(':')
    if name not in REFERENCES or not pk.isdecimal():
        return None
    return REFERENCES[name].objects.restrict(user, 'view').filter(pk=pk).first()


def split_reference(text):
    """("device", 12) from "device:12", without looking anything up."""
    name, _separator, pk = text.partition(':')
    return (name, int(pk)) if name in REFERENCES and pk.isdecimal() else None


def location_path(location):
    """ "Hall A / Line 1": location names are only unique under one parent."""
    return ' / '.join(str(item) for item in location.get_ancestors(include_self=True))


def find_location(text, site, user):
    """
    (location, parent, name) for typed text. The location is None when it is
    new; `parent` is then where it goes and `name` its own name.
    """
    names = [name.strip() for name in text.split(' / ')]
    locations = Location.objects.restrict(user, 'view').filter(site=site)
    if len(names) == 1:
        found = list(locations.filter(name__iexact=names[0])[:2])
        if len(found) == 1:
            return found[0], None, names[0]
        # Several with the name: the one at the top is the one its plain name means.
        return next((item for item in found if item.parent_id is None), None), None, names[0]
    parent = None
    for name in names[:-1]:
        parent = locations.filter(parent=parent, name__iexact=name).first()
        if parent is None:
            return None, None, text
    return locations.filter(parent=parent, name__iexact=names[-1]).first(), parent, names[-1]


def find_members(name, site, user):
    """Devices, then virtual machines, with this name: those at the site, else those anywhere."""
    for elsewhere in (False, True):
        found = []
        for model in (Device, VirtualMachine):
            objects = model.objects.restrict(user, 'view').filter(name__iexact=name).select_related('site', 'role')
            found += objects.exclude(site=site) if elsewhere else objects.filter(site=site)
        if found:
            return found
    return []


def find_ends(name, system, user):
    """
    What a name in a connection can mean, as (near, far). Near is the system
    or one of its members, else something at the same site or a zone or
    network. Far is something at another site, which a person should confirm.
    """
    wanted = name.casefold()
    if wanted == system.name.casefold():
        return [system], []
    own = [
        member for members in (system.devices, system.virtual_machines)
        for member in members.restrict(user, 'view') if str(member).casefold() == wanted
    ]
    if own:
        return own, []
    systems = OTSystem.objects.restrict(user, 'view').filter(name__iexact=name).select_related('site')
    found = [*find_members(name, system.site, user), *systems]
    near = [item for item in found if item.site_id == system.site_id]
    near += Zone.objects.restrict(user, 'view').filter(name__iexact=name)
    if network := addresses.parse_network(name):
        near += Prefix.objects.restrict(user, 'view').filter(prefix=str(network))
    return near, [item for item in found if item.site_id != system.site_id]


def known_zone_of_name(name, user):
    """The zone given to this name in another data flow, or None."""
    for end in ('source', 'target'):
        flow = DataFlow.objects.restrict(user, 'view').filter(
            **{f'{end}_external__iexact': name, f'{end}_zone__isnull': False},
        ).first()
        if flow:
            return getattr(flow, f'{end}_zone')
    return None


# -- suggestions -------------------------------------------------------------

def _names(queryset, text):
    return list(queryset.filter(name__icontains=text).order_by('name').values_list('name', flat=True)[:LIMIT])


def suggest_members(text, site, user):
    return [
        name for model in (Device, VirtualMachine)
        for name in _names(model.objects.restrict(user, 'view').filter(site=site), text)
    ][:LIMIT]


def suggest_ends(text, system, user):
    own = [str(system)]
    for members in (system.devices, system.virtual_machines):
        own += [str(member) for member in members.restrict(user, 'view')]
    names = [name for name in own if text.casefold() in name.casefold()]
    names += suggest_members(text, system.site, user)
    names += _names(OTSystem.objects.restrict(user, 'view'), text)
    names += _names(Zone.objects.restrict(user, 'view'), text)
    return list(dict.fromkeys(names))[:LIMIT]


def suggest_locations(text, site, user, limit=LIMIT):
    paths = (location_path(item) for item in Location.objects.restrict(user, 'view').filter(site=site))
    return [path for path in paths if text.casefold() in path.casefold()][:limit]


def suggest_contacts(text, user):
    return _names(Contact.objects.restrict(user, 'view'), text)


def role_names(user):
    """Every device role, and the usual ones a new NetBox doesn't have yet."""
    names = list(DeviceRole.objects.restrict(user, 'view').values_list('name', flat=True))
    known = {name.casefold() for name in names}
    return names + [str(name) for name in starters.ROLES if str(name).casefold() not in known]


def protocol_names(user):
    return list(Protocol.objects.restrict(user, 'view').values_list('name', flat=True))
