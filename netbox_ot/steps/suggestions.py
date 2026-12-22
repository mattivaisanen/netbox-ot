"""Names to pick from while someone types in a step."""
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.generic import View

from utilities.views import ConditionalLoginRequiredMixin

from .. import lookup
from ..models import OTSystem


class SuggestionsView(ConditionalLoginRequiredMixin, View):
    """<option>s for a <datalist>. Whatever field it is fetched for, its text is the only parameter."""

    def get(self, request, pk, kind):
        system = get_object_or_404(OTSystem.objects.restrict(request.user, 'view').select_related('site'), pk=pk)
        text = next(iter(request.GET.values()), '').strip()
        if kind == 'devices':
            names = lookup.suggest_members(text, system.site, request.user)
        elif kind == 'ends':
            names = lookup.suggest_ends(text, system, request.user)
        elif kind == 'contacts':
            names = lookup.suggest_contacts(text, request.user)
        else:
            raise Http404
        return render(request, 'netbox_ot/steps/suggestion_options.html', {'names': names})
