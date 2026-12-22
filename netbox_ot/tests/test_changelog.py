"""Members, zone prefixes and firewalls are in NetBox's change log."""
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from core.models import ObjectChange

from ..models import Conduit
from .utils import Plant, make_superuser


class ChangeLogTests(TestCase):
    def setUp(self):
        self.plant = Plant()
        self.client.force_login(make_superuser())

    def change(self, obj):
        """The one change logged for `obj`."""
        return ObjectChange.objects.get(
            changed_object_type=ContentType.objects.get_for_model(obj), changed_object_id=obj.pk,
        )

    def patch(self, model, obj, data):
        url = reverse(f'plugins-api:netbox_ot-api:{model}-detail', kwargs={'pk': obj.pk})
        response = self.client.patch(url, data, content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)

    def test_links_changed_through_the_api(self):
        conduit = Conduit.objects.create(name='C1', zone_a=self.plant.cell, zone_b=self.plant.operations)
        devices = sorted([self.plant.plc.pk, self.plant.gateway.pk])
        for model, obj, field, before, after in (
            ('otsystem', self.plant.machine, 'devices', devices, []),
            ('conduit', conduit, 'enforced_by', [], [self.plant.gateway.pk]),
        ):
            self.patch(model, obj, {field: after})
            change = self.change(obj)
            self.assertEqual((change.prechange_data[field], change.postchange_data[field]), (before, after))

    def test_set_zone_logs_both_zones(self):
        prefix = self.plant.operations.prefixes.get()
        self.client.post(
            reverse('plugins:netbox_ot:prefix_set_zone'), {'pk': [prefix.pk], 'zone': self.plant.cell.pk},
        )
        self.assertEqual(self.change(self.plant.operations).postchange_data['prefixes'], [])
        self.assertIn(prefix.pk, self.change(self.plant.cell).postchange_data['prefixes'])
