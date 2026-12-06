"""
A data flow's single conduit becomes a path: the conduits it passes, in
order. An existing conduit becomes a one-step path, confirmed, because a
person chose it. If it doesn't join the flow's zones, the flow page says the
path no longer fits, just as the old conduit showed as wrong.
"""

import django.contrib.postgres.fields
import django.db.models.deletion
import netbox_ot.models
from django.db import migrations, models


def conduit_to_path(apps, schema_editor):
    flows = apps.get_model('netbox_ot', 'DataFlow').objects.using(schema_editor.connection.alias)
    for flow in flows.exclude(conduit=None).only('pk', 'conduit_id', 'last_updated'):
        flows.filter(pk=flow.pk).update(
            path=[flow.conduit_id], path_confirmed=flow.last_updated, path_confirmed_by='',
        )


def path_to_conduit(apps, schema_editor):
    flows = apps.get_model('netbox_ot', 'DataFlow').objects.using(schema_editor.connection.alias)
    for flow in flows.exclude(path=[]).only('pk', 'path'):
        flows.filter(pk=flow.pk).update(conduit_id=flow.path[0])


class Migration(migrations.Migration):

    dependencies = [
        ("contenttypes", "0002_remove_content_type_name"),
        ("extras", "0144_customfield_status"),
        ("ipam", "0097_merge_ipaddress_host_index_and_multi_protocol_services"),
        ("netbox_ot", "0008_generic_tcp_udp_protocols"),
        ("users", "0016_default_ordering_indexes"),
    ]

    operations = [
        migrations.AddField(
            model_name="dataflow",
            name="path",
            field=django.contrib.postgres.fields.ArrayField(
                base_field=models.PositiveIntegerField(), blank=True, default=list
            ),
        ),
        migrations.AddField(
            model_name="dataflow",
            name="path_confirmed",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="dataflow",
            name="path_confirmed_by",
            field=models.CharField(blank=True, max_length=150),
        ),
        migrations.AddField(
            model_name="dataflow",
            name="via_id",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="dataflow",
            name="via_type",
            field=models.ForeignKey(
                blank=True,
                db_constraint=False,
                limit_choices_to=netbox_ot.models.flow_via_q,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="contenttypes.contenttype",
            ),
        ),
        migrations.AddIndex(
            model_name="dataflow",
            index=models.Index(
                fields=["via_type", "via_id"], name="netbox_ot_d_via_typ_cbf959_idx"
            ),
        ),
        migrations.RunPython(conduit_to_path, path_to_conduit),
        migrations.RemoveField(
            model_name="dataflow",
            name="conduit",
        ),
    ]
