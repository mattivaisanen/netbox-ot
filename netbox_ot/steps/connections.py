"""
Step 3, Connections: what does it talk to?

One line per data flow, remote access in a table of its own. Ends are typed
as names. A name that is not in this system, at this site or a zone or
network is listed below the connections, where a person says what it is: a
new server, another machine, or only a name.
"""
from collections import defaultdict
from dataclasses import dataclass, field

from django.shortcuts import render
from django.utils.functional import cached_property
from django.utils.translation import gettext as _

from dcim.models import Device
from virtualization.models import VirtualMachine

from .. import addresses, lookup, starters
from ..additions import UNKNOWN, Refused
from ..choices import CarriedByChoices, PurposeChoices, ZoneLevelChoices
from ..filtersets import flows_at_systems_q
from ..models import DataFlow, OTSystem, Protocol, Zone, with_ends
from ..zones import ZoneResolver
from .base import StepView, row_response
from .rows import AccessRow, ConnectionRow, NameRow, ProtocolRow, ZoneOptions

ENDS = ('source', 'target')


@dataclass
class End:
    """What an end of a connection turned out to be: a NetBox object, or only a name with its zone."""
    object: object = None
    name: str = ''
    zone: Zone = None


@dataclass
class UsedName:
    """A name in the connections that needs an answer: how it is used, and what it could be."""
    name: str
    found: list = field(default_factory=list)
    #: The lines it is on, as (row, 'source' or 'target').
    used: list = field(default_factory=list)
    #: The zone it has already, as a name.
    zone: Zone = None
    is_known_name: bool = False


class ConnectionsStep(StepView):
    name = 'connections'
    template_name = 'netbox_ot/steps/connections.html'

    # -- what is recorded -------------------------------------------------------------------

    @cached_property
    def flows(self):
        """The system's data flows by id, as far as the user may view them."""
        flows = with_ends(DataFlow.objects.restrict(self.user, 'view').filter(flows_at_systems_q([self.system])))
        return {str(flow.pk): flow for flow in flows}

    def _row_of(self, flow, **changes):
        values = {'ref': str(flow.pk), 'protocol': flow.protocol.name, 'port': flow.ports_display}
        for end in ENDS:
            obj = getattr(flow, end)
            values[end] = str(obj) if obj is not None else getattr(flow, f'{end}_external')
            values[f'{end}_ref'] = lookup.reference(obj) if obj is not None else ''
        if flow.is_remote_access:
            values |= {'access_method': flow.access_method, 'access_enabled': flow.access_enabled}
            return AccessRow(initial=values | changes)
        return ConnectionRow(initial=values | {'purpose': flow.purpose} | changes)

    def load(self):
        self.known = list(self.flows)
        rows = [self._row_of(flow) for flow in self.flows.values()] or self._copied_rows()
        self.flow_rows = [row for row in rows if isinstance(row, ConnectionRow)]
        self.access_rows = [row for row in rows if isinstance(row, AccessRow)]
        self._list_names({}, {})

    def _copied_rows(self):
        """
        The connections of the machine this one is a copy of. An end that was
        one of its devices becomes this system's device with the same role.
        """
        pk = self.request.GET.get('copy', '')
        original = OTSystem.objects.restrict(self.user, 'view').filter(pk=pk).first() if pk.isdecimal() else None
        if original is None:
            return []
        by_role = defaultdict(list)
        for own in (self.system.devices, self.system.virtual_machines):
            for member in own.restrict(self.user, 'view'):
                by_role[member.role_id].append(member)
        theirs = {lookup.reference(member) for member in (*original.devices.all(), *original.virtual_machines.all())}
        rows = []
        flows = DataFlow.objects.restrict(self.user, 'view').filter(flows_at_systems_q([original]))
        for flow in with_ends(flows):
            changes = {'ref': ''}
            for end in ENDS:
                obj = getattr(flow, end)
                if obj == original:
                    changes |= {end: str(self.system), f'{end}_ref': lookup.reference(self.system)}
                elif obj is not None and lookup.reference(obj) in theirs:
                    same = by_role[obj.role_id]
                    mine = same[0] if len(same) == 1 else self.system
                    changes |= {end: str(mine), f'{end}_ref': lookup.reference(mine)}
            rows.append(self._row_of(flow, **changes))
        return rows

    # -- what was typed ---------------------------------------------------------------------------

    def read(self, data):
        self.known = data.getlist('known')
        self.flow_rows = ConnectionRow.from_post(data)
        self.access_rows = AccessRow.from_post(data)
        self._list_names(
            {row.value('name').casefold(): row for row in NameRow.from_post(data, key='name')},
            {row.value('name').casefold(): row for row in ProtocolRow.from_post(data, key='name')},
        )

    @property
    def lines(self):
        return [row for row in (*self.flow_rows, *self.access_rows) if not row.is_blank]

    def _list_names(self, posted_names, posted_protocols):
        """Look up what the lines mention, and make a row for each name and protocol NetBox doesn't know."""
        #: End objects by (row id, end), for the ends that need no answer.
        self.objects = {}
        protocols = {protocol.name.casefold(): protocol for protocol in Protocol.objects.all()}
        used, new_protocols = {}, {}
        for row in self.lines:
            protocol = row.value('protocol')
            if protocol and protocol.casefold() not in protocols:
                new_protocols.setdefault(protocol.casefold(), protocol)
            for end in ENDS:
                self._look_up(row, end, used)

        self.protocol_rows = [
            posted_protocols.get(key) or ProtocolRow(
                initial={'name': name, 'carried_by': CarriedByChoices.NETWORK}, ident=name,
            )
            for key, name in new_protocols.items()
        ]
        for row in self.protocol_rows:
            row.is_unseen = row.value('name').casefold() not in posted_protocols
        self.off_network = {key for key, protocol in protocols.items() if not protocol.on_network} | {
            row.value('name').casefold() for row in self.protocol_rows
            if row.value('carried_by') != CarriedByChoices.NETWORK
        }
        self.options = ZoneOptions(self.user)
        self.name_rows = [self._name_row(item, posted_names.get(key)) for key, item in used.items()]
        self._ask_zones()

    def _look_up(self, row, end, used):
        """Find the object an end means, or add its name to `used`."""
        text = row.value(end)
        if not text:
            self.objects[id(row), end] = self.system
            return
        # Unchanged since the page was made: the same object, also when others have the same name.
        same = lookup.dereference(row.value(f'{end}_ref'), self.user) if row.value(f'{end}_ref') else None
        if same is not None and str(same).casefold() == text.casefold():
            self.objects[id(row), end] = same
            return
        item = used.get(text.casefold())
        if item is None:
            near, far = lookup.find_ends(text, self.system, self.user)
            flow = self.flows.get(row.value('ref'))
            was_name = flow is not None and getattr(flow, f'{end}_external').casefold() == text.casefold()
            if len(near) == 1 and not was_name:
                self.objects[id(row), end] = near[0]
                return
            item = UsedName(text, [*near, *far])
            item.zone = getattr(flow, f'{end}_zone') if was_name else lookup.known_zone_of_name(text, self.user)
            item.is_known_name = was_name or item.zone is not None
            used[text.casefold()] = item
        item.used.append((row, end))

    def _name_row(self, item, posted):
        guess = self._guess(item)
        row = posted or NameRow(initial={'name': item.name, 'what': guess, 'guess': guess}, ident=item.name)
        # What was typed last can change the suggestion after the page showed it.
        changed = posted is not None and row.suggest(guess)
        row.about, row.is_unseen = item, posted is None or changed
        row.offer_what([(lookup.reference(obj), self._describe(obj)) for obj in item.found])
        return row

    def _guess(self, item):
        """What a name most likely is. Shown to be changed, never saved unseen."""
        if item.is_known_name:
            return NameRow.NAME_ONLY
        if item.found:
            return lookup.reference(item.found[0])
        carried_by_hand = all(row.value('protocol').casefold() in self.off_network for row, _end in item.used)
        gets_in = any(isinstance(row, AccessRow) and end == 'source' for row, end in item.used)
        if carried_by_hand or gets_in or not self.additions.may('add', Device):
            return NameRow.NAME_ONLY
        return NameRow.SERVER

    @staticmethod
    def _describe(obj):
        """An object in a list to choose from: "HMI-1, device at North"."""
        kind = obj._meta.verbose_name
        site = getattr(obj, 'site', None)
        return _('{name}, {kind} at {site}').format(name=obj, kind=kind, site=site) if site else f'{obj}, {kind}'

    # -- zones of new names ------------------------------------------------------------------------------

    def _ask_zones(self):
        """Offer a zone where a name needs one: with a name only, and once for each new network."""
        typed = [(addresses.PLANT, row.value('address')) for row in self.name_rows if row.is_device]
        self.networks = addresses.networks_for(typed, None)
        resolver, first = ZoneResolver(), {}
        for row in self.name_rows:
            if row.is_name_only:
                self._ask_zone_of_name(row)
                continue
            parsed = addresses.parse_address(row.value('address')) if row.is_device else None
            if parsed is None:
                continue
            row.network = network = addresses.network_of(parsed[0], addresses.PLANT, self.networks)
            row.in_zone = resolver.zone_of_prefix(network.prefix) if network.prefix else None
            if row.in_zone is not None:
                continue
            if network.key in first:
                row.zone_note = _('Same network as {name}').format(name=first[network.key])
                continue
            first[network.key] = row.value('name')
            level = ZoneLevelChoices.AREA if row.value('what') == NameRow.MEMBER else ZoneLevelChoices.OPERATIONS
            row.ask_zone(self.options, '' if network.prefix else self.options.guess(level))

    def _ask_zone_of_name(self, row):
        used = row.about.used
        if all(line.value('protocol').casefold() in self.off_network for line, _end in used):
            row.zone_note = _('Not applicable')
            return
        gets_in = any(isinstance(line, AccessRow) and end == 'source' for line, end in used)
        suggestion = str(row.about.zone.pk) if row.about.zone else (
            self.options.guess(ZoneLevelChoices.OUTSIDE) if gets_in else ''
        )
        row.ask_zone(self.options, suggestion)

    # -- saving -----------------------------------------------------------------------------------------------

    def rows(self):
        return [*self.flow_rows, *self.access_rows, *self.name_rows, *self.protocol_rows]

    def save(self):
        for row in (*self.name_rows, *self.protocol_rows):
            if row.is_unseen:
                row.refuse(_('This name is not in NetBox. Check that it is correct, then save again.'))
        for row in self.name_rows:
            address = row.value('address') if row.is_device else ''
            if address and addresses.parse_address(address) is None:
                row.refuse(_('This is not a valid IP address.'), 'address')
        if self.has_problems:
            return
        #: What each name turned out to be.
        self.ends = {}
        # Names with a new network's zone first; the others in that network follow it.
        for row in sorted(self.name_rows, key=lambda row: not row.asks_zone):
            with self.refusing(row):
                self.ends[row.value('name').casefold()] = self._save_name(row)
        self.protocols = {}
        for row in self.protocol_rows:
            with self.refusing(row):
                name = row.value('name')
                self.protocols[name.casefold()] = self.additions.protocol(name, row.value('carried_by'))
        if self.has_problems:
            return
        self._remove_flows()
        for row in self.lines:
            with self.refusing(row):
                self._save_flow(row)

    def _save_name(self, row):
        """Make or find what a name stands for."""
        name, what = row.value('name'), row.value('what')
        if what == NameRow.NAME_ONLY:
            zone = self.additions.zone(self.options.read(row)) if row.asks_zone else row.about.zone
            return End(name=name, zone=zone)
        if what == NameRow.SYSTEM:
            return End(self.additions.system(name))
        if not row.is_device:
            obj = lookup.dereference(what, self.user)
            if obj is None:
                raise Refused(_('Select what it is.'))
            return End(obj)
        is_member = what == NameRow.MEMBER
        device = self.additions.device(
            name, str(starters.SERVER_ROLE) if what == NameRow.SERVER else '',
            self.system.location if is_member else None,
        )
        if is_member:
            self.system.snapshot()
            self.system.devices.add(device)
        if row.network is not None:
            prefix = row.network.prefix or self.additions.prefix(row.network.network, None)
            if row.asks_zone and (zone := self.additions.zone(self.options.read(row))):
                self.additions.put_in_zone(prefix, zone)
            self.additions.set_address(device, addresses.PLANT, row.value('address'), row.network.network, None)
        return End(device)

    def _remove_flows(self):
        """Delete the connections whose line was taken off the page, not ones added by others meanwhile."""
        kept = {row.value('ref') for row in self.lines}
        for pk in self.known:
            if pk in self.flows and pk not in kept:
                flow = self.flows[pk]
                with self.refusing():
                    if not self.user.has_perm('netbox_ot.delete_dataflow', flow):
                        raise Refused(_('You do not have permission to delete the connection {flow}.').format(
                            flow=flow,
                        ))
                    flow.snapshot()
                    # Deleted through a copy: this one is still needed when the page comes back.
                    DataFlow.objects.get(pk=flow.pk).delete()

    def _end(self, row, end):
        return End(self.objects[id(row), end]) if (id(row), end) in self.objects \
            else self.ends[row.value(end).casefold()]

    def _save_flow(self, row):
        ends = {end: self._end(row, end) for end in ENDS}
        if not any(self._is_ours(item.object) for item in ends.values()):
            raise Refused(_('One end must be {system} or one of its devices.').format(system=self.system))
        saved = self.flows.get(row.value('ref'))
        # Fetched again, so a refused change leaves nothing behind.
        flow = DataFlow.objects.get(pk=saved.pk) if saved else DataFlow()
        if saved is not None:
            flow.snapshot()
        protocol = self._protocol(row.value('protocol'))
        wanted = {
            'protocol': protocol, 'ports': self._ports(row, flow, protocol), **self._details(row),
        }
        for end, item in ends.items():
            wanted |= {end: item.object, f'{end}_external': item.name, f'{end}_zone': item.zone}
        changed = {name: value for name, value in wanted.items() if saved is None or getattr(flow, name) != value}
        if changed:
            for name, value in changed.items():
                setattr(flow, name, value)
            self.additions.save(flow)

    def _is_ours(self, obj):
        if obj == self.system:
            return True
        members = {Device: self.system.devices, VirtualMachine: self.system.virtual_machines}.get(type(obj))
        return members is not None and members.filter(pk=obj.pk).exists()

    def _protocol(self, name):
        # Nobody has to know the protocol to record the connection.
        return self.protocols.get(name.casefold()) or self.additions.protocol(name or UNKNOWN)

    @staticmethod
    def _ports(row, flow, protocol):
        text = row.value('port')
        try:
            ports = [int(part) for part in text.replace(' ', '').split(',') if part]
        except ValueError:
            raise Refused(_('A port must be a number, for example 4840. Separate several ports with commas.'))
        # Another protocol was picked and the port left alone: the old one's usual port goes with it.
        if flow.pk and flow.protocol != protocol and ports == flow.ports == flow.protocol.default_ports:
            ports = []
        return ports or list(protocol.default_ports)

    @staticmethod
    def _details(row):
        if isinstance(row, AccessRow):
            return {
                'purpose': PurposeChoices.REMOTE_ACCESS, 'access_method': row.value('access_method'),
                'access_enabled': row.value('access_enabled'),
            }
        return {'purpose': row.value('purpose') or 'other'}

    # -- the page ------------------------------------------------------------------------------------------------

    def get_context(self):
        return {
            'flow_rows': [*self.flow_rows, ConnectionRow()],
            'access_rows': [*self.access_rows, AccessRow()],
            'known': self.known,
            **self.names_context(),
            'protocol_names': lookup.protocol_names(self.user),
        }

    def names_context(self):
        return {'name_rows': self.name_rows, 'protocol_rows': self.protocol_rows}


class ConnectionRowView(ConnectionsStep):
    """An empty line, fetched when someone starts typing in the last one."""

    def get(self, request, pk, kind):
        row = AccessRow() if kind == AccessRow.section else ConnectionRow()
        return row_response(request, f'netbox_ot/steps/{row.section}_row.html', row, {'object': self.system})


class NamesView(ConnectionsStep):
    """The names typed so far that NetBox doesn't know. Saves nothing."""

    def post(self, request, pk):
        self.read(request.POST)
        return render(request, 'netbox_ot/steps/names.html', {'object': self.system, **self.names_context()})
