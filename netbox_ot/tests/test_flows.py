"""Ports on data flows: generic protocols, ports found by filter, default ports from the protocol."""
from django.test import TestCase

from ..filtersets import DataFlowFilterSet
from ..models import Conduit, DataFlow
from .utils import Plant, flow


class GenericProtocolTests(TestCase):
    def setUp(self):
        self.plant = Plant()

    def test_flow_on_own_tcp_port_is_found_by_port(self):
        data_flow = flow(self.plant.server, self.plant.machine, protocol='tcp', ports=[50123])
        flow(self.plant.server, self.plant.machine, protocol='udp', ports=[50124])
        self.assertEqual(data_flow.protocol.name, 'TCP (other)')

        found = DataFlowFilterSet({'port': 50123, 'protocol': ['tcp']}, DataFlow.objects.all()).qs
        self.assertEqual(list(found), [data_flow])

    def test_protocol_default_ports_fill_empty_ports(self):
        self.assertEqual(flow(self.plant.server, self.plant.machine).ports, [4840])
        self.assertEqual(flow(self.plant.server, self.plant.machine, ports=[4841]).ports, [4841])

    def test_conduit_without_name_is_named_after_its_zones(self):
        names = []
        for _ in range(2):
            conduit = Conduit(zone_a=self.plant.cell, zone_b=self.plant.operations)
            conduit.full_clean()
            conduit.save()
            names.append(conduit.name)
        self.assertEqual(names, ['Cell ↔ Operations', 'Cell ↔ Operations 2'])
