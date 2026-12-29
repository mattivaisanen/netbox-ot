"""Zones follow from addresses; a flow that leaves its zone needs a confirmed path of conduits."""
from django.test import TestCase

from .. import findings
from ..models import Conduit, DataFlow, Protocol, Zone
from ..paths import in_order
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

    def test_path_is_suggested_then_confirmed_then_invalidated(self):
        data_flow = flow(self.plant.server, self.plant.machine)
        self.assertEqual(keys(data_flow), [findings.FLOW_WITHOUT_CONDUIT])

        # A conduit now joins the zones: suggested, but nobody vouched for it yet.
        conduit = Conduit.objects.create(name='C1', zone_a=self.plant.cell, zone_b=self.plant.operations)
        self.assertEqual(keys(data_flow), [findings.CONDUIT_MISMATCH])

        data_flow.confirm_path(ZoneResolver().route(data_flow).suggestion, None)
        data_flow.save()
        self.assertEqual(keys(data_flow), [])

        # Deleting the conduit makes the confirmed path a finding again.
        conduit.delete()
        self.assertEqual(keys(data_flow), [findings.CONDUIT_MISMATCH])

    def test_path_through_several_conduits_and_the_dmz(self):
        dmz = Zone.objects.create(name='DMZ', level='dmz')
        dmz.prefixes.create(prefix='10.40.0.0/24')
        proxy = self.plant.device('PROXY', 'Proxy', '10.40.0.5/24')
        cell_fw = Conduit.objects.create(name='Cell FW', zone_a=self.plant.cell, zone_b=self.plant.operations)
        core_fw = Conduit.objects.create(name='Core FW', zone_a=dmz, zone_b=self.plant.operations)
        edge_fw = Conduit.objects.create(name='Edge FW', zone_a=dmz, zone_b=self.plant.internet)
        data_flow = flow(self.plant.plc, self.plant.internet)

        route = ZoneResolver().route(data_flow)
        self.assertEqual(route.suggestion, [cell_fw, core_fw, edge_fw])
        # Conduits picked by hand in any order are put in order from the source.
        waypoints = ZoneResolver().flow_waypoints(data_flow)
        self.assertEqual(in_order([edge_fw, cell_fw, core_fw], waypoints), [cell_fw, core_fw, edge_fw])

        data_flow.confirm_path(route.suggestion, None)
        data_flow.save()
        self.assertEqual(keys(data_flow), [findings.PASSES_DMZ])

        # Ending the connection at a proxy in the DMZ is the accepted way through.
        data_flow.via = proxy
        data_flow.save()
        self.assertEqual(keys(data_flow), [])

    def test_conduit_skipping_the_dmz_is_a_finding(self):
        Conduit.objects.create(name='Ops to cell', zone_a=self.plant.operations, zone_b=self.plant.cell)
        hole = Conduit.objects.create(name='Cell to internet', zone_a=self.plant.cell, zone_b=self.plant.internet)
        found = [obj for obj, _detail in findings.BY_KEY[findings.CONDUIT_SKIPS_LEVEL].find()]
        self.assertEqual(found, [hole])

    def test_name_as_an_end_has_the_zone_picked_for_it(self):
        data_flow = flow(None, self.plant.gateway, source_external='Vendor portal', purpose='remote_access')
        self.assertEqual(keys(data_flow), [findings.FLOW_END_WITHOUT_ZONE])
        data_flow.source_zone = self.plant.internet
        data_flow.save()
        self.assertEqual(keys(data_flow), [findings.FLOW_WITHOUT_CONDUIT])

    def test_what_the_network_does_not_carry_passes_no_zones(self):
        data_flow = flow(None, self.plant.gateway, source_external='USB stick', purpose='file_transfer')
        data_flow.protocol = Protocol.objects.create(name='By hand', slug='by-hand', carried_by='hand')
        data_flow.save()
        self.assertEqual(keys(data_flow), [])

    def test_conduit_needs_a_firewall_or_says_there_is_none(self):
        conduit = Conduit.objects.create(name='C1', zone_a=self.plant.cell, zone_b=self.plant.operations)
        finding = findings.BY_KEY[findings.CONDUIT_WITHOUT_FIREWALL]
        self.assertEqual([obj for obj, _detail in finding.find()], [conduit])
        Conduit.objects.update(unfiltered=True)
        self.assertEqual(finding.find(), [])

    def test_flow_inside_one_zone_needs_no_conduit(self):
        data_flow = flow(self.plant.gateway, self.plant.plc)
        self.assertEqual(keys(data_flow), [])

    def test_deleting_a_device_deletes_its_flows(self):
        flow(self.plant.server, self.plant.machine)
        self.plant.server.delete()
        self.assertFalse(DataFlow.objects.exists())
