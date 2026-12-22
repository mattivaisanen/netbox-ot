"""Conduits made through the REST API without a name were saved with an empty one; name them after their zones."""
from django.db import migrations


def name_conduits(apps, schema_editor):
    conduits = apps.get_model('netbox_ot', 'Conduit').objects.using(schema_editor.connection.alias)
    # Names are unique, so at most one conduit has none.
    for conduit in conduits.filter(name='').select_related('zone_a', 'zone_b'):
        name, number, suffix = f'{conduit.zone_a.name} ↔ {conduit.zone_b.name}', 1, ''
        while conduits.filter(name=f'{name[:100 - len(suffix)]}{suffix}').exists():
            number += 1
            suffix = f' {number}'
        conduit.name = f'{name[:100 - len(suffix)]}{suffix}'
        conduit.save()


class Migration(migrations.Migration):

    dependencies = [
        ('netbox_ot', '0011_protocol_ports_conduit_name'),
    ]

    operations = [
        migrations.RunPython(name_conduits, migrations.RunPython.noop),
    ]
