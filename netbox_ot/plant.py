"""
The zone map: zones top down by level, what is in each of them, and the
conduits between them. It is the Plant page, and a part of it is on
locations and in the audit report.

Nothing is drawn by hand: it is built from systems, flows, zones and
conduits as they are now, and holds only what the user looking may view.
"""
from collections import defaultdict
from dataclasses import dataclass, field

from django.db.models import Prefetch

from dcim.models import Device
from ipam.models import Prefix

from . import findings
from .choices import FlowStatusChoices
from .filtersets import flows_at_systems_q
from .models import Conduit, DataFlow, OTSystem, Zone, with_ends, with_flow_count
from .picture import kind_of
from .zones import ZoneResolver


@dataclass
class Place:
    """Something else than a system in a zone: the other end of a data flow."""
    #: A NetBox object, or the name of an end that is not in NetBox.
    end: object
    kind: str = ''


@dataclass
class Band:
    """A zone on the map. Its zone is None for what has no zone."""
    zone: object
    systems: list = field(default_factory=list)
    places: list = field(default_factory=list)
    #: Conduits joining this zone and the next one down.
    conduits_below: list = field(default_factory=list)


@dataclass
class ZoneMap:
    bands: list
    #: Conduits between zones that are not next to each other on the map.
    others: list
    #: Systems and other ends that have no zone.
    without_zone: Band


def _flows(access, systems, resolver, narrowed):
    """The data flows on the map. `narrowed`: only those at the given systems."""
    flows = DataFlow.objects.restrict(access.user, 'view').exclude(status=FlowStatusChoices.RETIRED)
    if narrowed:
        flows = flows.filter(flows_at_systems_q(systems)) if systems else flows.none()
    flows = list(with_ends(flows))
    resolver.prime_flows(flows)
    return flows


def _places(access, flows, resolver):
    """
    {zone or None: Places} for the ends of data flows, and the jump hosts
    they stop at, that are no system and no part of one.
    """
    members = {
        (model, pk) for system in OTSystem.objects.values_list('pk', flat=True)
        for model, ids in zip(('device', 'virtualmachine'), resolver.system_members(system)) for pk in ids
    }
    places, seen = defaultdict(list), set()
    for flow in flows:
        source, target = resolver.flow_zones(flow)
        stops = [(flow.source, flow.source_external, source), (flow.target, flow.target_external, target)]
        if flow.via:
            stops.append((flow.via, '', resolver.zones_of(flow.via)))
        for obj, name, zones in stops:
            # Zones are on the map already, and networks are in them.
            if isinstance(obj, (OTSystem, Zone, Prefix)):
                continue
            key = (obj._meta.model_name, obj.pk) if obj else name
            if key in members or key in seen or (obj and not access.visible([obj])):
                continue
            seen.add(key)
            place = Place(obj, kind_of(obj)) if obj else Place(key)
            # What only a carried connection reaches needs no zone.
            if zones or flow.protocol.on_network:
                places[min(zones, key=lambda zone: zone.level_rank) if zones else None].append(place)
    return places


def zone_map(access, systems=None, resolver=None, zone=None):
    """
    The ZoneMap of the given systems (default: all), or of one zone and what
    it is joined to. Zones with nothing in them and no conduits are left out.
    """
    resolver = resolver or ZoneResolver()
    narrowed = systems is not None
    systems = access.visible(OTSystem.objects.select_related('kind') if systems is None else systems)
    resolver.prime_systems(OTSystem.objects.values_list('pk', flat=True))
    in_zone = defaultdict(list)
    for system in sorted(systems, key=str):
        for item in resolver.system_zones(system.pk) or (None,):
            in_zone[item].append(system)
    flows = _flows(access, systems, resolver, narrowed)
    places = _places(access, flows, resolver)

    zones = sorted(Zone.objects.all(), key=lambda item: (item.level_rank, item.name))
    shown = set(access.visible(zones))
    conduits = [
        conduit for conduit in with_flow_count(
            Conduit.objects.restrict(access.user, 'view').select_related('zone_a', 'zone_b'),
        ).prefetch_related(Prefetch('enforced_by', queryset=Device.objects.restrict(access.user, 'view')))
        if {conduit.zone_a, conduit.zone_b} <= shown
    ]
    if zone is not None:
        conduits = [conduit for conduit in conduits if zone.pk in conduit.zone_ids]
        zones = [item for item in zones if item == zone or any(item.pk in conduit.zone_ids for conduit in conduits)]
    joined = {pk for conduit in conduits for pk in conduit.zone_ids}
    used = {item for item in (*in_zone, *places) if item}
    if narrowed:
        # Of a part of the plant: only the zones it is in or its data flows pass, and the way between them.
        used |= {item for flow in flows for leg in resolver.route(flow).legs() or () for item in leg[::2]}
        conduits = [conduit for conduit in conduits if {conduit.zone_a, conduit.zone_b} <= used]
        joined = set()
    zones = [item for item in zones if item in shown and (item in used or item.pk in joined)]

    bands = [Band(item, in_zone[item], places[item]) for item in zones]
    neighbours = {frozenset((upper.zone.pk, lower.zone.pk)): upper for upper, lower in zip(bands, bands[1:])}
    others = []
    for conduit in conduits:
        if band := neighbours.get(conduit.zone_ids):
            band.conduits_below.append(conduit)
        else:
            others.append(conduit)
    without_zone = Band(None, in_zone[None], places[None]) if zone is None else Band(None)
    return ZoneMap(bands, others, without_zone)


def open_counts(access):
    """[(finding, how many)] over the whole plant, the network's problems first."""
    counts = defaultdict(int)
    for row in access.visible_rows(findings.all_findings(name=access.name)):
        counts[row.key] += 1
    found = [(finding, counts[finding.key]) for finding in findings.FINDINGS if counts[finding.key]]
    return sorted(found, key=lambda item: item[0].key not in findings.PROBLEMS)
