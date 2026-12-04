import django_filters
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from dcim.models import Device, Location, Manufacturer, Site
from ipam.models import VRF, Prefix
from netbox.filtersets import PrimaryModelFilterSet
from tenancy.filtersets import TenancyFilterSet
from utilities.filters import ContentTypeFilter, TreeNodeMultipleChoiceFilter
from virtualization.models import VirtualMachine

from .choices import (
    AccessEnabledChoices,
    AccessMethodChoices,
    CriticalityChoices,
    DirectionChoices,
    FlowStatusChoices,
    KnowledgeChoices,
    ProtocolChoices,
    PurposeChoices,
    SystemKindChoices,
    SystemStatusChoices,
    VendorSupportChoices,
    ZoneLevelChoices,
)
from .models import Conduit, DataFlow, OTSystem, RemoteAccess, Zone


class OTSystemFilterSet(TenancyFilterSet, PrimaryModelFilterSet):
    kind = django_filters.MultipleChoiceFilter(choices=SystemKindChoices)
    status = django_filters.MultipleChoiceFilter(choices=SystemStatusChoices)
    criticality = django_filters.MultipleChoiceFilter(choices=CriticalityChoices)
    knowledge = django_filters.MultipleChoiceFilter(choices=KnowledgeChoices)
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
        fields = ('id', 'name', 'zone_a_id', 'zone_b_id', 'policy', 'description')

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
    protocol = django_filters.MultipleChoiceFilter(choices=ProtocolChoices)
    purpose = django_filters.MultipleChoiceFilter(choices=PurposeChoices)
    direction = django_filters.MultipleChoiceFilter(choices=DirectionChoices)
    status = django_filters.MultipleChoiceFilter(choices=FlowStatusChoices)
    conduit_id = django_filters.ModelMultipleChoiceFilter(queryset=Conduit.objects.all(), label=_('Conduit (ID)'))
    source_type = ContentTypeFilter()
    target_type = ContentTypeFilter()
    system_id = django_filters.ModelMultipleChoiceFilter(
        queryset=OTSystem.objects.all(), method='filter_system',
        label=_('OT system (ID): flows at the system or one of its members'),
    )

    class Meta:
        model = DataFlow
        fields = (
            'id', 'source_type_id', 'source_id', 'target_type_id', 'target_id', 'target_address_id',
            'needed_for_production', 'description',
        )

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(Q(description__icontains=value) | Q(comments__icontains=value))

    def filter_system(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(flows_at_systems_q(value))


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


class RemoteAccessFilterSet(PrimaryModelFilterSet):
    method = django_filters.MultipleChoiceFilter(choices=AccessMethodChoices)
    enabled = django_filters.MultipleChoiceFilter(choices=AccessEnabledChoices)
    system_id = django_filters.ModelMultipleChoiceFilter(
        field_name='systems', queryset=OTSystem.objects.all(), label=_('OT system (ID)'),
    )
    entry_point_id = django_filters.ModelMultipleChoiceFilter(
        queryset=Device.objects.all(), label=_('Entry point (ID)'),
    )

    class Meta:
        model = RemoteAccess
        fields = ('id', 'name', 'description')

    def search(self, queryset, name, value):
        if not value.strip():
            return queryset
        return queryset.filter(
            Q(name__icontains=value) | Q(description__icontains=value) | Q(procedure__icontains=value)
        )
