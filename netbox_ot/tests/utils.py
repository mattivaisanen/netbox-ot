"""Small helpers that build NetBox objects for the tests."""
from django.contrib.auth import get_user_model

from core.models import ObjectType
from dcim.models import Device, DeviceRole, DeviceType, Interface, Manufacturer, Site
from ipam.models import VRF, IPAddress, Prefix
from users.models import ObjectPermission

from ..models import DataFlow, OTSystem, Protocol, Zone


def make_user(name, *permissions):
    """A user with only these permissions, each as 'app.action_model'."""
    user = get_user_model().objects.create_user(username=name)
    for permission in permissions:
        grant(user, permission)
    return user


def grant(user, permission, constraints=None):
    """Give `user` one 'app.action_model' permission, on the objects matching `constraints` when given."""
    app_label, codename = permission.split('.')
    action, model = codename.split('_')
    granted = ObjectPermission.objects.create(name=permission, actions=[action], constraints=constraints)
    granted.object_types.add(ObjectType.objects.get_by_natural_key(app_label, model))
    granted.users.add(user)


def make_superuser(name='admin'):
    return get_user_model().objects.create_user(username=name, is_superuser=True)


class Plant:
    """
    A small plant: zones "Operations" (10.41.0.0/24) and "Cell" (10.42.4.0/24
    plus the machine LAN 192.168.214.0/24 in VRF M1-internal), a server in
    operations, and machine M1 with a PLC on its own LAN and a gateway on the
    cell network.
    """

    def __init__(self):
        self.site = Site.objects.create(name='Plant', slug='plant')
        maker = Manufacturer.objects.create(name='Maker', slug='maker')
        self.device_type = DeviceType.objects.create(manufacturer=maker, model='Box', slug='box')
        self.vrf = VRF.objects.create(name='M1-internal')
        self.operations = self.zone('Operations', '3', Prefix.objects.create(prefix='10.41.0.0/24'))
        self.cell = self.zone(
            'Cell', '2',
            Prefix.objects.create(prefix='10.42.4.0/24'),
            Prefix.objects.create(prefix='192.168.214.0/24', vrf=self.vrf),
        )
        self.internet = Zone.objects.create(name='Internet', level='5')
        self.server = self.device('SRV', 'Server', '10.41.0.10/24')
        self.plc = self.device('M1-PLC', 'PLC', '192.168.214.10/24', vrf=self.vrf)
        self.gateway = self.device('M1-GW', 'Gateway', '10.42.4.30/24')
        self.machine = OTSystem.objects.create(name='M1', site=self.site, internal_network=self.vrf)
        self.machine.devices.set([self.plc, self.gateway])

    def zone(self, name, level, *prefixes):
        zone = Zone.objects.create(name=name, level=level)
        zone.prefixes.set(prefixes)
        return zone

    def device(self, name, role, address, vrf=None):
        role, _ = DeviceRole.objects.get_or_create(name=role, slug=role.lower())
        device = Device.objects.create(name=name, site=self.site, device_type=self.device_type, role=role)
        interface = Interface.objects.create(device=device, name='eth0', type='1000base-t')
        IPAddress.objects.create(address=address, vrf=vrf, assigned_object=interface)
        return device


def flow(source, target, **fields):
    # Protocols by slug, from the starting list the migrations make.
    fields['protocol'] = Protocol.objects.get(slug=fields.get('protocol', 'opc_ua'))
    fields.setdefault('purpose', 'production_data')
    data_flow = DataFlow(**fields)
    if source is not None:
        data_flow.source = source
    if target is not None:
        data_flow.target = target
    data_flow.full_clean()
    data_flow.save()
    return data_flow
