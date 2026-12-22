"""
Room for every kind of OT setup:

- a device or virtual machine can belong to several systems;
- a protocol says how it travels: network, serial or fieldbus, or by hand;
- a data flow end given by name can have a zone;
- a conduit can be known to have no firewall.
"""
import django.db.models.deletion
from django.db import migrations, models


def one_system_each(apps, schema_editor):
    """Going back: a device or VM in several systems stays in the first."""
    db = schema_editor.connection.alias
    for model, field in (('SystemDevice', 'device_id'), ('SystemVirtualMachine', 'virtual_machine_id')):
        seen = set()
        for row in apps.get_model('netbox_ot', model).objects.using(db).order_by('pk'):
            if getattr(row, field) in seen:
                row.delete()
            seen.add(getattr(row, field))


def set_null_zone():
    return models.ForeignKey(
        blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='netbox_ot.zone',
    )


class Migration(migrations.Migration):

    dependencies = [
        ('netbox_ot', '0012_name_nameless_conduits'),
    ]

    operations = [
        migrations.RemoveConstraint(model_name='systemdevice', name='netbox_ot_systemdevice_unique_device'),
        migrations.RemoveConstraint(model_name='systemvirtualmachine', name='netbox_ot_systemvm_unique_vm'),
        # Undone before the old constraints come back.
        migrations.RunPython(migrations.RunPython.noop, one_system_each),
        migrations.AddConstraint(
            model_name='systemdevice',
            constraint=models.UniqueConstraint(fields=('system', 'device'), name='netbox_ot_systemdevice_unique'),
        ),
        migrations.AddConstraint(
            model_name='systemvirtualmachine',
            constraint=models.UniqueConstraint(
                fields=('system', 'virtual_machine'), name='netbox_ot_systemvm_unique',
            ),
        ),
        migrations.AddField(
            model_name='protocol', name='carried_by', field=models.CharField(default='network', max_length=10),
        ),
        migrations.AddField(
            model_name='conduit', name='unfiltered', field=models.BooleanField(default=False),
        ),
        migrations.AddField(model_name='dataflow', name='source_zone', field=set_null_zone()),
        migrations.AddField(model_name='dataflow', name='target_zone', field=set_null_zone()),
    ]
