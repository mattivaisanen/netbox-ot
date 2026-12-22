"""
Which conduits a data flow passes.

Zones are places, conduits are doors between two of them, and a data flow is
a journey from the zone of its source to the zone of its target, often
through several doors: a PLC in a cell reaching the internet passes the cell
firewall, the core firewall and the edge firewall.

The plugin works out the shortest journey through the conduits that exist
(suggest()) and shows it on the flow. A person confirms it, or picks the
conduits by hand; only then is it stored (DataFlow.path). A stored path is
checked again on every page view (walk()), so a conduit that is deleted or
moved to other zones, or an end that moves to another zone, turns it back
into a finding instead of leaving a stale answer.

Where no conduits lead to the target, propose() fills the gaps with conduits
that are not saved yet, so a person can name the firewalls and confirm the
whole path in one go.

A mobile or dial-up modem goes around the firewalls: its path is one conduit
straight from outside to its target, marked as having no firewall.

A flow with a "via" (a DMZ proxy or a jump host) is two journeys: source to
via, then via to target.
"""
from collections import deque
from dataclasses import dataclass, field

from .choices import ZoneLevelChoices


@dataclass
class Route:
    """What the plugin knows about one flow's way through the zones."""
    #: Zones of the source, the via (when it has zones) and the target.
    waypoints: list
    #: Does the flow leave its zone at all? False also when an end has no zone.
    needed: bool
    #: The stored path (Conduit, or None for a deleted one), empty when nobody confirmed one.
    confirmed: list = field(default_factory=list)
    #: The stored path still leads from source to target.
    fits: bool = False
    #: The suggested path: a list of conduits, or None when no conduits lead there.
    suggestion: list = None
    #: False for what is carried by hand, serial or fieldbus: it passes no zones.
    on_network: bool = True

    @property
    def ends_known(self):
        """Do both ends have a zone?"""
        return bool(self.waypoints[0]) and bool(self.waypoints[-1])

    @property
    def is_confirmed(self):
        return bool(self.confirmed)

    @property
    def ok(self):
        return not self.needed or (self.is_confirmed and self.fits)

    @property
    def shown(self):
        """The path to draw: the confirmed one while it fits, else the suggestion (or None)."""
        if self.is_confirmed and self.fits:
            return self.confirmed
        return self.suggestion

    def legs(self, path=None):
        """The zones and conduits of `path` (default: shown) per leg, as walk() gives them, or None."""
        path = self.shown if path is None else path
        return walk(path, self.waypoints) if path is not None else None


def graph(conduits):
    """{zone: [(conduit, zone on the other side), ...]} for a list of conduits."""
    doors = {}
    for conduit in conduits:
        doors.setdefault(conduit.zone_a, []).append((conduit, conduit.zone_b))
        doors.setdefault(conduit.zone_b, []).append((conduit, conduit.zone_a))
    return doors


def shortest(doors, start, goal):
    """
    The fewest conduits from any zone in `start` to any zone in `goal`, as
    (conduits, zone reached). No conduits when the two share a zone; None
    when no conduits lead there. Breadth-first over a few dozen zones.
    """
    shared = start & goal
    if shared:
        return [], next(iter(sorted(shared, key=str)))
    came_from = {zone: None for zone in start}
    queue = deque(sorted(start, key=str))
    while queue:
        zone = queue.popleft()
        for conduit, other in doors.get(zone, ()):
            if other in came_from:
                continue
            came_from[other] = (zone, conduit)
            if other in goal:
                conduits, here = [], other
                while came_from[here]:
                    here, step = came_from[here]
                    conduits.append(step)
                return conduits[::-1], other
            queue.append(other)
    return None


def suggest(doors, waypoints):
    """The shortest path through every waypoint in turn, or None."""
    path, here = [], waypoints[0]
    for goal in waypoints[1:]:
        found = shortest(doors, here, goal)
        if found is None:
            return None
        conduits, reached = found
        path.extend(conduits)
        here = frozenset((reached,))
    return path


def walk(path, waypoints):
    """
    Follow `path` from the first waypoint. Returns the legs between
    waypoints, each a list alternating zone, conduit, zone, ...; or None when
    the path breaks (a deleted conduit, or one not joined to where the flow
    is) or doesn't end at the last waypoint.
    """
    goals = list(waypoints[1:])
    here = frozenset(waypoints[0])
    legs = [[]]
    steps = list(path)
    while True:
        # A via reached: the next leg starts there.
        while len(goals) > 1 and here & goals[0]:
            here = here & goals.pop(0)
            legs.append([])
        if not steps:
            break
        conduit = steps.pop(0)
        if conduit is None:
            return None
        if conduit.zone_a in here:
            near, far = conduit.zone_a, conduit.zone_b
        elif conduit.zone_b in here:
            near, far = conduit.zone_b, conduit.zone_a
        else:
            return None
        if not legs[-1]:
            legs[-1].append(near)
        legs[-1] += [conduit, far]
        here = frozenset((far,))
    if len(goals) != 1 or not here & goals[0]:
        return None
    return legs


def in_order(conduits, waypoints):
    """
    Conduits picked by hand, put in order by following them from the
    source. Any that don't join on are kept at the end, so the path shows
    as not leading to the target rather than losing a conduit.
    """
    left = sorted(conduits, key=lambda conduit: conduit.name)
    ordered, here = [], frozenset(waypoints[0])
    while left:
        step = next((c for c in left if c.zone_a in here or c.zone_b in here), None)
        if step is None:
            break
        left.remove(step)
        ordered.append(step)
        here = frozenset((step.zone_b if step.zone_a in here else step.zone_a,))
    return ordered + left


def passed_dmz(legs):
    """DMZ zones a path goes through without stopping (not where a leg starts or ends)."""
    return [
        zone for leg in legs or () for zone in leg[2:-1:2]
        if zone.level == ZoneLevelChoices.DMZ
    ]


def skips_level(conduit):
    """Does the conduit join the plant floor (levels 0 to 3) straight to a level above the DMZ?"""
    levels = {conduit.zone_a.level, conduit.zone_b.level}
    return bool(levels & set(ZoneLevelChoices.PLANT)) and bool(levels & set(ZoneLevelChoices.ABOVE_DMZ))


def around_firewalls(doors, start, goal):
    """The conduit without a firewall that joins `start` straight to `goal`, as a path, or None."""
    return next((
        [conduit] for zone in sorted(start, key=str) for conduit, other in doors.get(zone, ())
        if conduit.unfiltered and other in goal
    ), None)


def between(start, goal, zones, doors):
    """
    The zones a flow would normally pass from `start` to `goal`: the plant's
    operations network (level 3) and the DMZ, when they lie between the two
    levels. With several zones on a level, the one already joined to either
    end, else the first by name.
    """
    order = ZoneLevelChoices.values()
    if start.level not in order or goal.level not in order:
        return []
    first, last = sorted((start.level_rank, goal.level_rank))
    passed = []
    for level in (ZoneLevelChoices.OPERATIONS, ZoneLevelChoices.DMZ):
        if level in order and first < order.index(level) < last:
            joined = {other for zone in (start, goal) for _conduit, other in doors.get(zone, ())}
            choices = [zone for zone in zones if zone.level == level]
            if choices:
                passed.append(next((zone for zone in choices if zone in joined), choices[0]))
    return sorted(passed, key=lambda zone: zone.level_rank, reverse=start.level_rank > goal.level_rank)


def propose(route, doors, zones, direct=False):
    """
    The whole path of a flow as conduits, unsaved ones (without a pk) where
    no conduit exists yet; or None when the flow needs no path.
    """
    from .models import Conduit

    if not route.needed:
        return None
    if route.shown is not None:
        return route.shown
    path, here = [], route.waypoints[0]
    for goal in route.waypoints[1:]:
        if here & goal:
            here = here & goal
            continue
        start, end = min(here, key=lambda zone: zone.name), min(goal, key=lambda zone: zone.name)
        stops = [start, *([] if direct else between(start, end, zones, doors)), end]
        for near, far in zip(stops, stops[1:]):
            found = None if direct else shortest(doors, frozenset((near,)), frozenset((far,)))
            path += found[0] if found else [Conduit(zone_a=near, zone_b=far, unfiltered=direct)]
        here = frozenset((end,))
    return path


def route(waypoints, doors, confirmed, on_network=True, direct=False):
    """
    The Route for a flow whose ends (and via) are in the given zones.
    `confirmed` is the stored path as Conduit objects (None for deleted ones);
    `direct` for a flow that goes around the firewalls.
    """
    # An end without a zone can't be judged; a via without one is passed over.
    ends_known = bool(waypoints[0]) and bool(waypoints[-1])
    waypoints = [waypoints[0], *[zones for zones in waypoints[1:-1] if zones], waypoints[-1]]
    needed = ends_known and any(not (a & b) for a, b in zip(waypoints, waypoints[1:]))
    result = Route(
        waypoints=waypoints, needed=needed and on_network, confirmed=list(confirmed), on_network=on_network,
    )
    if not ends_known or not on_network:
        return result
    result.fits = bool(confirmed) and walk(confirmed, waypoints) is not None
    result.suggestion = around_firewalls(doors, waypoints[0], waypoints[-1]) if direct and needed \
        else suggest(doors, waypoints)
    return result
