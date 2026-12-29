"""
Step 1, System: what is it?

NetBox's own edit view with a form cut down to what someone standing at the
machine knows. The rest is behind "More", or in the other steps.
"""
from django import forms
from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils.translation import gettext_lazy as _
from django.views.generic import View

from dcim.models import Device, Location, Manufacturer, Site
from netbox.context import current_request
from netbox.forms import PrimaryModelForm
from netbox.views import generic
from tenancy.forms import TenancyForm
from tenancy.models import ContactAssignment
from utilities.exceptions import AbortRequest
from utilities.forms.fields import CommentField, DynamicModelChoiceField
from utilities.views import ConditionalLoginRequiredMixin, register_model_view
from virtualization.models import VirtualMachine

from .. import lookup
from ..additions import Additions, Refused
from ..models import OTSystem, SystemKind
from .base import step_context, url_after

#: What a machine next to another one has in common with it.
CARRIED_OVER = ('site', 'location', 'kind', 'status')


class SystemForm(TenancyForm, PrimaryModelForm):
    """
    Read from the address when adding: `site`, `location`, and `next_to`, the
    system documented just before this one.
    """
    site = DynamicModelChoiceField(label=_('Site'), queryset=Site.objects.all(), quick_add=True)
    # Typed, not picked, so a new location is made together with the system.
    location_name = forms.CharField(
        label=_('Location'), required=False, widget=forms.TextInput(attrs={
            'list': 'ot-locations', 'autocomplete': 'off', 'placeholder': _('Hall, production line or cell'),
        }),
    )
    kind = DynamicModelChoiceField(label=_('Type'), queryset=SystemKind.objects.all(), required=False, quick_add=True)
    copy_from = DynamicModelChoiceField(
        label=_('Copy from'), queryset=OTSystem.objects.all(), required=False,
        help_text=_('For similar machines. Copies roles, connections and contacts, but not names and addresses.'),
    )
    vendor = DynamicModelChoiceField(
        label=_('Vendor'), queryset=Manufacturer.objects.all(), required=False, quick_add=True,
    )
    comments = CommentField()
    #: A device or virtual machine to put in it (lookup.reference()), from "Add to OT system" on its page.
    member = forms.CharField(required=False, widget=forms.HiddenInput())

    #: Shown at once; every other field is behind "More".
    main = ('name', 'site', 'location_name', 'kind', 'status', 'copy_from')

    class Meta:
        model = OTSystem
        fields = (
            'name', 'site', 'kind', 'status', 'criticality', 'vendor', 'vendor_support', 'tenant_group', 'tenant',
            'description', 'owner', 'comments', 'tags',
        )

    def __init__(self, *args, **kwargs):
        initial = kwargs.get('initial') or {}
        request = current_request.get()
        self.user = request.user if request else None
        self.next_to = None
        self._new_location = None
        super().__init__(*args, **kwargs)
        if self.instance.pk or not OTSystem.objects.exists():
            del self.fields['copy_from']
        if pk := str(initial.get('next_to') or ''):
            self._carry_over(pk)
        location = self.instance.location or self._viewable(Location, initial.get('location'))
        if location is not None:
            self.initial.setdefault('site', location.site_id)
            self.initial.setdefault('location_name', lookup.location_path(location))
        # One site: nothing to choose.
        if not self.instance.pk and not self.initial.get('site') and self.user:
            sites = list(Site.objects.restrict(self.user, 'view')[:2])
            if len(sites) == 1:
                self.initial['site'] = sites[0].pk

    def _viewable(self, model, pk):
        if self.user is None or not str(pk or '').isdecimal():
            return None
        return model.objects.restrict(self.user, 'view').filter(pk=pk).first()

    def _carry_over(self, pk):
        self.next_to = self._viewable(OTSystem, pk)
        if self.next_to is None:
            return
        for name in CARRIED_OVER:
            value = getattr(self.next_to, name)
            if name == 'location':
                if value is not None:
                    self.initial.setdefault('location_name', lookup.location_path(value))
            elif value is not None:
                self.initial[name] = getattr(value, 'pk', value)

    # -- the page -----------------------------------------------------------------------

    @property
    def main_fields(self):
        return [self[name] for name in self.main if name in self.fields]

    @property
    def more_fields(self):
        custom = set(self.custom_fields)
        return [
            field for field in self.visible_fields()
            if field.name not in self.main and field.name not in custom and field.name != 'changelog_message'
        ]

    @property
    def more_has_errors(self):
        return any(self[name].errors for name in self.fields if name not in self.main)

    # -- saving -----------------------------------------------------------------------------

    def clean(self):
        super().clean()
        site, text = self.cleaned_data.get('site'), self.cleaned_data.get('location_name')
        location = None
        if site and text:
            location, parent, name = lookup.find_location(text, site, self.user)
            if location is None:
                self._new_location = (name, parent)
        self.instance.location = location
        return self.cleaned_data

    def save(self, *args, **kwargs):
        additions = Additions(self.user, self.cleaned_data['site'])
        try:
            if self._new_location:
                self.instance.location = additions.save(additions.new_location(*self._new_location))
            system = super().save(*args, **kwargs)
            member = lookup.dereference(self.cleaned_data.get('member') or '', self.user)
            if isinstance(member, Device):
                system.devices.add(member)
            elif isinstance(member, VirtualMachine):
                system.virtual_machines.add(member)
            if original := self.cleaned_data.get('copy_from'):
                for assignment in original.contacts.restrict(self.user, 'view'):
                    additions.save(ContactAssignment(
                        object=system, contact=assignment.contact, role=assignment.role, priority=assignment.priority,
                    ))
        except Refused as refusal:
            raise AbortRequest(str(refusal))
        return system


@register_model_view(OTSystem, 'add', detail=False)
@register_model_view(OTSystem, 'edit')
class SystemStep(generic.ObjectEditView):
    queryset = OTSystem.objects.all()
    form = SystemForm
    template_name = 'netbox_ot/steps/system.html'

    def get_extra_context(self, request, instance):
        return step_context('system', instance)

    def post(self, request, *args, **kwargs):
        self._saved = None
        response = super().post(request, *args, **kwargs)
        if self._saved is None or response.status_code != 302:
            return response
        # The next step says enough, and a message would lie over its buttons.
        list(messages.get_messages(request))
        if original := request.POST.get('copy_from'):
            # The next steps fill in the roles and connections of the machine it is a copy of.
            request.GET = request.GET.copy()
            request.GET['copy'] = original
        return redirect(url_after('system', self._saved, request))

    def get_return_url(self, request, obj=None):
        # Called with the saved system once it is saved.
        if request.method == 'POST' and obj is not None and obj.pk:
            self._saved = obj
        return super().get_return_url(request, obj)


class LocationStateView(ConditionalLoginRequiredMixin, View):
    """Is a typed location new? Also gives the locations to pick from, for the site that is picked."""

    def get(self, request):
        text, pk = request.GET.get('location_name', '').strip(), request.GET.get('site', '')
        site = Site.objects.restrict(request.user, 'view').filter(pk=pk).first() if pk.isdecimal() else None
        return render(request, 'netbox_ot/steps/location_state.html', {
            'site': site,
            'is_new': bool(site and text and lookup.find_location(text, site, request.user)[0] is None),
            'locations': lookup.suggest_locations('', site, request.user, limit=None) if site else [],
        })
