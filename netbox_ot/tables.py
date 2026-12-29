import django_tables2 as tables
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _

from netbox.tables import OrganizationalModelTable, PrimaryModelTable, columns
from tenancy.tables import TenancyColumnsMixin

from .access import Access
from .models import Conduit, DataFlow, OTSystem, Protocol, SystemKind, Zone
from .summaries import FlowPaths

# Each table shows four or five columns by default; the rest can be added
# with "Configure table".

# A data flow end: its NetBox object or its name, with its zone below.
END = (
    '{% if end.object %}{{ end.object|linkify }}{% else %}{{ end.name }}{% endif %}'
    '<div class="text-secondary small">{% for zone in end.zones %}{{ zone }}{% if not forloop.last %}, {% endif %}'
    '{% empty %}{% if end.needs_zone %}{{ no_zone }}{% endif %}{% endfor %}</div>'
)
# What a flow is for; remote access also says how it is switched on.
PURPOSE = (
    '{{ record.get_purpose_display }}{% if record.access_enabled %}'
    '<div class="text-secondary small">{{ record.get_access_enabled_display }}</div>{% endif %}'
)
PROTOCOL = (
    '<a href="{{ record.get_absolute_url }}">'
    '{{ record.protocol }}{% if record.ports %} {{ record.ports_display }}{% endif %}</a>'
)
PATH = (
    '<span{% if path.is_problem %} class="text-danger"{% elif not path.is_done %} class="text-secondary"{% endif %}>'
    '{{ path.text }}</span>'
)


class EndColumn(tables.TemplateColumn):
    """An end of a data flow and its zone, as far as the user may view it."""

    def __init__(self, end, **kwargs):
        self.end = end
        super().__init__(template_code=END, orderable=False, **kwargs)

    def render(self, record, table, value, bound_column, **kwargs):
        self.extra_context = {'end': table.paths.end(record, self.end), 'no_zone': _('No zone')}
        return super().render(record, table, value, bound_column, **kwargs)

    def value(self, **kwargs):
        """For exports: the end alone."""
        return getattr(kwargs['record'], f'{self.end}_label')


class PathColumn(tables.TemplateColumn):
    """How a data flow gets there, in a few words."""

    def __init__(self, **kwargs):
        super().__init__(template_code=PATH, orderable=False, **kwargs)

    def render(self, record, table, value, bound_column, **kwargs):
        self.extra_context = {'path': table.paths.summary(record)}
        return super().render(record, table, value, bound_column, **kwargs)

    def value(self, **kwargs):
        return kwargs['table'].paths.summary(kwargs['record']).text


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
    carried_by = tables.Column(accessor='get_carried_by_display', order_by='carried_by', verbose_name=_('Carried by'))
    default_ports = columns.ArrayColumn(verbose_name=_('Default ports'))
    flow_count = columns.LinkedCountColumn(
        viewname='plugins:netbox_ot:dataflow_list', url_params={'protocol_id': 'pk'}, verbose_name=_('Data flows'),
    )

    class Meta(OrganizationalModelTable.Meta):
        model = Protocol
        fields = (
            'pk', 'id', 'name', 'slug', 'carried_by', 'default_ports', 'description', 'flow_count', 'created',
            'last_updated',
        )
        default_columns = ('pk', 'name', 'carried_by', 'default_ports', 'description', 'flow_count')


class OTSystemTable(TenancyColumnsMixin, PrimaryModelTable):
    name = tables.Column(linkify=True, verbose_name=_('Name'))
    kind = tables.Column(linkify=True, verbose_name=_('Type'))
    site = tables.Column(linkify=True, verbose_name=_('Site'))
    location = tables.Column(linkify=True, verbose_name=_('Location'))
    status = columns.ChoiceFieldColumn(verbose_name=_('Status'))
    # Plain text: a critical system is not a problem.
    criticality = tables.Column(
        accessor='get_criticality_display', order_by='criticality', verbose_name=_('Criticality'),
    )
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
    unfiltered = columns.BooleanColumn(verbose_name=_('No firewall'))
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
            'pk', 'id', 'name', 'zone_a', 'zone_b', 'enforced_by', 'unfiltered', 'policy', 'flow_count', 'findings',
            'description', 'tags', 'created', 'last_updated',
        )
        default_columns = ('pk', 'name', 'zone_a', 'zone_b', 'enforced_by', 'flow_count', 'findings')


class DataFlowTable(PrimaryModelTable):
    id = tables.Column(linkify=True, verbose_name=_('ID'))
    source = EndColumn('source', verbose_name=_('Who connects'))
    target = EndColumn('target', verbose_name=_('Target'))
    over = tables.TemplateColumn(template_code=PROTOCOL, order_by='protocol', verbose_name=_('Using'))
    target_address = tables.Column(linkify=True, verbose_name=_('Target address'))
    protocol = tables.Column(linkify=True, verbose_name=_('Protocol'))
    ports = tables.Column(accessor='ports_display', orderable=False, verbose_name=_('Ports'))
    direction = columns.ChoiceFieldColumn(verbose_name=_('Data direction'))
    purpose = tables.TemplateColumn(template_code=PURPOSE, verbose_name=_('Purpose'))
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
            'pk', 'id', 'source', 'target', 'over', 'target_address', 'protocol', 'ports', 'direction', 'purpose',
            'needed_for_production', 'via', 'path', 'status', 'access_method', 'access_enabled', 'description', 'tags',
            'created', 'last_updated',
        )
        default_columns = ('pk', 'source', 'target', 'over', 'purpose', 'path')

    # Set per request; an export renders without a template context.
    access = None

    def configure(self, request):
        self.access = Access(request.user)
        super().configure(request)

    @cached_property
    def paths(self):
        """The zones and paths of the flows on this page, worked out together when the first one is drawn."""
        if self.access is None and (request := getattr(self, 'context', {}).get('request')):
            self.access = Access(request.user)
        rows = self.page.object_list if getattr(self, 'page', None) else self.rows
        return FlowPaths([row.record for row in rows], self.access)
