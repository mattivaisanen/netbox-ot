"""
Public interface for other plugins and scripts (see docs/integrating.md).

Everything here is stable: names and meanings stay the same unless
API_VERSION goes up, which is announced in CHANGELOG.md. All other modules
of this plugin are internal and may change in any release.

Import it guarded, so your plugin still works without netbox-ot:

    try:
        from netbox_ot import public as ot
    except ImportError:
        ot = None

This module can be imported before Django's apps are loaded; models are
only looked up when a function is called.
"""
from django.dispatch import Signal

__all__ = ('API_VERSION', 'dependency_links', 'links_changed', 'members', 'system_of', 'systems_of')

#: Raised only on a breaking change to this module.
API_VERSION = 1

#: Sent (with sender = the changed model) when data flows or system
#: memberships change, so another plugin can refresh what it built from them.
links_changed = Signal()


def dependency_links(since=None):
    """
    Active data flows marked "needed for production", as (source, target,
    flow) tuples: the source needs the target. With `since` (a datetime),
    only flows changed at or after it.
    """
    from .choices import FlowStatusChoices
    from .models import DataFlow

    flows = DataFlow.objects.filter(needed_for_production=True, status=FlowStatusChoices.ACTIVE)
    if since is not None:
        flows = flows.filter(last_updated__gte=since)
    return [
        (flow.source, flow.target, flow)
        for flow in flows.prefetch_related('source', 'target')
        if flow.source is not None and flow.target is not None
    ]


def system_of(obj):
    """The OT system a device or virtual machine belongs to, or None. The first by name when it is in several."""
    return next(iter(systems_of(obj)), None)


def systems_of(obj):
    """Every OT system a device or virtual machine belongs to, by name."""
    from dcim.models import Device
    from virtualization.models import VirtualMachine

    from .models import OTSystem

    if isinstance(obj, Device):
        return list(OTSystem.objects.filter(devices=obj).order_by('name'))
    if isinstance(obj, VirtualMachine):
        return list(OTSystem.objects.filter(virtual_machines=obj).order_by('name'))
    return []


def members(system):
    """The devices and virtual machines of a system, devices first."""
    return [*system.devices.all(), *system.virtual_machines.all()]
