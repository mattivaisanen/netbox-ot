import django.db.models.deletion
from django.db import migrations, models

import netbox_ot.models


class Migration(migrations.Migration):

    dependencies = [
        ('contenttypes', '0002_remove_content_type_name'),
        ('netbox_ot', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='dataflow',
            name='access_enabled',
            field=models.CharField(blank=True, max_length=20),
        ),
        migrations.AddField(
            model_name='dataflow',
            name='access_method',
            field=models.CharField(blank=True, max_length=30),
        ),
        migrations.AddField(
            model_name='dataflow',
            name='procedure',
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name='dataflow',
            name='source_external',
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name='dataflow',
            name='target_external',
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name='zone',
            name='outside',
            field=models.BooleanField(default=False),
        ),
        migrations.AlterField(
            model_name='dataflow',
            name='source_id',
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='dataflow',
            name='source_type',
            field=models.ForeignKey(blank=True, db_constraint=False, limit_choices_to=netbox_ot.models.flow_end_q, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='contenttypes.contenttype'),
        ),
        migrations.AlterField(
            model_name='dataflow',
            name='target_id',
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='dataflow',
            name='target_type',
            field=models.ForeignKey(blank=True, db_constraint=False, limit_choices_to=netbox_ot.models.flow_end_q, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='contenttypes.contenttype'),
        ),
    ]
