import django_tables2 as tables
from django.utils.translation import gettext_lazy as _

from netbox.tables import PrimaryModelTable, columns
from tenancy.tables import TenancyColumnsMixin

from .models import Conduit, DataFlow, OTSystem, RemoteAccess, Zone

# Each table shows four or five columns by default; the rest can be added
# with "Configure table".


class OTSystemTable(TenancyColumnsMixin, PrimaryModelTable):
    name = tables.Column(linkify=True, verbose_name=_('Name'))
    kind = columns.ChoiceFieldColumn(verbose_name=_('Kind'))
    site = tables.Column(linkify=True, verbose_name=_('Site'))
    location = tables.Column(linkify=True, verbose_name=_('Location'))
    status = columns.ChoiceFieldColumn(verbose_name=_('Status'))
    criticality = columns.ChoiceFieldColumn(verbose_name=_('Criticality'))
    knowledge = columns.ChoiceFieldColumn(verbose_name=_('Knowledge'))
    vendor = tables.Column(linkify=True, verbose_name=_('Vendor'))
    vendor_support = columns.ChoiceFieldColumn(verbose_name=_('Vendor support'))
    internal_network = tables.Column(linkify=True, verbose_name=_('Internal network'))
    gateway = tables.Column(linkify=True, verbose_name=_('Gateway'))
    device_count = tables.Column(verbose_name=_('Devices'))
    tags = columns.TagColumn(url_name='plugins:netbox_ot:otsystem_list')

    class Meta(PrimaryModelTable.Meta):
        model = OTSystem
        fields = (
            'pk', 'id', 'name', 'kind', 'site', 'location', 'status', 'criticality', 'knowledge', 'vendor',
            'vendor_support', 'internal_network', 'gateway', 'device_count', 'tenant', 'tenant_group',
            'description', 'tags', 'created', 'last_updated',
        )
        default_columns = ('pk', 'name', 'kind', 'location', 'status', 'criticality', 'knowledge')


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
        viewname='plugins:netbox_ot:dataflow_list', url_params={'conduit_id': 'pk'}, verbose_name=_('Flows'),
        accessor='flow_count',
    )
    tags = columns.TagColumn(url_name='plugins:netbox_ot:conduit_list')

    class Meta(PrimaryModelTable.Meta):
        model = Conduit
        fields = (
            'pk', 'id', 'name', 'zone_a', 'zone_b', 'enforced_by', 'policy', 'flow_count', 'description', 'tags',
            'created', 'last_updated',
        )
        default_columns = ('pk', 'name', 'zone_a', 'zone_b', 'enforced_by', 'flow_count')


class DataFlowTable(PrimaryModelTable):
    id = tables.Column(linkify=True, verbose_name=_('ID'))
    source = tables.Column(linkify=True, orderable=False, verbose_name=_('Source'))
    target = tables.Column(linkify=True, orderable=False, verbose_name=_('Target'))
    target_address = tables.Column(linkify=True, verbose_name=_('Target address'))
    protocol = columns.ChoiceFieldColumn(verbose_name=_('Protocol'))
    ports = tables.Column(accessor='ports_display', orderable=False, verbose_name=_('Ports'))
    direction = columns.ChoiceFieldColumn(verbose_name=_('Data moves'))
    purpose = columns.ChoiceFieldColumn(verbose_name=_('Purpose'))
    needed_for_production = columns.BooleanColumn(verbose_name=_('Needed'))
    conduit = tables.Column(linkify=True, verbose_name=_('Conduit'))
    status = columns.ChoiceFieldColumn(verbose_name=_('Status'))
    tags = columns.TagColumn(url_name='plugins:netbox_ot:dataflow_list')

    class Meta(PrimaryModelTable.Meta):
        model = DataFlow
        fields = (
            'pk', 'id', 'source', 'target', 'target_address', 'protocol', 'ports', 'direction', 'purpose',
            'needed_for_production', 'conduit', 'status', 'description', 'tags', 'created', 'last_updated',
        )
        default_columns = ('pk', 'id', 'source', 'target', 'protocol', 'purpose', 'conduit')


class RemoteAccessTable(PrimaryModelTable):
    name = tables.Column(linkify=True, verbose_name=_('Name'))
    systems = columns.ManyToManyColumn(linkify_item=True, verbose_name=_('Systems'))
    method = columns.ChoiceFieldColumn(verbose_name=_('Method'))
    enabled = columns.ChoiceFieldColumn(verbose_name=_('Enabled'))
    entry_point = tables.Column(linkify=True, verbose_name=_('Entry point'))
    tags = columns.TagColumn(url_name='plugins:netbox_ot:remoteaccess_list')

    class Meta(PrimaryModelTable.Meta):
        model = RemoteAccess
        fields = (
            'pk', 'id', 'name', 'systems', 'method', 'enabled', 'entry_point', 'description', 'tags', 'created',
            'last_updated',
        )
        default_columns = ('pk', 'name', 'systems', 'method', 'enabled', 'entry_point')
