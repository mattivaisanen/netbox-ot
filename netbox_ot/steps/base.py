"""What the steps share: the bar with steps, saving, and going on to the next one."""
from contextlib import contextmanager
from dataclasses import dataclass

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.generic import View

from core.signals import clear_events
from utilities.request import safe_for_redirect
from utilities.views import ConditionalLoginRequiredMixin

from ..additions import Additions, Refused
from ..models import OTSystem

#: Parameters that stay in the address from step to step: the system copied
#: from, and the page to go back to when finished.
CARRIED = ('copy', 'return_url')


@dataclass(frozen=True)
class Step:
    name: str
    label: str
    url_name: str

    def url(self, system, request=None):
        params = {key: request.GET[key] for key in CARRIED if key in request.GET} if request else {}
        url = reverse(f'plugins:netbox_ot:{self.url_name}', kwargs={'pk': system.pk})
        return f'{url}?{urlencode(params)}' if params else url


STEPS = (
    Step('system', gettext_lazy('System'), 'otsystem_edit'),
    Step('devices', gettext_lazy('Devices'), 'otsystem_devices'),
    Step('connections', gettext_lazy('Connections'), 'otsystem_connections'),
    Step('people', gettext_lazy('Contacts and Notes'), 'otsystem_people'),
    Step('check', gettext_lazy('Check'), 'otsystem_check'),
)
BY_NAME = {step.name: step for step in STEPS}


def step_context(name, system):
    """What step.html needs to draw the bar and the buttons."""
    step = BY_NAME[name]
    number = STEPS.index(step)
    return {
        'steps': STEPS,
        'step': step,
        'next_step': STEPS[number + 1] if number + 1 < len(STEPS) else None,
        'saved_before': system.pk is not None,
    }


def url_after(name, system, request):
    """Where to go after saving, by the button that was pressed: another step, the next one, or out."""
    if '_finish' in request.POST:
        return_url = request.GET.get('return_url', '')
        return return_url if return_url and safe_for_redirect(return_url) else system.get_absolute_url()
    step = BY_NAME.get(request.POST.get('_goto')) or step_context(name, system)['next_step'] or BY_NAME[name]
    return step.url(system, request)


def row_response(request, template, row, context):
    """
    An empty line for a step, or the answer to removing one. The empty line
    at the end stays, since that is where the next one is typed.
    """
    if 'remove' in request.GET:
        typed = any(value for name, value in request.GET.items() if name != 'remove')
        return HttpResponse(headers={} if typed else {'HX-Reswap': 'none'})
    return render(request, template, {**context, 'row': row, 'add': True})


class _NotSaved(Exception):
    """Undoes the transaction of a step in which something was refused."""


class StepView(ConditionalLoginRequiredMixin, View):
    """
    Steps 2 to 5. A step reads what was posted into rows (read), and saves
    them (save), all or nothing: when anything is refused the page comes back
    with everything typed and the reason next to it.
    """
    #: A name in STEPS.
    name = None
    template_name = None

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.user = request.user
        #: What is wrong with the page as a whole.
        self.problems = []

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            systems = OTSystem.objects.restrict(request.user, 'change')
            self.system = get_object_or_404(systems.select_related('site', 'location'), pk=kwargs['pk'])
            self.additions = Additions(request.user, self.system.site, self.system.location)
        return super().dispatch(request, *args, **kwargs)

    # -- for each step to fill in -------------------------------------------------

    def load(self):
        """Make the rows for what is recorded already."""

    def read(self, data):
        """Make the rows from what was posted."""

    def save(self):
        """Save the rows, inside a transaction. Problems go on the rows (refusing) or in self.problems."""

    def undone(self):
        """Forget what was saved for a moment, after something was refused. The rows stay as typed."""

    def rows(self):
        """Every row that can have a problem."""
        return []

    def get_context(self):
        return {}

    # -- requests --------------------------------------------------------------------

    def get(self, request, pk):
        self.load()
        return self.render()

    def post(self, request, pk):
        self.read(request.POST)
        try:
            with transaction.atomic():
                self.save()
                if self.has_problems:
                    raise _NotSaved
        except _NotSaved:
            clear_events.send(sender=self)
            # What was set on it before it was refused is not in the database.
            self.system.refresh_from_db()
            self.undone()
            self.problems.insert(0, _('Nothing has been saved. Correct the errors below, then save again.'))
            return self.render()
        return redirect(self.next_url())

    def next_url(self):
        return url_after(self.name, self.system, self.request)

    def render(self):
        return render(self.request, self.template_name, {
            'object': self.system, 'problems': self.problems, **step_context(self.name, self.system),
            **self.get_context(),
        })

    @property
    def has_problems(self):
        return bool(self.problems) or any(row.errors for row in self.rows())

    @contextmanager
    def refusing(self, row=None, field=None):
        """Do one row's work. When it is refused, only that is undone and the row says why."""
        try:
            with transaction.atomic():
                yield
        except Refused as refusal:
            if row is None:
                self.problems.append(str(refusal))
            else:
                row.refuse(str(refusal), field)

    def change_system(self, **fields):
        """Set fields of the system, when they are different."""
        changed = {name: value for name, value in fields.items() if getattr(self.system, name) != value}
        if changed:
            self.system.snapshot()
            for name, value in changed.items():
                setattr(self.system, name, value)
            self.additions.save(self.system)
