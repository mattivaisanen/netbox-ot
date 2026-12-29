"""The five steps: a system documented from nothing, changed, and copied."""
from django.test import TestCase
from django.urls import reverse

from dcim.models import Device, Location
from tenancy.models import Contact, ContactRole

from ..additions import Additions, Refused
from ..models import Conduit, DataFlow, OTSystem
from .utils import Plant, grant, make_superuser, make_user


class StepTests(TestCase):
    def setUp(self):
        self.plant = Plant()
        self.client.force_login(make_superuser())

    def step(self, name, system, data, button='_continue', **query):
        """Save a step by one of its buttons."""
        url = reverse(f'plugins:netbox_ot:otsystem_{name}', kwargs={'pk': system.pk})
        return self.client.post(url, {**data, button: ''}, query_params=query)

    def shown(self, name, system, **query):
        """The page of a step."""
        url = reverse(f'plugins:netbox_ot:otsystem_{name}', kwargs={'pk': system.pk})
        response = self.client.get(url, query)
        self.assertEqual(response.status_code, 200)
        return response

    def new_system(self, name='M2', **fields):
        response = self.client.post(reverse('plugins:netbox_ot:otsystem_add'), {
            'name': name, 'site': self.plant.site.pk, 'status': 'production', 'criticality': 'medium',
            'vendor_support': 'unknown',
            '_continue': '', **fields,
        })
        self.assertEqual(response.status_code, 302, response.context and response.context['form'].errors)
        return OTSystem.objects.get(name=name)

    def document(self):
        """System M2 with an HMI that reads from a server NetBox doesn't know yet."""
        system = self.new_system(location_name='Hall 2')
        self.step('devices', system, {
            'device-name': ['M2-HMI'], 'device-role': ['HMI'], 'device-plant': ['10.42.4.50'],
            'device-inside': ['192.168.0.5'],
            'network-key': ['inside:192.168.0.0/24'], 'network-network': ['192.168.0.0/24'],
            'network-zone': [self.plant.cell.pk],
        })
        self.step('connections', system, {
            'flow-source': ['M2-HMI'], 'flow-target': ['ORDERS'], 'flow-protocol': ['OPC UA'],
            'flow-purpose': ['production_data'],
            'name-name': ['ORDERS'], 'name-what': ['server'], 'name-address': ['10.41.0.20'],
        })
        return system

    def test_a_new_system_from_start_to_finish(self):
        system = self.document()
        self.assertEqual(system.location, Location.objects.get(name='Hall 2'))
        hmi, orders = Device.objects.get(name='M2-HMI'), Device.objects.get(name='ORDERS')
        self.assertEqual(list(system.devices.all()), [hmi])
        self.assertEqual(str(hmi.primary_ip4), '10.42.4.50/24')
        system.refresh_from_db()
        self.assertTrue(system.internal_network.ip_addresses.filter(address='192.168.0.5/24').exists())
        flow = DataFlow.objects.get()
        self.assertEqual((flow.source, flow.target, flow.ports), (hmi, orders, [4840]))

        self.step('people', system, {
            'contact-role': [self.owner_role.pk], 'contact-contact': ['Night shift'],
            'operating_notes': 'Key by the door.',
        })
        self.assertEqual(system.contacts.get().contact, Contact.objects.get(name='Night shift'))

        # One firewall is named, and the path that follows from it confirmed.
        page = self.shown('check', system)
        row, = page.context['crossing_rows']
        self.step('check', system, {
            'shown': page.context['signature'], 'crossing-key': [row.about.key], 'crossing-firewall': ['FW'],
        }, '_confirm')
        flow.refresh_from_db()
        conduit = Conduit.objects.get()
        self.assertEqual((flow.path, conduit.enforced_by.get().name), ([conduit.pk], 'FW'))
        self.assertContains(self.client.get(system.get_absolute_url()), 'FW')

    @property
    def owner_role(self):
        return ContactRole.objects.get(slug='system-owner')

    def test_a_refused_line_saves_nothing_and_keeps_what_was_typed(self):
        system = self.new_system()
        response = self.step('devices', system, {
            'device-name': ['GOOD', 'BAD'], 'device-role': ['HMI', 'HMI'], 'device-plant': ['', '10.42.4.999'],
        })
        self.assertContains(response, 'This is not a valid IP address.')
        self.assertContains(response, 'value="10.42.4.999"')
        self.assertFalse(Device.objects.filter(name__in=['GOOD', 'BAD']).exists())

    def test_a_new_name_is_never_added_unseen(self):
        system = self.new_system()
        response = self.step('connections', system, {
            'flow-source': [''], 'flow-target': ['ORDERS'], 'flow-protocol': ['HTTPS'], 'flow-purpose': ['other'],
        })
        self.assertContains(response, 'This name is not in NetBox.')
        self.assertFalse(Device.objects.filter(name='ORDERS').exists())

    def test_a_suggestion_that_changed_is_shown_before_it_is_saved(self):
        system = self.new_system()
        line = {
            'flow-source': ['USB stick'], 'flow-target': [''], 'flow-protocol': ['USB stick'],
            'flow-purpose': ['other'],
            'name-name': ['USB stick'], 'name-guess': ['server'], 'name-what': ['server'],
        }
        response = self.step('connections', system, line)
        self.assertEqual(response.context['name_rows'][0].value('what'), 'name')
        self.step('connections', system, {**line, 'name-guess': ['name'], 'name-what': ['name']})
        self.assertEqual(DataFlow.objects.get().source_external, 'USB stick')

    def test_opening_and_saving_each_step_changes_nothing(self):
        system = OTSystem.objects.get(pk=self.document().pk)
        flow = DataFlow.objects.get()
        before = (system.last_updated, flow.last_updated, Device.objects.count())
        row = self.shown('devices', system).context['rows'][0]
        self.step('devices', system, {
            'known': [row.value('ref')], 'internal_network': system.internal_network.pk,
            **{f'device-{name}': [row.value(name)] for name in ('ref', 'name', 'role', 'plant', 'inside')},
        })
        line = self.shown('connections', system).context['flow_rows'][0]
        self.step('connections', system, {
            'known': [str(flow.pk)], **{f'flow-{name}': [line.value(name)] for name in line.fields},
        })
        flow.refresh_from_db()
        now = OTSystem.objects.get(pk=system.pk)
        self.assertEqual((now.last_updated, flow.last_updated, Device.objects.count()), before)
        self.assertEqual(now.devices.count(), 1)

    def test_a_removed_line_leaves_the_system_but_stays_in_netbox(self):
        system = self.document()
        hmi = system.devices.get()
        flow = DataFlow.objects.get()
        self.step('connections', system, {'known': [str(flow.pk)]})
        self.assertFalse(DataFlow.objects.exists())
        ref = self.shown('devices', system).context['rows'][0].value('ref')
        self.step('devices', system, {'known': [ref]})
        self.assertFalse(system.devices.exists())
        self.assertTrue(Device.objects.filter(pk=hmi.pk).exists())

    def test_copy_brings_roles_and_connections_without_names(self):
        original = self.document()
        system = self.new_system('M3')
        row = self.shown('devices', system, copy=original.pk).context['rows'][0]
        self.assertEqual((row.value('name'), row.value('role'), row.value('plant')), ('', 'HMI', ''))
        self.step('devices', system, {'device-name': ['M3-HMI'], 'device-role': ['HMI']})
        line = self.shown('connections', system, copy=original.pk).context['flow_rows'][0]
        self.assertEqual((line.value('source'), line.value('target'), line.value('ref')), ('M3-HMI', 'ORDERS', ''))

    def test_a_change_cannot_move_an_object_into_the_users_permissions(self):
        user = make_user('limited')
        grant(user, 'netbox_ot.change_otsystem', {'name': 'M2'})
        system = self.plant.machine
        system.name = 'M2'
        with self.assertRaises(Refused):
            Additions(user, self.plant.site).save(system)
        self.assertEqual(OTSystem.objects.get(pk=system.pk).name, 'M1')
