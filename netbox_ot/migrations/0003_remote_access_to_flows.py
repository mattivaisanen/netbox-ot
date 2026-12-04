from django.db import migrations

OLD_MODELS = ('remoteaccess', 'remoteaccesshop')


def move_remote_access(apps, schema_editor):
    """
    Remote access is now a data flow with the remote access purpose. Each old
    remote access record moves onto the first data flow of its path (or a new
    flow from outside the plant to its system when it had no path): method,
    how it is enabled, procedure and contacts go with it.
    """
    db = schema_editor.connection.alias
    RemoteAccess = apps.get_model('netbox_ot', 'RemoteAccess')
    if not RemoteAccess.objects.using(db).exists():
        return
    ContentType = apps.get_model('contenttypes', 'ContentType')
    DataFlow = apps.get_model('netbox_ot', 'DataFlow')
    Hop = apps.get_model('netbox_ot', 'RemoteAccessHop')
    ContactAssignment = apps.get_model('tenancy', 'ContactAssignment')

    def content_type(app_label, model):
        return ContentType.objects.using(db).get_or_create(app_label=app_label, model=model)[0]

    flow_type = content_type('netbox_ot', 'dataflow')
    access_type = ContentType.objects.using(db).filter(app_label='netbox_ot', model='remoteaccess').first()

    for access in RemoteAccess.objects.using(db).all():
        hop = Hop.objects.using(db).filter(remote_access=access).order_by('position').first()
        if hop is not None:
            flow = DataFlow.objects.using(db).get(pk=hop.data_flow_id)
        else:
            flow = DataFlow(source_external=access.name[:100], protocol='other', status='active')
            system = access.systems.first()
            if system is not None:
                flow.target_type, flow.target_id = content_type('netbox_ot', 'otsystem'), system.pk
            elif access.entry_point_id:
                flow.target_type, flow.target_id = content_type('dcim', 'device'), access.entry_point_id
            else:
                flow.target_external = access.name[:100]
        flow.purpose = 'remote_access'
        flow.access_method = access.method
        flow.access_enabled = access.enabled
        if access.procedure:
            flow.procedure = f'{flow.procedure}\n\n{access.procedure}' if flow.procedure else access.procedure
        if not flow.description:
            flow.description = access.name[:200]
        flow.save()
        if access_type is not None:
            ContactAssignment.objects.using(db).filter(object_type=access_type, object_id=access.pk).update(
                object_type=flow_type, object_id=flow.pk,
            )


def remove_old_history(apps, schema_editor):
    """
    NetBox keeps change log entries, bookmarks, notifications and
    subscriptions about the old remote access objects. Those reference the
    object types with PROTECT, so NetBox's remove_stale_contenttypes would
    fail while they exist. The objects are gone, so remove them too.
    """
    db = schema_editor.connection.alias
    ContentType = apps.get_model('contenttypes', 'ContentType')
    stale = list(
        ContentType.objects.using(db).filter(app_label='netbox_ot', model__in=OLD_MODELS).values_list('pk', flat=True)
    )
    if not stale:
        return
    ObjectChange = apps.get_model('core', 'ObjectChange')
    ObjectChange.objects.using(db).filter(changed_object_type_id__in=stale).delete()
    ObjectChange.objects.using(db).filter(related_object_type_id__in=stale).update(related_object_type=None)
    for model_name in ('Bookmark', 'Notification', 'Subscription'):
        apps.get_model('extras', model_name).objects.using(db).filter(object_type_id__in=stale).delete()
    apps.get_model('extras', 'CustomField').objects.using(db).filter(related_object_type_id__in=stale).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('netbox_ot', '0002_dataflow_outside_ends'),
        ('core', '0011_move_objectchange'),
        ('extras', '0144_customfield_status'),
        ('tenancy', '0026_consolidate_unique_constraints'),
    ]

    operations = [
        migrations.RunPython(move_remote_access, migrations.RunPython.noop),
        migrations.RunPython(remove_old_history, migrations.RunPython.noop),
    ]
