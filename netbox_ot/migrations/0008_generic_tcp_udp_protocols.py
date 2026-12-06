from django.db import migrations
from django.db.models import Q

# Catch-all entries for applications that speak their own protocol over plain
# TCP or UDP. The data flow's ports say which connection it is.
PROTOCOLS = (
    ('tcp', 'TCP (other)', ('TCP', 'Other TCP')),
    ('udp', 'UDP (other)', ('UDP', 'Other UDP')),
)


def add(apps, schema_editor):
    """Add the entries, unless an entry for plain TCP or UDP already exists."""
    entries = apps.get_model('netbox_ot', 'Protocol').objects.using(schema_editor.connection.alias)
    for slug, name, other_names in PROTOCOLS:
        same = Q(slug__in=(slug, f'{slug}-other', f'{slug}_other'))
        for existing_name in (name, *other_names):
            same |= Q(name__iexact=existing_name)
        if not entries.filter(same).exists():
            entries.create(name=name, slug=slug)


class Migration(migrations.Migration):

    dependencies = [
        ('netbox_ot', '0007_systemkind_protocol_fields'),
    ]

    operations = [
        migrations.RunPython(add, migrations.RunPython.noop),
    ]
