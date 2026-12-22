from django.contrib import messages
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.generic import View

from dcim.models import Device, Location
from ipam.filtersets import PrefixFilterSet
from ipam.models import VRF, IPAddress, Prefix
from netbox.views import generic
from utilities.exceptions import PermissionsViolation
from utilities.views import ConditionalLoginRequiredMixin, GetReturnURLMixin, ViewTab, register_model_view
from virtualization.models import VirtualMachine

from . import documentation, filtersets, findings, forms, public, tables, topology
from .access import HIDDEN, Access
from .choices import FlowStatusChoices, PurposeChoices, ZoneLevelChoices
from .filtersets import flows_at_systems_q
from .models import Conduit, DataFlow, OTSystem, Protocol, SystemKind, Zone, ZonePrefix, with_flow_count
from .paths import skips_level
from .zones import ZoneResolver

#: The plugin's mental model, said once under the title of each plant network list.
MODEL_SENTENCE = gettext_lazy('Zones group networks, conduits connect zones, and data flows go through '
                              'conduits.')


class IntroListView(generic.ObjectListView):
    """A list with one line under its title saying what the objects are."""
    template_name = 'netbox_ot/object_list_intro.html'
    intro = ''

    def get_extra_context(self, request):
        return {'intro': f'{MODEL_SENTENCE} {self.intro}'}


def _viewable(relation, model, user):
    """prefetch_related() argument for a many-to-many field, holding only what the user may view."""
    return Prefetch(relation, queryset=model.objects.restrict(user, 'view'))


def _check_result(user, *checks):
    """
    Refuse a result outside the user's permission constraints, as NetBox's
    own forms do. Takes (permission, object) pairs; call it after saving,
    inside the transaction, so that everything is undone.
    """
    if not all(user.has_perm(permission, obj) for permission, obj in checks):
        raise PermissionsViolation()


def _contacts_by_role(obj, user):
    """The object's contacts the user may view, ordered by role, for the overview card."""
    assignments = obj.contacts.restrict(user, 'view').select_related('contact', 'role')
    return assignments.order_by('role__name', 'priority', 'contact__name')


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
        user = request.user
        resolver, access = ZoneResolver(), Access(user)
        all_flows = DataFlow.objects.filter(flows_at_systems_q([instance]))
        flows = list(all_flows.exclude(status=FlowStatusChoices.RETIRED).select_related(
            'target_address', 'protocol',
        ).prefetch_related('source', 'target', 'via'))
        resolver.prime_flows(flows)
        routes = {flow: resolver.route(flow) for flow in flows}
        zones = sorted(resolver.system_zones(instance.pk), key=lambda zone: (zone.level_rank, zone.name))
        remote_accesses = list(remote_access_flows([instance]).prefetch_related('source', 'target'))
        members = [*instance.devices.all(), *instance.virtual_machines.all()]
        return {
            'contacts': _contacts_by_role(instance, user),
            'zones': access.visible(zones),
            'member_count': len(access.visible(members)),
            'flow_count': all_flows.restrict(user, 'view').count(),
            'remote_accesses': access.visible(remote_accesses),
            'checklist': documentation.checklist(instance, members, zones, routes, remote_accesses, access),
            # What this system needs: targets of its production flows.
            'dependencies': [
                flow.target for flow in DataFlow.objects.restrict(user, 'view').filter(
                    flows_at_systems_q([instance], ends=('source',)), needed_for_production=True,
                ).prefetch_related('target')
            ],
            'findings': findings.as_rows(
                [(instance, key, '') for key in findings.system_findings(instance)]
                + [
                    (flow, key, detail)
                    for flow in access.visible(flows)
                    for key, detail in findings.flow_findings(routes[flow], access.name)
                ]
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
    """
    The Network tab: each member with its role, addresses and zone, and the
    system's NAT, as far as the user may view them.
    """
    queryset = OTSystem.objects.all()
    template_name = 'netbox_ot/otsystem_members.html'
    tab = ViewTab(label=gettext_lazy('Network'), badge=_member_count, weight=500)

    def get_extra_context(self, request, instance):
        user = request.user
        resolver, access = ZoneResolver(), Access(user)
        members = [
            *instance.devices.restrict(user, 'view').select_related('role', 'device_type__manufacturer', 'platform'),
            *instance.virtual_machines.restrict(user, 'view').select_related('role', 'platform'),
        ]
        device_ids = [m.pk for m in members if m._meta.model_name == 'device']
        vm_ids = [m.pk for m in members if m._meta.model_name == 'virtualmachine']
        resolver.prime(device_ids=device_ids, vm_ids=vm_ids)
        viewable_ips = IPAddress.objects.restrict(user, 'view')
        addresses = viewable_ips.filter(interface__device_id__in=device_ids).select_related('vrf', 'nat_inside')
        vm_addresses = viewable_ips.filter(vminterface__virtual_machine_id__in=vm_ids).select_related('vrf')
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
                'zones': sorted(
                    access.visible(resolver.zones_of(member)), key=lambda zone: (zone.level_rank, zone.name),
                ),
                'is_gateway': member.pk == instance.gateway_id and member._meta.model_name == 'device',
            })
        # 1:1 NAT: plant addresses whose "NAT (inside)" is one of the members' internal addresses.
        member_ips = [ip.pk for ips in by_member.values() for ip in ips]
        nat = viewable_ips.filter(nat_inside_id__in=member_ips).select_related('nat_inside', 'vrf')
        return {
            'rows': rows,
            'nat': nat,
            'internal_prefixes': Prefix.objects.restrict(user, 'view').filter(vrf=instance.internal_network)
            if instance.internal_network_id else Prefix.objects.none(),
        }


@register_model_view(OTSystem, 'topology')
class OTSystemTopologyView(generic.ObjectView):
    queryset = OTSystem.objects.all()
    template_name = 'netbox_ot/otsystem_topology.html'
    tab = ViewTab(label=gettext_lazy('Topology'), weight=510)

    def get_extra_context(self, request, instance):
        return {'topology': topology.system_topology(instance, Access(request.user))}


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
        ).select_related('target_address', 'protocol').prefetch_related('source', 'target', 'via', 'tags')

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
            'target_address', 'protocol',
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
        zones = Access(request.user).visible(ZoneResolver().zones_of(system))
        form = forms.InternalNetworkForm(initial={
            'vrf_name': f'{system.name}-internal',
            'zone': zones[0].pk if len(zones) == 1 else None,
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
            form.add_error('zone', _('You do not have permission to change this zone.'))
            return render(request, self.template_name, {'object': system, 'form': form})
        try:
            vrf, prefix = self._create(request.user, system, zone, form.cleaned_data)
        except PermissionsViolation:
            form.add_error(None, _('You do not have permission to add this VRF or prefix.'))
            return render(request, self.template_name, {'object': system, 'form': form})
        messages.success(request, _('The VRF {vrf} with the prefix {prefix} was '
                                    'created.').format(vrf=vrf, prefix=prefix))
        return redirect(system.get_absolute_url())

    @staticmethod
    def _create(user, system, zone, data):
        """Make the VRF and prefix and link them; returns both."""
        with transaction.atomic():
            vrf = VRF(name=data['vrf_name'], description=_('Internal network of {system}').format(
                system=system.name,
            ))
            vrf.full_clean()
            vrf.save()
            prefix = Prefix(prefix=data['prefix'], vrf=vrf, scope=system.location or system.site)
            prefix.full_clean()
            prefix.save()
            if zone:
                zone.snapshot()
                zone.prefixes.add(prefix)
            system.snapshot()
            system.internal_network = vrf
            system.save()
            _check_result(
                user, ('ipam.add_vrf', vrf), ('ipam.add_prefix', prefix), ('netbox_ot.change_otsystem', system),
                *([('netbox_ot.change_zone', zone)] if zone else []),
            )
        return vrf, prefix


#
# Zones
#

@register_model_view(Zone, 'list', path='', detail=False)
class ZoneListView(IntroListView):
    intro = gettext_lazy(
        'A zone is a group of networks with the same protection, for example one cell, the plant floor, the '
        'office or the internet.'
    )
    queryset = Zone.objects.prefetch_related('tags')
    filterset = filtersets.ZoneFilterSet
    filterset_form = forms.ZoneFilterForm
    table = tables.ZoneTable

    def get_table(self, data, request, *args, **kwargs):
        return super().get_table(
            data.prefetch_related(_viewable('prefixes', Prefix, request.user)), request, *args, **kwargs,
        )


@register_model_view(Zone)
class ZoneView(generic.ObjectView):
    queryset = Zone.objects.all()

    def get_extra_context(self, request, instance):
        conduits = Conduit.objects.restrict(request.user, 'view').filter(zone_a=instance) | \
            Conduit.objects.restrict(request.user, 'view').filter(zone_b=instance)
        conduit_table = tables.ConduitTable(
            with_flow_count(conduits).select_related('zone_a', 'zone_b').prefetch_related(
                _viewable('enforced_by', Device, request.user),
            ),
            exclude=('pk',), orderable=False,
        )
        resolver = ZoneResolver()
        systems = OTSystem.objects.restrict(request.user, 'view')
        resolver.prime_systems(systems.values_list('pk', flat=True))
        in_zone = [system for system in systems if instance in resolver.system_zones(system.pk)]
        system_table = tables.OTSystemTable(in_zone, exclude=('pk',), orderable=False)
        prefixes = instance.prefixes.restrict(request.user, 'view').select_related('vrf')
        # Findings about this zone's doors: conduits that skip the DMZ.
        rows = [
            (conduit, findings.CONDUIT_SKIPS_LEVEL, '')
            for conduit in conduits.select_related('zone_a', 'zone_b') if skips_level(conduit)
        ]
        return {
            'conduit_table': conduit_table, 'system_table': system_table, 'prefixes': prefixes,
            'findings': findings.as_rows(rows),
        }


class StarterZonesView(ConditionalLoginRequiredMixin, View):
    """
    Create starter zones: a common Purdue set for a plant with no zones yet.
    Each is an ordinary zone to rename or delete; zones whose name is taken
    are skipped.
    """
    ZONES = (
        (gettext_lazy('Internet'), ZoneLevelChoices.OUTSIDE),
        (gettext_lazy('Enterprise'), '4'),
        (gettext_lazy('Industrial DMZ'), ZoneLevelChoices.DMZ),
        (gettext_lazy('Site operations'), '3'),
        (gettext_lazy('Area control'), '2'),
    )

    def post(self, request):
        if not request.user.has_perm('netbox_ot.add_zone'):
            return HttpResponseForbidden()
        created = []
        try:
            with transaction.atomic():
                for name, level in self.ZONES:
                    if not Zone.objects.filter(name=str(name)).exists():
                        zone = Zone(name=str(name), level=level)
                        zone.full_clean()
                        zone.save()
                        created.append(zone)
                _check_result(request.user, *(('netbox_ot.add_zone', zone) for zone in created))
        except PermissionsViolation:
            messages.error(request, _('You do not have permission to create all of the default zones.'))
            return redirect('plugins:netbox_ot:zone_list')
        messages.success(
            request, _('Created zones: {count}. You can rename or delete them.').format(count=len(created)),
        )
        return redirect('plugins:netbox_ot:zone_list')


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
class ConduitListView(IntroListView):
    intro = gettext_lazy(
        'A conduit is a controlled connection between two neighboring zones, for example through a firewall. '
        'One data flow can pass through several conduits, and the plugin finds them automatically.'
    )
    queryset = with_flow_count(
        Conduit.objects.select_related('zone_a', 'zone_b').prefetch_related('tags'),
    )
    filterset = filtersets.ConduitFilterSet
    filterset_form = forms.ConduitFilterForm
    table = tables.ConduitTable

    def get_table(self, data, request, *args, **kwargs):
        return super().get_table(
            data.prefetch_related(_viewable('enforced_by', Device, request.user)), request, *args, **kwargs,
        )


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
        return {
            'flow_table': flow_table,
            'enforced_by': instance.enforced_by.restrict(request.user, 'view'),
            'findings': findings.as_rows(rows),
        }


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
class DataFlowListView(IntroListView):
    intro = gettext_lazy('A data flow shows which source connects to which target, with which protocol and '
                         'for what purpose.')
    queryset = DataFlow.objects.select_related('protocol', 'target_address').prefetch_related(
        'source', 'target', 'via', 'tags',
    )
    filterset = filtersets.DataFlowFilterSet
    filterset_form = forms.DataFlowFilterForm
    table = tables.DataFlowTable


@register_model_view(DataFlow)
class DataFlowView(generic.ObjectView):
    queryset = DataFlow.objects.select_related('target_address', 'protocol')

    def get_extra_context(self, request, instance):
        resolver, access = ZoneResolver(), Access(request.user)
        source_zones, target_zones = resolver.flow_zones(instance)
        route = resolver.route(instance)
        return {
            'source_zones': sorted(access.visible(source_zones), key=str),
            'target_zones': sorted(access.visible(target_zones), key=str),
            'route': route,
            'steps': visible_steps(path_steps(route.legs(), instance.via), access),
            'add_conduit_url': add_conduit_url(route, instance, access),
            'findings': findings.as_rows([
                (instance, key, detail) for key, detail in findings.flow_findings(route, access.name)
            ]),
            'contacts': _contacts_by_role(instance, request.user),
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


def visible_steps(steps, access):
    """path_steps() with hidden zones and conduits marked, and the devices that enforce each conduit."""
    shown = []
    for step in steps:
        if conduit := step.get('conduit'):
            conduit = access.shown(conduit)
            devices = [] if conduit is HIDDEN else access.visible(conduit.enforced_by.all())
            step = {'conduit': conduit, 'devices': devices}
        elif zone := step.get('zone'):
            step = {'zone': access.shown(zone)}
        shown.append(step)
    return shown


def add_conduit_url(route, flow, access):
    """A link to a new conduit for a flow with no route, the zones filled in where each end has one."""
    if not route.needed or route.suggestion is not None:
        return None
    params = {'return_url': flow.get_absolute_url()}
    source, target = route.waypoints[0], route.waypoints[-1]
    if len(source) == 1 and len(target) == 1 and len(access.visible([*source, *target])) == 2:
        params.update(zone_a=next(iter(source)).pk, zone_b=next(iter(target)).pk)
    return f"{reverse('plugins:netbox_ot:conduit_add')}?{urlencode(params)}"


class DataFlowConfirmPathView(ConditionalLoginRequiredMixin, View):
    """Confirm path: store the suggested path as the one a person vouched for."""

    def post(self, request, pk):
        flow = get_object_or_404(DataFlow.objects.restrict(request.user, 'change'), pk=pk)
        route = ZoneResolver().route(flow)
        if route.suggestion is None:
            messages.error(request, _('No conduits connect to the target, so there is no path to confirm.'))
            return redirect(flow.get_absolute_url())
        try:
            with transaction.atomic():
                flow.snapshot()
                flow.confirm_path(route.suggestion, request.user)
                flow.save()
                _check_result(request.user, ('netbox_ot.change_dataflow', flow))
        except PermissionsViolation:
            messages.error(request, _('You do not have permission to make this change.'))
            return redirect(flow.get_absolute_url())
        messages.success(request, _('The path was confirmed.'))
        return redirect(flow.get_absolute_url())


@register_model_view(DataFlow, 'add', detail=False)
@register_model_view(DataFlow, 'edit')
class DataFlowEditView(generic.ObjectEditView):
    queryset = DataFlow.objects.all()
    form = forms.DataFlowForm

    def _own_form(self, request, pk=None, **kwargs):
        """Remote access has its own form; send its Edit button there. Only for flows the user may change."""
        if pk and self.queryset.filter(pk=pk, purpose=PurposeChoices.REMOTE_ACCESS).exists():
            url = reverse('plugins:netbox_ot:dataflow_edit_remote_access', kwargs={'pk': pk})
            return redirect(f"{url}?{request.GET.urlencode()}" if request.GET else url)
        return None

    def get(self, request, *args, **kwargs):
        return self._own_form(request, **kwargs) or super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        return self._own_form(request, **kwargs) or super().post(request, *args, **kwargs)


@register_model_view(DataFlow, 'add_remote_access', path='add-remote-access', detail=False)
@register_model_view(DataFlow, 'edit_remote_access', path='edit-remote-access')
class RemoteAccessEditView(generic.ObjectEditView):
    """Add remote access: a data flow with the remote access purpose, with a form of its own."""
    queryset = DataFlow.objects.all()
    form = forms.RemoteAccessForm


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
# Entry points on NetBox's own pages
#

def flows_at_q(obj):
    """Q for data flows that start, end or pass via a device or virtual machine."""
    content_type = ContentType.objects.get_for_model(obj)
    return (
        Q(source_type=content_type, source_id=obj.pk) | Q(target_type=content_type, target_id=obj.pk)
        | Q(via_type=content_type, via_id=obj.pk)
    )


class MemberFlowsView(generic.ObjectChildrenView):
    """The Data flows tab on a device or VM, with Add data flow and Add remote access from it."""
    child_model = DataFlow
    table = tables.DataFlowTable
    filterset = filtersets.DataFlowFilterSet
    filterset_form = forms.DataFlowFilterForm
    template_name = 'netbox_ot/member_flows.html'
    tab = ViewTab(
        label=gettext_lazy('Data flows'), weight=2050, permission='netbox_ot.view_dataflow',
        badge=lambda obj: DataFlow.objects.filter(flows_at_q(obj)).count(),
    )

    def get_children(self, request, parent):
        return DataFlow.objects.restrict(request.user, 'view').filter(flows_at_q(parent)).select_related(
            'protocol', 'target_address',
        ).prefetch_related('source', 'target', 'via', 'tags')

    def get_extra_context(self, request, instance):
        return {'object_type': ContentType.objects.get_for_model(instance)}


@register_model_view(Device, 'ot_flows', path='data-flows')
class DeviceFlowsView(MemberFlowsView):
    queryset = Device.objects.all()


@register_model_view(VirtualMachine, 'ot_flows', path='data-flows')
class VirtualMachineFlowsView(MemberFlowsView):
    queryset = VirtualMachine.objects.all()


class AddToSystemView(ConditionalLoginRequiredMixin, View):
    """Add to OT system, from a device or VM that belongs to none."""
    model = None
    template_name = 'netbox_ot/add_to_system.html'

    def _render(self, request, obj, form):
        return render(request, self.template_name, {'object': obj, 'form': form, 'return_url': obj.get_absolute_url()})

    def get(self, request, pk):
        obj = get_object_or_404(self.model.objects.restrict(request.user, 'view'), pk=pk)
        form = forms.AddToSystemForm()
        form.fields['system'].widget.add_query_params({'site_id': obj.site_id} if obj.site_id else {})
        return self._render(request, obj, form)

    def post(self, request, pk):
        obj = get_object_or_404(self.model.objects.restrict(request.user, 'view'), pk=pk)
        form = forms.AddToSystemForm(request.POST)
        if not form.is_valid():
            return self._render(request, obj, form)
        system = form.cleaned_data['system']
        if not request.user.has_perm('netbox_ot.change_otsystem', system):
            return HttpResponseForbidden()
        if public.system_of(obj):
            messages.error(request, _('{obj} already belongs to an OT system.').format(obj=obj))
            return redirect(obj.get_absolute_url())
        system.snapshot()
        members = system.devices if isinstance(obj, Device) else system.virtual_machines
        members.add(obj)
        messages.success(request, _('{obj} was added to {system}.').format(obj=obj, system=system))
        return redirect(obj.get_absolute_url())


class DeviceAddToSystemView(AddToSystemView):
    model = Device


class VirtualMachineAddToSystemView(AddToSystemView):
    model = VirtualMachine


class SetZoneView(ConditionalLoginRequiredMixin, GetReturnURLMixin, View):
    """
    Set zone on many prefixes at once. Opened from the prefix list with its
    filters (so "filter, then set zone" zones a whole site or VLAN group),
    or from one prefix's page.
    """
    template_name = 'netbox_ot/set_zone.html'
    default_return_url = 'ipam:prefix_list'
    #: More than this many prefixes is almost certainly an unfiltered list.
    limit = 1000

    def _prefixes(self, request, params):
        queryset = Prefix.objects.restrict(request.user, 'view').select_related('vrf')
        return PrefixFilterSet(params, queryset).qs.order_by('vrf', 'prefix')

    def get(self, request):
        prefixes = list(self._prefixes(request, request.GET)[:self.limit + 1])
        zones = {row.prefix_id: row.zone for row in ZonePrefix.objects.filter(
            prefix__in=prefixes[:self.limit],
        ).select_related('zone')}
        access = Access(request.user)
        rows = [(prefix, access.shown(zones.get(prefix.pk))) for prefix in prefixes[:self.limit]]
        return render(request, self.template_name, {
            'form': forms.SetZoneForm(initial={'zone': request.GET.get('zone')}),
            'rows': rows,
            'too_many': len(prefixes) > self.limit,
            'return_url': self.get_return_url(request),
        })

    def post(self, request):
        form = forms.SetZoneForm(request.POST)
        ids = [value for value in request.POST.getlist('pk') if value.isdecimal()]
        prefixes = Prefix.objects.restrict(request.user, 'view').filter(pk__in=ids)
        return_url = self.get_return_url(request)
        if not form.is_valid() or not prefixes.exists():
            messages.error(request, _('Select at least one prefix.'))
            return redirect(return_url)
        zone = form.cleaned_data['zone']
        current = {
            row.prefix_id: row.zone for row in ZonePrefix.objects.filter(prefix__in=prefixes).select_related('zone')
        }
        changed_zones = {zone, *current.values()} - {None}
        if not all(request.user.has_perm('netbox_ot.change_zone', z) for z in changed_zones):
            return HttpResponseForbidden()
        with transaction.atomic():
            # Through each zone's own prefixes, so the change log shows it on the zones.
            for old in set(current.values()):
                moving = [p for p in prefixes if current.get(p.pk) == old and old != zone]
                if moving:
                    old.snapshot()
                    old.prefixes.remove(*moving)
            if zone:
                adding = [p for p in prefixes if current.get(p.pk) != zone]
                if adding:
                    zone.snapshot()
                    zone.prefixes.add(*adding)
        count = prefixes.count()
        if zone:
            messages.success(request, _('Prefixes added to {zone}: {count}.').format(count=count, zone=zone))
        else:
            messages.success(request, _('Prefixes removed from their zone: {count}.').format(count=count))
        return redirect(return_url)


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
        zone_map = topology.zone_map(Access(request.user), systems)
        # Only the zones these systems are in, and the crossings of their own flows.
        zone_map['bands'] = [band for band in zone_map['bands'] if band.systems]
        zones = {band.zone.pk for band in zone_map['bands']}
        zone_map['skipping'] = [conduit for conduit in zone_map['skipping'] if conduit.zone_ids & zones]
        own = set()
        if systems:
            own = set(DataFlow.objects.filter(flows_at_systems_q(systems)).values_list('pk', flat=True))
        zone_map['crossings'] = [row for row in zone_map['crossings'] if row.object.pk in own]
        return {'zone_map': zone_map}
