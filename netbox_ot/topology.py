"""
The data behind the topology views. Nothing is drawn by hand: every view is
built from systems, members, flows, zones and conduits as they are now.

- system_topology(): one system in the middle, its member devices inside
  it (name and role), and its flows around it grouped by the zone at the
  far end.
- zone_map(): zones top down by level, the conduits between them and the
  OT systems in each.

Both take the Access of the user looking, and hold only what that user may
view.

Templates draw the result with NetBox's own cards, borders and colour
classes, so it follows the theme.
"""
from collections import defaultdict
from dataclasses import dataclass, field

from django.contrib.contenttypes.models import ContentType
from django.db.models import Prefetch

from dcim.models import Device
from virtualization.models import VirtualMachine

from . import findings
from .access import HIDDEN
from .choices import FlowStatusChoices, ZoneLevelChoices
from .filtersets import flows_at_systems_q
from .models import Conduit, DataFlow, OTSystem, Zone, with_flow_count
from .zones import ZoneResolver, crossing


def end_label(obj):
    """What an end is, in a word or two: a device's role, else its name."""
    if isinstance(obj, Device):
        return str(obj.role)
    if isinstance(obj, VirtualMachine):
        return str(obj.role) if obj.role else str(obj)
    return str(obj)


@dataclass
class FlowBox:
    flow: object
    #: The far end: a NetBox object, or the name of an end outside the plant.
    far: object
    #: "opens" from our side, or "opened by" the far end, as a short sentence.
    summary: str
    #: True when the flow has an open finding.
    finding: bool = False


@dataclass
class FlowGroup:
    #: The zone at the far end, or HIDDEN.
    zone: object
    #: Ends outside the plant while no zone is marked "outside the plant".
    outside: bool = False
    conduits: list = field(default_factory=list)
    boxes: list = field(default_factory=list)

    @property
    def rank(self):
        if self.outside:
            return -1, ''
        if self.zone is HIDDEN:
            return len(ZoneLevelChoices.values()) + 1, ''  # last, so its place says nothing about its level
        return self.zone.level_rank, self.zone.name


def _summary(flow, ours_is_source, ours):
    ports = f' {flow.ports_display}' if flow.ports else ''
    conversation = f'{flow.protocol}{ports}'
    if ours_is_source:
        return f'#{flow.pk} · {end_label(ours)} starts {conversation}'
    return f'#{flow.pk} · starts {conversation} to {end_label(ours)}'


def system_flows(system):
    """Flows that start or end at the system or one of its members, not retired."""
    return DataFlow.objects.filter(flows_at_systems_q([system])).exclude(
        status=FlowStatusChoices.RETIRED,
    ).select_related('target_address', 'protocol').prefetch_related('source', 'target', 'via')


def system_topology(system, access, resolver=None):
    resolver = resolver or ZoneResolver()
    flows = list(system_flows(system).restrict(access.user, 'view'))
    resolver.prime_flows(flows)
    device_ids, vm_ids = resolver.system_members(system.pk)
    types = ContentType.objects.get_for_models(OTSystem, Device, VirtualMachine)

    def is_ours(type_id, object_id):
        return (
            (type_id == types[OTSystem].pk and object_id == system.pk)
            or (type_id == types[Device].pk and object_id in device_ids)
            or (type_id == types[VirtualMachine].pk and object_id in vm_ids)
        )

    flagged = {
        flow.pk for flow, _key, _detail in findings.check_flows(
            DataFlow.objects.filter(pk__in=[f.pk for f in flows]), resolver,
        )
    }
    groups = {}
    inside = []
    for flow in flows:
        source_ours = is_ours(flow.source_type_id, flow.source_id)
        target_ours = is_ours(flow.target_type_id, flow.target_id)
        state = flow.pk in flagged
        if source_ours and target_ours:
            inside.append(FlowBox(flow, flow.target, _summary(flow, True, flow.source), state))
            continue
        ours = flow.source if source_ours else flow.target
        far_external = flow.target_external if source_ours else flow.source_external
        far = far_external or (flow.target if source_ours else flow.source)
        source_zones, target_zones = resolver.flow_zones(flow)
        far_zones = target_zones if source_ours else source_zones
        if not crossing(source_zones, target_zones):
            far_zones = frozenset()  # same zone: drawn next to the system, not in another zone's group
        zone = min(far_zones, key=lambda z: (z.level_rank, z.name)) if far_zones else None
        if zone is None and far_external:
            group = groups.setdefault('outside', FlowGroup(None, outside=True))
        elif access.shown(zone) is HIDDEN:
            group = groups.setdefault('hidden', FlowGroup(HIDDEN))
        else:
            group = groups.setdefault(zone.pk if zone else None, FlowGroup(zone))
        # The conduits of its confirmed path, as the firewalls this group of flows depends on.
        for conduit in access.visible(filter(None, resolver.route(flow).confirmed)):
            if conduit not in group.conduits:
                group.conduits.append(conduit)
        group.boxes.append(FlowBox(flow, far, _summary(flow, source_ours, ours), state))

    same_zone = groups.pop(None, FlowGroup(None))
    ordered = sorted(groups.values(), key=lambda g: g.rank)
    # Higher levels to the left, lower to the right, so the picture reads top-down like the zone map.
    middle = (len(ordered) + 1) // 2
    members = sorted(
        [
            *system.devices.restrict(access.user, 'view').select_related('role'),
            *system.virtual_machines.restrict(access.user, 'view').select_related('role'),
        ],
        key=lambda member: str(member),
    )
    return {
        'left': ordered[:middle],
        'right': ordered[middle:],
        'same_zone': same_zone.boxes,
        'inside': inside,
        'members': members,
        'zones': sorted(
            access.visible(resolver.system_zones(system.pk)), key=lambda z: (z.level_rank, z.name),
        ),
        'flow_count': len(flows),
    }


@dataclass
class Band:
    zone: object
    systems: list = field(default_factory=list)
    #: Conduits joining this zone and the next one down.
    conduits_below: list = field(default_factory=list)


def zone_map(access, systems=None, resolver=None):
    """
    {'bands': [Band, ...] top down, 'skipping': conduits between zones that
    are not next to each other, 'crossings': flows with no route}. A conduit
    is on the map only when both its zones are.
    """
    resolver = resolver or ZoneResolver()
    zones = sorted(Zone.objects.all(), key=lambda zone: (zone.level_rank, zone.name))
    systems = access.visible(OTSystem.objects.all() if systems is None else systems)
    resolver.prime_systems(system.pk for system in systems)
    in_zone = defaultdict(list)
    for system in systems:
        for zone in resolver.system_zones(system.pk):
            in_zone[zone.pk].append(system)

    bands = [Band(zone, sorted(in_zone[zone.pk], key=str)) for zone in zones]
    neighbours = {
        frozenset((upper.zone.pk, lower.zone.pk)): upper for upper, lower in zip(bands, bands[1:])
    }
    skipping = []
    shown_zones = {zone.pk for zone in access.visible(zones)}
    conduits = with_flow_count(Conduit.objects.restrict(access.user, 'view').select_related('zone_a', 'zone_b'))
    for conduit in conduits.prefetch_related(
        Prefetch('enforced_by', queryset=Device.objects.restrict(access.user, 'view')),
    ):
        if not conduit.zone_ids <= shown_zones:
            continue
        if band := neighbours.get(conduit.zone_ids):
            band.conduits_below.append(conduit)
        else:
            skipping.append(conduit)
    crossings = access.visible_rows(findings.all_findings(keys={findings.FLOW_WITHOUT_CONDUIT}, name=access.name))
    # Left out only now: which zones are next to each other is worked out from all of them.
    bands = [band for band in bands if band.zone.pk in shown_zones]
    return {'bands': bands, 'skipping': skipping, 'crossings': crossings}
