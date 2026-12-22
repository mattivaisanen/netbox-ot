import django_tables2 as tables
from django.utils.translation import gettext_lazy as _

from netbox.tables import OrganizationalModelTable, PrimaryModelTable, columns
from tenancy.tables import TenancyColumnsMixin

from .access import HIDDEN, Access
from .models import Conduit, DataFlow, OTSystem, Protocol, SystemKind, Zone

# Each table shows four or five columns by default; the rest can be added
# with "Configure table".

# A data flow end: its NetBox object, or the name of an end outside the plant.
SOURCE = '{% if record.source %}{{ record.source|linkify }}{% else %}{{ record.source_external }}{% endif %}'
TARGET = '{% if record.target %}{{ record.target|linkify }}{% else %}{{ record.target_external }}{% endif %}'
# The confirmed path, conduit by conduit; a deleted conduit shows as a dash.
PATH = (
    '{% for conduit in path %}{{ conduit|linkify|placeholder }}{% if not forloop.last %} › {% endif %}'
    '{% empty %}{{ ""|placeholder }}{% endfor %}'
)


class PathColumn(tables.TemplateColumn):
    """A data flow's path, with the conduits the user may not view hidden."""

    def __init__(self, **kwargs):
        super().__init__(template_code=PATH, orderable=False, **kwargs)

    def render(self, record, table, value, bound_column, **kwargs):
        self.extra_context = {'path': table.visible_path(record)}
        return super().render(record, table, value, bound_column, **kwargs)


class SystemKindTable(OrganizationalModelTable):
    name = tables.Column(linkify=True, verbose_name=_('Name'))
    system_count = columns.LinkedCountColumn(
        viewname='plugins:netbox_ot:otsystem_list', url_params={'kind_id': 'pk'}, verbose_name=_('OT systems'),
    )

    class Meta(OrganizationalModelTable.Meta):
        model = SystemKind
        fields = ('pk', 'id', 'name', 'slug', 'description', 'system_count', 'created', 'last_updated')
        default_columns = ('pk', 'name', 'description', 'system_count')


class ProtocolTable(OrganizationalModelTable):
    name = tables.Column(linkify=True, verbose_name=_('Name'))
    default_ports = columns.ArrayColumn(verbose_name=_('Default ports'))
    flow_count = columns.LinkedCountColumn(
        viewname='plugins:netbox_ot:dataflow_list', url_params={'protocol_id': 'pk'}, verbose_name=_('Data flows'),
    )

    class Meta(OrganizationalModelTable.Meta):
        model = Protocol
        fields = (
            'pk', 'id', 'name', 'slug', 'default_ports', 'description', 'flow_count', 'created', 'last_updated',
        )
        default_columns = ('pk', 'name', 'default_ports', 'description', 'flow_count')


class OTSystemTable(TenancyColumnsMixin, PrimaryModelTable):
    name = tables.Column(linkify=True, verbose_name=_('Name'))
    kind = tables.Column(linkify=True, verbose_name=_('Type'))
    site = tables.Column(linkify=True, verbose_name=_('Site'))
    location = tables.Column(linkify=True, verbose_name=_('Location'))
    status = columns.ChoiceFieldColumn(verbose_name=_('Status'))
    criticality = columns.ChoiceFieldColumn(verbose_name=_('Criticality'))
    vendor = tables.Column(linkify=True, verbose_name=_('Vendor'))
    vendor_support = columns.ChoiceFieldColumn(verbose_name=_('Vendor support'))
    internal_network = tables.Column(linkify=True, verbose_name=_('Internal network'))
    gateway = tables.Column(linkify=True, verbose_name=_('Gateway'))
    device_count = tables.Column(verbose_name=_('Devices'))
    tags = columns.TagColumn(url_name='plugins:netbox_ot:otsystem_list')

    class Meta(PrimaryModelTable.Meta):
        model = OTSystem
        empty_text = _(
            'No OT systems found. '
            'An OT system groups the devices and virtual machines that run one process.'
        )
        fields = (
            'pk', 'id', 'name', 'kind', 'site', 'location', 'status', 'criticality', 'vendor',
            'vendor_support', 'internal_network', 'gateway', 'device_count', 'tenant', 'tenant_group',
            'description', 'tags', 'created', 'last_updated',
        )
        default_columns = ('pk', 'name', 'kind', 'location', 'status', 'criticality')


class ZoneTable(PrimaryModelTable):
    name = tables.Column(linkify=True, verbose_name=_('Name'))
    level = columns.ChoiceFieldColumn(verbose_name=_('Level'))
    security_level_target = tables.Column(verbose_name=_('SL-T'))
    prefixes = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Prefixes'))
    tags = columns.TagColumn(url_name='plugins:netbox_ot:zone_list')

    class Meta(PrimaryModelTable.Meta):
        model = Zone
        fields = (
            'pk', 'id', 'name', 'level', 'security_level_target', 'prefixes', 'description', 'tags', 'created',
            'last_updated',
        )
        default_columns = ('pk', 'name', 'level', 'security_level_target', 'prefixes')


class ConduitTable(PrimaryModelTable):
    name = tables.Column(linkify=True, verbose_name=_('Name'))
    zone_a = tables.Column(linkify=True, verbose_name=_('Zone A'))
    zone_b = tables.Column(linkify=True, verbose_name=_('Zone B'))
    enforced_by = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Enforced by'))
    flow_count = columns.LinkedCountColumn(
        viewname='plugins:netbox_ot:dataflow_list', url_params={'conduit_id': 'pk'}, verbose_name=_('Data flows'),
        accessor='flow_count',
    )
    findings = tables.TemplateColumn(
        template_code=(
            '{% load i18n %}{% if record.skips_level %}'
            '<span class="badge text-bg-red">{% trans "Skips a level" %}</span>{% endif %}'
        ),
        orderable=False, verbose_name=_('Findings'),
    )
    tags = columns.TagColumn(url_name='plugins:netbox_ot:conduit_list')

    class Meta(PrimaryModelTable.Meta):
        model = Conduit
        fields = (
            'pk', 'id', 'name', 'zone_a', 'zone_b', 'enforced_by', 'policy', 'flow_count', 'findings', 'description',
            'tags', 'created', 'last_updated',
        )
        default_columns = ('pk', 'name', 'zone_a', 'zone_b', 'enforced_by', 'flow_count', 'findings')


class DataFlowTable(PrimaryModelTable):
    id = tables.Column(linkify=True, verbose_name=_('ID'))
    source = tables.TemplateColumn(template_code=SOURCE, orderable=False, verbose_name=_('Source'))
    target = tables.TemplateColumn(template_code=TARGET, orderable=False, verbose_name=_('Target'))
    target_address = tables.Column(linkify=True, verbose_name=_('Target address'))
    protocol = tables.Column(linkify=True, verbose_name=_('Protocol'))
    ports = tables.Column(accessor='ports_display', orderable=False, verbose_name=_('Ports'))
    direction = columns.ChoiceFieldColumn(verbose_name=_('Data direction'))
    purpose = columns.ChoiceFieldColumn(verbose_name=_('Purpose'))
    needed_for_production = columns.BooleanColumn(verbose_name=_('Required'))
    via = tables.Column(linkify=True, orderable=False, verbose_name=_('Via'))
    path = PathColumn(verbose_name=_('Path'))
    status = columns.ChoiceFieldColumn(verbose_name=_('Status'))
    access_method = columns.ChoiceFieldColumn(verbose_name=_('Access method'))
    access_enabled = columns.ChoiceFieldColumn(verbose_name=_('Access enabled'))
    tags = columns.TagColumn(url_name='plugins:netbox_ot:dataflow_list')

    class Meta(PrimaryModelTable.Meta):
        model = DataFlow
        fields = (
            'pk', 'id', 'source', 'target', 'target_address', 'protocol', 'ports', 'direction', 'purpose',
            'needed_for_production', 'via', 'path', 'status', 'access_method', 'access_enabled', 'description', 'tags',
            'created', 'last_updated',
        )
        default_columns = ('pk', 'id', 'source', 'target', 'protocol', 'ports', 'purpose', 'path')

    # Set per request; an export renders without a template context.
    access = None

    def configure(self, request):
        self.access = Access(request.user)
        super().configure(request)

    def visible_path(self, flow):
        if self.access is None and (request := getattr(self, 'context', {}).get('request')):
            self.access = Access(request.user)
        return self.access.path(flow) if self.access else [HIDDEN for _conduit in flow.path]


class RemoteAccessTable(DataFlowTable):
    """Data flows whose purpose is remote access, with how each is switched on."""

    class Meta(DataFlowTable.Meta):
        default_columns = ('pk', 'id', 'source', 'target', 'access_method', 'access_enabled', 'via')
