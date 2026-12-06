from django import forms
from django.contrib.contenttypes.models import ContentType
from django.db.models import Case, Value, When
from django.utils.translation import gettext_lazy as _

from dcim.models import Device, Location, Manufacturer, Site
from ipam.models import VRF, IPAddress, Prefix
from netbox.context import current_request
from netbox.forms import (
    OrganizationalModelBulkEditForm,
    OrganizationalModelFilterSetForm,
    OrganizationalModelForm,
    OrganizationalModelImportForm,
    PrimaryModelBulkEditForm,
    PrimaryModelFilterSetForm,
    PrimaryModelForm,
    PrimaryModelImportForm,
)
from tenancy.forms import TenancyFilterForm, TenancyForm
from utilities.forms import BOOLEAN_WITH_BLANK_CHOICES, add_blank_choice
from utilities.forms.fields import (
    CommentField,
    CSVChoiceField,
    CSVContentTypeField,
    CSVModelChoiceField,
    CSVModelMultipleChoiceField,
    DynamicModelChoiceField,
    DynamicModelMultipleChoiceField,
    GenericObjectChoiceField,
    NumericArrayField,
    SlugField,
    TagFilterField,
)
from utilities.forms.mixins import GenericObjectFormMixin
from utilities.forms.rendering import FieldSet
from utilities.forms.widgets import BulkEditNullBooleanSelect
from virtualization.models import VirtualMachine

from . import paths
from .choices import (
    AccessEnabledChoices,
    AccessMethodChoices,
    CriticalityChoices,
    DirectionChoices,
    FlowStatusChoices,
    PurposeChoices,
    SystemStatusChoices,
    VendorSupportChoices,
    ZoneLevelChoices,
)
from .models import FLOW_END_TYPES, Conduit, DataFlow, OTSystem, Protocol, SystemKind, Zone, flow_end_q, flow_via_q

MARKDOWN_HELP = _('<a href="https://docs.netbox.dev/en/stable/reference/markdown/" target="_blank">Markdown</a>')


def flow_end_types():
    """The object types a flow end can be, in FLOW_END_TYPES order (the usual ends first)."""
    rank = Case(*(
        When(app_label=app_label, model=model, then=Value(number))
        for number, (app_label, model) in enumerate(FLOW_END_TYPES)
    ))
    return ContentType.objects.filter(flow_end_q()).annotate(rank=rank).order_by('rank')


def flow_via_types():
    return ContentType.objects.filter(flow_via_q()).order_by('app_label', 'model')


def _current_user():
    request = current_request.get()
    return request.user if request is not None else None


def _in_use_by_other(field, model_ids, through_queryset, system):
    """Ids among model_ids that already belong to a system other than `system`."""
    taken = through_queryset.filter(**{f'{field}__in': model_ids})
    if system.pk:
        taken = taken.exclude(system=system)
    return taken


#
# System kinds and protocols: lists edited in the web UI
#

class SystemKindForm(OrganizationalModelForm):
    slug = SlugField()
    comments = CommentField()

    fieldsets = (FieldSet('name', 'slug', 'description', 'tags', name=_('System kind')),)

    class Meta:
        model = SystemKind
        fields = ('name', 'slug', 'description', 'owner', 'comments', 'tags')


class SystemKindBulkEditForm(OrganizationalModelBulkEditForm):
    description = forms.CharField(label=_('Description'), max_length=200, required=False)

    model = SystemKind
    fieldsets = (FieldSet('description'),)
    nullable_fields = ('description',)


class SystemKindImportForm(OrganizationalModelImportForm):
    slug = SlugField()

    class Meta:
        model = SystemKind
        fields = ('name', 'slug', 'description', 'owner', 'comments', 'tags')


class SystemKindFilterForm(OrganizationalModelFilterSetForm):
    model = SystemKind
    tag = TagFilterField(model)


class ProtocolForm(OrganizationalModelForm):
    slug = SlugField()
    comments = CommentField()

    default_ports = NumericArrayField(
        label=_('Default ports'), base_field=forms.IntegerField(min_value=1, max_value=65535), required=False,
        help_text=_('Comma-separated. Filled in on a data flow that gives no ports of its own.'),
    )

    fieldsets = (FieldSet('name', 'slug', 'default_ports', 'description', 'tags', name=_('Protocol')),)

    class Meta:
        model = Protocol
        fields = ('name', 'slug', 'default_ports', 'description', 'owner', 'comments', 'tags')


class ProtocolBulkEditForm(OrganizationalModelBulkEditForm):
    description = forms.CharField(label=_('Description'), max_length=200, required=False)

    model = Protocol
    fieldsets = (FieldSet('description'),)
    nullable_fields = ('description',)


class ProtocolImportForm(OrganizationalModelImportForm):
    slug = SlugField()

    class Meta:
        model = Protocol
        fields = ('name', 'slug', 'default_ports', 'description', 'owner', 'comments', 'tags')


class ProtocolFilterForm(OrganizationalModelFilterSetForm):
    model = Protocol
    tag = TagFilterField(model)


#
# OT systems
#

class OTSystemForm(TenancyForm, PrimaryModelForm):
    kind = DynamicModelChoiceField(
        label=_('Kind'), queryset=SystemKind.objects.all(), required=False, quick_add=True,
    )
    site = DynamicModelChoiceField(label=_('Site'), queryset=Site.objects.all(), selector=True)
    location = DynamicModelChoiceField(
        label=_('Location'), queryset=Location.objects.all(), required=False, query_params={'site_id': '$site'},
    )
    vendor = DynamicModelChoiceField(
        label=_('Vendor'), queryset=Manufacturer.objects.all(), required=False, quick_add=True,
    )
    internal_network = DynamicModelChoiceField(
        label=_('Internal network'), queryset=VRF.objects.all(), required=False,
        help_text=_("The machine's own LAN, as a VRF."),
    )
    gateway = DynamicModelChoiceField(
        label=_('Gateway'), queryset=Device.objects.all(), required=False, selector=True,
        help_text=_('The device that joins the internal network to the plant network.'),
    )
    devices = DynamicModelMultipleChoiceField(
        label=_('Devices'), queryset=Device.objects.all(), required=False, selector=True,
    )
    virtual_machines = DynamicModelMultipleChoiceField(
        label=_('Virtual machines'), queryset=VirtualMachine.objects.all(), required=False, selector=True,
    )
    operating_notes = forms.CharField(
        label=_('Operating notes'), required=False, widget=forms.Textarea(attrs={'rows': 6}),
        help_text=_('How to start, stop and use it, and who to call.') + ' ' + MARKDOWN_HELP,
    )
    recovery_notes = forms.CharField(
        label=_('Recovery notes'), required=False, widget=forms.Textarea(attrs={'rows': 4}),
        help_text=_('Where backups, install media and licences are.') + ' ' + MARKDOWN_HELP,
    )
    comments = CommentField()

    fieldsets = (
        FieldSet('name', 'kind', 'status', 'criticality', 'description', 'tags', name=_('OT system')),
        FieldSet('site', 'location', name=_('Location')),
        FieldSet('vendor', 'vendor_support', name=_('Vendor')),
        FieldSet('devices', 'virtual_machines', 'internal_network', 'gateway', name=_('Members and network')),
        FieldSet('operating_notes', 'recovery_notes', name=_('Notes')),
        FieldSet('tenant_group', 'tenant', name=_('Tenancy')),
    )

    class Meta:
        model = OTSystem
        fields = (
            'name', 'kind', 'status', 'criticality', 'site', 'location', 'vendor', 'vendor_support',
            'internal_network', 'gateway', 'devices', 'virtual_machines', 'operating_notes', 'recovery_notes',
            'tenant_group', 'tenant', 'description', 'owner', 'comments', 'tags',
        )

    def clean(self):
        super().clean()
        system = self.instance
        devices = self.cleaned_data.get('devices') or []
        taken = _in_use_by_other('device', devices, OTSystem.devices.through.objects, system)
        if taken.exists():
            names = ', '.join(f'{Device.objects.get(pk=row.device_id)} ({row.system})' for row in taken)
            self.add_error('devices', _('Already in another system: {names}').format(names=names))
        vms = self.cleaned_data.get('virtual_machines') or []
        taken = _in_use_by_other('virtual_machine', vms, OTSystem.virtual_machines.through.objects, system)
        if taken.exists():
            names = ', '.join(
                f'{VirtualMachine.objects.get(pk=row.virtual_machine_id)} ({row.system})' for row in taken
            )
            self.add_error('virtual_machines', _('Already in another system: {names}').format(names=names))
        return self.cleaned_data


class OTSystemBulkEditForm(PrimaryModelBulkEditForm):
    kind = DynamicModelChoiceField(label=_('Kind'), queryset=SystemKind.objects.all(), required=False)
    status = forms.ChoiceField(label=_('Status'), choices=add_blank_choice(SystemStatusChoices), required=False)
    criticality = forms.ChoiceField(
        label=_('Criticality'), choices=add_blank_choice(CriticalityChoices), required=False,
    )
    vendor = DynamicModelChoiceField(label=_('Vendor'), queryset=Manufacturer.objects.all(), required=False)
    vendor_support = forms.ChoiceField(
        label=_('Vendor support'), choices=add_blank_choice(VendorSupportChoices), required=False,
    )
    site = DynamicModelChoiceField(label=_('Site'), queryset=Site.objects.all(), required=False)
    location = DynamicModelChoiceField(
        label=_('Location'), queryset=Location.objects.all(), required=False, query_params={'site_id': '$site'},
    )
    description = forms.CharField(label=_('Description'), max_length=200, required=False)

    model = OTSystem
    fieldsets = (
        FieldSet('kind', 'status', 'criticality', 'description'),
        FieldSet('site', 'location', name=_('Location')),
        FieldSet('vendor', 'vendor_support', name=_('Vendor')),
    )
    nullable_fields = ('kind', 'location', 'vendor', 'description', 'comments')


class OTSystemImportForm(PrimaryModelImportForm):
    kind = CSVModelChoiceField(
        label=_('Kind'), queryset=SystemKind.objects.all(), to_field_name='name', required=False,
    )
    status = CSVChoiceField(label=_('Status'), choices=SystemStatusChoices, required=False)
    criticality = CSVChoiceField(label=_('Criticality'), choices=CriticalityChoices, required=False)
    vendor_support = CSVChoiceField(label=_('Vendor support'), choices=VendorSupportChoices, required=False)
    site = CSVModelChoiceField(label=_('Site'), queryset=Site.objects.all(), to_field_name='name')
    location = CSVModelChoiceField(
        label=_('Location'), queryset=Location.objects.all(), to_field_name='name', required=False,
    )
    vendor = CSVModelChoiceField(
        label=_('Vendor'), queryset=Manufacturer.objects.all(), to_field_name='name', required=False,
    )
    internal_network = CSVModelChoiceField(
        label=_('Internal network'), queryset=VRF.objects.all(), to_field_name='name', required=False,
    )

    class Meta:
        model = OTSystem
        fields = (
            'name', 'kind', 'status', 'criticality', 'site', 'location', 'vendor', 'vendor_support',
            'internal_network', 'operating_notes', 'recovery_notes', 'description', 'owner', 'comments', 'tags',
        )

    def __init__(self, data=None, *args, **kwargs):
        super().__init__(data, *args, **kwargs)
        # A location name is only unique within its site.
        if data and (site := data.get('site')):
            self.fields['location'].queryset = Location.objects.filter(site__name=site)


class OTSystemFilterForm(TenancyFilterForm, PrimaryModelFilterSetForm):
    model = OTSystem
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet('kind_id', 'status', 'criticality', name=_('OT system')),
        FieldSet('site_id', 'location_id', name=_('Location')),
        FieldSet('vendor_id', 'vendor_support', name=_('Vendor')),
        FieldSet('tenant_group_id', 'tenant_id', name=_('Tenancy')),
    )
    kind_id = DynamicModelMultipleChoiceField(label=_('Kind'), queryset=SystemKind.objects.all(), required=False)
    status = forms.MultipleChoiceField(label=_('Status'), choices=SystemStatusChoices, required=False)
    criticality = forms.MultipleChoiceField(label=_('Criticality'), choices=CriticalityChoices, required=False)
    vendor_support = forms.MultipleChoiceField(
        label=_('Vendor support'), choices=VendorSupportChoices, required=False,
    )
    site_id = DynamicModelMultipleChoiceField(label=_('Site'), queryset=Site.objects.all(), required=False)
    location_id = DynamicModelMultipleChoiceField(
        label=_('Location'), queryset=Location.objects.all(), required=False, query_params={'site_id': '$site_id'},
    )
    vendor_id = DynamicModelMultipleChoiceField(
        label=_('Vendor'), queryset=Manufacturer.objects.all(), required=False,
    )
    tag = TagFilterField(model)


class InternalNetworkForm(forms.Form):
    """Make a system's internal network: a VRF, its prefix, and the prefix's zone, in one step."""
    vrf_name = forms.CharField(label=_('VRF name'), max_length=100)
    prefix = forms.CharField(label=_('Prefix'), help_text=_('Such as 192.168.1.0/24'))
    zone = DynamicModelChoiceField(
        label=_('Zone'), queryset=Zone.objects.all(), required=False,
        help_text=_('The zone the prefix goes in. Usually the cell the machine stands in.'),
    )

    def clean_prefix(self):
        import netaddr

        try:
            return netaddr.IPNetwork(self.cleaned_data['prefix']).cidr
        except (netaddr.AddrFormatError, ValueError):
            raise forms.ValidationError(_('Not a valid prefix.'))


class FindingFilterForm(forms.Form):
    """Filters for the plant-wide Findings list."""
    site = DynamicModelChoiceField(label=_('Site'), queryset=Site.objects.all(), required=False)
    zone = DynamicModelChoiceField(label=_('Zone'), queryset=Zone.objects.all(), required=False)
    system = DynamicModelChoiceField(label=_('OT system'), queryset=OTSystem.objects.all(), required=False)


class AddToSystemForm(forms.Form):
    """Add a device or virtual machine to an existing OT system, from its own page."""
    system = DynamicModelChoiceField(label=_('OT system'), queryset=OTSystem.objects.all())


#
# Zones
#

class SetZoneForm(forms.Form):
    """Put the chosen prefixes in a zone, or take them out of their zone."""
    zone = DynamicModelChoiceField(
        label=_('Zone'), queryset=Zone.objects.all(), required=False,
        help_text=_('Leave empty to take the prefixes out of their zone.'),
    )


class ZoneForm(PrimaryModelForm):
    prefixes = DynamicModelMultipleChoiceField(
        label=_('Prefixes'), queryset=Prefix.objects.all(), required=False, selector=True,
        help_text=_("A prefix belongs to at most one zone. A device's zone follows from its IP addresses."),
    )
    comments = CommentField()

    fieldsets = (
        FieldSet('name', 'level', 'security_level_target', 'description', 'tags', name=_('Zone')),
        FieldSet('prefixes', name=_('Networks')),
    )

    class Meta:
        model = Zone
        fields = (
            'name', 'level', 'security_level_target', 'prefixes', 'description', 'owner', 'comments', 'tags',
        )

    def clean(self):
        super().clean()
        prefixes = self.cleaned_data.get('prefixes') or []
        taken = Zone.prefixes.through.objects.filter(prefix__in=prefixes)
        if self.instance.pk:
            taken = taken.exclude(zone=self.instance)
        if taken.exists():
            names = ', '.join(f'{Prefix.objects.get(pk=row.prefix_id)} ({row.zone})' for row in taken)
            self.add_error('prefixes', _('Already in another zone: {names}').format(names=names))
        return self.cleaned_data


class ZoneBulkEditForm(PrimaryModelBulkEditForm):
    level = forms.ChoiceField(label=_('Level'), choices=add_blank_choice(ZoneLevelChoices), required=False)
    security_level_target = forms.IntegerField(
        label=_('Target security level'), min_value=0, max_value=4, required=False,
    )
    description = forms.CharField(label=_('Description'), max_length=200, required=False)

    model = Zone
    fieldsets = (FieldSet('level', 'security_level_target', 'description'),)
    nullable_fields = ('level', 'security_level_target', 'description', 'comments')


class ZoneImportForm(PrimaryModelImportForm):
    level = CSVChoiceField(label=_('Level'), choices=ZoneLevelChoices, required=False)

    class Meta:
        model = Zone
        fields = ('name', 'level', 'security_level_target', 'description', 'owner', 'comments', 'tags')


class ZoneFilterForm(PrimaryModelFilterSetForm):
    model = Zone
    fieldsets = (FieldSet('q', 'filter_id', 'tag'), FieldSet('level', name=_('Zone')))
    level = forms.MultipleChoiceField(label=_('Level'), choices=ZoneLevelChoices, required=False)
    tag = TagFilterField(model)


#
# Conduits
#

class ConduitForm(PrimaryModelForm):
    """One firewall crossing between two neighbouring zones. A flow may pass several; the plugin finds them."""
    zone_a = DynamicModelChoiceField(
        label=_('Zone A'), queryset=Zone.objects.all(),
        help_text=_('One firewall crossing between two neighbouring zones. A flow may pass several; the plugin '
                    'finds them.'),
    )
    zone_b = DynamicModelChoiceField(label=_('Zone B'), queryset=Zone.objects.all())
    enforced_by = DynamicModelMultipleChoiceField(
        label=_('Enforced by'), queryset=Device.objects.all(), required=False, selector=True,
        help_text=_('The firewalls or routers that filter it.'),
    )
    comments = CommentField()

    fieldsets = (
        FieldSet('zone_a', 'zone_b', 'name', 'description', 'tags', name=_('Conduit')),
        FieldSet('enforced_by', 'policy', name=_('Enforcement')),
    )

    class Meta:
        model = Conduit
        fields = ('name', 'zone_a', 'zone_b', 'enforced_by', 'policy', 'description', 'owner', 'comments', 'tags')


class ConduitBulkEditForm(PrimaryModelBulkEditForm):
    policy = forms.CharField(label=_('Policy'), max_length=200, required=False)
    description = forms.CharField(label=_('Description'), max_length=200, required=False)

    model = Conduit
    fieldsets = (FieldSet('policy', 'description'),)
    nullable_fields = ('policy', 'description', 'comments')


class ConduitImportForm(PrimaryModelImportForm):
    zone_a = CSVModelChoiceField(label=_('Zone A'), queryset=Zone.objects.all(), to_field_name='name')
    zone_b = CSVModelChoiceField(label=_('Zone B'), queryset=Zone.objects.all(), to_field_name='name')
    enforced_by = CSVModelMultipleChoiceField(
        label=_('Enforced by'), queryset=Device.objects.all(), to_field_name='name', required=False,
        help_text=_('Device names, comma-separated and quoted'),
    )

    class Meta:
        model = Conduit
        fields = ('name', 'zone_a', 'zone_b', 'enforced_by', 'policy', 'description', 'owner', 'comments', 'tags')


class ConduitFilterForm(PrimaryModelFilterSetForm):
    model = Conduit
    fieldsets = (FieldSet('q', 'filter_id', 'tag'), FieldSet('zone_id', 'enforced_by_id', name=_('Conduit')))
    zone_id = DynamicModelMultipleChoiceField(label=_('Zone'), queryset=Zone.objects.all(), required=False)
    enforced_by_id = DynamicModelMultipleChoiceField(
        label=_('Enforced by'), queryset=Device.objects.all(), required=False,
    )
    tag = TagFilterField(model)


#
# Data flows
#

class FlowFormBase(GenericObjectFormMixin, PrimaryModelForm):
    """
    What the data flow and remote access forms share: the two ends, the
    protocol, and the path. Both edit the same model; remote access is a
    data flow whose purpose is remote access.
    """
    protocol = DynamicModelChoiceField(label=_('Protocol'), queryset=Protocol.objects.all(), quick_add=True)
    source = GenericObjectChoiceField(
        label=_('Source'), content_type_queryset=flow_end_types(), selector=True, hx_target_id='source',
        required=False, help_text=_('The side that opens the connection.'),
    )
    target = GenericObjectChoiceField(
        label=_('Target'), content_type_queryset=flow_end_types(), selector=True, hx_target_id='target',
        required=False,
    )
    ports = NumericArrayField(
        label=_('Ports'), base_field=forms.IntegerField(min_value=1, max_value=65535), required=False,
        help_text=_(
            'Comma-separated, such as 4840 or 1194,443. With TCP (other) or UDP (other), the application\'s own port.'
        ),
    )
    via = GenericObjectChoiceField(
        label=_('Via'), content_type_queryset=flow_via_types(), selector=True, hx_target_id='path',
        required=False,
        help_text=_('A proxy or jump host the connection ends at on the way, such as one in the DMZ.'),
    )
    path = DynamicModelMultipleChoiceField(
        label=_('Path'), queryset=Conduit.objects.all(), required=False,
        help_text=_(
            'The conduits the flow passes, in any order. Leave empty and confirm the suggested path on the '
            "flow's page instead."
        ),
    )
    comments = CommentField()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and 'path' not in self.initial:
            # Conduits deleted since are left out.
            self.initial['path'] = list(Conduit.objects.filter(pk__in=self.instance.path).values_list('pk', flat=True))

    def save(self, *args, **kwargs):
        # Conduits picked by hand count as a confirmed path, put in order from the source.
        if 'path' in self.changed_data:
            from .zones import ZoneResolver

            waypoints = ZoneResolver().flow_waypoints(self.instance)
            self.instance.confirm_path(paths.in_order(self.cleaned_data['path'], waypoints), _current_user())
        return super().save(*args, **kwargs)


class DataFlowForm(FlowFormBase):
    """A data flow other than remote access, which has a form of its own."""
    purpose = forms.ChoiceField(label=_('Purpose'), choices=())
    target_address = DynamicModelChoiceField(
        label=_('Target address'), queryset=IPAddress.objects.all(), required=False, selector=True,
        help_text=_('The address actually dialled, when it is not the target\'s own, such as a NAT outside address.'),
    )

    fieldsets = (
        FieldSet('source', 'source_external', name=_('Source'), html_id='source'),
        FieldSet('target', 'target_external', name=_('Talks to'), html_id='target'),
        FieldSet('protocol', 'ports', 'direction', name=_('Over')),
        FieldSet('purpose', 'needed_for_production', name=_('For')),
        FieldSet('via', 'path', name=_('Path'), html_id='path'),
        FieldSet('status', 'description', 'tags', name=_('Details')),
        FieldSet('target_address', name=_('NAT')),
    )

    class Meta:
        model = DataFlow
        fields = (
            'source_external', 'target_external', 'target_address', 'protocol', 'ports', 'direction', 'purpose',
            'needed_for_production', 'status', 'description', 'owner', 'comments', 'tags',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['purpose'].choices = add_blank_choice([
            (value, label) for value, label in PurposeChoices if value != PurposeChoices.REMOTE_ACCESS
        ])


class RemoteAccessForm(FlowFormBase):
    """
    Add remote access: who connects, to what, through what, and how it is
    switched on. Who may use it is added afterwards as contacts on the flow.
    """
    source = GenericObjectChoiceField(
        label=_('Who connects'), content_type_queryset=flow_end_types(), selector=True, hx_target_id='source',
        required=False, help_text=_('A device in NetBox, or leave empty and name the outside end below.'),
    )
    target = GenericObjectChoiceField(
        label=_('To what'), content_type_queryset=flow_end_types(), selector=True, hx_target_id='target',
        required=False, help_text=_('The system, gateway or device reached.'),
    )
    via = GenericObjectChoiceField(
        label=_('Via'), content_type_queryset=flow_via_types(), selector=True, hx_target_id='path',
        required=False, help_text=_('The jump host or vendor router the connection goes through.'),
    )
    procedure = forms.CharField(
        label=_('Procedure'), required=False, widget=forms.Textarea(attrs={'rows': 4}),
        help_text=_('How remote access is requested and switched on.') + ' ' + MARKDOWN_HELP,
    )

    fieldsets = (
        FieldSet('source', 'source_external', name=_('Who connects'), html_id='source'),
        FieldSet('target', name=_('To what'), html_id='target'),
        FieldSet('via', 'path', name=_('Path'), html_id='path'),
        FieldSet('access_method', 'access_enabled', 'procedure', name=_('Access')),
        FieldSet('protocol', 'ports', 'status', 'description', 'tags', name=_('Details')),
    )

    class Meta:
        model = DataFlow
        fields = (
            'source_external', 'protocol', 'ports', 'access_method', 'access_enabled', 'procedure', 'status',
            'description', 'owner', 'comments', 'tags',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.purpose = PurposeChoices.REMOTE_ACCESS
        self.fields['source_external'].label = _('Outside, by name')
        self.fields['source_external'].help_text = _('Such as the vendor\'s support portal.')


class DataFlowBulkEditForm(PrimaryModelBulkEditForm):
    protocol = DynamicModelChoiceField(label=_('Protocol'), queryset=Protocol.objects.all(), required=False)
    direction = forms.ChoiceField(label=_('Data goes'), choices=add_blank_choice(DirectionChoices), required=False)
    purpose = forms.ChoiceField(label=_('Purpose'), choices=add_blank_choice(PurposeChoices), required=False)
    needed_for_production = forms.NullBooleanField(
        label=_('Needed for production'), required=False, widget=BulkEditNullBooleanSelect(),
    )
    status = forms.ChoiceField(label=_('Status'), choices=add_blank_choice(FlowStatusChoices), required=False)
    access_method = forms.ChoiceField(
        label=_('Access method'), choices=add_blank_choice(AccessMethodChoices), required=False,
    )
    access_enabled = forms.ChoiceField(
        label=_('Access enabled'), choices=add_blank_choice(AccessEnabledChoices), required=False,
    )
    description = forms.CharField(label=_('Description'), max_length=200, required=False)

    model = DataFlow
    fieldsets = (
        FieldSet('protocol', 'direction', 'purpose', 'needed_for_production'),
        FieldSet('access_method', 'access_enabled', name=_('Remote access')),
        FieldSet('status', 'description', name=_('Details')),
    )
    nullable_fields = ('access_method', 'access_enabled', 'description', 'comments')


class DataFlowImportForm(PrimaryModelImportForm):
    source_type = CSVContentTypeField(
        label=_('Source type'), queryset=flow_end_types(), required=False,
        help_text=_('Such as netbox_ot.otsystem or dcim.device. Empty for an end outside the plant (source_external)'),
    )
    target_type = CSVContentTypeField(label=_('Target type'), queryset=flow_end_types(), required=False)
    protocol = CSVModelChoiceField(label=_('Protocol'), queryset=Protocol.objects.all(), to_field_name='name')
    direction = CSVChoiceField(label=_('Data goes'), choices=DirectionChoices, required=False)
    purpose = CSVChoiceField(label=_('Purpose'), choices=PurposeChoices)
    status = CSVChoiceField(label=_('Status'), choices=FlowStatusChoices, required=False)
    access_method = CSVChoiceField(label=_('Access method'), choices=AccessMethodChoices, required=False)
    access_enabled = CSVChoiceField(label=_('Access enabled'), choices=AccessEnabledChoices, required=False)
    path = CSVModelMultipleChoiceField(
        label=_('Path'), queryset=Conduit.objects.all(), to_field_name='name', required=False,
        help_text=_('Conduit names the flow passes, comma-separated and quoted. Imported as confirmed.'),
    )

    class Meta:
        model = DataFlow
        fields = (
            'source_type', 'source_id', 'source_external', 'target_type', 'target_id', 'target_external', 'protocol',
            'ports', 'direction', 'purpose', 'needed_for_production', 'access_method', 'access_enabled', 'procedure',
            'status', 'description', 'owner', 'comments', 'tags',
        )

    def save(self, *args, **kwargs):
        if self.cleaned_data.get('path'):
            from .zones import ZoneResolver

            waypoints = ZoneResolver().flow_waypoints(self.instance)
            self.instance.confirm_path(paths.in_order(self.cleaned_data['path'], waypoints), _current_user())
        return super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        for end in ('source', 'target'):
            content_type = self.cleaned_data.get(f'{end}_type')
            pk = self.cleaned_data.get(f'{end}_id')
            if content_type and pk and not content_type.model_class().objects.filter(pk=pk).exists():
                self.add_error(f'{end}_id', _('No such object.'))
        return self.cleaned_data


class DataFlowFilterForm(PrimaryModelFilterSetForm):
    model = DataFlow
    fieldsets = (
        FieldSet('q', 'filter_id', 'tag'),
        FieldSet(
            'system_id', 'protocol_id', 'port', 'purpose', 'needed_for_production', 'outside', name=_('Conversation'),
        ),
        FieldSet('access_method', 'access_enabled', name=_('Remote access')),
        FieldSet('conduit_id', 'status', name=_('Details')),
    )
    system_id = DynamicModelMultipleChoiceField(
        label=_('OT system'), queryset=OTSystem.objects.all(), required=False,
    )
    protocol_id = DynamicModelMultipleChoiceField(
        label=_('Protocol'), queryset=Protocol.objects.all(), required=False,
    )
    port = forms.IntegerField(label=_('Port'), min_value=1, max_value=65535, required=False)
    purpose = forms.MultipleChoiceField(label=_('Purpose'), choices=PurposeChoices, required=False)
    needed_for_production = forms.NullBooleanField(
        label=_('Needed for production'), required=False, widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    outside = forms.NullBooleanField(
        label=_('Has an end outside the plant'), required=False,
        widget=forms.Select(choices=BOOLEAN_WITH_BLANK_CHOICES),
    )
    access_method = forms.MultipleChoiceField(label=_('Access method'), choices=AccessMethodChoices, required=False)
    access_enabled = forms.MultipleChoiceField(
        label=_('Access enabled'), choices=AccessEnabledChoices, required=False,
    )
    conduit_id = DynamicModelMultipleChoiceField(
        label=_('Passes conduit'), queryset=Conduit.objects.all(), required=False,
    )
    status = forms.MultipleChoiceField(label=_('Status'), choices=FlowStatusChoices, required=False)
    tag = TagFilterField(model)
