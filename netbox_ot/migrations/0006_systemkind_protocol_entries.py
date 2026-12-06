from django.db import migrations
from django.utils.text import slugify

# The lists the plugin starts with. They are ordinary entries afterwards:
# rename, add or delete them under OT > Setup.
KINDS = (
    ('production_machine', 'Production machine'),
    ('material_handling', 'Material handling'),
    ('control_system', 'Control system'),
    ('server', 'Server or application'),
    ('other', 'Other'),
)
PROTOCOLS = (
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
    ('other', 'Other'),
)


def fill(apps, schema_editor):
    """
    Make the starting entries, then point every system and data flow at the
    entry for the value it had. A value from an earlier FIELD_CHOICES setting
    that isn't in the starting list gets an entry of its own, so nothing is
    lost.
    """
    db = schema_editor.connection.alias
    for list_model, record_model, old, new, defaults in (
        ('SystemKind', 'OTSystem', 'kind', 'kind_new', KINDS),
        ('Protocol', 'DataFlow', 'protocol', 'protocol_new', PROTOCOLS),
    ):
        entries = apps.get_model('netbox_ot', list_model).objects.using(db)
        records = apps.get_model('netbox_ot', record_model).objects.using(db)
        names = dict(defaults)
        values = set(records.exclude(**{old: ''}).values_list(old, flat=True).distinct())
        for value in [value for value, _name in defaults] + sorted(values - set(names)):
            name = names.get(value, value.replace('_', ' ').capitalize())
            entry = entries.filter(slug=slugify(value)).first() or entries.filter(name=name).first()
            if entry is None:
                entry = entries.create(name=name, slug=slugify(value))
            records.filter(**{old: value}).update(**{new: entry})


class Migration(migrations.Migration):

    dependencies = [
        ('netbox_ot', '0005_systemkind_protocol'),
    ]

    operations = [
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
