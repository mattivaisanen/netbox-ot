"""
What a person does about the paths of data flows, shared by the Check step
and the Findings list: name the firewall between two zones, say there is
none, add a jump host, and confirm paths.

Each function takes the person's Additions and raises Refused when they may
not do it.
"""
from django.utils.translation import gettext as _

from tenancy.models import ContactRole

from . import addresses, settings, starters
from .additions import Refused
from .zones import ZoneResolver


def set_firewall(additions, conduit, name='', unfiltered=False):
    """Say what filters a conduit, new or existing: a device by name, or nothing at all."""
    device = additions.find_or_add_device(name, str(starters.FIREWALL_ROLE)) if name else None
    if conduit.pk is None:
        conduit.unfiltered = unfiltered or conduit.unfiltered
        additions.save(conduit)
    elif unfiltered != conduit.unfiltered:
        conduit.snapshot()
        conduit.unfiltered = unfiltered
        additions.save(conduit)
    if device is not None and not conduit.enforced_by.filter(pk=device.pk).exists():
        conduit.snapshot()
        conduit.enforced_by.add(device)
        # The firewalls are kept in a table of their own; saving puts the change in the change log.
        additions.save(conduit)


def add_jump_host(additions, flow, zone, name, address=''):
    """
    Let a data flow stop at a jump host in `zone`, a DMZ it went straight
    through. A jump host without an address there is given one, since its
    zone follows from its address.
    """
    host = additions.find_or_add_device(name, str(starters.JUMP_HOST_ROLE))
    if zone not in ZoneResolver().zones_of(host):
        parsed = addresses.parse_address(address)
        if parsed is None:
            raise Refused(_('Enter an address of {name} in {zone}.').format(name=host, zone=zone))
        network = addresses.networks_for([(addresses.PLANT, address)], None)[0]
        prefix = network.prefix or additions.prefix(network.network, None)
        current = ZoneResolver().zone_of_prefix(prefix)
        if current is None:
            additions.put_in_zone(prefix, zone)
        elif current != zone:
            raise Refused(_('{address} is in the zone {zone}, not in {wanted}.').format(
                address=address, zone=current, wanted=zone,
            ))
        additions.set_address(host, addresses.PLANT, address, network.network, None)
    flow.snapshot()
    flow.via = host
    additions.save(flow)


def confirm(additions, flow, conduits):
    """Store the path a person confirmed."""
    flow.snapshot()
    flow.confirm_path(conduits, additions.user)
    additions.save(flow)


def add_owner(additions, system, name):
    """Give a system the contact that answers for it."""
    role = ContactRole.objects.filter(slug=settings.get('owner_role')).first()
    if role is None:
        raise Refused(_('NetBox has no contact role with the slug {slug}.').format(slug=settings.get('owner_role')))
    additions.assign_contact(system, role, name)

