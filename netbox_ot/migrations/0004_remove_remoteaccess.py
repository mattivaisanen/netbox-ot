from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('netbox_ot', '0003_remote_access_to_flows'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='remoteaccess',
            name='entry_point',
        ),
        migrations.RemoveField(
            model_name='remoteaccess',
            name='owner',
        ),
        migrations.RemoveField(
            model_name='remoteaccess',
            name='path',
        ),
        migrations.RemoveField(
            model_name='remoteaccess',
            name='systems',
        ),
        migrations.RemoveField(
            model_name='remoteaccess',
            name='tags',
        ),
        migrations.RemoveConstraint(
            model_name='remoteaccesshop',
            name='netbox_ot_remoteaccesshop_unique',
        ),
        migrations.RemoveField(
            model_name='remoteaccesshop',
            name='data_flow',
        ),
        migrations.RemoveField(
            model_name='remoteaccesshop',
            name='remote_access',
        ),
        migrations.DeleteModel(
            name='RemoteAccess',
        ),
        migrations.DeleteModel(
            name='RemoteAccessHop',
        ),
    ]
