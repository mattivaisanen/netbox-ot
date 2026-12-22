from io import StringIO

from django.core.management import call_command
from django.db import connection
from django.test import TestCase

from dcim.models import Device
from extras.models import Bookmark

from ..models import Conduit, OTSystem
from .utils import Plant, flow, make_superuser


class PrepareUninstallTests(TestCase):
    def test_removes_rows_that_point_at_plugin_objects(self):
        plant = Plant()
        Bookmark.objects.create(user=make_superuser(), object=plant.machine)

        call_command('prepare_ot_uninstall', interactive=False, stdout=StringIO())
        self.assertFalse(Bookmark.objects.exists())
        self.assertTrue(OTSystem.objects.filter(pk=plant.machine.pk).exists())
        # NetBox's own objects stay.
        self.assertTrue(plant.plc.__class__.objects.filter(pk=plant.plc.pk).exists())


class RemoveTablesTests(TestCase):
    """The documented uninstall, on an installation with data in it."""

    def test_tables_are_dropped_with_data_in_them(self):
        # The test is one transaction, undone afterwards. Checking constraints
        # right away lets the migrations alter tables inside it.
        with connection.cursor() as cursor:
            cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
        plant = Plant()
        Conduit.objects.create(name='C1', zone_a=plant.cell, zone_b=plant.operations).enforced_by.add(plant.gateway)
        flow(plant.server, plant.machine)

        call_command('prepare_ot_uninstall', interactive=False, stdout=StringIO())
        call_command('migrate', 'netbox_ot', 'zero', interactive=False, verbosity=0)
        self.assertFalse([name for name in connection.introspection.table_names() if name.startswith('netbox_ot_')])
        self.assertTrue(Device.objects.filter(pk=plant.server.pk).exists())
