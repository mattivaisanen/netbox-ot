"""
Which network a typed IP address is in.

People know a device's address, seldom its mask. The mask comes from the
smallest network NetBox has around the address. When there is none, a new
network is suggested (a /24, or /64 for IPv6), shown in the step and easy to
change there.

A system's own network ("inside the machine") is a VRF of its own, so every
machine can use the same addresses.
"""
from dataclasses import dataclass, field

import netaddr

from ipam.choices import PrefixStatusChoices
from ipam.models import Prefix

PLANT = 'plant'
INSIDE = 'inside'

SUGGESTED_LENGTH = {4: 24, 6: 64}


def parse_address(text):
    """(address, network when a mask was typed) or None when the text isn't an address."""
    try:
        interface = netaddr.IPNetwork(text.strip())
    except (netaddr.AddrFormatError, ValueError):
        return None
    return interface.ip, interface.cidr if '/' in text else None


def parse_network(text):
    """The network, or None when the text isn't one (it needs a mask)."""
    try:
        return netaddr.IPNetwork(text.strip()).cidr if '/' in text else None
    except (netaddr.AddrFormatError, ValueError):
        return None


@dataclass
class Network:
    """A network that typed addresses are in: in NetBox already (`prefix`), or new."""
    side: str
    network: netaddr.IPNetwork
    prefix: Prefix = None
    #: What its row in the form is recognised by, also after someone changes the suggestion.
    key: str = ''
    addresses: list = field(default_factory=list)


def smallest_prefix(address, vrf):
    """The smallest network in NetBox around an address, leaving out mere containers of networks."""
    return Prefix.objects.filter(vrf=vrf, prefix__net_contains_or_equals=str(address)).exclude(
        status=PrefixStatusChoices.STATUS_CONTAINER,
    ).order_by('-prefix__net_mask_length').first()


def networks_for(typed, internal_vrf, changed=None):
    """
    The Networks that addresses are in. `typed` is (side, text) pairs; text
    that isn't an address is left out. `internal_vrf` may be None: then every
    inside network is new. `changed` holds networks someone typed over a
    suggestion, by key.
    """
    changed = changed or {}
    networks = {}
    for side, text in typed:
        parsed = parse_address(text)
        if parsed is None:
            continue
        address, wanted = parsed
        vrf = internal_vrf if side == INSIDE else None
        searchable = side == PLANT or internal_vrf is not None
        if wanted is None:
            prefix = smallest_prefix(address, vrf) if searchable else None
            suggestion = netaddr.IPNetwork(f'{address}/{SUGGESTED_LENGTH[address.version]}').cidr
        else:
            prefix = Prefix.objects.filter(vrf=vrf, prefix=str(wanted)).first() if searchable else None
            suggestion = wanted
        if prefix is not None:
            network, key = netaddr.IPNetwork(str(prefix.prefix)), f'{side}:{prefix.pk}'
        else:
            key = f'{side}:{suggestion}'
            network = changed.get(key, suggestion)
            # Several suggestions can turn out to be one larger network.
            same = next((
                item for item in networks.values()
                if item.side == side and item.prefix is None and address in item.network
            ), None)
            if same is not None:
                key = same.key
        networks.setdefault(key, Network(side, network, prefix, key)).addresses.append(address)
    return list(networks.values())


def network_of(address, side, networks):
    """The Network among `networks` that holds an address, the smallest first."""
    around = [item for item in networks if item.side == side and address in item.network]
    return max(around, key=lambda item: item.network.prefixlen, default=None)
