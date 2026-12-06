from django.contrib import messages
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Count
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.generic import View

from dcim.models import Location
from ipam.models import VRF, IPAddress, Prefix
from netbox.views import generic
from utilities.views import ConditionalLoginRequiredMixin, ViewTab, register_model_view

from . import filtersets, findings, forms, tables, topology
from .choices import PurposeChoices
from .filtersets import flows_at_systems_q
from .models import Conduit, DataFlow, OTSystem, Protocol, SystemKind, Zone, with_flow_count
from .paths import skips_level
from .zones import ZoneResolver


def _contacts_by_role(obj):
    """The object's contacts, ordered by role, for the overview card."""
    return obj.contacts.select_related('contact', 'role').order_by('role__name', 'priority', 'contact__name')


#
# System kinds and protocols
#

@register_model_view(SystemKind, 'list', path='', detail=False)
class SystemKindListView(generic.ObjectListView):
    queryset = SystemKind.objects.annotate(system_count=Count('systems'))
    filterset = filtersets.SystemKindFilterSet
    filterset_form = forms.SystemKindFilterForm
    table = tables.SystemKindTable


@register_model_view(SystemKind)
class SystemKindView(generic.ObjectView):
    queryset = SystemKind.objects.all()
    template_name = 'netbox_ot/list_entry.html'

    def get_extra_context(self, request, instance):
        return {
            'count': instance.systems.restrict(request.user, 'view').count(),
            'count_label': _('OT systems'),
            'count_url': f"{reverse('plugins:netbox_ot:otsystem_list')}?kind_id={instance.pk}",
        }


@register_model_view(SystemKind, 'add', detail=False)
@register_model_view(SystemKind, 'edit')
class SystemKindEditView(generic.ObjectEditView):
    queryset = SystemKind.objects.all()
    form = forms.SystemKindForm


@register_model_view(SystemKind, 'delete')
class SystemKindDeleteView(generic.ObjectDeleteView):
    queryset = SystemKind.objects.all()


@register_model_view(SystemKind, 'bulk_import', path='import', detail=False)
class SystemKindBulkImportView(generic.BulkImportView):
    queryset = SystemKind.objects.all()
    model_form = forms.SystemKindImportForm


@register_model_view(SystemKind, 'bulk_edit', path='edit', detail=False)
class SystemKindBulkEditView(generic.BulkEditView):
    queryset = SystemKind.objects.all()
    filterset = filtersets.SystemKindFilterSet
    table = tables.SystemKindTable
    form = forms.SystemKindBulkEditForm


@register_model_view(SystemKind, 'bulk_delete', path='delete', detail=False)
class SystemKindBulkDeleteView(generic.BulkDeleteView):
    queryset = SystemKind.objects.all()
    filterset = filtersets.SystemKindFilterSet
    table = tables.SystemKindTable


@register_model_view(Protocol, 'list', path='', detail=False)
class ProtocolListView(generic.ObjectListView):
    queryset = Protocol.objects.annotate(flow_count=Count('data_flows'))
    filterset = filtersets.ProtocolFilterSet
    filterset_form = forms.ProtocolFilterForm
    table = tables.ProtocolTable


@register_model_view(Protocol)
class ProtocolView(generic.ObjectView):
    queryset = Protocol.objects.all()
    template_name = 'netbox_ot/list_entry.html'

    def get_extra_context(self, request, instance):
        return {
            'count': instance.data_flows.restrict(request.user, 'view').count(),
            'count_label': _('Data flows'),
            'count_url': f"{reverse('plugins:netbox_ot:dataflow_list')}?protocol_id={instance.pk}",
        }


@register_model_view(Protocol, 'add', detail=False)
@register_model_view(Protocol, 'edit')
class ProtocolEditView(generic.ObjectEditView):
    queryset = Protocol.objects.all()
    form = forms.ProtocolForm


@register_model_view(Protocol, 'delete')
class ProtocolDeleteView(generic.ObjectDeleteView):
    queryset = Protocol.objects.all()


@register_model_view(Protocol, 'bulk_import', path='import', detail=False)
class ProtocolBulkImportView(generic.BulkImportView):
    queryset = Protocol.objects.all()
    model_form = forms.ProtocolImportForm


@register_model_view(Protocol, 'bulk_edit', path='edit', detail=False)
class ProtocolBulkEditView(generic.BulkEditView):
    queryset = Protocol.objects.all()
    filterset = filtersets.ProtocolFilterSet
    table = tables.ProtocolTable
    form = forms.ProtocolBulkEditForm


@register_model_view(Protocol, 'bulk_delete', path='delete', detail=False)
class ProtocolBulkDeleteView(generic.BulkDeleteView):
    queryset = Protocol.objects.all()
    filterset = filtersets.ProtocolFilterSet
    table = tables.ProtocolTable


#
# OT systems
#

@register_model_view(OTSystem, 'list', path='', detail=False)
class OTSystemListView(generic.ObjectListView):
    queryset = OTSystem.objects.select_related('kind', 'site', 'location', 'vendor', 'tenant').annotate(
        device_count=Count('device_memberships', distinct=True),
    ).prefetch_related('tags')
    filterset = filtersets.OTSystemFilterSet
    filterset_form = forms.OTSystemFilterForm
    table = tables.OTSystemTable


@register_model_view(OTSystem)
class OTSystemView(generic.ObjectView):
    queryset = OTSystem.objects.select_related('site', 'location', 'vendor', 'internal_network', 'gateway', 'tenant')

    def get_extra_context(self, request, instance):
        resolver = ZoneResolver()
        flows = DataFlow.objects.filter(flows_at_systems_q([instance]))
        flow_findings = [
            (flow, key, detail) for flow, key, detail in findings.check_flows(flows.exclude(status='retired'), resolver)
        ]
        return {
            'contacts': _contacts_by_role(instance),
            'zones': sorted(resolver.system_zones(instance.pk), key=lambda zone: (zone.level_rank, zone.name)),
            'member_count': instance.devices.count() + instance.virtual_machines.count(),
            'flow_count': flows.count(),
            'remote_accesses': remote_access_flows([instance]).prefetch_related('source', 'target'),
            # What this system needs: targets of its production flows.
            'dependencies': [
                flow.target for flow in DataFlow.objects.filter(
                    flows_at_systems_q([instance], ends=('source',)), needed_for_production=True,
                ).prefetch_related('target')
            ],
            'findings': findings.as_rows(
                [(instance, key, '') for key in findings.system_findings(instance)] + flow_findings
            ),
        }


@register_model_view(OTSystem, 'add', detail=False)
@register_model_view(OTSystem, 'edit')
class OTSystemEditView(generic.ObjectEditView):
    queryset = OTSystem.objects.all()
    form = forms.OTSystemForm


@register_model_view(OTSystem, 'delete')
class OTSystemDeleteView(generic.ObjectDeleteView):
    queryset = OTSystem.objects.all()


@register_model_view(OTSystem, 'bulk_import', path='import', detail=False)
class OTSystemBulkImportView(generic.BulkImportView):
    queryset = OTSystem.objects.all()
    model_form = forms.OTSystemImportForm


@register_model_view(OTSystem, 'bulk_edit', path='edit', detail=False)
class OTSystemBulkEditView(generic.BulkEditView):
    queryset = OTSystem.objects.all()
    filterset = filtersets.OTSystemFilterSet
    table = tables.OTSystemTable
    form = forms.OTSystemBulkEditForm


@register_model_view(OTSystem, 'bulk_delete', path='delete', detail=False)
class OTSystemBulkDeleteView(generic.BulkDeleteView):
    queryset = OTSystem.objects.all()
    filterset = filtersets.OTSystemFilterSet
    table = tables.OTSystemTable


def _member_count(system):
    return system.device_memberships.count() + system.vm_memberships.count()


@register_model_view(OTSystem, 'members', path='network')
class OTSystemMembersView(generic.ObjectView):
    """The Network tab: each member with its role, addresses and zone, and the system's NAT."""
    queryset = OTSystem.objects.all()
    template_name = 'netbox_ot/otsystem_members.html'
    tab = ViewTab(label=gettext_lazy('Network'), badge=_member_count, weight=500)

    def get_extra_context(self, request, instance):
        resolver = ZoneResolver()
        members = [
            *instance.devices.select_related('role', 'device_type__manufacturer', 'platform'),
            *instance.virtual_machines.select_related('role', 'platform'),
        ]
        device_ids = [m.pk for m in members if m._meta.model_name == 'device']
        vm_ids = [m.pk for m in members if m._meta.model_name == 'virtualmachine']
        resolver.prime(device_ids=device_ids, vm_ids=vm_ids)
        addresses = IPAddress.objects.filter(interface__device_id__in=device_ids).select_related('vrf', 'nat_inside')
        vm_addresses = IPAddress.objects.filter(vminterface__virtual_machine_id__in=vm_ids).select_related('vrf')
        by_member = {}
        for ip in addresses.prefetch_related('assigned_object'):
            by_member.setdefault(('device', ip.assigned_object.device_id), []).append(ip)
        for ip in vm_addresses.prefetch_related('assigned_object'):
            by_member.setdefault(('virtualmachine', ip.assigned_object.virtual_machine_id), []).append(ip)

        def internal(ip):
            return bool(instance.internal_network_id) and ip.vrf_id == instance.internal_network_id

        rows = []
        for member in members:
            ips = by_member.get((member._meta.model_name, member.pk), [])
            rows.append({
                'object': member,
                'internal': [ip for ip in ips if internal(ip)],
                'plant': [ip for ip in ips if not internal(ip)],
                'zones': sorted(resolver.zones_of(member), key=lambda zone: (zone.level_rank, zone.name)),
                'is_gateway': member.pk == instance.gateway_id and member._meta.model_name == 'device',
            })
        # 1:1 NAT: plant addresses whose "NAT (inside)" is one of the members' internal addresses.
        member_ips = [ip.pk for ips in by_member.values() for ip in ips]
        nat = IPAddress.objects.filter(nat_inside_id__in=member_ips).select_related('nat_inside', 'vrf')
        return {
            'rows': rows,
            'nat': nat,
            'internal_prefixes': Prefix.objects.filter(vrf=instance.internal_network) if instance.internal_network_id
            else Prefix.objects.none(),
        }


@register_model_view(OTSystem, 'topology')
class OTSystemTopologyView(generic.ObjectView):
    queryset = OTSystem.objects.all()
    template_name = 'netbox_ot/otsystem_topology.html'
    tab = ViewTab(label=gettext_lazy('Topology'), weight=510)

    def get_extra_context(self, request, instance):
        return {'topology': topology.system_topology(instance)}


@register_model_view(OTSystem, 'flows', path='data-flows')
class OTSystemFlowsView(generic.ObjectChildrenView):
    queryset = OTSystem.objects.all()
    child_model = DataFlow
    table = tables.DataFlowTable
    filterset = filtersets.DataFlowFilterSet
    filterset_form = forms.DataFlowFilterForm
    template_name = 'netbox_ot/otsystem_flows.html'
    tab = ViewTab(
        label=gettext_lazy('Data flows'), weight=520, permission='netbox_ot.view_dataflow',
        badge=lambda system: DataFlow.objects.filter(flows_at_systems_q([system])).count(),
    )

    def get_children(self, request, parent):
        return DataFlow.objects.restrict(request.user, 'view').filter(
            flows_at_systems_q([parent]),
        ).select_related('target_address').prefetch_related('source', 'target', 'via', 'tags')

    def get_extra_context(self, request, instance):
        return {'system_type': ContentType.objects.get_for_model(OTSystem)}


def remote_access_flows(systems):
    """Data flows with the remote access purpose at the systems or their members."""
    return DataFlow.objects.filter(flows_at_systems_q(systems), purpose=PurposeChoices.REMOTE_ACCESS)


@register_model_view(OTSystem, 'remote_access', path='remote-access')
class OTSystemRemoteAccessView(generic.ObjectChildrenView):
    """Remote access is a data flow with that purpose; this tab lists the system's."""
    queryset = OTSystem.objects.all()
    child_model = DataFlow
    table = tables.RemoteAccessTable
    filterset = filtersets.DataFlowFilterSet
    filterset_form = forms.DataFlowFilterForm
    template_name = 'netbox_ot/otsystem_remoteaccess.html'
    tab = ViewTab(
        label=gettext_lazy('Remote access'), weight=530, permission='netbox_ot.view_dataflow',
        badge=lambda system: remote_access_flows([system]).count(),
    )

    def get_children(self, request, parent):
        return remote_access_flows([parent]).restrict(request.user, 'view').select_related(
            'target_address',
        ).prefetch_related('source', 'target', 'via', 'tags')

    def get_extra_context(self, request, instance):
        return {'system_type': ContentType.objects.get_for_model(OTSystem)}


class InternalNetworkView(ConditionalLoginRequiredMixin, View):
    """
    Create internal network: the VRF, its prefix and the prefix's zone in one
    step, and set it as the system's internal network. Reused machine
    addresses stay apart because each machine gets its own VRF.
    """
    template_name = 'netbox_ot/internal_network.html'

    def _allowed(self, request, system):
        user = request.user
        return all((
            user.has_perm('netbox_ot.change_otsystem', system),
            user.has_perm('ipam.add_vrf'),
            user.has_perm('ipam.add_prefix'),
        ))

    def get(self, request, pk):
        system = get_object_or_404(OTSystem.objects.restrict(request.user, 'view'), pk=pk)
        if not self._allowed(request, system):
            return HttpResponseForbidden()
        zones = ZoneResolver().zones_of(system)
        form = forms.InternalNetworkForm(initial={
            'vrf_name': f'{system.name}-internal',
            'zone': next(iter(zones)).pk if len(zones) == 1 else None,
        })
        return render(request, self.template_name, {'object': system, 'form': form})

    def post(self, request, pk):
        system = get_object_or_404(OTSystem.objects.restrict(request.user, 'view'), pk=pk)
        if not self._allowed(request, system):
            return HttpResponseForbidden()
        form = forms.InternalNetworkForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {'object': system, 'form': form})
        zone = form.cleaned_data['zone']
        if zone and not request.user.has_perm('netbox_ot.change_zone', zone):
            form.add_error('zone', _('You may not change this zone.'))
            return render(request, self.template_name, {'object': system, 'form': form})
        with transaction.atomic():
            vrf = VRF(name=form.cleaned_data['vrf_name'], description=_('Internal network of {system}').format(
                system=system.name,
            ))
            vrf.full_clean()
            vrf.save()
            prefix = Prefix(prefix=form.cleaned_data['prefix'], vrf=vrf, scope=system.location or system.site)
            prefix.full_clean()
            prefix.save()
            if zone:
                zone.snapshot()
                zone.prefixes.add(prefix)
            system.snapshot()
            system.internal_network = vrf
            system.save()
        messages.success(request, _('Created VRF {vrf} with prefix {prefix}.').format(vrf=vrf, prefix=prefix))
        return redirect(system.get_absolute_url())


#
# Zones
#

@register_model_view(Zone, 'list', path='', detail=False)
class ZoneListView(generic.ObjectListView):
    queryset = Zone.objects.prefetch_related('prefixes', 'tags')
    filterset = filtersets.ZoneFilterSet
    filterset_form = forms.ZoneFilterForm
    table = tables.ZoneTable


@register_model_view(Zone)
class ZoneView(generic.ObjectView):
    queryset = Zone.objects.all()

    def get_extra_context(self, request, instance):
        conduits = Conduit.objects.restrict(request.user, 'view').filter(zone_a=instance) | \
            Conduit.objects.restrict(request.user, 'view').filter(zone_b=instance)
        conduit_table = tables.ConduitTable(
            with_flow_count(conduits).select_related('zone_a', 'zone_b'),
            exclude=('pk',), orderable=False,
        )
        resolver = ZoneResolver()
        systems = OTSystem.objects.restrict(request.user, 'view')
        resolver.prime_systems(systems.values_list('pk', flat=True))
        in_zone = [system for system in systems if instance in resolver.system_zones(system.pk)]
        system_table = tables.OTSystemTable(in_zone, exclude=('pk',), orderable=False)
        prefixes = instance.prefixes.restrict(request.user, 'view').select_related('vrf')
        return {'conduit_table': conduit_table, 'system_table': system_table, 'prefixes': prefixes}


@register_model_view(Zone, 'add', detail=False)
@register_model_view(Zone, 'edit')
class ZoneEditView(generic.ObjectEditView):
    queryset = Zone.objects.all()
    form = forms.ZoneForm


@register_model_view(Zone, 'delete')
class ZoneDeleteView(generic.ObjectDeleteView):
    queryset = Zone.objects.all()


@register_model_view(Zone, 'bulk_import', path='import', detail=False)
class ZoneBulkImportView(generic.BulkImportView):
    queryset = Zone.objects.all()
    model_form = forms.ZoneImportForm


@register_model_view(Zone, 'bulk_edit', path='edit', detail=False)
class ZoneBulkEditView(generic.BulkEditView):
    queryset = Zone.objects.all()
    filterset = filtersets.ZoneFilterSet
    table = tables.ZoneTable
    form = forms.ZoneBulkEditForm


@register_model_view(Zone, 'bulk_delete', path='delete', detail=False)
class ZoneBulkDeleteView(generic.BulkDeleteView):
    queryset = Zone.objects.all()
    filterset = filtersets.ZoneFilterSet
    table = tables.ZoneTable


#
# Conduits
#

@register_model_view(Conduit, 'list', path='', detail=False)
class ConduitListView(generic.ObjectListView):
    queryset = with_flow_count(
        Conduit.objects.select_related('zone_a', 'zone_b').prefetch_related('enforced_by', 'tags'),
    )
    filterset = filtersets.ConduitFilterSet
    filterset_form = forms.ConduitFilterForm
    table = tables.ConduitTable


@register_model_view(Conduit)
class ConduitView(generic.ObjectView):
    queryset = Conduit.objects.select_related('zone_a', 'zone_b')

    def get_extra_context(self, request, instance):
        # Every flow whose confirmed path passes this conduit: what a firewall owner reviews.
        flows = DataFlow.objects.restrict(request.user, 'view').filter(path__contains=[instance.pk])
        flow_table = tables.DataFlowTable(
            flows.prefetch_related('source', 'target', 'via'), exclude=('pk',), orderable=False,
        )
        rows = [(instance, findings.CONDUIT_SKIPS_LEVEL, '')] if skips_level(instance) else []
        return {'flow_table': flow_table, 'findings': findings.as_rows(rows)}


@register_model_view(Conduit, 'add', detail=False)
@register_model_view(Conduit, 'edit')
class ConduitEditView(generic.ObjectEditView):
    queryset = Conduit.objects.all()
    form = forms.ConduitForm


@register_model_view(Conduit, 'delete')
class ConduitDeleteView(generic.ObjectDeleteView):
    queryset = Conduit.objects.all()


@register_model_view(Conduit, 'bulk_import', path='import', detail=False)
class ConduitBulkImportView(generic.BulkImportView):
    queryset = Conduit.objects.all()
    model_form = forms.ConduitImportForm


@register_model_view(Conduit, 'bulk_edit', path='edit', detail=False)
class ConduitBulkEditView(generic.BulkEditView):
    queryset = Conduit.objects.all()
    filterset = filtersets.ConduitFilterSet
    table = tables.ConduitTable
    form = forms.ConduitBulkEditForm


@register_model_view(Conduit, 'bulk_delete', path='delete', detail=False)
class ConduitBulkDeleteView(generic.BulkDeleteView):
    queryset = Conduit.objects.all()
    filterset = filtersets.ConduitFilterSet
    table = tables.ConduitTable


#
# Data flows
#

@register_model_view(DataFlow, 'list', path='', detail=False)
class DataFlowListView(generic.ObjectListView):
    queryset = DataFlow.objects.select_related('protocol', 'target_address').prefetch_related(
        'source', 'target', 'via', 'tags',
    )
    filterset = filtersets.DataFlowFilterSet
    filterset_form = forms.DataFlowFilterForm
    table = tables.DataFlowTable


@register_model_view(DataFlow)
class DataFlowView(generic.ObjectView):
    queryset = DataFlow.objects.select_related('target_address')

    def get_extra_context(self, request, instance):
        resolver = ZoneResolver()
        source_zones, target_zones = resolver.flow_zones(instance)
        route = resolver.route(instance)
        return {
            'source_zones': sorted(source_zones, key=str),
            'target_zones': sorted(target_zones, key=str),
            'route': route,
            'steps': path_steps(route.legs(), instance.via),
            'add_conduit_url': add_conduit_url(route, instance),
            'findings': findings.as_rows([(instance, key, detail) for key, detail in findings.flow_findings(route)]),
            'contacts': _contacts_by_role(instance),
        }


def path_steps(legs, via):
    """
    The zones and conduits of a path in one list for the flow page, with the
    via between legs: [{'zone': ...}, {'conduit': ...}, {'via': ...}, ...].
    """
    steps = []
    for number, leg in enumerate(legs or ()):
        if number:
            steps.append({'via': via})
        for item in leg:
            kind = 'conduit' if isinstance(item, Conduit) else 'zone'
            # A leg starts in the zone the last one ended in; show it once.
            if kind == 'zone' and steps and steps[-1].get('zone') == item:
                continue
            if kind == 'zone' and len(steps) > 1 and 'via' in steps[-1] and steps[-2].get('zone') == item:
                continue
            steps.append({kind: item})
    return steps


def add_conduit_url(route, flow):
    """A link to a new conduit for a flow with no route, the zones filled in where each end has one."""
    if not route.needed or route.suggestion is not None:
        return None
    params = {'return_url': flow.get_absolute_url()}
    source, target = route.waypoints[0], route.waypoints[-1]
    if len(source) == 1 and len(target) == 1:
        params.update(zone_a=next(iter(source)).pk, zone_b=next(iter(target)).pk)
    return f"{reverse('plugins:netbox_ot:conduit_add')}?{urlencode(params)}"


class DataFlowConfirmPathView(ConditionalLoginRequiredMixin, View):
    """Confirm path: store the suggested path as the one a person vouched for."""

    def post(self, request, pk):
        flow = get_object_or_404(DataFlow.objects.restrict(request.user, 'change'), pk=pk)
        route = ZoneResolver().route(flow)
        if route.suggestion is None:
            messages.error(request, _('No conduits lead to the target, so there is no path to confirm.'))
            return redirect(flow.get_absolute_url())
        flow.snapshot()
        flow.confirm_path(route.suggestion, request.user)
        flow.save()
        messages.success(request, _('Path confirmed.'))
        return redirect(flow.get_absolute_url())


@register_model_view(DataFlow, 'add', detail=False)
@register_model_view(DataFlow, 'edit')
class DataFlowEditView(generic.ObjectEditView):
    queryset = DataFlow.objects.all()
    form = forms.DataFlowForm


@register_model_view(DataFlow, 'delete')
class DataFlowDeleteView(generic.ObjectDeleteView):
    queryset = DataFlow.objects.all()


@register_model_view(DataFlow, 'bulk_import', path='import', detail=False)
class DataFlowBulkImportView(generic.BulkImportView):
    queryset = DataFlow.objects.all()
    model_form = forms.DataFlowImportForm


@register_model_view(DataFlow, 'bulk_edit', path='edit', detail=False)
class DataFlowBulkEditView(generic.BulkEditView):
    queryset = DataFlow.objects.all()
    filterset = filtersets.DataFlowFilterSet
    table = tables.DataFlowTable
    form = forms.DataFlowBulkEditForm


@register_model_view(DataFlow, 'bulk_delete', path='delete', detail=False)
class DataFlowBulkDeleteView(generic.BulkDeleteView):
    queryset = DataFlow.objects.all()
    filterset = filtersets.DataFlowFilterSet
    table = tables.DataFlowTable


#
# The OT tab on a location: the systems in that cell, line or hall
#

def _systems_at(location):
    return OTSystem.objects.filter(location__in=location.get_descendants(include_self=True))


@register_model_view(Location, 'ot_systems', path='ot-systems')
class LocationOTSystemsView(generic.ObjectChildrenView):
    queryset = Location.objects.all()
    child_model = OTSystem
    table = tables.OTSystemTable
    filterset = filtersets.OTSystemFilterSet
    filterset_form = forms.OTSystemFilterForm
    template_name = 'netbox_ot/location_ot.html'
    tab = ViewTab(
        label=gettext_lazy('OT systems'), weight=2100, permission='netbox_ot.view_otsystem', hide_if_empty=True,
        badge=lambda location: _systems_at(location).count(),
    )

    def get_children(self, request, parent):
        return _systems_at(parent).restrict(request.user, 'view').select_related(
            'site', 'location', 'vendor', 'tenant',
        ).annotate(device_count=Count('device_memberships', distinct=True)).prefetch_related('tags')

    def get_extra_context(self, request, instance):
        systems = list(_systems_at(instance).restrict(request.user, 'view'))
        zone_map = topology.zone_map(systems)
        # Only the zones these systems are in, and the crossings of their own flows.
        zone_map['bands'] = [band for band in zone_map['bands'] if band.systems]
        zones = {band.zone.pk for band in zone_map['bands']}
        zone_map['skipping'] = [conduit for conduit in zone_map['skipping'] if conduit.zone_ids & zones]
        own = set()
        if systems:
            own = set(DataFlow.objects.filter(flows_at_systems_q(systems)).values_list('pk', flat=True))
        zone_map['crossings'] = [row for row in zone_map['crossings'] if row.object.pk in own]
        return {'zone_map': zone_map}
