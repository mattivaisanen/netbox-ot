import django.db.models.deletion
from django.db import migrations, models


def delete_flows(apps, schema_editor):
    """
    Undoing this migration brings back the old, required protocol column,
    which can't be filled for existing data flows. Going back this far only
    happens on uninstall, so delete them.
    """
    apps.get_model('netbox_ot', 'DataFlow').objects.using(schema_editor.connection.alias).all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('netbox_ot', '0006_systemkind_protocol_entries'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='otsystem',
            name='kind',
        ),
        migrations.RemoveField(
            model_name='dataflow',
            name='protocol',
        ),
        migrations.RenameField(
            model_name='otsystem',
            old_name='kind_new',
            new_name='kind',
        ),
        migrations.RenameField(
            model_name='dataflow',
            old_name='protocol_new',
            new_name='protocol',
        ),
        migrations.AlterField(
            model_name='otsystem',
            name='kind',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='systems', to='netbox_ot.systemkind'),
        ),
        migrations.AlterField(
            model_name='dataflow',
            name='protocol',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='data_flows', to='netbox_ot.protocol'),
        ),
        # Last here, so first when undone.
        migrations.RunPython(migrations.RunPython.noop, delete_flows),
    ]
