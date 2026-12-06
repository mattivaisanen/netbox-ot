from netbox.api.viewsets import NetBoxModelViewSet

from .. import filtersets
from ..models import Conduit, DataFlow, OTSystem, Protocol, SystemKind, Zone
from . import serializers


class SystemKindViewSet(NetBoxModelViewSet):
    queryset = SystemKind.objects.prefetch_related('tags')
    serializer_class = serializers.SystemKindSerializer
    filterset_class = filtersets.SystemKindFilterSet


class ProtocolViewSet(NetBoxModelViewSet):
    queryset = Protocol.objects.prefetch_related('tags')
    serializer_class = serializers.ProtocolSerializer
    filterset_class = filtersets.ProtocolFilterSet


class OTSystemViewSet(NetBoxModelViewSet):
    queryset = OTSystem.objects.select_related(
        'kind', 'site', 'location', 'vendor', 'internal_network', 'gateway', 'tenant',
    ).prefetch_related('devices', 'virtual_machines', 'tags')
    serializer_class = serializers.OTSystemSerializer
    filterset_class = filtersets.OTSystemFilterSet


class ZoneViewSet(NetBoxModelViewSet):
    queryset = Zone.objects.prefetch_related('prefixes', 'tags')
    serializer_class = serializers.ZoneSerializer
    filterset_class = filtersets.ZoneFilterSet


class ConduitViewSet(NetBoxModelViewSet):
    queryset = Conduit.objects.select_related('zone_a', 'zone_b').prefetch_related('enforced_by', 'tags')
    serializer_class = serializers.ConduitSerializer
    filterset_class = filtersets.ConduitFilterSet


class DataFlowViewSet(NetBoxModelViewSet):
    queryset = DataFlow.objects.select_related('protocol', 'conduit', 'target_address').prefetch_related(
        'source', 'target', 'tags',
    )
    serializer_class = serializers.DataFlowSerializer
    filterset_class = filtersets.DataFlowFilterSet
