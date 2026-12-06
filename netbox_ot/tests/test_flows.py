"""Applications on their own TCP or UDP port are recorded with the generic protocols and found by port."""
from django.test import TestCase

from ..filtersets import DataFlowFilterSet
from ..models import DataFlow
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
