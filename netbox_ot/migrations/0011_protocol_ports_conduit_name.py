"""
Protocols get default ports, filled in on data flows that give none. The
starting protocols get their usual ports, unless someone already changed
them. A conduit's name may be left empty; it is then "Zone A ↔ Zone B".
"""

import django.contrib.postgres.fields
import django.core.validators
from django.db import migrations, models


# The usual ports of the protocols migration 0006 starts with, by slug.
DEFAULT_PORTS = {
    'opc_ua': [4840],
    'modbus_tcp': [502],
    's7': [102],
    'ethernet_ip': [44818],
    'mqtt': [1883],
    'smb': [445],
    'ftp': [21],
    'https': [443],
    'rdp': [3389],
    'vnc': [5900],
    'ssh': [22],
    'ntp': [123],
    'ipsec': [500, 4500],
    'openvpn': [1194],
}


def add_default_ports(apps, schema_editor):
    protocols = apps.get_model('netbox_ot', 'Protocol').objects.using(schema_editor.connection.alias)
    for slug, ports in DEFAULT_PORTS.items():
        protocols.filter(slug=slug, default_ports=[]).update(default_ports=ports)


class Migration(migrations.Migration):

    dependencies = [
        ("netbox_ot", "0010_outside_level_documented"),
    ]

    operations = [
        migrations.AddField(
            model_name="protocol",
            name="default_ports",
            field=django.contrib.postgres.fields.ArrayField(
                base_field=models.PositiveIntegerField(
                    validators=[
                        django.core.validators.MinValueValidator(1),
                        django.core.validators.MaxValueValidator(65535),
                    ]
                ),
                blank=True,
                default=list,
            ),
        ),
        migrations.AlterField(
            model_name="conduit",
            name="name",
            field=models.CharField(blank=True, max_length=100, unique=True),
        ),
        migrations.RunPython(add_default_ports, migrations.RunPython.noop),
    ]
