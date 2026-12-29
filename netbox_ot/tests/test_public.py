"""The stable interface other plugins use (docs/integrating.md)."""
from django.test import TestCase

from .. import public
from ..models import OTSystem
from .utils import Plant, flow


class PublicTests(TestCase):
    def setUp(self):
        self.plant = Plant()

    def test_api_version(self):
        self.assertEqual(public.API_VERSION, 1)

    def test_system_of_and_members(self):
        self.assertEqual(public.system_of(self.plant.plc), self.plant.machine)
        self.assertIsNone(public.system_of(self.plant.server))
        # A shared server can be in several systems.
        second = OTSystem.objects.create(name='M2', site=self.plant.site)
        second.devices.add(self.plant.gateway)
        self.assertEqual(list(public.systems_of(self.plant.gateway)), [self.plant.machine, second])
        self.assertEqual(set(public.members(self.plant.machine)), {self.plant.plc, self.plant.gateway})

    def test_dependency_links_are_production_flows(self):
        needed = flow(self.plant.machine, self.plant.server, needed_for_production=True)
        flow(self.plant.server, self.plant.machine, purpose='monitoring')
        self.assertEqual(public.dependency_links(), [(self.plant.machine, self.plant.server, needed)])

    def test_links_changed_is_sent(self):
        received = []
        public.links_changed.connect(lambda sender, **kwargs: received.append(sender), weak=False)
        flow(self.plant.machine, self.plant.server)
        self.assertTrue(received)
