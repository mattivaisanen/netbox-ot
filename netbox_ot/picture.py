"""
The picture of a system's connections: zones side by side by level, and one
line per data flow from who connects to what it reaches, through the
firewalls between the zones.

It is a CSS grid of NetBox's own cards, borders and colours. Zones are the
odd columns (tracks) of the grid, the borders between them the even ones.
Red is only for what somebody should change.
"""
from dataclasses import dataclass, field

from . import findings
from .models import Conduit


@dataclass
class Cell:
    """One field of the grid: a box with an end, a stretch of line, or a gate in the line."""
    kind: str
    track: int
    #: What is in a box: (object or name, what it is) pairs.
    items: list = field(default_factory=list)
    #: Of a gate.
    conduit: Conduit = None
    #: 'left' or 'right' on the last gate before the target.
    arrow: str = ''
    #: A DMZ the line goes through.
    passes: bool = False


@dataclass
class Line:
    """A data flow in the picture."""
    flow: object
    cells: list = field(default_factory=list)
    #: The zones and conduits by name, for a path that doesn't go one way through the columns.
    chain: list = field(default_factory=list)
    is_confirmed: bool = True
    problems: list = field(default_factory=list)


@dataclass
class Column:
    zone: object
    track: int


@dataclass
class Gate:
    """The border between two columns, with the firewalls the lines pass there."""
    track: int
    devices: list = field(default_factory=list)
    is_unknown: bool = False
    is_unfiltered: bool = False


@dataclass
class Picture:
    columns: list = field(default_factory=list)
    gates: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    #: Flows that pass no zones, or whose ends have none.
    others: list = field(default_factory=list)
    #: Members no flow starts or ends at.
    inside: list = field(default_factory=list)

    @property
    def grid(self):
        """grid-template-columns: wide tracks for zones, narrow ones for the borders."""
        return ' '.join(['minmax(9rem, 1fr)'] + ['minmax(4.5rem, .5fr) minmax(9rem, 1fr)'] * (len(self.columns) - 1))


def kind_of(end):
    """What an end is, in a word or two: a device's role, a system's kind."""
    if end is None:
        return ''
    if hasattr(end, 'role'):
        return str(end.role or '')
    if hasattr(end, 'kind'):
        return str(end.kind or end._meta.verbose_name)
    return str(end._meta.verbose_name)


def _box(flow, end):
    obj = getattr(flow, end)
    return (obj, kind_of(obj)) if obj is not None else (getattr(flow, f'{end}_external'), '')


def _chain(legs):
    """The zones of all legs in a row, the conduits between them, and the places in it where a via is."""
    zones, conduits, stops = [], [], []
    for leg in legs:
        if not leg:
            continue
        if zones:
            stops.append(len(zones) - 1)
        zones += leg[0::2] if not zones else leg[2::2]
        conduits += leg[1::2]
    return zones, conduits, stops


def _goes_one_way(positions):
    steps = [b - a for a, b in zip(positions, positions[1:])]
    return all(step > 0 for step in steps) or all(step < 0 for step in steps)


def draw(plan, access, members=()):
    """
    The Picture of a Plan. Zones, firewalls and flows the user may not view
    are hidden or left out; an end shows its name as on its data flow.
    """
    picture = Picture()
    drawn = {}
    for flow in access.visible(plan.flows):
        route = plan.routes[flow]
        if flow in plan.paths:
            zones, conduits, stops = _chain(plan.legs(flow))
        elif route.on_network and route.ends_known:
            shared = route.waypoints[0] & route.waypoints[-1]
            zones, conduits, stops = sorted(shared, key=str)[:1], [], []
        else:
            picture.others.append(flow)
            continue
        drawn[flow] = zones, conduits, stops

    order = sorted(
        {zone for zones, _conduits, _stops in drawn.values() for zone in zones},
        key=lambda zone: (zone.level_rank, zone.name),
    )
    tracks = {zone: 2 * number + 1 for number, zone in enumerate(order)}
    picture.columns = [Column(access.shown(zone), track) for zone, track in tracks.items()]
    gates = {track: Gate(track) for track in range(2, 2 * len(order), 2)}

    for flow, (zones, conduits, stops) in drawn.items():
        found = [
            key for key, _detail in findings.flow_findings(flow, plan.routes[flow]) if key in findings.PROBLEMS
        ]
        # A path that is only proposed can pass the DMZ too.
        passed = plan.passed_dmz(flow)
        if passed and findings.PASSES_DMZ not in found:
            found.append(findings.PASSES_DMZ)
        # Without conduits yet there is no route; the picture shows the proposed one instead.
        line = Line(flow, is_confirmed=plan.routes[flow].ok, problems=[
            findings.label(key) for key in found if key != findings.FLOW_WITHOUT_CONDUIT
        ])
        positions = [tracks[zone] for zone in zones]
        if _goes_one_way(positions):
            line.cells = _cells(flow, positions, conduits, stops, {tracks[zone] for zone in passed}, gates, access)
        else:
            line.chain = [access.name(zone) for zone in zones]
        picture.lines.append(line)
    picture.gates = list(gates.values())

    ends = {(end._meta.model_name, end.pk) for flow in plan.flows for end in (flow.source, flow.target) if end}
    picture.inside = [
        (member, kind_of(member)) for member in members if (member._meta.model_name, member.pk) not in ends
    ]
    return picture


def _cells(flow, positions, conduits, stops, passed, gates, access):
    """The cells of one line, `positions` being the tracks of the zones it passes."""
    if len(positions) == 1:
        return [Cell('pair', positions[0], [_box(flow, 'source'), _box(flow, 'target')])]
    boxes = {positions[0]: [_box(flow, 'source')], positions[-1]: [_box(flow, 'target')]}
    for stop in stops:
        boxes[positions[stop]] = [(flow.via, kind_of(flow.via))]
    step = 1 if positions[-1] > positions[0] else -1
    # A conduit is drawn on the first border after the zone it leaves.
    at_gate = {position + step: conduit for position, conduit in zip(positions, conduits)}
    cells = []
    for track in range(positions[0], positions[-1] + step, step):
        if track in boxes:
            cells.append(Cell('box', track, boxes[track]))
        elif track in at_gate:
            conduit = at_gate[track]
            cells.append(Cell('gate', track, conduit=conduit))
            _note_firewalls(gates[track], conduit, access)
        else:
            cells.append(Cell('line', track, passes=track in passed))
    cells[-2].arrow = 'right' if step > 0 else 'left'
    return cells


def _note_firewalls(gate, conduit, access):
    devices = list(conduit.enforced_by.all()) if conduit.pk else []
    gate.is_unfiltered |= conduit.unfiltered
    gate.is_unknown |= not devices and not conduit.unfiltered
    for device in devices:
        shown = access.shown(device)
        if shown not in gate.devices:
            gate.devices.append(shown)
