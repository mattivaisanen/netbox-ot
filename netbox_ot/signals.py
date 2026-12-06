"""
Signal receivers, connected from ready():

- after migrate, make the plugin's contact roles (settings.CONTACT_ROLES);
- when a device, VM or prefix is deleted, delete the data flows that start or
  end at it (a flow without an end means nothing). Flows at OT systems and
  zones go through GenericRelation, which Django deletes by itself. Flows
  that only passed through a deleted device or VM (their via) lose the via;
- tell netbox_ot.public.links_changed listeners when flows or memberships
  change.
"""
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.db.models.signals import m2m_changed, post_delete, post_migrate, post_save, pre_delete

from dcim.models import Device
from ipam.models import Prefix
from virtualization.models import VirtualMachine

from . import public, settings
from .models import DataFlow, OTSystem


def create_contact_roles(sender, **kwargs):
    if not settings.get('create_contact_roles'):
        return
    from tenancy.models import ContactRole

    for slug, name in settings.CONTACT_ROLES:
        if not ContactRole.objects.filter(Q(slug=slug) | Q(name=name)).exists():
            ContactRole.objects.create(slug=slug, name=name)


def delete_flows_at(sender, instance, **kwargs):
    content_type = ContentType.objects.get_for_model(instance)
    flows = DataFlow.objects.filter(
        Q(source_type=content_type, source_id=instance.pk) | Q(target_type=content_type, target_id=instance.pk)
    )
    # One by one, so each change is in the change log.
    for flow in flows:
        flow.delete()
    for flow in DataFlow.objects.filter(via_type=content_type, via_id=instance.pk):
        flow.snapshot()
        flow.via_type, flow.via_id = None, None
        flow.save()


def announce(sender, **kwargs):
    public.links_changed.send(sender=sender)


def announce_membership(sender, action, **kwargs):
    if action in ('post_add', 'post_remove', 'post_clear'):
        public.links_changed.send(sender=OTSystem)


def connect(app_config):
    post_migrate.connect(create_contact_roles, sender=app_config, dispatch_uid='netbox_ot_contact_roles')
    for model in (Device, VirtualMachine, Prefix):
        pre_delete.connect(delete_flows_at, sender=model, dispatch_uid=f'netbox_ot_flows_{model._meta.label_lower}')
    post_save.connect(announce, sender=DataFlow, dispatch_uid='netbox_ot_flow_saved')
    post_delete.connect(announce, sender=DataFlow, dispatch_uid='netbox_ot_flow_deleted')
    for through in (OTSystem.devices.through, OTSystem.virtual_machines.through):
        m2m_changed.connect(announce_membership, sender=through, dispatch_uid=f'netbox_ot_members_{through.__name__}')
