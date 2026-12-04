from django.contrib.contenttypes.models import ContentType
from rest_framework import serializers

from dcim.api.serializers import DeviceSerializer, LocationSerializer, ManufacturerSerializer, SiteSerializer
from dcim.models import Device
from ipam.api.serializers import IPAddressSerializer, PrefixSerializer, VRFSerializer
from ipam.models import Prefix
from netbox.api.fields import ChoiceField, ContentTypeField, SerializedPKRelatedField
from netbox.api.gfk_fields import GFKSerializerField
from netbox.api.serializers import NetBoxModelSerializer
from tenancy.api.serializers import TenantSerializer
from virtualization.api.serializers import VirtualMachineSerializer
from virtualization.models import VirtualMachine

from ..choices import (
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
from ..models import Conduit, DataFlow, OTSystem, RemoteAccess, Zone, flow_end_q


class OTSystemSerializer(NetBoxModelSerializer):
    kind = ChoiceField(choices=SystemKindChoices, required=False)
    site = SiteSerializer(nested=True)
    location = LocationSerializer(nested=True, required=False, allow_null=True)
    status = ChoiceField(choices=SystemStatusChoices, required=False)
    criticality = ChoiceField(choices=CriticalityChoices, required=False)
    knowledge = ChoiceField(choices=KnowledgeChoices, required=False)
    vendor = ManufacturerSerializer(nested=True, required=False, allow_null=True)
    vendor_support = ChoiceField(choices=VendorSupportChoices, required=False)
    internal_network = VRFSerializer(nested=True, required=False, allow_null=True)
    gateway = DeviceSerializer(nested=True, required=False, allow_null=True)
    tenant = TenantSerializer(nested=True, required=False, allow_null=True)
    devices = SerializedPKRelatedField(
        queryset=Device.objects.all(), serializer=DeviceSerializer, nested=True, required=False, many=True,
    )
    virtual_machines = SerializedPKRelatedField(
        queryset=VirtualMachine.objects.all(), serializer=VirtualMachineSerializer, nested=True, required=False,
        many=True,
    )

    class Meta:
        model = OTSystem
        fields = (
            'id', 'url', 'display_url', 'display', 'name', 'kind', 'site', 'location', 'status', 'criticality',
            'knowledge', 'vendor', 'vendor_support', 'operating_notes', 'recovery_notes', 'internal_network',
            'gateway', 'devices', 'virtual_machines', 'tenant', 'description', 'owner', 'comments', 'tags',
            'custom_fields', 'created', 'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name', 'description')

    def validate(self, data):
        data = super().validate(data)
        for field, through_field in (('devices', 'device'), ('virtual_machines', 'virtual_machine')):
            through = getattr(OTSystem, field).through.objects.filter(**{f'{through_field}__in': data.get(field, [])})
            if self.instance is not None:
                through = through.exclude(system=self.instance)
            if through.exists():
                raise serializers.ValidationError({field: 'Already in another system.'})
        return data


class ZoneSerializer(NetBoxModelSerializer):
    level = ChoiceField(choices=ZoneLevelChoices, required=False, allow_blank=True)
    prefixes = SerializedPKRelatedField(
        queryset=Prefix.objects.all(), serializer=PrefixSerializer, nested=True, required=False, many=True,
    )

    class Meta:
        model = Zone
        fields = (
            'id', 'url', 'display_url', 'display', 'name', 'level', 'security_level_target', 'prefixes',
            'description', 'owner', 'comments', 'tags', 'custom_fields', 'created', 'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name', 'description')


class ConduitSerializer(NetBoxModelSerializer):
    zone_a = ZoneSerializer(nested=True)
    zone_b = ZoneSerializer(nested=True)
    enforced_by = SerializedPKRelatedField(
        queryset=Device.objects.all(), serializer=DeviceSerializer, nested=True, required=False, many=True,
    )

    class Meta:
        model = Conduit
        fields = (
            'id', 'url', 'display_url', 'display', 'name', 'zone_a', 'zone_b', 'enforced_by', 'policy',
            'description', 'owner', 'comments', 'tags', 'custom_fields', 'created', 'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name', 'description')


class DataFlowSerializer(NetBoxModelSerializer):
    source_type = ContentTypeField(queryset=ContentType.objects.filter(flow_end_q()))
    source = GFKSerializerField(read_only=True)
    target_type = ContentTypeField(queryset=ContentType.objects.filter(flow_end_q()))
    target = GFKSerializerField(read_only=True)
    target_address = IPAddressSerializer(nested=True, required=False, allow_null=True)
    protocol = ChoiceField(choices=ProtocolChoices)
    direction = ChoiceField(choices=DirectionChoices, required=False)
    purpose = ChoiceField(choices=PurposeChoices)
    conduit = ConduitSerializer(nested=True, required=False, allow_null=True)
    status = ChoiceField(choices=FlowStatusChoices, required=False)

    class Meta:
        model = DataFlow
        fields = (
            'id', 'url', 'display_url', 'display', 'source_type', 'source_id', 'source', 'target_type', 'target_id',
            'target', 'target_address', 'protocol', 'ports', 'direction', 'purpose', 'needed_for_production',
            'conduit', 'status', 'description', 'owner', 'comments', 'tags', 'custom_fields', 'created',
            'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'protocol', 'description')


class RemoteAccessSerializer(NetBoxModelSerializer):
    systems = SerializedPKRelatedField(
        queryset=OTSystem.objects.all(), serializer=OTSystemSerializer, nested=True, required=False, many=True,
    )
    method = ChoiceField(choices=AccessMethodChoices)
    enabled = ChoiceField(choices=AccessEnabledChoices, required=False)
    entry_point = DeviceSerializer(nested=True, required=False, allow_null=True)
    path = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = RemoteAccess
        fields = (
            'id', 'url', 'display_url', 'display', 'name', 'systems', 'method', 'enabled', 'entry_point', 'path',
            'procedure', 'description', 'owner', 'comments', 'tags', 'custom_fields', 'created', 'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name', 'description')

    def get_path(self, obj):
        """The path's data flow IDs in order. Set it in the web UI."""
        return [flow.pk for flow in obj.hops]
