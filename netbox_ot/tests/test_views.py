"""Every page renders for a user who may see it."""
from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from dcim.models import Location

from .. import findings
from ..models import Conduit, OTSystem, Protocol, SystemKind, Zone
from .utils import Plant, flow, make_superuser


class PageTests(TestCase):
    def setUp(self):
        self.plant = Plant()
        self.client.force_login(make_superuser())
        self.conduit = Conduit.objects.create(name='C1', zone_a=self.plant.cell, zone_b=self.plant.operations)
        self.flow = flow(self.plant.server, self.plant.machine, ports=[4840])
        flow(self.plant.gateway, self.plant.internet, protocol='ntp', purpose='time_sync')
        self.access = flow(
            None, self.plant.gateway, source_external='Vendor portal', protocol='openvpn', purpose='remote_access',
            access_method='vendor_cloud', access_enabled='key_switch',
        )

    def assertPage(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response

    def test_lists_and_details(self):
        for model, obj in (
            ('otsystem', self.plant.machine), ('zone', self.plant.cell), ('conduit', self.conduit),
            ('dataflow', self.access), ('systemkind', SystemKind.objects.first()),
            ('protocol', Protocol.objects.first()),
        ):
            self.assertPage(reverse(f'plugins:netbox_ot:{model}_list'))
            self.assertPage(obj.get_absolute_url())
            self.assertPage(reverse(f'plugins:netbox_ot:{model}_add'))

    def test_system_tabs(self):
        for tab in ('members', 'topology', 'flows', 'remote_access'):
            self.assertPage(reverse(f'plugins:netbox_ot:otsystem_{tab}', kwargs={'pk': self.plant.machine.pk}))

    def test_reports(self):
        for name in ('topology', 'report_remote_access'):
            self.assertPage(reverse(f'plugins:netbox_ot:{name}'))
        # One Findings list for the plant, narrowed to a system.
        findings_url = reverse('plugins:netbox_ot:report_findings')
        self.assertContains(self.assertPage(findings_url), 'No path')
        other = OTSystem.objects.create(name='M9', site=self.plant.site)
        narrowed = self.assertPage(f'{findings_url}?system={other.pk}')
        self.assertContains(narrowed, 'No details recorded')
        self.assertNotContains(narrowed, 'No path')
        audit = reverse('plugins:netbox_ot:report_audit')
        self.assertPage(f'{audit}?site_id={self.plant.site.pk}')
        response = self.client.get(f'{audit}?site_id={self.plant.site.pk}&format=zip')
        self.assertEqual(response['Content-Type'], 'application/zip')

    def test_core_pages(self):
        self.assertContains(self.assertPage(self.plant.plc.get_absolute_url()), self.plant.machine.name)
        location = Location.objects.create(name='Cell 4', slug='cell-4', site=self.plant.site)
        OTSystem.objects.filter(pk=self.plant.machine.pk).update(location=location)
        self.assertPage(reverse('dcim:location_ot_systems', kwargs={'pk': location.pk}))

    def test_create_internal_network(self):
        system = OTSystem.objects.create(name='M2', site=self.plant.site)
        url = reverse('plugins:netbox_ot:otsystem_internal_network', kwargs={'pk': system.pk})
        self.assertPage(url)
        self.client.post(url, {'vrf_name': 'M2-internal', 'prefix': '192.168.214.0/24', 'zone': self.plant.cell.pk})
        system.refresh_from_db()
        self.assertEqual(system.internal_network.name, 'M2-internal')
        self.assertTrue(self.plant.cell.prefixes.filter(vrf=system.internal_network).exists())

    def test_confirm_suggested_path(self):
        self.assertContains(self.assertPage(self.flow.get_absolute_url()), 'Confirm Path')
        self.client.post(reverse('plugins:netbox_ot:dataflow_confirm_path', kwargs={'pk': self.flow.pk}))
        self.flow.refresh_from_db()
        self.assertEqual(self.flow.path, [self.conduit.pk])
        self.assertEqual(self.flow.path_confirmed_by, 'admin')
        self.assertPage(self.conduit.get_absolute_url())

    def test_entry_points_on_netbox_pages(self):
        # Data flows tab on a device, with remote access in its own form.
        tab = reverse('dcim:device_ot_flows', kwargs={'pk': self.plant.gateway.pk})
        self.assertContains(self.assertPage(tab), 'Add Remote Access')
        self.assertPage(reverse('plugins:netbox_ot:dataflow_add_remote_access'))
        edit = self.client.get(reverse('plugins:netbox_ot:dataflow_edit', kwargs={'pk': self.access.pk}))
        own_form = reverse('plugins:netbox_ot:dataflow_edit_remote_access', kwargs={'pk': self.access.pk})
        self.assertRedirects(edit, own_form)

        # Add to OT system from the server's own page.
        self.assertContains(self.assertPage(self.plant.server.get_absolute_url()), 'Add to OT System')
        url = reverse('plugins:netbox_ot:device_add_to_system', kwargs={'pk': self.plant.server.pk})
        self.client.post(url, {'system': self.plant.machine.pk})
        self.assertIn(self.plant.server, self.plant.machine.devices.all())

    def test_documented_card_and_name_only_finding(self):
        system = OTSystem.objects.create(name='M3', site=self.plant.site)
        self.assertEqual(
            [obj for obj, _detail in findings.BY_KEY[findings.KNOWLEDGE_NAME_ONLY].find()], [system],
        )
        self.assertContains(self.assertPage(system.get_absolute_url()), 'Documentation Status')
        system.operating_notes = 'Start from the main panel.'
        system.save()
        self.assertEqual(findings.BY_KEY[findings.KNOWLEDGE_NAME_ONLY].find(), [])

    def test_starter_zones_only_while_empty(self):
        self.assertNotContains(self.assertPage(reverse('plugins:netbox_ot:zone_list')), 'Create Default Zones')
        Conduit.objects.all().delete()
        Zone.objects.all().delete()
        self.assertContains(self.assertPage(reverse('plugins:netbox_ot:zone_list')), 'Create Default Zones')
        self.client.post(reverse('plugins:netbox_ot:zone_starter'))
        self.assertEqual(Zone.objects.get(level='outside').name, 'Internet')
        self.assertEqual(Zone.objects.count(), 5)

    def test_set_zone_on_filtered_prefixes(self):
        url = reverse('plugins:netbox_ot:prefix_set_zone')
        self.assertContains(self.assertPage(f'{url}?q=10.41.'), '10.41.0.0/24')
        # Moving the operations prefix into the cell zone takes it out of operations.
        prefix = self.plant.operations.prefixes.get()
        self.client.post(url, {'pk': [prefix.pk], 'zone': self.plant.cell.pk})
        self.assertIn(prefix, self.plant.cell.prefixes.all())
        self.assertFalse(self.plant.operations.prefixes.exists())

    def test_add_flow_form_takes_source_from_link(self):
        ct = ContentType.objects.get_for_model(OTSystem)
        url = reverse('plugins:netbox_ot:dataflow_add')
        response = self.assertPage(f'{url}?source_content_type={ct.pk}&source_object_id={self.plant.machine.pk}')
        self.assertContains(response, self.plant.machine.name)

    def test_cloned_flow_keeps_its_ends(self):
        self.access.via = self.plant.server
        attrs = self.access.clone()
        self.assertEqual(attrs['target_object_id'], self.plant.gateway.pk)
        self.assertEqual(attrs['via_object_id'], self.plant.server.pk)

    def test_csv_cells_open_as_text(self):
        OTSystem.objects.create(name='=1+1', site=self.plant.site)
        response = self.client.get(f"{reverse('plugins:netbox_ot:report_findings')}?export=csv")
        self.assertContains(response, ",'=1+1,")

    def test_filters_that_are_not_numbers_are_ignored(self):
        self.assertPage(f"{reverse('plugins:netbox_ot:topology')}?location_id=x&zone_id=x")
        self.assertPage(f"{reverse('plugins:netbox_ot:report_audit')}?site_id=x")
        self.assertPage(f"{reverse('plugins:netbox_ot:prefix_set_zone')}?zone=x")

    def test_queries_do_not_grow_with_the_number_of_flows(self):
        def count(url):
            with CaptureQueriesContext(connection) as queries:
                self.assertPage(url)
            return len(queries)

        urls = [
            reverse('plugins:netbox_ot:dataflow_list'), reverse('plugins:netbox_ot:report_remote_access'),
            f"{reverse('plugins:netbox_ot:report_audit')}?site_id={self.plant.site.pk}",
        ]
        def add_flow():
            flow(self.plant.server, self.plant.gateway, purpose='remote_access', path=[self.conduit.pk])

        add_flow()
        for url in urls:
            count(url)  # fills NetBox's own caches
        before = [count(url) for url in urls]
        for _ in range(5):
            add_flow()
        self.assertEqual([count(url) for url in urls], before)

    def test_filter_bars_keep_the_choice_and_can_be_cleared(self):
        for name, field, chosen in (
            ('report_findings', 'system', self.plant.machine), ('topology', 'zone_id', self.plant.cell),
        ):
            response = self.assertPage(f"{reverse(f'plugins:netbox_ot:{name}')}?{field}={chosen.pk}")
            self.assertContains(response, f'<option value="{chosen.pk}" selected>{chosen}</option>', html=True)
            self.assertContains(response, '<a href="?" class="btn btn-outline-secondary">Clear</a>', html=True)
