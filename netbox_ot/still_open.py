"""
"Missing Information" on a system's page: what nobody has written down yet, or what
needs a change, each with the button that solves it. What is done is not on
it, so an empty list means the system is documented.
"""
from dataclasses import dataclass

from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from . import settings
from .choices import VendorSupportChoices


@dataclass
class Item:
    text: str
    action: str
    url: str
    #: Something about the network or the system to change, not just to write down.
    is_problem: bool = False


def items(system, plan, members, access):
    """
    The open Items of one system, problems first. `plan` holds the paths of
    its data flows. A user who may not see data flows gets no items about them.
    """
    def step(name):
        return reverse(f'plugins:netbox_ot:otsystem_{name}', kwargs={'pk': system.pk})

    open_items = []

    def add(text, action, url, is_problem=False):
        open_items.append(Item(text, action, url, is_problem))

    if system.vendor_support == VendorSupportChoices.ENDED:
        add(_('Vendor support has ended'), _('Edit'), step('edit'), True)
    if not members:
        add(_('No devices are recorded'), _('Add Devices'), step('devices'))
    if access.user.has_perm('netbox_ot.view_dataflow'):
        _add_flow_items(add, step, plan, access)

    roles = set(system.contacts.values_list('role__slug', flat=True))
    if settings.get('owner_role') not in roles:
        add(_('No system owner is recorded'), _('Add Owner'), step('people'))
    # Only for systems somebody from outside looks after.
    needs_vendor = system.vendor_id or any(flow.is_remote_access for flow in plan.flows)
    if needs_vendor and 'vendor-support' not in roles:
        add(_('No contact for vendor support is recorded'), _('Add Contact'), step('people'))
    if not system.operating_notes:
        add(_('No operating notes are recorded'), _('Add Notes'), step('people'))
    if not system.recovery_notes:
        add(_('No recovery notes are recorded'), _('Add Notes'), step('people'))
    return sorted(open_items, key=lambda item: not item.is_problem)


def _add_flow_items(add, step, plan, access):
    """Items about connections, one for each kind of problem rather than one per connection."""
    if not plan.flows:
        add(_('No connections are recorded'), _('Add Connections'), step('connections'))
        return
    for flow in access.visible(plan.paths):
        if plan.passed_dmz(flow):
            add(_('{source} to {target} passes through the DMZ without stopping there').format(
                source=flow.source_label, target=flow.target_label,
            ), _('Add Jump Host'), step('check'), True)
    for crossing in plan.crossings.values():
        conduit = crossing.conduit
        if conduit.pk and conduit.skips_level and access.visible([conduit]):
            add(_('{conduit} skips a level').format(conduit=conduit), _('Show'), conduit.get_absolute_url(), True)

    without_zone = [
        flow for flow, route in plan.routes.items() if route.on_network and not route.ends_known
    ]
    if count := len(access.visible(without_zone)):
        add(ngettext(
            '{count} connection has an end without a zone', '{count} connections have an end without a zone', count,
        ).format(count=count), _('Set Zones'), step(_step_for_zones(without_zone)))
    if count := len(access.visible(plan.unconfirmed)):
        add(ngettext('{count} path is not confirmed', '{count} paths are not confirmed', count).format(
            count=count,
        ), _('Check'), step('check'))
    if count := sum(1 for crossing in plan.crossings.values() if crossing.is_open):
        add(ngettext('{count} firewall is unknown', '{count} firewalls are unknown', count).format(
            count=count,
        ), _('Add Firewall'), step('check'))


def _step_for_zones(flows):
    """Names get their zone in Connections, devices through their address in Devices."""
    names_only = any(
        getattr(flow, end) is None and getattr(flow, f'{end}_zone_id') is None
        for flow in flows for end in ('source', 'target')
    )
    return 'connections' if names_only else 'devices'

