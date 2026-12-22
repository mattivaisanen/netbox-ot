"""
What the plugin adds to NetBox's own pages, so OT is documented from the
page a person is already on:

- device and virtual machine: a card with its OT system, zones and the
  conduits it enforces, with Add to OT system and Add conduit; and a Data
  flows tab (views.MemberFlowsView);
- prefix: its zone with Set zone, and the system whose internal network it
  is in; the prefix list gets a Set zone button for the prefixes it shows;
- VRF: the systems using it as their internal network;
- location: an Add OT system button, and an "OT systems" tab
  (views.LocationOTSystemsView);
- the plugin's own zone list, while empty: Create starter zones.
"""
from urllib.parse import urlencode

from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext as _

from netbox.plugins import PluginTemplateExtension

from . import public
from .access import Access
from .models import Conduit, OTSystem, Zone, ZonePrefix
from .zones import ZoneResolver

TEMPLATE = 'netbox_ot/inc/core_card.html'


def _can_view(context):
    return context['request'].user.has_perm('netbox_ot.view_otsystem')


def _url(name, **params):
    return f"{reverse(f'plugins:netbox_ot:{name}')}?{urlencode(params)}"


def _button(url, label, icon='mdi-plus-thick'):
    return format_html(
        '<a href="{}" class="btn btn-primary"><i class="mdi {}" aria-hidden="true"></i> {}</a>', url, icon, label,
    )


class MemberCard(PluginTemplateExtension):
    models = ['dcim.device', 'virtualization.virtualmachine']

    def right_page(self):
        if not _can_view(self.context):
            return ''
        obj = self.context['object']
        user = self.context['request'].user
        access = Access(user)
        system = access.shown(public.system_of(obj))
        zones = sorted(access.visible(ZoneResolver().zones_of(obj)), key=str)
        is_device = obj._meta.model_name == 'device'
        conduits = list(Conduit.objects.restrict(user, 'view').filter(enforced_by=obj)) if is_device else []
        if system is None and not zones and not conduits:
            return ''
        add_to_system_url = add_conduit_url = None
        if system is None and user.has_perm('netbox_ot.change_otsystem'):
            add_to_system_url = reverse(f'plugins:netbox_ot:{obj._meta.model_name}_add_to_system', args=[obj.pk])
        # A device with addresses in two zones sits on a zone boundary: likely a firewall.
        if is_device and (len(zones) > 1 or conduits) and user.has_perm('netbox_ot.add_conduit'):
            params = {'enforced_by': obj.pk, 'return_url': obj.get_absolute_url()}
            if len(zones) == 2:
                params.update(zone_a=zones[0].pk, zone_b=zones[1].pk)
            add_conduit_url = _url('conduit_add', **params)
        return self.render(TEMPLATE, extra_context={
            'system': system, 'zones': zones, 'conduits': conduits,
            'add_to_system_url': add_to_system_url, 'add_conduit_url': add_conduit_url,
        })


class PrefixCard(PluginTemplateExtension):
    models = ['ipam.prefix']

    def right_page(self):
        if not _can_view(self.context):
            return ''
        prefix = self.context['object']
        user = self.context['request'].user
        membership = ZonePrefix.objects.filter(prefix=prefix).select_related('zone').first()
        zone = membership.zone if membership else ZoneResolver().zone_of_prefix(prefix)
        zone = Access(user).shown(zone)
        systems = OTSystem.objects.restrict(user, 'view').filter(internal_network=prefix.vrf_id) \
            if prefix.vrf_id else OTSystem.objects.none()
        set_zone_url = None
        if user.has_perm('netbox_ot.change_zone'):
            set_zone_url = _url('prefix_set_zone', id=prefix.pk, return_url=prefix.get_absolute_url())
        return self.render(TEMPLATE, extra_context={
            'zones': [zone] if zone else [], 'zone_inherited': zone and membership is None, 'systems': systems,
            'show_zone': True, 'set_zone_url': set_zone_url,
        })


class PrefixListButtons(PluginTemplateExtension):
    """Set zone for every prefix the list shows, filters and all."""
    models = ['ipam.prefix']

    def list_buttons(self):
        request = self.context['request']
        if not request.user.has_perm('netbox_ot.change_zone'):
            return ''
        params = {key: value for key, value in request.GET.lists() if key not in ('page', 'per_page', 'sort')}
        query = urlencode({**params, 'return_url': request.get_full_path()}, doseq=True)
        return _button(f"{reverse('plugins:netbox_ot:prefix_set_zone')}?{query}", _('Set zone'), 'mdi-shield-outline')


class VRFCard(PluginTemplateExtension):
    models = ['ipam.vrf']

    def right_page(self):
        if not _can_view(self.context):
            return ''
        systems = OTSystem.objects.restrict(self.context['request'].user, 'view').filter(
            internal_network=self.context['object'],
        )
        if not systems.exists():
            return ''
        return self.render(TEMPLATE, extra_context={'systems': systems})


class LocationButtons(PluginTemplateExtension):
    """Add OT system, with the site and location filled in."""
    models = ['dcim.location']

    def buttons(self):
        if not self.context['request'].user.has_perm('netbox_ot.add_otsystem'):
            return ''
        location = self.context['object']
        url = _url('otsystem_add', site=location.site_id, location=location.pk, return_url=location.get_absolute_url())
        return _button(url, _('Add OT system'))


class StarterZonesButton(PluginTemplateExtension):
    """Create starter zones, offered only while there are no zones at all."""
    models = ['netbox_ot.zone']

    def list_buttons(self):
        if not self.context['request'].user.has_perm('netbox_ot.add_zone') or Zone.objects.exists():
            return ''
        return self.render('netbox_ot/inc/starter_zones_button.html')


template_extensions = (MemberCard, PrefixCard, PrefixListButtons, VRFCard, LocationButtons, StarterZonesButton)
