from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from extras.models import Bookmark

from ..models import OTSystem
from .utils import Plant, make_superuser


class PrepareUninstallTests(TestCase):
    def test_removes_rows_that_point_at_plugin_objects(self):
        plant = Plant()
        Bookmark.objects.create(user=make_superuser(), object=plant.machine)

        call_command('prepare_ot_uninstall', interactive=False, stdout=StringIO())
        self.assertFalse(Bookmark.objects.exists())
        self.assertTrue(OTSystem.objects.filter(pk=plant.machine.pk).exists())
        # NetBox's own objects stay.
        self.assertTrue(plant.plc.__class__.objects.filter(pk=plant.plc.pk).exists())
