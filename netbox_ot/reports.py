"""
The OT menu's reports. Each is a read-only page built from the current data;
most can also be downloaded as CSV (?export=csv).

- Remote access: every way in, how it is switched on, who uses it.
- Findings: every open finding in the plant, grouped by kind, filtered by
  site, zone and system. Each finding is also shown on the object it is
  about (system, flow, conduit, zone).
- Topology: the plant-wide zone map and every system's topology.
- Audit: one printable page per site or zone, or a ZIP of CSV files.
"""
import csv
import io
import zipfile
from collections import defaultdict

from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.generic import View

from dcim.models import Device, Location, Site
from tenancy.models import ContactAssignment
from utilities.views import ConditionalLoginRequiredMixin
from virtualization.models import VirtualMachine

from . import findings, forms, settings, topology
from .access import Access
from .choices import FlowStatusChoices, PurposeChoices
from .filtersets import flows_at_systems_q
from .models import Conduit, DataFlow, OTSystem, SystemDevice, SystemVirtualMachine, Zone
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


#: A cell starting with one of these is run as a formula by spreadsheet programs.
FORMULA_START = ('=', '+', '-', '@', '\t', '\r')


def csv_safe(value):
    """A CSV cell that opens as text: a leading ' before a character that would start a formula."""
    value = str(value)
    return f"'{value}" if value.startswith(FORMULA_START) else value


def write_csv(file, header, rows):
    writer = csv.writer(file)
    writer.writerow(header)
    writer.writerows([[csv_safe(value) for value in row] for row in rows])


def chosen(request, name, queryset):
    """The object of `queryset` picked with ?name=<id>, or None when it is empty, not a number or not there."""
    value = request.GET.get(name, '')
    return queryset.filter(pk=value).first() if value.isdecimal() else None


def csv_response(filename, header, rows):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    write_csv(response, header, rows)
    return response


def path_text(path):
    """A flow's path (Access.path()) as text, for CSV files."""
    return ' › '.join(str(conduit or '?') for conduit in path)


#
# Remote access
#

class SystemLookup:
    """The OT system that each end of the given data flows is, or belongs to, with two queries for all of them."""

    def __init__(self, flows):
        ends = [end for flow in flows for end in (flow.source, flow.target)]
        self._systems = {}
        for model, through, field in (
            (Device, SystemDevice, 'device_id'), (VirtualMachine, SystemVirtualMachine, 'virtual_machine_id'),
        ):
            ids = {end.pk for end in ends if isinstance(end, model)}
            if ids:
                for row in through.objects.filter(**{f'{field}__in': ids}).select_related('system'):
                    self._systems[model, getattr(row, field)] = row.system

    def of(self, end):
        return end if isinstance(end, OTSystem) else self._systems.get((type(end), end.pk)) if end else None


def remote_access_rows(flows, access):
    """Each remote access flow with the system it reaches, its path and its users (contacts)."""
    flows = list(flows.select_related('protocol').prefetch_related('source', 'target'))
    systems = SystemLookup(flows)
    users = defaultdict(list)
    assignments = ContactAssignment.objects.restrict(access.user, 'view').filter(
        object_type=ContentType.objects.get_for_model(DataFlow), object_id__in=[flow.pk for flow in flows],
    )
    for assignment in assignments.select_related('contact', 'role'):
        users[assignment.object_id].append(assignment)
    return [
        {
            'flow': flow,
            'system': access.shown(systems.of(flow.target) or systems.of(flow.source)),
            'path': access.path(flow),
            'contacts': users[flow.pk],
        }
        for flow in flows
    ]


class RemoteAccessReportView(ReportView):
    template_name = 'netbox_ot/reports/remote_access.html'
    title = _('Remote Access')
    permissions = ('netbox_ot.view_dataflow',)

    def get_context(self, request):
        flows = DataFlow.objects.restrict(request.user, 'view').filter(purpose=PurposeChoices.REMOTE_ACCESS)
        return {'rows': remote_access_rows(flows, Access(request.user))}

    def csv_rows(self, request, context):
        return 'ot-remote-access.csv', ['Data flow', 'System', 'Method', 'Enabled', 'Path', 'Users'], [
            [row['flow'], row['system'] or '', row['flow'].get_access_method_display(),
             row['flow'].get_access_enabled_display(), path_text(row['path']),
             ', '.join(f'{c.contact} ({c.role})' for c in row['contacts'])]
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
        form = forms.FindingFilterForm(request.GET)
        wanted = form.cleaned_data if form.is_valid() else {}
        access = Access(request.user)
        rows = access.visible_rows(findings.all_findings(name=access.name))
        if any(wanted.get(name) for name in ('site', 'zone', 'system')):
            resolver = ZoneResolver()
            lookup = SystemLookup([row.object for row in rows if isinstance(row.object, DataFlow)])
            rows = [row for row in rows if in_scope(row.object, wanted, resolver, lookup)]
        groups = [
            (finding, [row for row in rows if row.key == finding.key]) for finding in findings.FINDINGS
        ]
        return {'groups': groups, 'filter_form': form, 'total': len(rows)}

    def csv_rows(self, request, context):
        return 'ot-findings.csv', ['Key', 'Finding', 'Object', 'Detail'], [
            [row.key, row.label, str(row.object), row.detail]
            for _finding, rows in context['groups'] for row in rows
        ]


def in_scope(obj, wanted, resolver, lookup):
    """Is a finding's object in the chosen site, zone and system (each optional)?"""
    if isinstance(obj, OTSystem):
        systems, zones = {obj}, resolver.system_zones(obj.pk)
    elif isinstance(obj, DataFlow):
        systems = {system for end in (obj.source, obj.target) if (system := lookup.of(end))}
        source, target = resolver.flow_zones(obj)
        zones = source | target
    elif isinstance(obj, Conduit):
        systems, zones = set(), {obj.zone_a, obj.zone_b}
    else:
        return False
    if (site := wanted.get('site')) and not any(system.site_id == site.pk for system in systems):
        return False
    if (zone := wanted.get('zone')) and zone not in zones:
        return False
    if (system := wanted.get('system')) and system not in systems:
        return False
    return True


#
# Topology
#

class TopologyView(ReportView):
    template_name = 'netbox_ot/reports/topology.html'
    title = _('Topology')
    permissions = ('netbox_ot.view_otsystem', 'netbox_ot.view_zone', 'netbox_ot.view_dataflow')

    def get_context(self, request):
        resolver, access = ZoneResolver(), Access(request.user)
        systems = OTSystem.objects.restrict(request.user, 'view').select_related('location')
        locations = Location.objects.restrict(request.user, 'view')
        zones = Zone.objects.restrict(request.user, 'view')
        location = chosen(request, 'location_id', locations)
        zone = chosen(request, 'zone_id', zones)
        if location:
            systems = systems.filter(location__in=location.get_descendants(include_self=True))
        systems = list(systems)
        resolver.prime_systems(system.pk for system in systems)
        if zone:
            systems = [system for system in systems if zone in resolver.system_zones(system.pk)]
        shown = request.GET.get('system')
        return {
            'zone_map': topology.zone_map(access, resolver=resolver),
            'systems': systems,
            'open_system': next((s for s in systems if str(s.pk) == shown), None),
            'open_topology': next((
                topology.system_topology(s, access, resolver) for s in systems if str(s.pk) == shown
            ), None),
            'locations': locations.filter(ot_systems__isnull=False).distinct(),
            'zones': zones,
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
    title = _('Audit Report')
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
        site = chosen(request, 'site_id', sites)
        zone = chosen(request, 'zone_id', zones)
        context = {'sites': sites, 'zones': zones, 'site': site, 'zone': zone, 'scope': site or zone}
        if not context['scope']:
            return context

        resolver, access = ZoneResolver(), Access(request.user)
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
            assignment.object_id: assignment.contact for assignment in ContactAssignment.objects.restrict(
                request.user, 'view',
            ).filter(
                object_type=ContentType.objects.get_for_model(OTSystem), role__slug=settings.get('owner_role'),
                object_id__in=[system.pk for system in systems],
            ).select_related('contact')
        }
        zone_map = topology.zone_map(access, systems, resolver)
        zone_map['bands'] = [band for band in zone_map['bands'] if band.zone in scope_zones]

        # Flows crossing zones, at least one end in scope, with their conduit and finding.
        flows = DataFlow.objects.restrict(request.user, 'view').exclude(status=FlowStatusChoices.RETIRED)
        flows = list(flows.select_related('target_address', 'protocol').prefetch_related('source', 'target', 'via'))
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
            crossing_rows.append({
                'flow': flow, 'path': access.path(flow),
                'source_zones': sorted(access.visible(source), key=str),
                'target_zones': sorted(access.visible(target), key=str),
                'finding': findings.label(key) if key else '',
            })

        accesses = DataFlow.objects.restrict(request.user, 'view').filter(
            flows_at_systems_q(systems), purpose=PurposeChoices.REMOTE_ACCESS,
        ) if systems else DataFlow.objects.none()
        system_ids = {system.pk for system in systems}
        gaps = [
            row for row in access.visible_rows(findings.all_findings(name=access.name))
            if (isinstance(row.object, OTSystem) and row.object.pk in system_ids)
            or (isinstance(row.object, DataFlow) and any(r['flow'].pk == row.object.pk for r in crossing_rows))
        ]
        context.update({
            'made_at': timezone.localtime(),
            'made_by': request.user,
            'zone_map': zone_map,
            'systems': [{'system': system, 'owner': owners.get(system.pk)} for system in systems],
            'crossings': crossing_rows,
            'remote_access': remote_access_rows(accesses, access),
            'gaps': gaps,
        })
        return context

    def zip_response(self, context):
        sections = {
            'scope.csv': (
                ['Scope', 'Created at', 'Created by'], [[context['scope'], context['made_at'], context['made_by']]],
            ),
            'zones.csv': (['Zone', 'Level', 'SL-T', 'Conduits to the next lower zone'], [
                [band.zone, band.zone.get_level_display(), band.zone.security_level_target or '',
                 ', '.join(f'{c} ({", ".join(str(d) for d in c.enforced_by.all())})' for c in band.conduits_below)]
                for band in context['zone_map']['bands']
            ]),
            'systems.csv': (['System', 'Type', 'Location', 'Criticality', 'Vendor support', 'Owner'], [
                [row['system'].name, row['system'].kind or '', row['system'].location or row['system'].site,
                 row['system'].get_criticality_display(), row['system'].get_vendor_support_display(),
                 row['owner'] or '']
                for row in context['systems']
            ]),
            'zone_crossings.csv': (['Flow', 'From zones', 'To zones', 'Path', 'Finding'], [
                [row['flow'], ', '.join(map(str, row['source_zones'])), ', '.join(map(str, row['target_zones'])),
                 path_text(row['path']), row['finding']]
                for row in context['crossings']
            ]),
            'remote_access.csv': (['Data flow', 'System', 'Method', 'Enabled', 'Users'], [
                [row['flow'], row['system'] or '', row['flow'].get_access_method_display(),
                 row['flow'].get_access_enabled_display(),
                 ', '.join(f'{c.contact} ({c.role})' for c in row['contacts'])]
                for row in context['remote_access']
            ]),
            'gaps.csv': (['Finding', 'Object', 'Detail'], [
                [row.label, row.object, row.detail] for row in context['gaps']
            ]),
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, (header, rows) in sections.items():
                text = io.StringIO()
                write_csv(text, header, rows)
                archive.writestr(name, text.getvalue())
        stamp = context['made_at'].strftime('%Y-%m-%d')
        response = HttpResponse(buffer.getvalue(), content_type='application/zip')
        response['Content-Disposition'] = f'attachment; filename="ot-audit-{stamp}.zip"'
        return response
