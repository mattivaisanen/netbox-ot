"""
Which zone something is in.

Zones are assigned to prefixes, never to devices. A device's zones follow
from its IP addresses: each address is in the zone of the most specific
zoned prefix that contains it, in the same VRF. So moving a device to
another subnet moves it to another zone without anyone touching the plugin.

- an IP address: one zone or none;
- a device or virtual machine: the zones of all its addresses;
- an OT system: the zones of all its members;
- a prefix: the zone of the most specific zoned prefix containing it;
- a zone: itself;
- a data flow end given by name only: the zone recorded with the name.

It also holds the conduits between zones, loaded once, for working out the
paths of data flows (paths.py).

ZoneResolver answers these with a few queries per page instead of a few per
object: it loads every zoned prefix once, and loads the addresses of many
devices at once with prime().
"""
from collections import defaultdict

import netaddr
from django.contrib.contenttypes.models import ContentType

from dcim.models import Device
from ipam.models import IPAddress, Prefix
from virtualization.models import VirtualMachine

from . import paths
from .models import Conduit, OTSystem, Zone, ZonePrefix


class ZoneResolver:
    def __init__(self):
        # (vrf_id, IPNetwork, zone), most specific first.
        self._networks = None
        self._zones = {}
        self._device_zones = {}
        self._vm_zones = {}
        self._system_members = {}
        self._conduits = None
        self._doors = None
        self._all_zones = None

    # -- prefixes and addresses --------------------------------------------

    def _load_networks(self):
        if self._networks is None:
            rows = ZonePrefix.objects.select_related('zone', 'prefix')
            self._networks = sorted(
                ((row.prefix.vrf_id, netaddr.IPNetwork(str(row.prefix.prefix)), row.zone) for row in rows),
                key=lambda item: item[1].prefixlen, reverse=True,
            )
        return self._networks

    def zone_of_network(self, network, vrf_id):
        """The zone of an address or network (netaddr or text) in a VRF (None: global), or None."""
        network = netaddr.IPNetwork(str(network))
        for zone_vrf_id, zone_network, zone in self._load_networks():
            if zone_vrf_id == vrf_id and zone_network.version == network.version and network in zone_network:
                return zone
        return None

    def zone_of_ip(self, ip):
        return self.zone_of_network(ip.address.ip, ip.vrf_id)

    def zone_of_prefix(self, prefix):
        return self.zone_of_network(prefix.prefix, prefix.vrf_id)

    # -- devices, VMs and systems --------------------------------------------

    def prime(self, device_ids=(), vm_ids=()):
        """Load the addresses of many devices and VMs in two queries."""
        device_ids = set(device_ids) - set(self._device_zones)
        vm_ids = set(vm_ids) - set(self._vm_zones)
        for ids, cache, path in (
            (device_ids, self._device_zones, 'interface__device_id'),
            (vm_ids, self._vm_zones, 'vminterface__virtual_machine_id'),
        ):
            if not ids:
                continue
            found = defaultdict(set)
            rows = IPAddress.objects.filter(**{f'{path}__in': ids}).values_list(path, 'address', 'vrf_id')
            for owner_id, address, vrf_id in rows:
                if zone := self.zone_of_network(address.ip, vrf_id):
                    found[owner_id].add(zone)
            for owner_id in ids:
                cache[owner_id] = frozenset(found.get(owner_id, ()))

    def device_zones(self, device_id):
        if device_id not in self._device_zones:
            self.prime(device_ids=(device_id,))
        return self._device_zones[device_id]

    def vm_zones(self, vm_id):
        if vm_id not in self._vm_zones:
            self.prime(vm_ids=(vm_id,))
        return self._vm_zones[vm_id]

    def system_members(self, system_id):
        """(device ids, VM ids) of a system."""
        if system_id not in self._system_members:
            self.prime_systems((system_id,))
        return self._system_members[system_id]

    def prime_systems(self, system_ids):
        """Load the members of many systems, and their addresses."""
        system_ids = set(system_ids) - set(self._system_members)
        if not system_ids:
            return
        members = {pk: (set(), set()) for pk in system_ids}
        systems = OTSystem.objects.filter(pk__in=system_ids)
        for system_id, device_id in systems.values_list('pk', 'device_memberships__device_id'):
            if device_id:
                members[system_id][0].add(device_id)
        for system_id, vm_id in systems.values_list('pk', 'vm_memberships__virtual_machine_id'):
            if vm_id:
                members[system_id][1].add(vm_id)
        self._system_members.update(members)
        self.prime(
            device_ids={pk for devices, _vms in members.values() for pk in devices},
            vm_ids={pk for _devices, vms in members.values() for pk in vms},
        )

    def system_zones(self, system_id):
        devices, vms = self.system_members(system_id)
        zones = set()
        for device_id in devices:
            zones |= self.device_zones(device_id)
        for vm_id in vms:
            zones |= self.vm_zones(vm_id)
        return frozenset(zones)

    def zones_of(self, obj):
        """The zones of any data flow end (see the module docstring)."""
        if obj is None:
            return frozenset()
        if isinstance(obj, Zone):
            return frozenset((obj,))
        if isinstance(obj, OTSystem):
            return self.system_zones(obj.pk)
        if isinstance(obj, Device):
            return self.device_zones(obj.pk)
        if isinstance(obj, VirtualMachine):
            return self.vm_zones(obj.pk)
        if isinstance(obj, Prefix):
            zone = self.zone_of_prefix(obj)
            return frozenset((zone,)) if zone else frozenset()
        return frozenset()

    # -- data flows -----------------------------------------------------------

    def prime_flows(self, flows):
        """Load what the ends of many flows need, so flow_zones() costs no queries."""
        content_types = ContentType.objects.get_for_models(OTSystem, Device, VirtualMachine).values()
        types = {ct.pk: ct.model for ct in content_types}
        ids = defaultdict(set)
        for flow in flows:
            for type_id, object_id in (
                (flow.source_type_id, flow.source_id), (flow.target_type_id, flow.target_id),
                (flow.via_type_id, flow.via_id),
            ):
                if type_id in types:
                    ids[types[type_id]].add(object_id)
        self.prime_systems(ids['otsystem'])
        self.prime(device_ids=ids['device'], vm_ids=ids['virtualmachine'])

    def flow_zones(self, flow):
        """
        (source zones, target zones) of a flow. The target's zone comes from
        the target address when one is set, since that is the address the
        firewall sees.
        """
        source = self._end_zones(flow.source, flow.source_zone)
        if flow.target_address_id:
            zone = self.zone_of_ip(flow.target_address)
            target = frozenset((zone,)) if zone else self._end_zones(flow.target, flow.target_zone)
        else:
            target = self._end_zones(flow.target, flow.target_zone)
        return source, target

    def _end_zones(self, end, zone_of_name):
        return self.zones_of(end) if end is not None else frozenset(filter(None, (zone_of_name,)))

    def flow_waypoints(self, flow):
        """[source zones, via zones, target zones] of a flow; the via's are empty when it has none."""
        source, target = self.flow_zones(flow)
        return [source, self.zones_of(flow.via) if flow.via_id else frozenset(), target]

    # -- conduits and paths ---------------------------------------------------

    def conduits(self):
        """Every conduit by ID, with its zones."""
        if self._conduits is None:
            queryset = Conduit.objects.select_related('zone_a', 'zone_b').prefetch_related('enforced_by')
            self._conduits = {conduit.pk: conduit for conduit in queryset}
        return self._conduits

    def doors(self):
        if self._doors is None:
            self._doors = paths.graph(sorted(self.conduits().values(), key=lambda conduit: conduit.name))
        return self._doors

    def route(self, flow):
        """The flow's paths.Route: its confirmed path, whether it still fits, and the suggestion."""
        conduits = self.conduits()
        confirmed = [conduits.get(pk) for pk in flow.path]
        return paths.route(
            self.flow_waypoints(flow), self.doors(), confirmed, on_network=flow.protocol.on_network,
            direct=flow.is_modem,
        )

    def zones(self):
        """Every zone, by name."""
        if self._all_zones is None:
            self._all_zones = list(Zone.objects.order_by('name'))
        return self._all_zones

    def propose(self, flow, route):
        """paths.propose() for one flow: its path, with unsaved conduits where none exists yet."""
        return paths.propose(route, self.doors(), self.zones(), direct=flow.is_modem)


def crossing(source_zones, target_zones):
    """
    Does a flow leave its zone? Only when both ends have a zone and they
    share none: an end without a zone can't be judged, and an end that spans
    zones (a system with members on two networks) may talk inside one.
    """
    return bool(source_zones and target_zones and not (source_zones & target_zones))
