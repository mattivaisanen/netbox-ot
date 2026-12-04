"""Zones follow from addresses; zone crossings without a matching conduit are findings."""
from django.test import TestCase

from .. import findings
from ..models import Conduit, DataFlow
from ..zones import ZoneResolver
from .utils import Plant, flow


def keys(data_flow):
    return [key for _flow, key, _detail in findings.check_flows() if _flow.pk == data_flow.pk]


class ZoneTests(TestCase):
    def setUp(self):
        self.plant = Plant()

    def test_zones_follow_from_addresses_and_vrf(self):
        resolver = ZoneResolver()
        self.assertEqual(resolver.zones_of(self.plant.server), {self.plant.operations})
        # The PLC's address is only in the cell zone through its own VRF.
        self.assertEqual(resolver.zones_of(self.plant.plc), {self.plant.cell})
        self.assertEqual(resolver.zones_of(self.plant.machine), {self.plant.cell})

    def test_crossing_without_conduit_is_a_finding(self):
        data_flow = flow(self.plant.server, self.plant.machine)
        self.assertEqual(keys(data_flow), [findings.FLOW_WITHOUT_CONDUIT])

        conduit = Conduit.objects.create(name='C1', zone_a=self.plant.cell, zone_b=self.plant.operations)
        data_flow.conduit = conduit
        data_flow.save()
        self.assertEqual(keys(data_flow), [])

    def test_wrong_conduit_is_a_finding(self):
        conduit = Conduit.objects.create(name='C2', zone_a=self.plant.cell, zone_b=self.plant.internet)
        data_flow = flow(self.plant.server, self.plant.machine, conduit=conduit)
        self.assertEqual(keys(data_flow), [findings.CONDUIT_MISMATCH])

    def test_end_outside_the_plant_is_in_the_outside_zone(self):
        data_flow = flow(None, self.plant.gateway, source_external='Vendor portal', purpose='remote_access')
        # No zone is marked "outside the plant" yet: nothing to judge.
        self.assertEqual(keys(data_flow), [])
        self.plant.internet.outside = True
        self.plant.internet.save()
        self.assertEqual(keys(data_flow), [findings.FLOW_WITHOUT_CONDUIT])

    def test_flow_inside_one_zone_needs_no_conduit(self):
        data_flow = flow(self.plant.gateway, self.plant.plc)
        self.assertEqual(keys(data_flow), [])

    def test_deleting_a_device_deletes_its_flows(self):
        flow(self.plant.server, self.plant.machine)
        self.plant.server.delete()
        self.assertFalse(DataFlow.objects.exists())
