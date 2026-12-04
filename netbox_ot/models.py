"""
The plugin's models.

- OTSystem: one production system as people on the floor name it, with its
  member devices and virtual machines.
- Zone: networks (prefixes) that share a security level.
- Conduit: the allowed path between two zones and what enforces it.
- DataFlow: one kind of conversation between two ends.
- RemoteAccess: one way someone outside the plant reaches a system.

Every foreign key to a NetBox table is made without a database constraint
(db_constraint=False). While the plugin is installed Django still applies
on_delete as usual; once it is removed and its tables are left behind,
nothing in them can stop NetBox from deleting a site, device or prefix.
"""
from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from netbox.models import PrimaryModel
from netbox.models.features import ContactsMixin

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

#: Object types a data flow can start or end at, as (app_label, model).
FLOW_END_TYPES = (
    ('netbox_ot', 'otsystem'),
    ('netbox_ot', 'zone'),
    ('dcim', 'device'),
    ('virtualization', 'virtualmachine'),
    ('ipam', 'prefix'),
)


def flow_end_q():
    """limit_choices_to for the ends of a data flow."""
    query = models.Q()
    for app_label, model in FLOW_END_TYPES:
        query |= models.Q(app_label=app_label, model=model)
    return query


def _netbox_fk(to, on_delete, **kwargs):
    """A foreign key to one of NetBox's own tables (see the module docstring)."""
    return models.ForeignKey(to=to, on_delete=on_delete, db_constraint=False, **kwargs)


class OTSystem(ContactsMixin, PrimaryModel):
    """
    A machining centre, an automated storage system, an FMS: one record. It
    may have many devices, one, or none at all.
    """
    name = models.CharField(verbose_name=_('name'), max_length=100, help_text=_('The name operators use.'))
    kind = models.CharField(
        verbose_name=_('kind'), max_length=30, choices=SystemKindChoices,
        default=SystemKindChoices.PRODUCTION_MACHINE,
    )
    site = _netbox_fk('dcim.Site', models.PROTECT, related_name='ot_systems', verbose_name=_('site'))
    location = _netbox_fk(
        'dcim.Location', models.SET_NULL, related_name='ot_systems', blank=True, null=True,
        verbose_name=_('location'), help_text=_('The cell, line or hall the system stands in.'),
    )
    status = models.CharField(
        verbose_name=_('status'), max_length=30, choices=SystemStatusChoices,
        default=SystemStatusChoices.PRODUCTION,
    )
    criticality = models.CharField(
        verbose_name=_('criticality'), max_length=10, choices=CriticalityChoices, default=CriticalityChoices.MEDIUM,
    )
    knowledge = models.CharField(
        verbose_name=_('knowledge'), max_length=20, choices=KnowledgeChoices, default=KnowledgeChoices.NAME_ONLY,
        help_text=_('How much of the system is documented.'),
    )
    vendor = _netbox_fk(
        'dcim.Manufacturer', models.SET_NULL, related_name='ot_systems', blank=True, null=True,
        verbose_name=_('vendor'),
    )
    vendor_support = models.CharField(
        verbose_name=_('vendor support'), max_length=20, choices=VendorSupportChoices,
        default=VendorSupportChoices.UNKNOWN,
    )
    operating_notes = models.TextField(
        verbose_name=_('operating notes'), blank=True,
        help_text=_('How to start, stop and use it, and who to call. Markdown.'),
    )
    recovery_notes = models.TextField(
        verbose_name=_('recovery notes'), blank=True,
        help_text=_('Where backups, install media and licences are. Markdown.'),
    )
    internal_network = _netbox_fk(
        'ipam.VRF', models.SET_NULL, related_name='ot_systems', blank=True, null=True,
        verbose_name=_('internal network'), help_text=_("The machine's own LAN, when it has one."),
    )
    gateway = _netbox_fk(
        'dcim.Device', models.SET_NULL, related_name='+', blank=True, null=True,
        verbose_name=_('gateway'), help_text=_('The device that joins the internal network to the plant network.'),
    )
    tenant = _netbox_fk(
        'tenancy.Tenant', models.SET_NULL, related_name='ot_systems', blank=True, null=True,
        verbose_name=_('tenant'),
    )
    devices = models.ManyToManyField(
        to='dcim.Device', through='SystemDevice', related_name='ot_systems', blank=True, verbose_name=_('devices'),
    )
    virtual_machines = models.ManyToManyField(
        to='virtualization.VirtualMachine', through='SystemVirtualMachine', related_name='ot_systems', blank=True,
        verbose_name=_('virtual machines'),
    )
    # So deleting a system also deletes the data flows that start or end at it.
    flows_out = GenericRelation(
        to='netbox_ot.DataFlow', content_type_field='source_type', object_id_field='source_id',
        related_query_name='source_system',
    )
    flows_in = GenericRelation(
        to='netbox_ot.DataFlow', content_type_field='target_type', object_id_field='target_id',
        related_query_name='target_system',
    )

    clone_fields = ('kind', 'site', 'location', 'status', 'criticality', 'knowledge', 'vendor', 'tenant')

    class Meta:
        ordering = ('site', 'name')
        verbose_name = _('OT system')
        verbose_name_plural = _('OT systems')
        constraints = (
            models.UniqueConstraint(fields=('site', 'name'), name='netbox_ot_otsystem_unique_site_name'),
        )

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.location_id and self.site_id and self.location.site_id != self.site_id:
            raise ValidationError({'location': _('The location must be in the selected site.')})

    def get_status_color(self):
        return SystemStatusChoices.colors.get(self.status)

    def get_criticality_color(self):
        return CriticalityChoices.colors.get(self.criticality)

    def get_knowledge_color(self):
        return KnowledgeChoices.colors.get(self.knowledge)

    def get_vendor_support_color(self):
        return VendorSupportChoices.colors.get(self.vendor_support)


class SystemDevice(models.Model):
    """A device's membership of a system. A device belongs to at most one."""
    system = models.ForeignKey(to=OTSystem, on_delete=models.CASCADE, related_name='device_memberships')
    device = _netbox_fk('dcim.Device', models.CASCADE, related_name='+')

    class Meta:
        constraints = (models.UniqueConstraint(fields=('device',), name='netbox_ot_systemdevice_unique_device'),)


class SystemVirtualMachine(models.Model):
    """A virtual machine's membership of a system. A VM belongs to at most one."""
    system = models.ForeignKey(to=OTSystem, on_delete=models.CASCADE, related_name='vm_memberships')
    virtual_machine = _netbox_fk('virtualization.VirtualMachine', models.CASCADE, related_name='+')

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=('virtual_machine',), name='netbox_ot_systemvm_unique_vm'),
        )


class Zone(PrimaryModel):
    """
    A group of networks that share a security level, in the IEC 62443 sense.
    Internet and Enterprise IT are zones too, so a flow to "anywhere
    outside" has an end.
    """
    name = models.CharField(verbose_name=_('name'), max_length=100, unique=True)
    level = models.CharField(
        verbose_name=_('level'), max_length=10, choices=ZoneLevelChoices, blank=True,
        help_text=_('Purdue level, for sorting and the zone map.'),
    )
    security_level_target = models.PositiveSmallIntegerField(
        verbose_name=_('target security level'), blank=True, null=True,
        validators=(MinValueValidator(0), MaxValueValidator(4)), help_text=_('SL-T, 0 to 4.'),
    )
    prefixes = models.ManyToManyField(
        to='ipam.Prefix', through='ZonePrefix', related_name='ot_zones', blank=True, verbose_name=_('prefixes'),
    )
    flows_out = GenericRelation(
        to='netbox_ot.DataFlow', content_type_field='source_type', object_id_field='source_id',
        related_query_name='source_zone',
    )
    flows_in = GenericRelation(
        to='netbox_ot.DataFlow', content_type_field='target_type', object_id_field='target_id',
        related_query_name='target_zone',
    )

    class Meta:
        ordering = ('name',)
        verbose_name = _('zone')
        verbose_name_plural = _('zones')

    def __str__(self):
        return self.name

    @property
    def level_rank(self):
        """Position from the top of the zone map; zones without a level go last."""
        values = ZoneLevelChoices.values()
        return values.index(self.level) if self.level in values else len(values)


class ZonePrefix(models.Model):
    """A prefix in a zone. A prefix belongs to at most one zone."""
    zone = models.ForeignKey(to=Zone, on_delete=models.CASCADE, related_name='prefix_memberships')
    prefix = _netbox_fk('ipam.Prefix', models.CASCADE, related_name='+')

    class Meta:
        constraints = (models.UniqueConstraint(fields=('prefix',), name='netbox_ot_zoneprefix_unique_prefix'),)


class Conduit(PrimaryModel):
    """The allowed path between two zones. The firewall holds the rules; this says where they are."""
    name = models.CharField(verbose_name=_('name'), max_length=100, unique=True)
    zone_a = models.ForeignKey(
        to=Zone, on_delete=models.PROTECT, related_name='conduits_a', verbose_name=_('zone A'),
    )
    zone_b = models.ForeignKey(
        to=Zone, on_delete=models.PROTECT, related_name='conduits_b', verbose_name=_('zone B'),
    )
    enforced_by = models.ManyToManyField(
        to='dcim.Device', through='ConduitDevice', related_name='ot_conduits', blank=True,
        verbose_name=_('enforced by'), help_text=_('The firewalls or routers that filter it.'),
    )
    policy = models.CharField(
        verbose_name=_('policy'), max_length=200, blank=True,
        help_text=_('Where the rule set is, as text or a link. Not the rules themselves.'),
    )

    class Meta:
        ordering = ('name',)
        verbose_name = _('conduit')
        verbose_name_plural = _('conduits')

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.zone_a_id and self.zone_a_id == self.zone_b_id:
            raise ValidationError({'zone_b': _('A conduit joins two different zones.')})

    @property
    def zone_ids(self):
        return frozenset((self.zone_a_id, self.zone_b_id))


class ConduitDevice(models.Model):
    conduit = models.ForeignKey(to=Conduit, on_delete=models.CASCADE, related_name='device_links')
    device = _netbox_fk('dcim.Device', models.CASCADE, related_name='+')

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=('conduit', 'device'), name='netbox_ot_conduitdevice_unique'),
        )


class DataFlow(PrimaryModel):
    """
    One kind of conversation, read as "source opens a connection to target".
    Each end is an OT system, a device, a virtual machine, a prefix or a zone.
    """
    source_type = _netbox_fk(
        'contenttypes.ContentType', models.PROTECT, related_name='+', limit_choices_to=flow_end_q,
    )
    source_id = models.PositiveBigIntegerField()
    source = GenericForeignKey(ct_field='source_type', fk_field='source_id')
    target_type = _netbox_fk(
        'contenttypes.ContentType', models.PROTECT, related_name='+', limit_choices_to=flow_end_q,
    )
    target_id = models.PositiveBigIntegerField()
    target = GenericForeignKey(ct_field='target_type', fk_field='target_id')
    target_address = _netbox_fk(
        'ipam.IPAddress', models.SET_NULL, related_name='ot_flows', blank=True, null=True,
        verbose_name=_('target address'), help_text=_('The address actually dialled, such as a NAT outside address.'),
    )
    protocol = models.CharField(verbose_name=_('protocol'), max_length=30, choices=ProtocolChoices)
    ports = ArrayField(
        base_field=models.PositiveIntegerField(validators=(MinValueValidator(1), MaxValueValidator(65535))),
        blank=True, default=list, verbose_name=_('ports'),
    )
    direction = models.CharField(
        verbose_name=_('data moves'), max_length=20, choices=DirectionChoices, default=DirectionChoices.TO_TARGET,
    )
    purpose = models.CharField(verbose_name=_('purpose'), max_length=30, choices=PurposeChoices)
    needed_for_production = models.BooleanField(
        verbose_name=_('needed for production'), default=False, help_text=_('Production stops without it.'),
    )
    conduit = models.ForeignKey(
        to=Conduit, on_delete=models.SET_NULL, related_name='data_flows', blank=True, null=True,
        verbose_name=_('conduit'), help_text=_('Needed when the ends are in different zones.'),
    )
    status = models.CharField(
        verbose_name=_('status'), max_length=20, choices=FlowStatusChoices, default=FlowStatusChoices.ACTIVE,
    )

    clone_fields = (
        'source_type', 'source_id', 'target_type', 'protocol', 'direction', 'purpose', 'needed_for_production',
        'conduit', 'status',
    )

    class Meta:
        ordering = ('pk',)
        verbose_name = _('data flow')
        verbose_name_plural = _('data flows')
        indexes = (
            models.Index(fields=('source_type', 'source_id')),
            models.Index(fields=('target_type', 'target_id')),
        )

    def __str__(self):
        return f'{self.source or "?"} › {self.target or "?"} ({self.get_protocol_display()})'

    def clean(self):
        super().clean()
        if self.source_type_id and self.source_type_id == self.target_type_id and self.source_id == self.target_id:
            raise ValidationError(_('Source and target must be different.'))

    def get_status_color(self):
        return FlowStatusChoices.colors.get(self.status)

    @property
    def ports_display(self):
        return ', '.join(str(port) for port in self.ports)


class RemoteAccess(ContactsMixin, PrimaryModel):
    """One way someone outside the plant reaches one or more systems."""
    name = models.CharField(verbose_name=_('name'), max_length=100, unique=True)
    systems = models.ManyToManyField(
        to=OTSystem, related_name='remote_accesses', blank=True, verbose_name=_('systems'),
        help_text=_('What it reaches.'),
    )
    method = models.CharField(verbose_name=_('method'), max_length=30, choices=AccessMethodChoices)
    enabled = models.CharField(
        verbose_name=_('enabled'), max_length=20, choices=AccessEnabledChoices,
        default=AccessEnabledChoices.ON_REQUEST,
    )
    entry_point = _netbox_fk(
        'dcim.Device', models.SET_NULL, related_name='+', blank=True, null=True, verbose_name=_('entry point'),
        help_text=_('Where the session enters the plant.'),
    )
    path = models.ManyToManyField(
        to=DataFlow, through='RemoteAccessHop', related_name='remote_accesses', blank=True, verbose_name=_('path'),
        help_text=_('The data flows from outside to the target, in order.'),
    )
    procedure = models.TextField(
        verbose_name=_('procedure'), blank=True, help_text=_('How access is requested and switched on. Markdown.'),
    )

    class Meta:
        ordering = ('name',)
        verbose_name = _('remote access')
        verbose_name_plural = _('remote access')

    def __str__(self):
        return self.name

    def get_enabled_color(self):
        return AccessEnabledChoices.colors.get(self.enabled)

    @property
    def hops(self):
        """The path's data flows in order."""
        return [hop.data_flow for hop in self.path_hops.select_related('data_flow').order_by('position')]


class RemoteAccessHop(models.Model):
    remote_access = models.ForeignKey(to=RemoteAccess, on_delete=models.CASCADE, related_name='path_hops')
    data_flow = models.ForeignKey(to=DataFlow, on_delete=models.CASCADE, related_name='+')
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ('position',)
        constraints = (
            models.UniqueConstraint(fields=('remote_access', 'data_flow'), name='netbox_ot_remoteaccesshop_unique'),
        )
