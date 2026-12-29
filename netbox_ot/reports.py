"""
The OT menu's pages that are not lists of one kind of object, built from the
current data:

- Plant: the zone map with every system, what is still open, and every way
  in from outside.
- Findings: every open finding in the plant, with a field or button to fix
  most of them in the list. Also as CSV (?export=csv).
- Audit: one printable page per site or zone, or a ZIP of CSV files.
"""
import csv
import io
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.utils.translation import gettext_lazy as _
from django.views.generic import View

from core.signals import clear_events
from dcim.models import Device, Location, Site
from tenancy.models import ContactAssignment
from utilities.views import ConditionalLoginRequiredMixin
from virtualization.models import VirtualMachine

from . import findings, fixes, forms, settings
from .access import Access
from .additions import Additions, Refused
from .choices import FlowStatusChoices, PurposeChoices
from .filtersets import flows_at_systems_q
from .models import Conduit, DataFlow, OTSystem, SystemDevice, SystemVirtualMachine, Zone, with_ends
from .paths import passed_dmz
from .plant import open_counts, zone_map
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


class SystemLookup:
    """The OT systems that each end of the given data flows is, or belongs to, with two queries for all of them."""

    def __init__(self, flows):
        ends = [end for flow in flows for end in (flow.source, flow.target)]
        self._systems = defaultdict(list)
        for model, through, member in (
            (Device, SystemDevice, 'device_id'), (VirtualMachine, SystemVirtualMachine, 'virtual_machine_id'),
        ):
            ids = {end.pk for end in ends if isinstance(end, model)}
            if ids:
                rows = through.objects.filter(**{f'{member}__in': ids}).select_related('system')
                for row in rows.order_by('system__name'):
                    self._systems[model, getattr(row, member)].append(row.system)

    def of(self, end):
        """The systems of one end; a server can be in several."""
        if end is None:
            return []
        return [end] if isinstance(end, OTSystem) else self._systems.get((type(end), end.pk), [])

    def of_flow(self, flow):
        """The systems at either end of a flow, each once."""
        return list(dict.fromkeys((*self.of(flow.source), *self.of(flow.target))))


def remote_access_rows(flows, access):
    """Each remote access flow with the systems it reaches, its path and its users (contacts)."""
    flows = list(with_ends(flows))
    lookup = SystemLookup(flows)
    users = defaultdict(list)
    assignments = ContactAssignment.objects.restrict(access.user, 'view').filter(
        object_type=ContentType.objects.get_for_model(DataFlow), object_id__in=[flow.pk for flow in flows],
    )
    for assignment in assignments.select_related('contact', 'role'):
        users[assignment.object_id].append(assignment)
    return [
        {
            'flow': flow,
            'systems': access.visible(lookup.of(flow.target) or lookup.of(flow.source)),
            'path': access.path(flow),
            'contacts': users[flow.pk],
        }
        for flow in flows
    ]


#
# Findings
#

@dataclass
class FindingRow:
    """A finding with where it is and how it is fixed; see findings.html."""
    finding: findings.OpenFinding
    systems: list
    #: 'confirm', 'jump_host', 'firewall' or 'owner' for what is fixed in the list, else ''.
    fix: str = ''
    #: Where to go on for the rest: (label, address).
    link: tuple = ()
    #: What was typed and refused, and why.
    typed: dict = field(default_factory=dict)
    refusal: str = ''


#: Findings fixed in the list, and what is asked for.
FIXES = {
    findings.CONDUIT_MISMATCH: 'confirm',
    findings.PASSES_DMZ: 'jump_host',
    findings.CONDUIT_WITHOUT_FIREWALL: 'firewall',
    findings.NO_OWNER: 'owner',
}
#: What a person must be allowed to do for each fix; without it they get a link instead.
FIX_PERMISSIONS = {
    'confirm': 'netbox_ot.change_dataflow',
    'jump_host': 'netbox_ot.change_dataflow',
    'firewall': 'netbox_ot.change_conduit',
    'owner': 'tenancy.add_contactassignment',
}


class FindingsView(ReportView):
    """
    The Findings list. A fix is posted with the key and the object it is
    about; the list is made again afterwards, so what is solved is gone.
    """
    template_name = 'netbox_ot/reports/findings.html'
    title = _('Findings')
    permissions = ('netbox_ot.view_otsystem', 'netbox_ot.view_dataflow')

    def get_context(self, request):
        form = forms.FindingFilterForm(request.GET)
        wanted = form.cleaned_data if form.is_valid() else {}
        access = Access(request.user)
        keys = {wanted['key']} if wanted.get('key') else None
        found = access.visible_rows(findings.all_findings(keys=keys, name=access.name))
        resolver = ZoneResolver()
        flows = [row.object for row in found if isinstance(row.object, DataFlow)]
        resolver.prime_flows(flows)
        lookup = SystemLookup(flows)
        if any(wanted.get(name) for name in ('site', 'zone', 'system')):
            found = [row for row in found if in_scope(row.object, wanted, resolver, lookup)]
        # The network's problems first, then what is not written down yet.
        found.sort(key=lambda row: not row.is_problem)
        rows = [self._row(row, lookup, access, resolver) for row in found]
        return {'rows': rows, 'filter_form': form, 'total': len(rows)}

    def _row(self, finding, lookup, access, resolver):
        obj = finding.object
        if isinstance(obj, OTSystem):
            systems = [obj]
        else:
            systems = access.visible(lookup.of_flow(obj)) if isinstance(obj, DataFlow) else []
        row = FindingRow(finding, systems, FIXES.get(finding.key, ''))
        # A path that no longer fits is worked out again in the Check step.
        if finding.key == findings.CONDUIT_MISMATCH and resolver.route(obj).suggestion is None:
            row.fix = ''
        if row.fix and not self.request.user.has_perm(FIX_PERMISSIONS[row.fix]):
            row.fix = ''
        if not row.fix:
            row.link = self._link(finding, systems)
        return row

    def _link(self, finding, systems):
        step = {
            findings.FLOW_WITHOUT_CONDUIT: ('otsystem_check', _('Continue: Check')),
            findings.CONDUIT_MISMATCH: ('otsystem_check', _('Continue: Check')),
            findings.FLOW_END_WITHOUT_ZONE: ('otsystem_connections', _('Continue: Connections')),
            findings.KNOWLEDGE_NAME_ONLY: ('otsystem_devices', _('Continue: Devices')),
        }.get(finding.key)
        if step is None or not systems or not self.request.user.has_perm('netbox_ot.change_otsystem'):
            return _('Show'), finding.object.get_absolute_url()
        name, label = step
        back = urlencode({'return_url': self.request.get_full_path()})
        return label, f"{reverse(f'plugins:netbox_ot:{name}', kwargs={'pk': systems[0].pk})}?{back}"

    def post(self, request):
        key, pk = request.POST.get('key', ''), request.POST.get('pk', '')
        refusal = ''
        if key in FIXES and pk.isdecimal():
            obj = findings.BY_KEY[key].model.objects.restrict(request.user, 'view').filter(pk=pk).first()
            try:
                with transaction.atomic():
                    if obj is not None:
                        self._fix(FIXES[key], obj, request)
            except Refused as problem:
                clear_events.send(sender=self)
                refusal = str(problem)
        context = self.get_context(request)
        if refusal:
            for row in context['rows']:
                if row.finding.key == key and str(row.finding.object.pk) == pk:
                    row.refusal, row.typed = refusal, request.POST
        return render(request, self.template_name, {'title': self.title, **context})

    @staticmethod
    def _fix(fix, obj, request):
        name = request.POST.get('name', '').strip()
        if fix != 'confirm' and not name and 'unfiltered' not in request.POST:
            raise Refused(_('Enter a name first.'))
        if fix == 'owner':
            fixes.add_owner(Additions(request.user, obj.site), obj, name)
        elif fix == 'firewall':
            # A conduit is at no site; a new firewall goes where the systems on its flows are.
            fixes.set_firewall(Additions(request.user, _site_of_conduit(obj)), obj, name, 'unfiltered' in request.POST)
        elif fix == 'confirm':
            route = ZoneResolver().route(obj)
            if route.suggestion is None:
                raise Refused(_('No conduits connect to the target, so there is no path to confirm.'))
            fixes.confirm(Additions(request.user, None), obj, route.suggestion)
        else:
            passed = passed_dmz(ZoneResolver().route(obj).legs())
            if passed:
                site = getattr(obj.target or obj.source, 'site', None) or Site.objects.first()
                fixes.add_jump_host(
                    Additions(request.user, site), obj, passed[0], name, request.POST.get('address', ''),
                )

    def csv_rows(self, request, context):
        return 'ot-findings.csv', ['Key', 'Finding', 'Object', 'Detail'], [
            [row.finding.key, row.finding.label, str(row.finding.object), row.finding.detail]
            for row in context['rows']
        ]


def _site_of_conduit(conduit):
    """The site a firewall on this conduit is most likely at."""
    flows = with_ends(DataFlow.objects.filter(path__contains=[conduit.pk]))
    sites = (getattr(end, 'site', None) for flow in flows for end in (flow.source, flow.target))
    return next(filter(None, sites), None) or Site.objects.first()


def in_scope(obj, wanted, resolver, lookup):
    """Is a finding's object in the chosen site, zone and system (each optional)?"""
    if isinstance(obj, OTSystem):
        systems, zones = {obj}, resolver.system_zones(obj.pk)
    elif isinstance(obj, DataFlow):
        systems = set(lookup.of_flow(obj))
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
# Plant
#

class PlantView(ReportView):
    template_name = 'netbox_ot/reports/plant.html'
    title = _('Plant')
    permissions = ('netbox_ot.view_otsystem', 'netbox_ot.view_zone', 'netbox_ot.view_dataflow')

    def get_context(self, request):
        user = request.user
        resolver, access = ZoneResolver(), Access(user)
        systems = OTSystem.objects.restrict(user, 'view').select_related('kind', 'site', 'location')
        locations = Location.objects.restrict(user, 'view')
        sites = Site.objects.restrict(user, 'view').filter(ot_systems__isnull=False).distinct()
        zones = Zone.objects.restrict(user, 'view')
        site = chosen(request, 'site_id', sites)
        location = chosen(request, 'location_id', locations)
        zone = chosen(request, 'zone_id', zones)
        if site:
            systems = systems.filter(site=site)
        if location:
            systems = systems.filter(location__in=location.get_descendants(include_self=True))
        shown = list(systems)
        everything = not site and not location
        if zone:
            resolver.prime_systems(system.pk for system in shown)
            shown = [system for system in shown if zone in resolver.system_zones(system.pk)]
        flows = DataFlow.objects.restrict(user, 'view').filter(purpose=PurposeChoices.REMOTE_ACCESS)
        if not everything or zone:
            flows = flows.filter(flows_at_systems_q(shown)) if shown else flows.none()
        used = locations.filter(ot_systems__isnull=False).distinct()
        return {
            'zone_map': zone_map(access, None if everything else shown, resolver, zone),
            'has_systems': bool(shown) or everything and zones.exists(),
            'open_counts': open_counts(access),
            'remote_access': remote_access_rows(flows, access),
            'filters': [
                ('site_id', _('All sites'), sites, site),
                ('location_id', _('All locations'), used.filter(site=site) if site else used, location),
                ('zone_id', _('All zones'), zones, zone),
            ],
            'site': site,
            'location': location,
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
        scope_map = zone_map(access, systems, resolver)

        # Flows crossing zones, at least one end in scope, with their conduit and finding.
        flows = DataFlow.objects.restrict(request.user, 'view').exclude(status=FlowStatusChoices.RETIRED)
        flows = list(with_ends(flows))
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
            'zone_map': scope_map,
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
                for band in context['zone_map'].bands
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
                [row['flow'], ', '.join(map(str, row['systems'])), row['flow'].get_access_method_display(),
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
