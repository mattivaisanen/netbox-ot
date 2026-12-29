"""
Step 5, Check: is this right?

Shows what was described as a picture, asks once for each firewall on the
way, and lets a person confirm the paths. Conduits that don't exist yet are
made on saving, so nobody has to know what a conduit is to get here.
"""
from django.urls import reverse
from django.utils.functional import cached_property
from django.utils.translation import gettext as _

from .. import fixes, members
from ..access import Access
from ..choices import FlowStatusChoices
from ..filtersets import flows_at_systems_q
from ..models import DataFlow, with_ends
from ..picture import draw
from ..plan import Plan
from ..zones import ZoneResolver
from .base import StepView
from .rows import CrossingRow, JumpHostRow


class CheckStep(StepView):
    name = 'check'
    template_name = 'netbox_ot/steps/check.html'

    def _make_plan(self):
        flows = DataFlow.objects.restrict(self.user, 'view').filter(flows_at_systems_q([self.system])).exclude(
            status=FlowStatusChoices.RETIRED,
        )
        return Plan(with_ends(flows), ZoneResolver())

    @cached_property
    def plan(self):
        return self._make_plan()

    def _make_rows(self, crossings, hosts):
        """A row for each firewall nobody has named yet, and for each flow that passes a DMZ; from posted ones."""
        self.crossing_rows, self.host_rows = [], []
        for crossing in sorted(self.plan.crossings.values(), key=lambda item: -item.zones[0].level_rank):
            row = crossings.get(crossing.key) or CrossingRow(
                initial={'key': crossing.key, 'firewalled': CrossingRow.NONE if crossing.conduit.unfiltered else ''},
                ident=crossing.key,
            )
            row.about = crossing
            self.crossing_rows.append(row)
        for flow in self.plan.paths:
            if passed := self.plan.passed_dmz(flow):
                key = str(flow.pk)
                row = hosts.get(key) or JumpHostRow(initial={'flow': key}, ident=key)
                row.about, row.dmz = flow, passed[0]
                self.host_rows.append(row)

    def load(self):
        self._make_rows({}, {})

    def read(self, data):
        self._make_rows(
            {row.value('key'): row for row in CrossingRow.from_post(data, key='key')},
            {row.value('flow'): row for row in JumpHostRow.from_post(data, key='flow')},
        )

    def undone(self):
        self.plan = self._make_plan()
        for row in self.crossing_rows:
            row.about = self.plan.crossings.get(row.about.key, row.about)

    def rows(self):
        return [*self.crossing_rows, *self.host_rows]

    # -- saving --------------------------------------------------------------------------------

    @property
    def confirms(self):
        return any(name in self.request.POST for name in ('_confirm', '_confirm_next'))

    def save(self):
        if self.confirms and self.request.POST.get('shown', '') != self.plan.signature:
            self.problems.append(_('The paths changed while this page was open. Check them again before you confirm.'))
            return
        for row in self.crossing_rows:
            self._save_crossing(row)
        if self.has_problems:
            return
        for row in self.host_rows:
            if row.value('host'):
                with self.refusing(row):
                    # Fetched again, so a refused change leaves the plan as it was.
                    flow = DataFlow.objects.get(pk=row.about.pk)
                    fixes.add_jump_host(self.additions, flow, row.dmz, row.value('host'), row.value('address'))
        if self.has_problems or not self.confirms:
            return
        # Worked out again: the conduits exist now, and a jump host can change a path.
        plan = self._make_plan()
        for flow in plan.unconfirmed:
            with self.refusing():
                fixes.confirm(self.additions, flow, [crossing.conduit for crossing in plan.paths[flow]])

    def _save_crossing(self, row):
        """Name the firewall, or make a conduit that a confirmed path needs."""
        conduit, name = row.about.conduit, row.value('firewall')
        unfiltered = row.value('firewalled') == CrossingRow.NONE
        if name and unfiltered:
            row.refuse(_('Enter a firewall or select that there is none, not both.'), 'firewall')
        elif name or unfiltered != conduit.unfiltered or (conduit.pk is None and (unfiltered or self.confirms)):
            with self.refusing(row, 'firewall'):
                fixes.set_firewall(self.additions, conduit, name, unfiltered)

    def next_url(self):
        if '_confirm_next' in self.request.POST or '_save_next' in self.request.POST:
            return f"{reverse('plugins:netbox_ot:otsystem_add')}?next_to={self.system.pk}"
        if '_goto' not in self.request.POST:
            # Every other button here finishes.
            self.request.POST = self.request.POST.copy()
            self.request.POST['_finish'] = ''
        return super().next_url()

    # -- the page ------------------------------------------------------------------------------------

    def get_context(self):
        access = Access(self.user)
        found = [member.object for member in members.members_of(self.system, access, ZoneResolver())]
        return {
            'crossing_rows': self.crossing_rows,
            'asks_firewall': any(not row.about.firewalls for row in self.crossing_rows),
            'host_rows': self.host_rows,
            'picture': draw(self.plan, access, found),
            'has_flows': bool(self.plan.flows),
            'path_count': len(self.plan.unconfirmed),
            'signature': self.plan.signature,
            'place': self.system.location or self.system.site,
        }
