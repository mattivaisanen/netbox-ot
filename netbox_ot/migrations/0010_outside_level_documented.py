"""
Zones marked "outside the plant" get the new Outside level instead, and the
hand-set knowledge field of OT systems goes: the system page now shows what
is documented from what is recorded.
"""

from django.db import migrations


def outside_to_level(apps, schema_editor):
    zones = apps.get_model('netbox_ot', 'Zone').objects.using(schema_editor.connection.alias)
    zones.filter(outside=True).update(level='outside')


def level_to_outside(apps, schema_editor):
    zones = apps.get_model('netbox_ot', 'Zone').objects.using(schema_editor.connection.alias)
    zones.filter(level='outside').update(outside=True, level='')


class Migration(migrations.Migration):

    dependencies = [
        ("netbox_ot", "0009_dataflow_path"),
    ]

    operations = [
        migrations.RunPython(outside_to_level, level_to_outside),
        migrations.RemoveField(
            model_name="otsystem",
            name="knowledge",
        ),
        migrations.RemoveField(
            model_name="zone",
            name="outside",
        ),
    ]
