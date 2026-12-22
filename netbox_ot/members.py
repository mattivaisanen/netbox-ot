"""A system's devices and virtual machines with their roles, addresses and zones, as far as a user may view them."""
from dataclasses import dataclass, field

from ipam.models import IPAddress

from . import addresses


@dataclass
class Member:
    object: object
    is_gateway: bool = False
    #: IPAddress lists per side: addresses.PLANT and addresses.INSIDE.
    sides: dict = field(default_factory=lambda: {addresses.PLANT: [], addresses.INSIDE: []})
    #: Plant addresses translated one to one to an address inside the machine.
    nat: list = field(default_factory=list)
    zones: list = field(default_factory=list)

    @property
    def plant(self):
        return self.sides[addresses.PLANT]

    @property
    def inside(self):
        return self.sides[addresses.INSIDE]


def members_of(system, access, resolver):
    """The system's Members by name."""
    user = access.user
    found = {}
    for obj in (
        *system.devices.restrict(user, 'view').select_related('role', 'site'),
        *system.virtual_machines.restrict(user, 'view').select_related('role', 'site'),
    ):
        is_gateway = obj._meta.model_name == 'device' and obj.pk == system.gateway_id
        found[obj._meta.model_name, obj.pk] = Member(obj, is_gateway)
    device_ids = [pk for model, pk in found if model == 'device']
    vm_ids = [pk for model, pk in found if model == 'virtualmachine']
    resolver.prime(device_ids=device_ids, vm_ids=vm_ids)

    viewable = IPAddress.objects.restrict(user, 'view').select_related('vrf').prefetch_related('assigned_object')
    owner_of = {}
    for model, field_name, ips in (
        ('device', 'device_id', viewable.filter(interface__device_id__in=device_ids)),
        ('virtualmachine', 'virtual_machine_id', viewable.filter(vminterface__virtual_machine_id__in=vm_ids)),
    ):
        for ip in ips:
            member = found[model, getattr(ip.assigned_object, field_name)]
            inside = system.internal_network_id is not None and ip.vrf_id == system.internal_network_id
            member.sides[addresses.INSIDE if inside else addresses.PLANT].append(ip)
            owner_of[ip.pk] = member
    for ip in viewable.filter(nat_inside_id__in=owner_of):
        owner_of[ip.nat_inside_id].nat.append(ip)

    for member in found.values():
        zones = access.visible(resolver.zones_of(member.object))
        member.zones = sorted(zones, key=lambda zone: (zone.level_rank, zone.name))
    return sorted(found.values(), key=lambda member: str(member.object).casefold())
