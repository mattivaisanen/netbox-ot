"""Data flows in a table: each end with its zone, and the path in a few words."""
from dataclasses import dataclass

from django.utils.translation import gettext as _

from . import findings
from .access import HIDDEN
from .zones import ZoneResolver


@dataclass
class End:
    object: object
    name: str
    zones: list
    #: Is it on the network, so that a missing zone matters?
    needs_zone: bool


@dataclass
class PathSummary:
    text: str
    is_problem: bool = False
    #: Is there nothing left to do about it?
    is_done: bool = True


class FlowPaths:
    """What a table says about the flows it shows, for one user (Access, or None for nobody)."""

    def __init__(self, flows, access):
        self.access = access
        self.resolver = ZoneResolver()
        self.resolver.prime_flows(flows)

    def _name(self, obj):
        return self.access.name(obj) if self.access else str(HIDDEN)

    def end(self, flow, end):
        zones = self.resolver.flow_zones(flow)[end == 'target']
        return End(
            getattr(flow, end), getattr(flow, f'{end}_external'),
            sorted({self._name(zone) for zone in zones}), flow.protocol.on_network,
        )

    def summary(self, flow):
        route = self.resolver.route(flow)
        if not route.on_network:
            return PathSummary(_('Carried {how}').format(how=flow.protocol.get_carried_by_display().lower()))
        if not route.ends_known:
            return PathSummary(_('Not known'), is_done=False)
        if not route.needed:
            return PathSummary(_('Stays in the same zone'))
        keys = {key for key, _detail in findings.flow_findings(flow, route)}
        if findings.PASSES_DMZ in keys:
            return PathSummary(_('Passes through the DMZ without stopping'), is_problem=True)
        if findings.FLOW_WITHOUT_CONDUIT in keys:
            return PathSummary(_('No path'), is_problem=True)
        through = _('Through {firewalls}').format(firewalls=', '.join(self._firewalls(route)))
        if findings.CONDUIT_MISMATCH in keys:
            return PathSummary(_('{path}, not confirmed').format(path=through), is_done=False)
        return PathSummary(through)

    def _firewalls(self, route):
        """The firewalls on the way, each once; a conduit by its own name while its firewall is not known."""
        names = []
        for conduit in route.shown or ():
            may_view = self.access is not None and self.access.visible([conduit])
            devices = conduit.enforced_by.all() if may_view else ()
            names += [self._name(device) for device in devices] or [self._name(conduit)]
        return dict.fromkeys(names)
