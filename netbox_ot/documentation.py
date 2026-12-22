"""
The "What is documented" card on an OT system: a checklist that fills
itself from what is recorded, with a link to the form that closes each open
line. It replaces a hand-set "knowledge" field, which went stale the moment
someone added a device and forgot to change it.
"""
from dataclasses import dataclass

from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _

from . import findings


@dataclass
class Item:
    label: str
    done: bool
    #: What was found, such as "3 devices".
    detail: str = ''
    #: Where to close it, when open.
    url: str = ''
    action: str = ''
    #: False for lines that may rightly stay empty (not every machine has remote access).
    required: bool = True


def _recorded(objects):
    return _('{count} recorded').format(count=len(objects))


def checklist(system, members, zones, routes, remote_accesses, access):
    """
    Items for one system. `routes` holds the paths.Route of each of its data
    flows (not retired), `remote_accesses` its remote access flows.

    A line is ticked by what is recorded, so it means the same to everyone;
    names and counts cover only what the user may view (`access`). A user
    who may view no data flows at all gets no lines about them.
    """
    edit = reverse('plugins:netbox_ot:otsystem_edit', kwargs={'pk': system.pk})
    back = {'return_url': system.get_absolute_url()}
    system_type = ContentType.objects.get_for_model(system)
    add_flow = f"{reverse('plugins:netbox_ot:dataflow_add')}?" + urlencode(
        {'source_content_type': system_type.pk, 'source_object_id': system.pk, **back},
    )
    add_access = f"{reverse('plugins:netbox_ot:dataflow_add_remote_access')}?" + urlencode(
        {'target_content_type': system_type.pk, 'target_object_id': system.pk, **back},
    )
    add_owner = f"{reverse('tenancy:contactassignment_add')}?" + urlencode(
        {'object_type': system_type.pk, 'object_id': system.pk, **back},
    )
    has_owner = not findings.systems_without_owner(type(system).objects.filter(pk=system.pk)).exists()
    paths_done = bool(routes) and all(route.ok for route in routes.values())
    flows = access.visible(routes)
    open_paths = sum(1 for flow in flows if not routes[flow].ok)
    items = [
        Item(_('Devices and VMs'), bool(members), _recorded(access.visible(members)),
             f'{edit}?{urlencode(back)}', _('Add')),
        Item(_('System owner'), has_owner, url=add_owner, action=_('Add contact')),
        Item(_('Zones'), bool(zones), ', '.join(str(zone) for zone in access.visible(zones)),
             reverse('plugins:netbox_ot:otsystem_members', kwargs={'pk': system.pk}), _('Check IP addresses')),
    ]
    if access.user.has_perm('netbox_ot.view_dataflow'):
        items += [
            Item(_('Data flows'), bool(routes), _recorded(flows), add_flow, _('Add')),
            Item(_('Paths confirmed'), paths_done, _('{count} open').format(count=open_paths) if open_paths else '',
                 reverse('plugins:netbox_ot:otsystem_flows', kwargs={'pk': system.pk}), _('Review')),
            Item(_('Remote access'), bool(remote_accesses),
                 _recorded(access.visible(remote_accesses)) if remote_accesses else _('None recorded'),
                 add_access, _('Add'), required=False),
        ]
    return items + [
        Item(
            _('Operating notes'), bool(system.operating_notes), url=f'{edit}?{urlencode(back)}', action=_('Add notes'),
        ),
        Item(_('Recovery notes'), bool(system.recovery_notes), url=f'{edit}?{urlencode(back)}', action=_('Add notes')),
    ]
