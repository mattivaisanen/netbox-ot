"""
The plugin's models.

- SystemKind, Protocol: lists each NetBox keeps for itself and edits in the
  web UI, like device roles.
- OTSystem: one production system as people on the floor name it, with its
  member devices and virtual machines.
- Zone: networks (prefixes) that share a security level.
- Conduit: the allowed path between two zones and what enforces it.
- DataFlow: one kind of conversation between two ends, and the conduits it
  passes on the way (its path). A flow whose purpose is remote access also
  says how that access is switched on; an end outside the plant (a vendor's
  cloud service) is just a name.

Every foreign key to a NetBox table is made without a database constraint
(db_constraint=False). While the plugin is installed Django still applies
on_delete as usual; once it is removed and its tables are left behind,
nothing in them can stop NetBox from deleting a site, device or prefix.
"""
from django.apps import apps
from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.prefetch import GenericPrefetch
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from netbox.models import OrganizationalModel, PrimaryModel
from netbox.models.features import ContactsMixin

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

#: Object types a data flow can start or end at, as (app_label, model), in
#: the order the form offers them: the usual ends first.
FLOW_END_TYPES = (
    ('netbox_ot', 'otsystem'),
    ('dcim', 'device'),
    ('virtualization', 'virtualmachine'),
    ('ipam', 'prefix'),
    ('netbox_ot', 'zone'),
)


#: Object types a data flow can pass through on its way (its "via").
FLOW_VIA_TYPES = (
    ('dcim', 'device'),
    ('virtualization', 'virtualmachine'),
)


def _types_q(types):
    query = models.Q()
    for app_label, model in types:
        query |= models.Q(app_label=app_label, model=model)
    return query


def flow_end_q():
    """limit_choices_to for the ends of a data flow."""
    return _types_q(FLOW_END_TYPES)


def flow_via_q():
    """limit_choices_to for the device or VM a data flow passes through."""
    return _types_q(FLOW_VIA_TYPES)


def _netbox_fk(to, on_delete, **kwargs):
    """A foreign key to one of NetBox's own tables (see the module docstring)."""
    return models.ForeignKey(to=to, on_delete=on_delete, db_constraint=False, **kwargs)


class LogsLinks:
    """
    Puts the many-to-many fields in `logged_links` in the change log.

    NetBox leaves out relations that have their own link table, and then sees
    no change when only a member, prefix or firewall was added or removed.
    """
    logged_links = ()

    def serialize_object(self, exclude=None):
        data = super().serialize_object(exclude=exclude)
        # An object that isn't saved yet has no links to read.
        if self.pk:
            for name in set(self.logged_links) - set(exclude or ()):
                data[name] = list(getattr(self, name).order_by('pk').values_list('pk', flat=True))
        return data


class SystemKind(OrganizationalModel):
    """What an OT system is: production machine, material handling, ..."""

    class Meta:
        ordering = ('name',)
        verbose_name = _('system type')
        verbose_name_plural = _('system types')


class Protocol(OrganizationalModel):
    """A protocol a data flow speaks: OPC UA, Modbus TCP, SMB, ..."""
    default_ports = ArrayField(
        base_field=models.PositiveIntegerField(validators=(MinValueValidator(1), MaxValueValidator(65535))),
        blank=True, default=list, verbose_name=_('default ports'),
        help_text=_('These ports are used for data flows that have no ports of their own.'),
    )

    carried_by = models.CharField(
        verbose_name=_('carried by'), max_length=10, choices=CarriedByChoices, default=CarriedByChoices.NETWORK,
        help_text=_('Only protocols that use the network pass through zones and firewalls.'),
    )

    class Meta:
        ordering = ('name',)
        verbose_name = _('protocol')
        verbose_name_plural = _('protocols')

    @property
    def on_network(self):
        return self.carried_by == CarriedByChoices.NETWORK


class OTSystem(LogsLinks, ContactsMixin, PrimaryModel):
    """
    A machining centre, an automated storage system, an FMS: one record. It
    may have many devices, one, or none at all.
    """
    name = models.CharField(verbose_name=_('name'), max_length=100, help_text=_('The name that operators use.'))
    kind = models.ForeignKey(
        to=SystemKind, on_delete=models.PROTECT, related_name='systems', blank=True, null=True,
        verbose_name=_('type'),
    )
    site = _netbox_fk('dcim.Site', models.PROTECT, related_name='ot_systems', verbose_name=_('site'))
    location = _netbox_fk(
        'dcim.Location', models.SET_NULL, related_name='ot_systems', blank=True, null=True,
        verbose_name=_('location'), help_text=_('The cell, production line or hall where the system is located.'),
    )
    status = models.CharField(
        verbose_name=_('status'), max_length=30, choices=SystemStatusChoices,
        default=SystemStatusChoices.PRODUCTION,
    )
    criticality = models.CharField(
        verbose_name=_('criticality'), max_length=10, choices=CriticalityChoices, default=CriticalityChoices.MEDIUM,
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
        help_text=_('How to start, stop and use the system, and who to contact. Markdown is supported.'),
    )
    recovery_notes = models.TextField(
        verbose_name=_('recovery notes'), blank=True,
        help_text=_('Where to find backups, installation media and licenses. Markdown is supported.'),
    )
    internal_network = _netbox_fk(
        'ipam.VRF', models.SET_NULL, related_name='ot_systems', blank=True, null=True,
        verbose_name=_('internal network'), help_text=_('The local network inside the machine, if it has one.'),
    )
    gateway = _netbox_fk(
        'dcim.Device', models.SET_NULL, related_name='+', blank=True, null=True,
        verbose_name=_('gateway'), help_text=_('The device that connects the internal network to the plant '
                                               'network.'),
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

    clone_fields = ('kind', 'site', 'location', 'status', 'criticality', 'vendor', 'tenant')
    logged_links = ('devices', 'virtual_machines')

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

    def get_vendor_support_color(self):
        return VendorSupportChoices.colors.get(self.vendor_support)


class SystemDevice(models.Model):
    """A device's membership of a system. A server can belong to several systems."""
    system = models.ForeignKey(to=OTSystem, on_delete=models.CASCADE, related_name='device_memberships')
    device = _netbox_fk('dcim.Device', models.CASCADE, related_name='+')

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=('system', 'device'), name='netbox_ot_systemdevice_unique'),
        )


class SystemVirtualMachine(models.Model):
    """A virtual machine's membership of a system, like SystemDevice."""
    system = models.ForeignKey(to=OTSystem, on_delete=models.CASCADE, related_name='vm_memberships')
    virtual_machine = _netbox_fk('virtualization.VirtualMachine', models.CASCADE, related_name='+')

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=('system', 'virtual_machine'), name='netbox_ot_systemvm_unique'),
        )


class Zone(LogsLinks, PrimaryModel):
    """
    A group of networks that share a security level, in the IEC 62443 sense:
    a place. Internet and Enterprise IT are zones too, so a flow to
    "anywhere outside" has an end.
    """
    name = models.CharField(
        verbose_name=_('name'), max_length=100, unique=True,
        help_text=_('A zone is a group of networks with the same protection, for example one cell, the plant '
                    'floor, the office or the internet.'),
    )
    level = models.CharField(
        verbose_name=_('level'), max_length=10, choices=ZoneLevelChoices, blank=True,
        help_text=_(
            'The Purdue level, used for the zone map and the checks on conduits. "External" is for the '
            'internet and the networks of vendors.'
        ),
    )
    security_level_target = models.PositiveSmallIntegerField(
        verbose_name=_('target security level'), blank=True, null=True,
        validators=(MinValueValidator(0), MaxValueValidator(4)), help_text=_('Security level (SL-T) from 0 to 4.'),
    )
    prefixes = models.ManyToManyField(
        to='ipam.Prefix', through='ZonePrefix', related_name='ot_zones', blank=True, verbose_name=_('prefixes'),
    )
    flows_out = GenericRelation(
        to='netbox_ot.DataFlow', content_type_field='source_type', object_id_field='source_id',
        related_query_name='zone_as_source',
    )
    flows_in = GenericRelation(
        to='netbox_ot.DataFlow', content_type_field='target_type', object_id_field='target_id',
        related_query_name='zone_as_target',
    )

    logged_links = ('prefixes',)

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


class Conduit(LogsLinks, PrimaryModel):
    """
    One firewall crossing between two neighbouring zones: a door between two
    places. A data flow may pass several on its way. The firewall holds the
    rules; this says where they are.
    """
    name = models.CharField(
        verbose_name=_('name'), max_length=100, unique=True, blank=True,
        help_text=_('Leave blank to use the name "Zone A ↔ Zone B".'),
    )
    zone_a = models.ForeignKey(
        to=Zone, on_delete=models.PROTECT, related_name='conduits_a', verbose_name=_('zone A'),
    )
    zone_b = models.ForeignKey(
        to=Zone, on_delete=models.PROTECT, related_name='conduits_b', verbose_name=_('zone B'),
    )
    enforced_by = models.ManyToManyField(
        to='dcim.Device', through='ConduitDevice', related_name='ot_conduits', blank=True,
        verbose_name=_('enforced by'), help_text=_('The firewalls or routers that filter the traffic.'),
    )
    unfiltered = models.BooleanField(
        verbose_name=_('no firewall'), default=False,
        help_text=_('Select if it is known that there is no firewall, for example for a modem inside a machine.'),
    )
    policy = models.CharField(
        verbose_name=_('policy'), max_length=200, blank=True,
        help_text=_('A description of the firewall rules, or a link to them. Do not enter the rules themselves.'),
    )

    logged_links = ('enforced_by',)

    class Meta:
        ordering = ('name',)
        verbose_name = _('conduit')
        verbose_name_plural = _('conduits')

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.zone_a_id and self.zone_a_id == self.zone_b_id:
            raise ValidationError({'zone_b': _('A conduit must connect two different zones.')})
        self._fill_name()

    def save(self, *args, **kwargs):
        # The REST API cleans a copy, so what clean() filled in would be lost.
        self._fill_name()
        super().save(*args, **kwargs)

    def _fill_name(self):
        if not self.name and self.zone_a_id and self.zone_b_id:
            self.name = self._free_name(f'{self.zone_a} ↔ {self.zone_b}')

    def _free_name(self, name):
        """
        `name`, or `name 2`, `name 3`... when another conduit has it (two
        firewalls between the same zones). Cut to fit the field, number included.
        """
        length = self._meta.get_field('name').max_length
        others = Conduit.objects.exclude(pk=self.pk)
        candidate, number = name[:length], 1
        while others.filter(name=candidate).exists():
            number += 1
            suffix = f' {number}'
            candidate = f'{name[:length - len(suffix)]}{suffix}'
        return candidate

    @property
    def zone_ids(self):
        return frozenset((self.zone_a_id, self.zone_b_id))

    @property
    def skips_level(self):
        """Does it join the plant floor straight to a level above the DMZ? See paths.skips_level()."""
        from .paths import skips_level

        return skips_level(self)


class ConduitDevice(models.Model):
    conduit = models.ForeignKey(to=Conduit, on_delete=models.CASCADE, related_name='device_links')
    device = _netbox_fk('dcim.Device', models.CASCADE, related_name='+')

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=('conduit', 'device'), name='netbox_ot_conduitdevice_unique'),
        )


class DataFlow(ContactsMixin, PrimaryModel):
    """
    One kind of conversation, read as "source opens a connection to target".
    Each end is an OT system, a device, a virtual machine, a prefix or a zone,
    or only a name (`source_external`, `target_external`): a vendor's cloud
    service, or a server nobody has recorded yet. A name can have a zone of
    its own (`source_zone`, `target_zone`), empty while nobody knows it.

    `path` is the conduits the flow passes, in order from the source, as a
    person confirmed them (see paths.py). The plugin suggests a path from the
    conduits that exist, but never stores one nobody confirmed. Conduit IDs
    are kept as a list, so the order is kept and a deleted conduit leaves a
    path that visibly no longer fits instead of a silently shorter one.
    """
    source_type = _netbox_fk(
        'contenttypes.ContentType', models.PROTECT, related_name='+', limit_choices_to=flow_end_q,
        blank=True, null=True,
    )
    source_id = models.PositiveBigIntegerField(blank=True, null=True)
    source = GenericForeignKey(ct_field='source_type', fk_field='source_id')
    source_external = models.CharField(
        verbose_name=_('source name'), max_length=100, blank=True,
        help_text=_('An end that is not in NetBox, for example a cloud service of a vendor.'),
    )
    source_zone = models.ForeignKey(
        to=Zone, on_delete=models.SET_NULL, related_name='+', blank=True, null=True, verbose_name=_('source zone'),
        help_text=_('The zone of a source that is entered as a name. Leave blank if the zone is not known.'),
    )
    target_type = _netbox_fk(
        'contenttypes.ContentType', models.PROTECT, related_name='+', limit_choices_to=flow_end_q,
        blank=True, null=True,
    )
    target_id = models.PositiveBigIntegerField(blank=True, null=True)
    target = GenericForeignKey(ct_field='target_type', fk_field='target_id')
    target_external = models.CharField(
        verbose_name=_('target name'), max_length=100, blank=True,
        help_text=_('An end that is not in NetBox, for example a cloud service of a vendor.'),
    )
    target_zone = models.ForeignKey(
        to=Zone, on_delete=models.SET_NULL, related_name='+', blank=True, null=True, verbose_name=_('target zone'),
        help_text=_('The zone of a target that is entered as a name. Leave blank if the zone is not known.'),
    )
    target_address = _netbox_fk(
        'ipam.IPAddress', models.SET_NULL, related_name='ot_flows', blank=True, null=True,
        verbose_name=_('target address'), help_text=_('The address that is used for the connection, for example '
                                                      'the external address of a NAT.'),
    )
    protocol = models.ForeignKey(
        to=Protocol, on_delete=models.PROTECT, related_name='data_flows', verbose_name=_('protocol'),
    )
    ports = ArrayField(
        base_field=models.PositiveIntegerField(validators=(MinValueValidator(1), MaxValueValidator(65535))),
        blank=True, default=list, verbose_name=_('ports'),
    )
    direction = models.CharField(
        verbose_name=_('data direction'), max_length=20, choices=DirectionChoices, default=DirectionChoices.TO_TARGET,
        help_text=_('The source starts the connection. Data can still be sent in both directions.'),
    )
    purpose = models.CharField(verbose_name=_('purpose'), max_length=30, choices=PurposeChoices)
    needed_for_production = models.BooleanField(
        verbose_name=_('required for production'), default=False,
        help_text=_('Production stops if this data flow does not work.'),
    )
    via_type = _netbox_fk(
        'contenttypes.ContentType', models.PROTECT, related_name='+', limit_choices_to=flow_via_q,
        blank=True, null=True,
    )
    via_id = models.PositiveBigIntegerField(blank=True, null=True)
    via = GenericForeignKey(ct_field='via_type', fk_field='via_id')
    path = ArrayField(
        base_field=models.PositiveIntegerField(), blank=True, default=list, verbose_name=_('path'),
        help_text=_('The IDs of the conduits that the data flow passes through, in order from the source.'),
    )
    path_confirmed = models.DateTimeField(verbose_name=_('path confirmed'), blank=True, null=True)
    path_confirmed_by = models.CharField(verbose_name=_('path confirmed by'), max_length=150, blank=True)
    status = models.CharField(
        verbose_name=_('status'), max_length=20, choices=FlowStatusChoices, default=FlowStatusChoices.ACTIVE,
    )
    # Remote access: filled in when the purpose is remote access.
    access_method = models.CharField(
        verbose_name=_('access method'), max_length=30, choices=AccessMethodChoices, blank=True,
    )
    access_enabled = models.CharField(
        verbose_name=_('access enabled'), max_length=20, choices=AccessEnabledChoices, blank=True,
        help_text=_('How remote access is enabled.'),
    )
    procedure = models.TextField(
        verbose_name=_('procedure'), blank=True,
        help_text=_('How to request and enable remote access. Markdown is supported.'),
    )

    # source, target and via by their own names: NetBox turns them into what the form reads.
    clone_fields = (
        'source', 'source_external', 'source_zone', 'target', 'target_external', 'target_zone', 'protocol',
        'direction', 'purpose',
        'needed_for_production', 'via', 'status', 'access_method', 'access_enabled',
    )

    class Meta:
        ordering = ('pk',)
        verbose_name = _('data flow')
        verbose_name_plural = _('data flows')
        indexes = (
            models.Index(fields=('source_type', 'source_id')),
            models.Index(fields=('target_type', 'target_id')),
            models.Index(fields=('via_type', 'via_id')),
        )

    def __str__(self):
        return f'{self.source_label} › {self.target_label} ({self.protocol})'

    def clean(self):
        super().clean()
        errors = {}
        for end in ('source', 'target'):
            has_object = getattr(self, f'{end}_type_id') is not None and getattr(self, f'{end}_id') is not None
            external = getattr(self, f'{end}_external')
            if has_object == bool(external):
                errors[f'{end}_external'] = _('Select an object or enter a name, not both.') \
                    if has_object else _('Select an object or enter a name.')
            elif has_object and getattr(self, f'{end}_zone_id'):
                errors[f'{end}_zone'] = _('Only for an end that is entered as a name. The zone of an object '
                                          'comes from its IP addresses.')
        if not errors and self.source_external and self.target_external:
            errors['target_external'] = _('At least one end must be an object in NetBox.')
        if errors:
            raise ValidationError(errors)
        if self.source_type_id and self.source_type_id == self.target_type_id and self.source_id == self.target_id:
            raise ValidationError(_('Source and target must be different.'))
        self._fill_ports()

    def save(self, *args, **kwargs):
        # The REST API cleans a copy, so what clean() filled in would be lost.
        self._fill_ports()
        super().save(*args, **kwargs)

    def _fill_ports(self):
        """No ports given: use the protocol's usual ones (OPC UA 4840, Modbus TCP 502, ...)."""
        if not self.ports and self.protocol_id and self.protocol.default_ports:
            self.ports = list(self.protocol.default_ports)

    @property
    def sentence(self):
        """The flow as one sentence: "PLC talks to MES over OPC UA 4840, for production data"."""
        ports = f' {self.ports_display}' if self.ports else ''
        return _('{source} connects to {target} using {protocol}{ports}, for {purpose}').format(
            source=self.source_label, target=self.target_label, protocol=self.protocol, ports=ports,
            purpose=self.get_purpose_display().lower(),
        )

    @property
    def source_label(self):
        return str(self.source) if self.source_type_id else self.source_external or '?'

    @property
    def target_label(self):
        return str(self.target) if self.target_type_id else self.target_external or '?'

    def confirm_path(self, conduits, user):
        """Store `conduits` as the path a person (`user`) confirmed. An empty list clears it."""
        self.path = [conduit.pk for conduit in conduits]
        self.path_confirmed = timezone.now() if self.path else None
        self.path_confirmed_by = (user.get_username() if user else '') if self.path else ''

    @property
    def is_modem(self):
        """Remote access that goes around the plant's firewalls."""
        return self.is_remote_access and self.access_method == AccessMethodChoices.CELLULAR_MODEM

    @property
    def is_remote_access(self):
        return self.purpose == PurposeChoices.REMOTE_ACCESS

    def get_status_color(self):
        return FlowStatusChoices.colors.get(self.status)

    def get_access_enabled_color(self):
        return AccessEnabledChoices.colors.get(self.access_enabled)

    @property
    def ports_display(self):
        return ', '.join(str(port) for port in self.ports)


def with_ends(flows):
    """Data flows with what every page shows of them (ends, roles, protocol, zones), in a fixed number of queries."""
    related = {'device': ('role', 'site'), 'virtualmachine': ('role', 'site'), 'otsystem': ('kind', 'site')}
    ends = {
        model: apps.get_model(app_label, model).objects.select_related(*related.get(model, ()))
        for app_label, model in FLOW_END_TYPES
    }
    vias = [ends[model] for _app_label, model in FLOW_VIA_TYPES]
    return flows.select_related('target_address', 'protocol', 'source_zone', 'target_zone').prefetch_related(
        GenericPrefetch('source', list(ends.values())), GenericPrefetch('target', list(ends.values())),
        GenericPrefetch('via', vias),
    )


def with_flow_count(conduits):
    """Conduits annotated with `flow_count`: the data flows, not retired, whose path passes each."""
    from .choices import FlowStatusChoices

    passing = DataFlow.objects.filter(path__contains=[models.OuterRef('pk')]).exclude(
        status=FlowStatusChoices.RETIRED,
    ).order_by().values(one=models.Value(1)).annotate(count=models.Count('pk')).values('count')
    return conduits.annotate(flow_count=Coalesce(models.Subquery(passing), 0))
