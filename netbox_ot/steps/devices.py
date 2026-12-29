"""
Step 2, Devices: what is it made of?

One line per device or virtual machine. A name NetBox has at the site means
that device; any other name makes a new one. Addresses are optional; the
networks they are in are listed below the devices, each with its zone, and
made on saving when they are new.
"""
from django import forms
from django.shortcuts import render
from django.utils.functional import cached_property
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from dcim.models import Device
from ipam.models import VRF
from utilities.forms.fields import DynamicModelChoiceField
from utilities.forms.utils import restrict_form_fields
from virtualization.models import VirtualMachine

from .. import addresses, lookup, members
from ..access import Access
from ..additions import Refused
from ..choices import ZoneLevelChoices
from ..models import OTSystem
from ..zones import ZoneResolver
from .base import StepView, row_response
from .rows import DeviceRow, NetworkRow, ZoneOptions

SIDES = (addresses.PLANT, addresses.INSIDE)

#: Devices offered to tick at once.
PICK_LIMIT = 200


class NetworkSettingsForm(forms.Form):
    """How the network inside the machine is joined to the plant. Rarely needed, so behind "More"."""
    internal_network = DynamicModelChoiceField(
        label=gettext_lazy('Internal network'), queryset=VRF.objects.all(), required=False,
        help_text=gettext_lazy('Created automatically when you enter an internal address.'),
    )
    gateway = DynamicModelChoiceField(
        label=gettext_lazy('Gateway'), queryset=Device.objects.all(), required=False,
        help_text=gettext_lazy('The device that connects the internal network to the plant network.'),
    )


def find_at_site(name, system, user):
    """The devices and virtual machines at the system's site with this name."""
    return [
        member for member in lookup.find_members(name, system.site, user)
        if member.site_id in (system.site_id, None)
    ]


def state_of(name, system, user):
    """
    What a name typed for a new line means: {'new': True}, or the device it
    was found to be, with the other systems it is in.
    """
    if not name:
        return {}
    found = find_at_site(name, system, user)
    if not found:
        return {'new': True}
    systems = OTSystem.objects.restrict(user, 'view').exclude(pk=system.pk)
    field = 'devices' if isinstance(found[0], Device) else 'virtual_machines'
    return {
        'found': found[0], 'several': len(found) > 1, 'other_systems': systems.filter(**{field: found[0]}),
        'here': getattr(system, field).filter(pk=found[0].pk).exists(),
    }


class DevicesStep(StepView):
    name = 'devices'
    template_name = 'netbox_ot/steps/devices.html'

    # -- what is recorded ------------------------------------------------------------

    @cached_property
    def members(self):
        """The system's members by reference."""
        found = members.members_of(self.system, Access(self.user), ZoneResolver())
        return {lookup.reference(member.object): member for member in found}

    def _row_of(self, member):
        row = DeviceRow(initial={
            'ref': lookup.reference(member.object), 'name': str(member.object),
            'role': member.object.role.name if member.object.role else '',
        })
        row.member = member
        for side in SIDES:
            # The address alone: its network, with the mask, is listed below.
            if member.sides[side] and not row.link_only(side):
                row.initial[side] = str(member.sides[side][0].address.ip)
        return row

    def load(self):
        self.known = list(self.members)
        self.device_rows = [self._row_of(member) for member in self.members.values()]
        if not self.device_rows:
            self.device_rows = [DeviceRow(initial={'role': role}) for role in self._roles_to_copy()]
        self.picked = []
        self.settings_form = NetworkSettingsForm(initial={
            'internal_network': self.system.internal_network_id, 'gateway': self.system.gateway_id,
        })
        self._list_networks({})

    def _roles_to_copy(self):
        """The roles of the machine this one is a copy of, to put names to."""
        pk = self.request.GET.get('copy', '')
        original = OTSystem.objects.restrict(self.user, 'view').filter(pk=pk).first() if pk.isdecimal() else None
        if original is None:
            return []
        return [
            member.object.role.name for member in members.members_of(original, Access(self.user), ZoneResolver())
            if member.object.role
        ]

    # -- what was typed ----------------------------------------------------------------

    def read(self, data):
        self.device_rows = DeviceRow.from_post(data)
        for row in self.device_rows:
            row.member = self.members.get(row.value('ref'))
            if row.member is None:
                row.state = state_of(row.value('name'), self.system, self.user)
        self.picked = [ref for ref in data.getlist('pick') if lookup.split_reference(ref)]
        # A member is taken out only when it was on the page: someone else may have added one since.
        kept = {row.value('ref') for row in self.device_rows}
        self.known = data.getlist('known')
        self.removed = [ref for ref in self.known if ref in self.members and ref not in kept]
        self.settings_form = NetworkSettingsForm(data)
        restrict_form_fields(self.settings_form, self.user)
        self.settings_form.is_valid()
        self._list_networks({row.value('key'): row for row in NetworkRow.from_post(data, key='key')})

    def _list_networks(self, posted):
        """Work out the networks of the addresses in the rows; `posted` are their rows by key."""
        typed = [(side, row.value(side)) for row in self.device_rows for side in SIDES if row.value(side)]
        changed = {
            key: network for key, row in posted.items()
            if (network := addresses.parse_network(row.value('network')))
        }
        self.networks = addresses.networks_for(typed, self._internal_vrf(), changed)
        options, resolver = ZoneOptions(self.user), ZoneResolver()
        suggestion = options.guess(ZoneLevelChoices.AREA)
        self.network_rows = []
        for network in self.networks:
            row = posted.get(network.key)
            seen = row is not None
            if row is None:
                row = NetworkRow(initial={'key': network.key, 'network': str(network.network)}, ident=network.key)
            row.about, row.is_unseen = network, not seen
            row.in_zone = resolver.zone_of_prefix(network.prefix) if network.prefix else None
            if row.in_zone is None:
                # A network somebody left without a zone is not given one unasked.
                row.ask_zone(options, '' if network.prefix else suggestion)
            self.network_rows.append(row)

    def _internal_vrf(self):
        if self.settings_form.is_bound:
            return self.settings_form.cleaned_data.get('internal_network')
        return self.system.internal_network

    # -- saving ----------------------------------------------------------------------------

    def undone(self):
        del self.members
        for row in self.device_rows:
            row.member = self.members.get(row.value('ref'))

    def rows(self):
        return [*self.device_rows, *self.network_rows]

    def save(self):
        rows = [row for row in self.device_rows if not row.is_blank]
        self._check(rows)
        if self.has_problems:
            return
        with self.refusing():
            self.change_system(
                internal_network=self._internal_vrf(), gateway=self.settings_form.cleaned_data.get('gateway'),
            )
        for row in self.network_rows:
            with self.refusing(row):
                self._save_network(row)
        # An address needs its network, so nothing else is tried while one is refused.
        if self.has_problems:
            return
        for ref in self.removed:
            self._link(self.members[ref].object, remove=True)
        for ref in self.picked:
            if obj := lookup.dereference(ref, self.user):
                self._link(obj)
        for row in rows:
            with self.refusing(row):
                self._save_device(row)

    def _check(self, rows):
        """What is wrong with the lines by themselves."""
        names = set()
        for row in rows:
            name = row.value('name')
            if row.member is None:
                if not name:
                    row.refuse(_('Enter a name.'), 'name')
                elif row.state.get('several'):
                    row.refuse(_('NetBox has several devices with this name at the site.'), 'name')
            if name and name.casefold() in names:
                row.refuse(_('This name is also on another line.'), 'name')
            names.add(name.casefold())
            for side in SIDES:
                if row.value(side) and addresses.parse_address(row.value(side)) is None:
                    row.refuse(_('This is not a valid IP address.'), side)
        for row in self.network_rows:
            network = addresses.parse_network(row.value('network'))
            if row.about.prefix is None and (
                network is None or not all(address in network for address in row.about.addresses)
            ):
                row.refuse(_('Enter a network that contains the addresses above, for example {example}.').format(
                    example=row.about.network,
                ), 'network')
            elif row.is_unseen and row.about.prefix is None:
                row.refuse(_('This network is new. Check the network and its zone, then save again.'))
        if not self.settings_form.is_valid():
            self.problems.append(_('Check the internal network and gateway.'))

    def _save_network(self, row):
        network = row.about
        # The internal network is made only once there is an address for it.
        vrf = self.additions.internal_vrf(self.system) if network.side == addresses.INSIDE else None
        prefix = network.prefix or self.additions.prefix(network.network, vrf)
        if row.asks_zone and (zone := self.additions.zone(ZoneOptions(self.user).read(row))):
            self.additions.put_in_zone(prefix, zone)

    def _save_device(self, row):
        name, role = row.value('name'), row.value('role')
        if row.member is not None:
            obj = row.member.object
            self.additions.set_role(obj, role)
        elif found := find_at_site(name, self.system, self.user):
            obj = found[0]
            self.additions.set_role(obj, role)
        else:
            obj = self.additions.device(name, role, self.system.location)
        self._link(obj)
        for side in SIDES:
            if not row.link_only(side):
                with self.refusing(row, side):
                    self._save_address(row, obj, side)

    def _save_address(self, row, obj, side):
        current = next(iter(row.member.sides[side]), None) if row.member else None
        text = row.value(side)
        if not text:
            if current is not None:
                self.additions.remove_address(obj, current)
            return
        address, _mask = addresses.parse_address(text)
        if current is not None and current.address.ip == address:
            return
        network = addresses.network_of(address, side, self.networks)
        vrf = self.system.internal_network if side == addresses.INSIDE else None
        self.additions.set_address(obj, side, text, network.network, vrf, current)

    def _link(self, obj, remove=False):
        """Put a device or VM in the system, or take it out. It stays in NetBox."""
        if not isinstance(obj, (Device, VirtualMachine)):
            raise Refused(_('{name} is not a device.').format(name=obj))
        linked = self.system.devices if isinstance(obj, Device) else self.system.virtual_machines
        if linked.filter(pk=obj.pk).exists() == remove:
            self.system.snapshot()
            linked.remove(obj) if remove else linked.add(obj)

    # -- the page -------------------------------------------------------------------------------

    def get_context(self):
        return {
            'rows': [*self.device_rows, DeviceRow()],
            'known': self.known,
            'network_rows': self.network_rows,
            'settings_form': self.settings_form,
            'pickable': self._pickable(),
            'picked': self.picked,
            'pick_from': self.system.location or self.system.site,
            'role_names': lookup.role_names(self.user),
            'has_internal': self.system.internal_network_id is not None,
        }

    def _pickable(self):
        """Devices and VMs already in NetBox where the system stands, by reference."""
        found = []
        for model, linked in ((Device, self.system.devices), (VirtualMachine, self.system.virtual_machines)):
            objects = model.objects.restrict(self.user, 'view').filter(site=self.system.site).exclude(
                pk__in=linked.values('pk'),
            ).select_related('role')
            if self.system.location is not None:
                if model is VirtualMachine:
                    continue
                objects = objects.filter(location__in=self.system.location.get_descendants(include_self=True))
            found += [(lookup.reference(obj), obj) for obj in objects.order_by('name')[:PICK_LIMIT] if obj.name]
        return found


class DeviceRowView(DevicesStep):
    """An empty line, fetched when someone starts typing in the last one."""

    def get(self, request, pk):
        return row_response(request, 'netbox_ot/steps/device_row.html', DeviceRow(), {'object': self.system})


class DeviceStateView(DevicesStep):
    """What the name in a line means: new, or already in NetBox."""

    def get(self, request, pk):
        name = request.GET.get('device-name', '').strip()
        return render(request, 'netbox_ot/steps/device_state.html', {
            'state': state_of(name, self.system, self.user),
        })


class NetworksView(DevicesStep):
    """The networks of the addresses typed so far. Saves nothing."""

    def post(self, request, pk):
        self.read(request.POST)
        return render(request, 'netbox_ot/steps/networks.html', {
            'object': self.system, 'network_rows': self.network_rows,
        })
