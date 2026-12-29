"""
The paths of a group of data flows together, usually those of one system,
with the conduits still to be made where none exists (paths.propose()).

Several flows can need the same missing conduit. It is one Crossing here, so
a person names its firewall once and every path uses it.
"""
from dataclasses import dataclass, field

from . import paths
from .models import Conduit


@dataclass
class Crossing:
    """A conduit that the flows pass: one that exists, or one still to be made."""
    key: str
    conduit: Conduit
    flows: list = field(default_factory=list)

    @property
    def is_new(self):
        return self.conduit.pk is None

    @property
    def zones(self):
        """The two zones, the lower level first."""
        return sorted((self.conduit.zone_a, self.conduit.zone_b), key=lambda zone: (-zone.level_rank, zone.name))

    @property
    def firewalls(self):
        return [] if self.is_new else list(self.conduit.enforced_by.all())

    @property
    def is_open(self):
        """Has nobody said which firewall it is, or that there is none?"""
        return not self.conduit.unfiltered and not self.firewalls


def _key(conduit):
    """What a crossing is recognised by between showing a page and saving it."""
    if conduit.pk:
        return str(conduit.pk)
    low, high = sorted((conduit.zone_a_id, conduit.zone_b_id))
    return f'{low}-{high}{"-open" if conduit.unfiltered else ""}'


class Plan:
    def __init__(self, flows, resolver):
        self.flows = list(flows)
        resolver.prime_flows(self.flows)
        self.routes = {flow: resolver.route(flow) for flow in self.flows}
        #: The path of each flow that needs one, as Crossings.
        self.paths = {}
        #: Every Crossing once, by key.
        self.crossings = {}
        for flow, route in self.routes.items():
            proposed = resolver.propose(flow, route)
            if proposed is None:
                continue
            self.paths[flow] = path = []
            for conduit in proposed:
                crossing = self.crossings.setdefault(_key(conduit), Crossing(_key(conduit), conduit))
                crossing.flows.append(flow)
                path.append(crossing)

    def legs(self, flow):
        """Zones and conduits of a flow's path per leg (paths.walk()), or None when it needs no path."""
        if flow not in self.paths:
            return None
        return paths.walk([crossing.conduit for crossing in self.paths[flow]], self.routes[flow].waypoints)

    def passed_dmz(self, flow):
        """The DMZ zones a flow goes through without stopping."""
        return paths.passed_dmz(self.legs(flow))

    @property
    def unconfirmed(self):
        """The flows whose path nobody confirmed, or no longer fits."""
        return [flow for flow in self.paths if not self.routes[flow].ok]

    @property
    def signature(self):
        """The paths as text, to see on saving that they are still the ones a person looked at."""
        return ';'.join(
            f'{flow.pk}:{",".join(crossing.key for crossing in self.paths[flow])}' for flow in self.unconfirmed
        )
