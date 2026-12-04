"""
The OT menu's reports. Each is a read-only page built from the current data;
most can also be downloaded as CSV (?export=csv).

- Zone crossings: flows between zones with no conduit, or the wrong one.
- Documentation gaps: systems known by name only or partly, without an
  owner, or out of vendor support.
- Remote access: every way in, how it is switched on, who uses it.
- Conduits: every conduit, its zones, firewall and flows.
- Findings: every open finding by key.
- Topology: the plant-wide zone map and every system's topology.
- Audit: one printable page per site or zone, or a ZIP of CSV files.
"""
import csv
import io
import zipfile
from collections import defaultdict

from django.contrib.contenttypes.models import ContentType
from django.db.models import Count, Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _
from django.views.generic import View

from dcim.models import Location, Site
from tenancy.models import ContactAssignment
from utilities.views import ConditionalLoginRequiredMixin

from . import findings, integrations, public, settings, topology
from .choices import FlowStatusChoices, KnowledgeChoices, PurposeChoices, VendorSupportChoices
from .filtersets import flows_at_systems_q
from .models import Conduit, DataFlow, OTSystem, Zone
from .zones import ZoneResolver, crossing


class ReportView(ConditionalLoginRequiredMixin, View):
    """A report page: checks the view permissions it needs, then renders."""
    template_name = None
    title = None
    permissions = ('netbox_ot.view_otsystem',)

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.has_perms(self.permissions):
            return HttpResponseForbidden()
        return super().dispatch(request, *args, **kwargs)

    def get_context(self, request):
        return {}

    def csv_rows(self, request, context):
        """(filename, header, rows) for ?export=csv, or None when the report has no CSV."""
        return None

    def get(self, request):
        context = self.get_context(request)
        if request.GET.get('export') == 'csv' and (export := self.csv_rows(request, context)):
            return csv_response(*export)
        return render(request, self.template_name, {'title': self.title, **context})


def csv_response(filename, header, rows):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow(header)
    writer.writerows(rows)
    return response


def visible(rows, user):
    """Findings whose object the user may view."""
    allowed = defaultdict(set)
    for model in {type(row.object) for row in rows}:
        allowed[model] = set(model.objects.restrict(user, 'view').values_list('pk', flat=True))
    return [row for row in rows if row.object.pk in allowed[type(row.object)]]


def add_conduit_url(row, resolver):
    """A link to a new conduit between the two zones of a crossing, or None."""
    source, target = resolver.flow_zones(row.object)
    if len(source) != 1 or len(target) != 1:
        return None
    params = {
        'zone_a': next(iter(source)).pk, 'zone_b': next(iter(target)).pk, 'return_url': row.object.get_absolute_url(),
    }
    return f"{reverse('plugins:netbox_ot:conduit_add')}?{urlencode(params)}"


#
# Zone crossings
#

class CrossingsReportView(ReportView):
    template_name = 'netbox_ot/reports/crossings.html'
    title = _('Zone crossings without conduit')
    permissions = ('netbox_ot.view_dataflow',)

    def get_context(self, request):
        resolver = ZoneResolver()
        rows = visible(findings.all_findings(keys={findings.FLOW_WITHOUT_CONDUIT, findings.CONDUIT_MISMATCH}),
                       request.user)
        for row in rows:
            row.add_conduit_url = add_conduit_url(row, resolver)
        return {'rows': rows}

    def csv_rows(self, request, context):
        return 'ot-zone-crossings.csv', ['Flow', 'Finding', 'Zones', 'Exception'], [
            [str(row.object), row.label, row.detail, 'accepted' if row.accepted else '']
            for row in context['rows']
        ]


#
# Documentation gaps
#

class DocumentationGapsView(ReportView):
    template_name = 'netbox_ot/reports/gaps.html'
    title = _('Documentation gaps')

    def get_context(self, request):
        systems = OTSystem.objects.restrict(request.user, 'view').select_related('site', 'location')
        no_owner = set(findings.systems_without_owner(systems).values_list('pk', flat=True))
        gaps = systems.filter(
            Q(knowledge__in=(KnowledgeChoices.NAME_ONLY, KnowledgeChoices.PARTIAL))
            | Q(vendor_support=VendorSupportChoices.ENDED) | Q(pk__in=no_owner)
        )
        rows = []
        for system in gaps:
            missing = []
            if system.knowledge != KnowledgeChoices.DOCUMENTED:
                missing.append(system.get_knowledge_display())
            if system.pk in no_owner:
                missing.append(_('No system owner'))
            if system.vendor_support == VendorSupportChoices.ENDED:
                missing.append(_('Vendor support ended'))
            if not system.device_memberships.exists() and not system.vm_memberships.exists():
                missing.append(_('No devices'))
            rows.append({'system': system, 'missing': missing})
        return {'rows': rows}

    def csv_rows(self, request, context):
        return 'ot-documentation-gaps.csv', ['System', 'Site', 'Location', 'Knowledge', 'Missing'], [
            [row['system'].name, row['system'].site, row['system'].location or '',
             row['system'].get_knowledge_display(), '; '.join(str(item) for item in row['missing'])]
            for row in context['rows']
        ]


#
# Remote access
#

def system_of_end(obj):
    """The OT system a data flow end is, or belongs to, or None."""
    return obj if isinstance(obj, OTSystem) else public.system_of(obj)


def remote_access_rows(flows):
    """Each remote access flow with the system it reaches, its users (contacts) and its review status."""
    flows = list(flows.select_related('conduit').prefetch_related('source', 'target'))
    users = defaultdict(list)
    assignments = ContactAssignment.objects.filter(
        object_type=ContentType.objects.get_for_model(DataFlow), object_id__in=[flow.pk for flow in flows],
    )
    for assignment in assignments.select_related('contact', 'role'):
        users[assignment.object_id].append(assignment)
    return [
        {
            'flow': flow,
            'system': system_of_end(flow.target) or system_of_end(flow.source),
            'contacts': users[flow.pk],
            'review': integrations.review_status(flow),
        }
        for flow in flows
    ]


class RemoteAccessReportView(ReportView):
    template_name = 'netbox_ot/reports/remote_access.html'
    title = _('Remote access')
    permissions = ('netbox_ot.view_dataflow',)

    def get_context(self, request):
        flows = DataFlow.objects.restrict(request.user, 'view').filter(purpose=PurposeChoices.REMOTE_ACCESS)
        return {'rows': remote_access_rows(flows), 'reviews_installed': integrations.reviews() is not None}

    def csv_rows(self, request, context):
        return 'ot-remote-access.csv', ['Data flow', 'System', 'Method', 'Enabled', 'Conduit', 'Users', 'Review'], [
            [row['flow'], row['system'] or '', row['flow'].get_access_method_display(),
             row['flow'].get_access_enabled_display(), row['flow'].conduit or '',
             ', '.join(f'{c.contact} ({c.role})' for c in row['contacts']),
             ', '.join(f'{r.policy_name}: {r.status}' for r in row['review'])]
            for row in context['rows']
        ]


#
# Conduits
#

def conduit_rows(queryset):
    """Each conduit with its flow count and the flows between its zones that name no conduit."""
    crossings = defaultdict(int)
    resolver = ZoneResolver()
    for flow, key, _detail in findings.check_flows(resolver=resolver):
        if key != findings.FLOW_WITHOUT_CONDUIT:
            continue
        source, target = resolver.flow_zones(flow)
        for a in source:
            for b in target:
                crossings[frozenset((a.pk, b.pk))] += 1
    conduits = queryset.select_related('zone_a', 'zone_b').prefetch_related('enforced_by').annotate(
        flow_count=Count('data_flows', filter=~Q(data_flows__status=FlowStatusChoices.RETIRED)),
    )
    return [{'conduit': conduit, 'missing': crossings.get(conduit.zone_ids, 0)} for conduit in conduits]


class ConduitsReportView(ReportView):
    template_name = 'netbox_ot/reports/conduits.html'
    title = _('Conduits')
    permissions = ('netbox_ot.view_conduit', 'netbox_ot.view_dataflow')

    def get_context(self, request):
        return {'rows': conduit_rows(Conduit.objects.restrict(request.user, 'view'))}

    def csv_rows(self, request, context):
        return 'ot-conduits.csv', ['Conduit', 'Zone A', 'Zone B', 'Enforced by', 'Policy', 'Flows',
                                   'Flows without conduit'], [
            [row['conduit'].name, row['conduit'].zone_a, row['conduit'].zone_b,
             ', '.join(str(d) for d in row['conduit'].enforced_by.all()), row['conduit'].policy,
             row['conduit'].flow_count, row['missing']]
            for row in context['rows']
        ]


#
# Findings
#

class FindingsView(ReportView):
    template_name = 'netbox_ot/reports/findings.html'
    title = _('Findings')
    permissions = ('netbox_ot.view_otsystem', 'netbox_ot.view_dataflow')

    def get_context(self, request):
        rows = visible(findings.all_findings(), request.user)
        groups = [
            (finding, [row for row in rows if row.key == finding.key]) for finding in findings.FINDINGS
        ]
        return {'groups': groups, 'reviews_installed': integrations.reviews() is not None}

    def csv_rows(self, request, context):
        return 'ot-findings.csv', ['Key', 'Finding', 'Object', 'Detail', 'Exception'], [
            [row.key, row.label, str(row.object), row.detail, 'accepted' if row.accepted else '']
            for _finding, rows in context['groups'] for row in rows
        ]


#
# Topology
#

class TopologyView(ReportView):
    template_name = 'netbox_ot/reports/topology.html'
    title = _('Topology')
    permissions = ('netbox_ot.view_otsystem', 'netbox_ot.view_zone', 'netbox_ot.view_dataflow')

    def get_context(self, request):
        resolver = ZoneResolver()
        systems = OTSystem.objects.restrict(request.user, 'view').select_related('location')
        location = Location.objects.filter(pk=request.GET.get('location_id') or None).first()
        zone = Zone.objects.filter(pk=request.GET.get('zone_id') or None).first()
        if location:
            systems = systems.filter(location__in=location.get_descendants(include_self=True))
        systems = list(systems)
        resolver.prime_systems(system.pk for system in systems)
        if zone:
            systems = [system for system in systems if zone in resolver.system_zones(system.pk)]
        shown = request.GET.get('system')
        return {
            'zone_map': topology.zone_map(resolver=resolver),
            'systems': systems,
            'open_system': next((s for s in systems if str(s.pk) == shown), None),
            'open_topology': next((
                topology.system_topology(s, resolver) for s in systems if str(s.pk) == shown
            ), None),
            'locations': Location.objects.restrict(request.user, 'view').filter(ot_systems__isnull=False).distinct(),
            'zones': Zone.objects.restrict(request.user, 'view'),
            'location': location,
            'zone': zone,
        }


#
# Audit
#

class AuditView(ReportView):
    """
    The state today for one site or zone, stamped with the date and the user
    who made it. Opens as a printable page; ?format=zip gives the same
    sections as CSV files.
    """
    template_name = 'netbox_ot/reports/audit.html'
    title = _('Audit report')
    permissions = (
        'netbox_ot.view_otsystem', 'netbox_ot.view_zone', 'netbox_ot.view_conduit', 'netbox_ot.view_dataflow',
    )

    def get(self, request):
        context = self.get_context(request)
        if context['scope'] and request.GET.get('format') == 'zip':
            return self.zip_response(context)
        return render(request, self.template_name, {'title': self.title, **context})

    def get_context(self, request):
        sites = Site.objects.restrict(request.user, 'view').filter(ot_systems__isnull=False).distinct()
        zones = Zone.objects.restrict(request.user, 'view')
        site = sites.filter(pk=request.GET.get('site_id') or None).first()
        zone = zones.filter(pk=request.GET.get('zone_id') or None).first()
        context = {'sites': sites, 'zones': zones, 'site': site, 'zone': zone, 'scope': site or zone}
        if not context['scope']:
            return context

        resolver = ZoneResolver()
        systems = list(OTSystem.objects.restrict(request.user, 'view').select_related('site', 'location'))
        resolver.prime_systems(system.pk for system in systems)
        if site:
            systems = [system for system in systems if system.site_id == site.pk]
            scope_zones = set()
            for system in systems:
                scope_zones |= resolver.system_zones(system.pk)
        else:
            systems = [system for system in systems if zone in resolver.system_zones(system.pk)]
            scope_zones = {zone}

        owners = {
            assignment.object_id: assignment.contact for assignment in ContactAssignment.objects.filter(
                object_type=ContentType.objects.get_for_model(OTSystem), role__slug=settings.get('owner_role'),
                object_id__in=[system.pk for system in systems],
            ).select_related('contact')
        }
        zone_map = topology.zone_map(systems, resolver)
        zone_map['bands'] = [band for band in zone_map['bands'] if band.zone in scope_zones]

        # Flows crossing zones, at least one end in scope, with their conduit or exception.
        flows = DataFlow.objects.restrict(request.user, 'view').exclude(status=FlowStatusChoices.RETIRED)
        flows = list(flows.select_related('conduit', 'target_address').prefetch_related('source', 'target'))
        resolver.prime_flows(flows)
        flagged = {(flow.pk, key) for flow, key, _detail in findings.check_flows(
            DataFlow.objects.filter(pk__in=[f.pk for f in flows]), resolver,
        )}
        crossing_rows = []
        for flow in flows:
            source, target = resolver.flow_zones(flow)
            if not crossing(source, target) or not ((source | target) & scope_zones):
                continue
            key = next((k for pk, k in flagged if pk == flow.pk), None)
            exception = integrations.active_exception(flow, key) if key else None
            crossing_rows.append({
                'flow': flow, 'source_zones': sorted(source, key=str), 'target_zones': sorted(target, key=str),
                'finding': findings.label(key) if key else '', 'exception': exception,
            })

        accesses = DataFlow.objects.restrict(request.user, 'view').filter(
            flows_at_systems_q(systems), purpose=PurposeChoices.REMOTE_ACCESS,
        ) if systems else DataFlow.objects.none()
        system_ids = {system.pk for system in systems}
        gaps = [
            row for row in visible(findings.all_findings(), request.user)
            if (isinstance(row.object, OTSystem) and row.object.pk in system_ids)
            or (isinstance(row.object, DataFlow) and any(r['flow'].pk == row.object.pk for r in crossing_rows))
        ]
        context.update({
            'made_at': timezone.localtime(),
            'made_by': request.user,
            'zone_map': zone_map,
            'systems': [{'system': system, 'owner': owners.get(system.pk)} for system in systems],
            'crossings': crossing_rows,
            'remote_access': remote_access_rows(accesses),
            'exceptions': [row for row in gaps if row.accepted],
            'gaps': [row for row in gaps if not row.accepted],
            'reviews_installed': integrations.reviews() is not None,
        })
        return context

    def zip_response(self, context):
        sections = {
            'scope.csv': (
                ['Scope', 'Made at', 'Made by'], [[context['scope'], context['made_at'], context['made_by']]],
            ),
            'zones.csv': (['Zone', 'Level', 'SL-T', 'Conduits to the next zone down'], [
                [band.zone, band.zone.get_level_display(), band.zone.security_level_target or '',
                 ', '.join(f'{c} ({", ".join(str(d) for d in c.enforced_by.all())})' for c in band.conduits_below)]
                for band in context['zone_map']['bands']
            ]),
            'systems.csv': (['System', 'Kind', 'Location', 'Criticality', 'Knowledge', 'Vendor support', 'Owner'], [
                [row['system'].name, row['system'].get_kind_display(), row['system'].location or row['system'].site,
                 row['system'].get_criticality_display(), row['system'].get_knowledge_display(),
                 row['system'].get_vendor_support_display(), row['owner'] or '']
                for row in context['systems']
            ]),
            'zone_crossings.csv': (['Flow', 'From zones', 'To zones', 'Conduit', 'Finding', 'Exception'], [
                [row['flow'], ', '.join(map(str, row['source_zones'])), ', '.join(map(str, row['target_zones'])),
                 row['flow'].conduit or '', row['finding'], row['exception'] or '']
                for row in context['crossings']
            ]),
            'remote_access.csv': (['Data flow', 'System', 'Method', 'Enabled', 'Users', 'Review'], [
                [row['flow'], row['system'] or '', row['flow'].get_access_method_display(),
                 row['flow'].get_access_enabled_display(),
                 ', '.join(f'{c.contact} ({c.role})' for c in row['contacts']),
                 ', '.join(f'{r.policy_name}: {r.status}' for r in row['review'])]
                for row in context['remote_access']
            ]),
            'exceptions.csv': (['Finding', 'Object', 'Exception'], [
                [row.label, row.object, row.exception] for row in context['exceptions']
            ]),
            'gaps.csv': (['Finding', 'Object', 'Detail'], [
                [row.label, row.object, row.detail] for row in context['gaps']
            ]),
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, (header, rows) in sections.items():
                text = io.StringIO()
                writer = csv.writer(text)
                writer.writerow(header)
                writer.writerows([[str(value) for value in row] for row in rows])
                archive.writestr(name, text.getvalue())
        stamp = context['made_at'].strftime('%Y-%m-%d')
        response = HttpResponse(buffer.getvalue(), content_type='application/zip')
        response['Content-Disposition'] = f'attachment; filename="ot-audit-{stamp}.zip"'
        return response
