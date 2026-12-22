from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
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
    PurposeChoices,
    SystemStatusChoices,
    VendorSupportChoices,
    ZoneLevelChoices,
)
from ..models import Conduit, DataFlow, OTSystem, Protocol, SystemKind, Zone, ZonePrefix, flow_end_q, flow_via_q


class SystemKindSerializer(NetBoxModelSerializer):
    class Meta:
        model = SystemKind
        fields = (
            'id', 'url', 'display_url', 'display', 'name', 'slug', 'description', 'owner', 'comments', 'tags',
            'custom_fields', 'created', 'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name', 'slug', 'description')


class ProtocolSerializer(NetBoxModelSerializer):
    class Meta:
        model = Protocol
        fields = (
            'id', 'url', 'display_url', 'display', 'name', 'slug', 'default_ports', 'description', 'owner', 'comments',
            'tags', 'custom_fields', 'created', 'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name', 'slug', 'description')


class OTSystemSerializer(NetBoxModelSerializer):
    kind = SystemKindSerializer(nested=True, required=False, allow_null=True)
    site = SiteSerializer(nested=True)
    location = LocationSerializer(nested=True, required=False, allow_null=True)
    status = ChoiceField(choices=SystemStatusChoices, required=False)
    criticality = ChoiceField(choices=CriticalityChoices, required=False)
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
            'vendor', 'vendor_support', 'operating_notes', 'recovery_notes', 'internal_network',
            'gateway', 'devices', 'virtual_machines', 'tenant', 'description', 'owner', 'comments', 'tags',
            'custom_fields', 'created', 'last_updated',
        )
        brief_fields = ('id', 'url', 'display', 'name', 'description')

    def validate(self, data):
        data = super().validate(data)
        # A nested object is only looked up, not written.
        if self.nested:
            return data
        for field, through_field in (('devices', 'device'), ('virtual_machines', 'virtual_machine')):
            through = getattr(OTSystem, field).through.objects.filter(**{f'{through_field}__in': data.get(field, [])})
            if self.instance is not None:
                through = through.exclude(system=self.instance)
            if through.exists():
                raise serializers.ValidationError({field: 'This object already belongs to another system.'})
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

    def validate(self, data):
        data = super().validate(data)
        # A nested object is only looked up, not written.
        if self.nested:
            return data
        taken = ZonePrefix.objects.filter(prefix__in=data.get('prefixes', []))
        if self.instance is not None:
            taken = taken.exclude(zone=self.instance)
        if taken.exists():
            raise serializers.ValidationError({'prefixes': 'This prefix already belongs to another zone.'})
        return data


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
    source_type = ContentTypeField(
        queryset=ContentType.objects.filter(flow_end_q()), required=False, allow_null=True,
    )
    source = GFKSerializerField(read_only=True)
    target_type = ContentTypeField(
        queryset=ContentType.objects.filter(flow_end_q()), required=False, allow_null=True,
    )
    target = GFKSerializerField(read_only=True)
    target_address = IPAddressSerializer(nested=True, required=False, allow_null=True)
    protocol = ProtocolSerializer(nested=True)
    direction = ChoiceField(choices=DirectionChoices, required=False)
    purpose = ChoiceField(choices=PurposeChoices)
    via_type = ContentTypeField(
        queryset=ContentType.objects.filter(flow_via_q()), required=False, allow_null=True,
    )
    via = GFKSerializerField(read_only=True)
    status = ChoiceField(choices=FlowStatusChoices, required=False)
    access_method = ChoiceField(choices=AccessMethodChoices, required=False, allow_blank=True)
    access_enabled = ChoiceField(choices=AccessEnabledChoices, required=False, allow_blank=True)

    class Meta:
        model = DataFlow
        fields = (
            'id', 'url', 'display_url', 'display', 'source_type', 'source_id', 'source', 'source_external',
            'target_type', 'target_id', 'target', 'target_external', 'target_address', 'protocol', 'ports',
            'direction', 'purpose', 'needed_for_production', 'access_method', 'access_enabled', 'procedure',
            'via_type', 'via_id', 'via', 'path', 'path_confirmed', 'path_confirmed_by', 'status', 'description',
            'owner', 'comments', 'tags', 'custom_fields', 'created', 'last_updated',
        )
        read_only_fields = ('path_confirmed', 'path_confirmed_by')
        brief_fields = ('id', 'url', 'display', 'protocol', 'description')

    def validate_path(self, value):
        missing = set(value) - set(Conduit.objects.filter(pk__in=value).values_list('pk', flat=True))
        if missing:
            raise serializers.ValidationError("These conduits do not exist: "
                                              f"{', '.join(map(str, sorted(missing)))}")
        return value

    def _confirm(self, validated_data):
        # A path written through the API counts as confirmed by the caller, in the order given.
        if 'path' in validated_data:
            path = validated_data['path']
            request = self.context.get('request')
            validated_data['path_confirmed'] = timezone.now() if path else None
            validated_data['path_confirmed_by'] = request.user.get_username() if path and request else ''
        return validated_data

    def create(self, validated_data):
        return super().create(self._confirm(validated_data))

    def update(self, instance, validated_data):
        return super().update(instance, self._confirm(validated_data))
