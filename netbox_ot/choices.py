"""
Choice lists. The ones with a `key` can be changed per installation with
NetBox's FIELD_CHOICES setting (see docs/configuration.md), so every plant
can use its own words. Colours are NetBox's own colour names, so badges
follow the active theme.
"""
from django.utils.translation import gettext_lazy as _

from utilities.choices import ChoiceSet


class SystemKindChoices(ChoiceSet):
    key = 'OTSystem.kind'

    PRODUCTION_MACHINE = 'production_machine'
    MATERIAL_HANDLING = 'material_handling'
    CONTROL_SYSTEM = 'control_system'
    SERVER = 'server'
    OTHER = 'other'

    CHOICES = [
        (PRODUCTION_MACHINE, _('Production machine')),
        (MATERIAL_HANDLING, _('Material handling')),
        (CONTROL_SYSTEM, _('Control system')),
        (SERVER, _('Server or application')),
        (OTHER, _('Other')),
    ]


class SystemStatusChoices(ChoiceSet):
    key = 'OTSystem.status'

    PLANNED = 'planned'
    PRODUCTION = 'production'
    STANDBY = 'standby'
    RETIRING = 'retiring'
    RETIRED = 'retired'

    CHOICES = [
        (PLANNED, _('Planned'), 'cyan'),
        (PRODUCTION, _('In production'), 'green'),
        (STANDBY, _('Standby'), 'blue'),
        (RETIRING, _('Being retired'), 'orange'),
        (RETIRED, _('Retired'), 'gray'),
    ]


class CriticalityChoices(ChoiceSet):
    """The same words as netbox-relationships uses."""
    LOW = 'low'
    MEDIUM = 'medium'
    HIGH = 'high'
    CRITICAL = 'critical'

    CHOICES = (
        (LOW, _('Low'), 'gray'),
        (MEDIUM, _('Medium'), 'blue'),
        (HIGH, _('High'), 'orange'),
        (CRITICAL, _('Critical'), 'red'),
    )


class KnowledgeChoices(ChoiceSet):
    """How much of a system is documented. Set by hand."""
    NAME_ONLY = 'name_only'
    PARTIAL = 'partial'
    DOCUMENTED = 'documented'

    CHOICES = (
        (NAME_ONLY, _('Name only'), 'red'),
        (PARTIAL, _('Partial'), 'orange'),
        (DOCUMENTED, _('Documented'), 'green'),
    )


class VendorSupportChoices(ChoiceSet):
    SUPPORTED = 'supported'
    ENDED = 'ended'
    UNKNOWN = 'unknown'

    CHOICES = (
        (SUPPORTED, _('Supported'), 'green'),
        (ENDED, _('Ended'), 'red'),
        (UNKNOWN, _('Unknown'), 'gray'),
    )


class ZoneLevelChoices(ChoiceSet):
    """
    Purdue levels, top down. The zone map draws zones in this order, so a
    replacement list in FIELD_CHOICES should keep the top level first.
    """
    key = 'Zone.level'

    CHOICES = [
        ('5', _('Level 5')),
        ('4', _('Level 4')),
        ('dmz', _('DMZ')),
        ('3', _('Level 3')),
        ('2', _('Level 2')),
        ('1', _('Level 1')),
        ('0', _('Level 0')),
    ]


class ProtocolChoices(ChoiceSet):
    key = 'DataFlow.protocol'

    CHOICES = [
        ('opc_ua', 'OPC UA'),
        ('modbus_tcp', 'Modbus TCP'),
        ('s7', 'S7'),
        ('ethernet_ip', 'EtherNet/IP'),
        ('mqtt', 'MQTT'),
        ('smb', 'SMB'),
        ('ftp', 'FTP'),
        ('https', 'HTTPS'),
        ('rdp', 'RDP'),
        ('vnc', 'VNC'),
        ('ssh', 'SSH'),
        ('ntp', 'NTP'),
        ('ipsec', 'IPsec'),
        ('openvpn', 'OpenVPN'),
        ('other', _('Other')),
    ]


class DirectionChoices(ChoiceSet):
    """Which way the data moves, separate from which end opens the connection."""
    TO_TARGET = 'to_target'
    FROM_TARGET = 'from_target'
    BOTH = 'both'

    CHOICES = (
        (TO_TARGET, _('To target')),
        (FROM_TARGET, _('From target')),
        (BOTH, _('Both')),
    )


class PurposeChoices(ChoiceSet):
    key = 'DataFlow.purpose'

    #: Flows with this purpose are listed as remote access. Keep it in a replacement list.
    REMOTE_ACCESS = 'remote_access'

    CHOICES = [
        ('production_data', _('Production data')),
        ('file_transfer', _('File transfer')),
        ('remote_access', _('Remote access')),
        ('monitoring', _('Monitoring')),
        ('engineering', _('Engineering')),
        ('time_sync', _('Time sync')),
        ('updates', _('Updates')),
        ('backup', _('Backup')),
        ('other', _('Other')),
    ]


class FlowStatusChoices(ChoiceSet):
    PLANNED = 'planned'
    ACTIVE = 'active'
    RETIRED = 'retired'

    CHOICES = (
        (PLANNED, _('Planned'), 'cyan'),
        (ACTIVE, _('Active'), 'green'),
        (RETIRED, _('Retired'), 'gray'),
    )


class AccessMethodChoices(ChoiceSet):
    key = 'DataFlow.access_method'

    CHOICES = [
        ('vendor_vpn_router', _('Vendor VPN router')),
        ('vendor_cloud', _('Vendor cloud portal')),
        ('jump_host', _('Jump host')),
        ('site_to_site', _('Site-to-site VPN')),
        ('cellular_modem', _('Cellular modem')),
        ('other', _('Other')),
    ]


class AccessEnabledChoices(ChoiceSet):
    ALWAYS = 'always'
    ON_REQUEST = 'on_request'
    KEY_SWITCH = 'key_switch'
    DISABLED = 'disabled'

    CHOICES = (
        (ALWAYS, _('Always on'), 'red'),
        (ON_REQUEST, _('On request'), 'orange'),
        (KEY_SWITCH, _('Key switch'), 'blue'),
        (DISABLED, _('Disabled'), 'gray'),
    )
