"""Pages show only what the user may view, and links back stay on this NetBox."""
from django.test import TestCase
from django.urls import reverse

from dcim.models import Device
from tenancy.models import Contact, ContactAssignment, ContactRole

from ..models import Conduit, OTSystem, Zone
from .utils import Plant, flow, grant, make_superuser, make_user


class AccessTests(TestCase):
    def setUp(self):
        self.plant = Plant()
        self.plant.internet.prefixes.create(prefix='203.0.113.0/24')
        self.conduit = Conduit.objects.create(name='FW-7', zone_a=self.plant.cell, zone_b=self.plant.operations)
        self.conduit.enforced_by.add(self.plant.gateway)
        self.flow = flow(self.plant.server, self.plant.machine, needed_for_production=True)
        self.no_route = flow(self.plant.machine, self.plant.internet, protocol='ntp', purpose='time_sync')
        ContactAssignment.objects.create(
            object=self.plant.machine, contact=Contact.objects.create(name='Pat Example'),
            role=ContactRole.objects.get(slug='system-owner'),
        )
        #: Everything around machine M1 that has permissions of its own.
        self.names = ('SRV', 'M1-PLC', 'M1-GW', '192.168.214.', 'Cell', 'Operations', 'FW-7', 'NTP', 'Pat Example')

    def system_pages(self):
        for step in ('', '_edit', '_devices', '_connections', '_people', '_check'):
            yield reverse(f'plugins:netbox_ot:otsystem{step}', kwargs={'pk': self.plant.machine.pk})

    def test_system_page_and_steps_with_permission_on_systems_only(self):
        self.client.force_login(make_user('limited', 'netbox_ot.view_otsystem', 'netbox_ot.change_otsystem'))
        for url in self.system_pages():
            response = self.client.get(url)
            self.assertContains(response, 'M1')
            for name in self.names:
                self.assertNotContains(response, name, msg_prefix=url)

    def test_system_pages_show_everything_to_an_administrator(self):
        self.client.force_login(make_superuser())
        pages = ''.join(self.client.get(url).content.decode() for url in self.system_pages())
        for name in self.names:
            self.assertIn(name, pages)

    def test_flow_page_hides_zones_and_conduits(self):
        self.client.force_login(make_user('limited', 'netbox_ot.view_dataflow'))
        for data_flow in (self.flow, self.no_route):
            response = self.client.get(data_flow.get_absolute_url())
            self.assertContains(response, 'Hidden')
            for name in ('Cell', 'Operations', 'FW-7'):
                self.assertNotContains(response, name)

    def test_plant_and_location_map_follow_constraints(self):
        location = self.plant.site.locations.create(name='Hall', slug='hall')
        OTSystem.objects.filter(pk=self.plant.machine.pk).update(location=location)
        user = make_user(
            'limited', 'netbox_ot.view_otsystem', 'netbox_ot.view_conduit', 'netbox_ot.view_dataflow',
            'dcim.view_location',
        )
        grant(user, 'netbox_ot.view_zone', constraints={'name': 'Cell'})
        self.client.force_login(user)
        for url in (
            reverse('plugins:netbox_ot:plant'), reverse('dcim:location_ot_systems', kwargs={'pk': location.pk}),
        ):
            response = self.client.get(url)
            self.assertContains(response, 'Cell')
            # Its other zone may not be viewed, so the conduit isn't drawn either.
            self.assertNotContains(response, 'Operations')
            self.assertNotContains(response, 'FW-7')

    def test_card_on_a_device(self):
        self.client.force_login(make_user('limited', 'dcim.view_device', 'netbox_ot.view_otsystem'))
        response = self.client.get(self.plant.gateway.get_absolute_url())
        self.assertContains(response, self.plant.machine.get_absolute_url())
        self.assertNotContains(response, 'Cell')
        self.assertNotContains(response, 'FW-7')

    def test_set_zone_returns_to_local_pages_only(self):
        self.client.force_login(make_superuser())
        url = reverse('plugins:netbox_ot:prefix_set_zone')
        prefixes = reverse('ipam:prefix_list')
        self.assertEqual(self.client.get(url, {'return_url': 'https://example.com/'}).context['return_url'], prefixes)
        data = {'pk': [self.plant.cell.prefixes.first().pk], 'zone': Zone.objects.get(name='Internet').pk}
        response = self.client.post(url, {**data, 'return_url': 'https://example.com/'})
        self.assertRedirects(response, prefixes)
        response = self.client.post(url, {**data, 'return_url': f'{prefixes}?q=10.'})
        self.assertRedirects(response, f'{prefixes}?q=10.')

    def test_new_objects_must_fit_the_permission(self):
        user = make_user('limited', 'netbox_ot.view_otsystem', 'netbox_ot.change_otsystem', 'dcim.view_site')
        for model in ('manufacturer', 'devicetype', 'devicerole'):
            grant(user, f'dcim.add_{model}')
        grant(user, 'dcim.add_device', constraints={'name__startswith': 'OT-'})
        self.client.force_login(user)
        system = OTSystem.objects.create(name='M2', site=self.plant.site)
        url = reverse('plugins:netbox_ot:otsystem_devices', kwargs={'pk': system.pk})
        for name, created in (('OFFICE-PC', False), ('OT-HMI', True)):
            self.client.post(url, {'device-name': name, 'device-role': 'HMI', '_continue': ''})
            self.assertEqual(Device.objects.filter(name=name).exists(), created, name)

    def test_findings_offer_only_fixes_the_user_may_do(self):
        permissions = ['netbox_ot.view_otsystem', 'netbox_ot.view_dataflow']
        OTSystem.objects.create(name='M2', site=self.plant.site)
        url = reverse('plugins:netbox_ot:report_findings')
        for name, more, fixes in (('viewer', (), set()), ('owner', ('tenancy.add_contactassignment',), {'owner'})):
            self.client.force_login(make_user(name, *permissions, *more))
            self.assertEqual({row.fix for row in self.client.get(url).context['rows']} - {''}, fixes)

    def test_edit_link_asks_for_permission_first(self):
        access = flow(None, self.plant.gateway, source_external='Vendor', purpose='remote_access')
        url = reverse('plugins:netbox_ot:dataflow_edit', kwargs={'pk': access.pk})
        self.assertIn('/login/', self.client.get(url).url)
