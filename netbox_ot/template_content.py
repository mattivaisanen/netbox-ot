"""
What the plugin adds to NetBox's own pages, as a small card in the right
column:

- device and virtual machine: its OT system and zones;
- prefix: its zone, and the system whose internal network it is in;
- VRF: the systems using it as their internal network.

A location gets an "OT systems" tab instead (views.LocationOTSystemsView).
"""
from netbox.plugins import PluginTemplateExtension

from . import public
from .models import OTSystem, ZonePrefix
from .zones import ZoneResolver

TEMPLATE = 'netbox_ot/inc/core_card.html'


def _can_view(context):
    return context['request'].user.has_perm('netbox_ot.view_otsystem')


class MemberCard(PluginTemplateExtension):
    models = ['dcim.device', 'virtualization.virtualmachine']

    def right_page(self):
        if not _can_view(self.context):
            return ''
        obj = self.context['object']
        system = public.system_of(obj)
        zones = sorted(ZoneResolver().zones_of(obj), key=str)
        if system is None and not zones:
            return ''
        return self.render(TEMPLATE, extra_context={'system': system, 'zones': zones})


class PrefixCard(PluginTemplateExtension):
    models = ['ipam.prefix']

    def right_page(self):
        if not _can_view(self.context):
            return ''
        prefix = self.context['object']
        membership = ZonePrefix.objects.filter(prefix=prefix).select_related('zone').first()
        zone = membership.zone if membership else ZoneResolver().zone_of_prefix(prefix)
        systems = OTSystem.objects.filter(internal_network=prefix.vrf_id) if prefix.vrf_id else OTSystem.objects.none()
        if zone is None and not systems.exists():
            return ''
        return self.render(TEMPLATE, extra_context={
            'zones': [zone] if zone else [], 'zone_inherited': membership is None, 'systems': systems,
        })


class VRFCard(PluginTemplateExtension):
    models = ['ipam.vrf']

    def right_page(self):
        if not _can_view(self.context):
            return ''
        systems = OTSystem.objects.filter(internal_network=self.context['object'])
        if not systems.exists():
            return ''
        return self.render(TEMPLATE, extra_context={'systems': systems})


template_extensions = (MemberCard, PrefixCard, VRFCard)
