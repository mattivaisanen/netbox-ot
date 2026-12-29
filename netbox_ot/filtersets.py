import django_filters
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from dcim.models import Device, Location, Manufacturer, Site
from ipam.models import VRF, Prefix
from netbox.filtersets import OrganizationalModelFilterSet, PrimaryModelFilterSet
from tenancy.filtersets import TenancyFilterSet
from utilities.filters import ContentTypeFilter, TreeNodeMultipleChoiceFilter
from virtualization.models import VirtualMachine

from .choices import (
    AccessEnabledChoices,
    AccessMethodChoices,
    CarriedByChoices,
    CriticalityChoices,
    DirectionChoices,
    FlowStatusChoices,
    PurposeChoices,
    SystemStatusChoices,
    VendorSupportChoices,
    ZoneLevelChoices,
)
from .models import Conduit, DataFlow, OTSystem, Protocol, SystemKind, Zone


class SystemKindFilterSet(OrganizationalModelFilterSet):
    class Meta:
        model = SystemKind
        fields = ('id', 'name', 'slug', 'description')


class ProtocolFilterSet(OrganizationalModelFilterSet):
    carried_by = django_filters.MultipleChoiceFilter(choices=CarriedByChoices)

    class Meta:
        model = Protocol
        fields = ('id', 'name', 'slug', 'description')


class OTSystemFilterSet(TenancyFilterSet, PrimaryModelFilterSet):
    kind_id = django_filters.ModelMultipleChoiceFilter(queryset=SystemKind.objects.all(), label=_('Type (ID)'))
    kind = django_filters.ModelMultipleChoiceFilter(
        field_name='kind__slug', queryset=SystemKind.objects.all(), to_field_name='slug', label=_('Type (slug)'),
    )
    status = django_filters.MultipleChoiceFilter(choices=SystemStatusChoices)
    criticality = django_filters.MultipleChoiceFilter(choices=CriticalityChoices)
    vendor_support = django_filters.MultipleChoiceFilter(choices=VendorSupportChoices)
    site_id = django_filters.ModelMultipleChoiceFilter(queryset=Site.objects.all(), label=_('Site (ID)'))
    location_id = TreeNodeMultipleChoiceFilter(
        queryset=Location.objects.all(), field_name='location', lookup_expr='in', label=_('Location (ID)'),
    )
    vendor_id = django_filters.ModelMultipleChoiceFilter(
        queryset=Manufacturer.objects.all(), label=_('Vendor (ID)'),
    )
    internal_network_id = django_filters.ModelMultipleChoiceFilter(
        queryset=VRF.objects.all(), label=_('Internal network (ID)'),
    )
    device_id = django_filters.ModelMultipleChoiceFilter(
        field_name='devices', queryset=Device.objects.all(), label=_('Member device (ID)'),
    )
    virtual_machine_id = django_filters.ModelMultipleChoiceFilter(
        field_name='virtual_machines', queryset=VirtualMachine.objects.all(), label=_('Member VM (ID)'),
    )
    zone_id = django_filters.NumberFilter(method='filter_zone', label=_('Zone (ID)'))

    class Meta:
        model = OTSystem
        fields = ('id', 'name', 'description')

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(
            Q(name__icontains=value) | Q(description__icontains=value) | Q(operating_notes__icontains=value)
            | Q(comments__icontains=value)
        )

    def filter_zone(self, queryset, name, value):
        from .zones import ZoneResolver

        # Zones follow from addresses, so this is worked out in Python.
        resolver = ZoneResolver()
        resolver.prime_systems(queryset.values_list('pk', flat=True))
        ids = [pk for pk in queryset.values_list('pk', flat=True) if int(value) in {
            zone.pk for zone in resolver.system_zones(pk)
        }]
        return queryset.filter(pk__in=ids)


class ZoneFilterSet(PrimaryModelFilterSet):
    level = django_filters.MultipleChoiceFilter(choices=ZoneLevelChoices)
    prefix_id = django_filters.ModelMultipleChoiceFilter(
        field_name='prefixes', queryset=Prefix.objects.all(), label=_('Prefix (ID)'),
    )

    class Meta:
        model = Zone
        fields = ('id', 'name', 'security_level_target', 'description')

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(Q(name__icontains=value) | Q(description__icontains=value))


class ConduitFilterSet(PrimaryModelFilterSet):
    zone_id = django_filters.ModelMultipleChoiceFilter(
        queryset=Zone.objects.all(), method='filter_zone', label=_('Either zone (ID)'),
    )
    enforced_by_id = django_filters.ModelMultipleChoiceFilter(
        field_name='enforced_by', queryset=Device.objects.all(), label=_('Enforced by (ID)'),
    )

    class Meta:
        model = Conduit
        fields = ('id', 'name', 'zone_a_id', 'zone_b_id', 'unfiltered', 'policy', 'description')

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(
            Q(name__icontains=value) | Q(policy__icontains=value) | Q(description__icontains=value)
        )

    def filter_zone(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(Q(zone_a__in=value) | Q(zone_b__in=value))


class DataFlowFilterSet(PrimaryModelFilterSet):
    protocol_id = django_filters.ModelMultipleChoiceFilter(
        queryset=Protocol.objects.all(), label=_('Protocol (ID)'),
    )
    protocol = django_filters.ModelMultipleChoiceFilter(
        field_name='protocol__slug', queryset=Protocol.objects.all(), to_field_name='slug', label=_('Protocol (slug)'),
    )
    port = django_filters.NumberFilter(method='filter_port', label=_('Port'))
    purpose = django_filters.MultipleChoiceFilter(choices=PurposeChoices)
    direction = django_filters.MultipleChoiceFilter(choices=DirectionChoices)
    status = django_filters.MultipleChoiceFilter(choices=FlowStatusChoices)
    access_method = django_filters.MultipleChoiceFilter(choices=AccessMethodChoices)
    access_enabled = django_filters.MultipleChoiceFilter(choices=AccessEnabledChoices)
    outside = django_filters.BooleanFilter(method='filter_outside', label=_('Has an end entered as a name'))
    attention = django_filters.BooleanFilter(method='filter_attention', label=_('Has an open finding'))
    conduit_id = django_filters.ModelMultipleChoiceFilter(
        queryset=Conduit.objects.all(), method='filter_conduit', label=_('Conduit on the path (ID)'),
    )
    via_type = ContentTypeFilter()
    source_type = ContentTypeFilter()
    target_type = ContentTypeFilter()
    system_id = django_filters.ModelMultipleChoiceFilter(
        queryset=OTSystem.objects.all(), method='filter_system',
        label=_('OT system (ID): data flows of the system or its members'),
    )

    class Meta:
        model = DataFlow
        fields = (
            'id', 'source_type_id', 'source_id', 'source_external', 'source_zone_id', 'target_type_id', 'target_id',
            'target_external', 'target_zone_id',
            'target_address_id', 'via_type_id', 'via_id', 'needed_for_production', 'description',
        )

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(
            Q(description__icontains=value) | Q(comments__icontains=value) | Q(source_external__icontains=value)
            | Q(target_external__icontains=value) | Q(procedure__icontains=value)
        )

    def filter_outside(self, queryset, name, value):
        outside = ~Q(source_external='') | ~Q(target_external='')
        return queryset.filter(outside) if value else queryset.exclude(outside)

    def filter_attention(self, queryset, name, value):
        from .findings import check_flows

        # Findings follow from zones and conduits, so this is worked out in Python.
        flows = DataFlow.objects.filter(pk__in=queryset.values('pk')).exclude(status=FlowStatusChoices.RETIRED)
        found = {flow.pk for flow, _key, _detail in check_flows(flows)}
        return queryset.filter(pk__in=found) if value else queryset.exclude(pk__in=found)

    def filter_system(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(flows_at_systems_q(value))

    def filter_conduit(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(path__overlap=[conduit.pk for conduit in value])

    def filter_port(self, queryset, name, value):
        if value is None:
            return queryset
        return queryset.filter(ports__contains=[value])


def flows_at_systems_q(systems, ends=('source', 'target')):
    """
    Q for flows with an end at any of the systems, or at one of their member
    devices or VMs. `ends` narrows it to flows starting (source) or ending
    (target) there.
    """
    types = ContentType.objects.get_for_models(OTSystem, Device, VirtualMachine)
    members = (
        (types[OTSystem], [system.pk for system in systems]),
        (types[Device], Device.objects.filter(ot_systems__in=systems).values_list('pk', flat=True)),
        (types[VirtualMachine], VirtualMachine.objects.filter(ot_systems__in=systems).values_list('pk', flat=True)),
    )
    query = Q()
    for content_type, ids in members:
        ids = list(ids)
        for end in ends:
            query |= Q(**{f'{end}_type': content_type, f'{end}_id__in': ids})
    return query
