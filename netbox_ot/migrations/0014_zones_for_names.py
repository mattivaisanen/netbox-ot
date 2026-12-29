"""
Data flow ends given by name were always outside the plant until now, so they
get the zone at the Outside level. Protocols that don't use the network join
the starting list.
"""
from django.db import migrations
from django.db.models import Q


def zones_for_names(apps, schema_editor):
    db = schema_editor.connection.alias
    conduits = apps.get_model('netbox_ot', 'Conduit').objects.using(db)
    flows = apps.get_model('netbox_ot', 'DataFlow').objects.using(db)
    outside = list(apps.get_model('netbox_ot', 'Zone').objects.using(db).filter(level='outside').order_by('name'))
    if not outside:
        return
    joined = {zone_id for pair in conduits.values_list('zone_a_id', 'zone_b_id') for zone_id in pair}
    for flow in flows.exclude(source_external='', target_external=''):
        on_path = {
            zone_id for pair in conduits.filter(pk__in=flow.path).values_list('zone_a_id', 'zone_b_id')
            for zone_id in pair
        }
        # With several, the one its path reaches, else one that has a conduit.
        zone = min(outside, key=lambda item: (item.pk not in on_path, item.pk not in joined))
        end = 'source' if flow.source_external else 'target'
        flows.filter(pk=flow.pk).update(**{f'{end}_zone': zone})


PROTOCOLS = (
    ('usb-stick', 'USB stick', 'hand'),
    ('serial', 'Serial', 'serial'),
    ('fieldbus', 'Fieldbus', 'serial'),
)


def add_protocols(apps, schema_editor):
    entries = apps.get_model('netbox_ot', 'Protocol').objects.using(schema_editor.connection.alias)
    for slug, name, carried_by in PROTOCOLS:
        if not entries.filter(Q(slug=slug) | Q(name__iexact=name)).exists():
            entries.create(slug=slug, name=name, carried_by=carried_by)


class Migration(migrations.Migration):

    dependencies = [
        ('netbox_ot', '0013_anything_can_be_documented'),
    ]

    operations = [
        migrations.RunPython(zones_for_names, migrations.RunPython.noop),
        migrations.RunPython(add_protocols, migrations.RunPython.noop),
    ]
