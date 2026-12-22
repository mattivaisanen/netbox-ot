"""The REST API fills in and checks the same things as the forms."""
from django.test import TestCase
from django.urls import reverse

from ..models import Conduit, Protocol
from .utils import Plant, make_superuser


class APITests(TestCase):
    def setUp(self):
        self.plant = Plant()
        self.client.force_login(make_superuser())

    def create(self, model, data):
        return self.client.post(
            reverse(f'plugins-api:netbox_ot-api:{model}-list'), data, content_type='application/json',
        )

    def test_conduit_names_and_default_ports_are_filled_in(self):
        # As long as names can be, so the number has to fit too.
        self.plant.cell.name = 'C' * 100
        self.plant.cell.save()
        names = [
            self.create('conduit', {'zone_a': self.plant.cell.pk, 'zone_b': self.plant.operations.pk}).json()['name']
            for _ in range(2)
        ]
        self.assertEqual(names, ['C' * 100, 'C' * 98 + ' 2'])
        self.assertEqual(Conduit.objects.count(), 2)

        response = self.create('dataflow', {
            'source_type': 'dcim.device', 'source_id': self.plant.server.pk, 'target_external': 'Update service',
            'protocol': Protocol.objects.get(slug='https').pk, 'purpose': 'production_data',
        })
        self.assertEqual(response.json()['ports'], [443])

    def test_prefix_of_another_zone_is_refused(self):
        prefix = self.plant.cell.prefixes.first()
        response = self.create('zone', {'name': 'Second', 'prefixes': [prefix.pk]})
        self.assertEqual(response.status_code, 400)
        self.assertIn('prefixes', response.json())
