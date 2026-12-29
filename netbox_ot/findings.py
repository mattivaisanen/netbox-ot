"""
What counts as a finding: something in the OT documentation that a person
should look at. The plugin only warns; it never refuses to save.

Each finding has a fixed key, so scripts and saved filters keep working; a
key is never renamed.

    ot.flow_without_conduit   a data flow leaves its zone and no conduits lead
                              to its target (no route)
    ot.conduit_mismatch       a data flow's path is not confirmed, or the
                              confirmed path no longer leads to its target
    ot.passes_dmz             a data flow's path goes through the DMZ without
                              stopping there (no via in the DMZ)
    ot.conduit_skips_level    a conduit joins the plant floor (levels 0 to 3)
                              straight to a level above the DMZ
    ot.flow_end_without_zone  an end of a data flow has no zone, so its path
                              can't be checked
    ot.conduit_without_firewall  nobody has said which firewall a conduit
                              passes, or that there is none
    ot.vendor_support_ended   an OT system's vendor support has ended
    ot.knowledge_name_only    an OT system is known by name only: no members,
                              no data flows, no operating or recovery notes
    ot.no_owner               an OT system has no System owner contact
"""
from dataclasses import dataclass
from typing import Callable

from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from tenancy.models import ContactAssignment

from . import settings
from .choices import FlowStatusChoices, VendorSupportChoices
from .models import Conduit, DataFlow, OTSystem, with_ends
from .paths import passed_dmz, skips_level
from .zones import ZoneResolver

FLOW_WITHOUT_CONDUIT = 'ot.flow_without_conduit'
CONDUIT_MISMATCH = 'ot.conduit_mismatch'
PASSES_DMZ = 'ot.passes_dmz'
CONDUIT_SKIPS_LEVEL = 'ot.conduit_skips_level'
FLOW_END_WITHOUT_ZONE = 'ot.flow_end_without_zone'
CONDUIT_WITHOUT_FIREWALL = 'ot.conduit_without_firewall'
VENDOR_SUPPORT_ENDED = 'ot.vendor_support_ended'
KNOWLEDGE_NAME_ONLY = 'ot.knowledge_name_only'
NO_OWNER = 'ot.no_owner'


@dataclass(frozen=True)
class Finding:
    key: str
    label: str
    model: type
    description: str
    #: Takes no arguments, returns (object, detail text) pairs.
    find: Callable


# -- data flows ---------------------------------------------------------------

def _zone_names(zones, name):
    return ', '.join(sorted({name(zone) for zone in zones}))


def _path_text(conduits, name):
    return ' › '.join(name(conduit) for conduit in conduits)


def flow_findings(flow, route, name=str):
    """
    (key, detail) for each finding of one flow and its paths.Route. `name` gives the
    text for a zone or conduit; Access.name leaves out what a user may not view.
    """
    found = []
    if route.on_network and not route.ends_known:
        ends = [label for label, zones in (
            (flow.source_label, route.waypoints[0]), (flow.target_label, route.waypoints[-1]),
        ) if not zones]
        found.append((FLOW_END_WITHOUT_ZONE, _('No zone: {ends}.').format(ends=', '.join(ends))))
    if route.needed and not (route.is_confirmed and route.fits):
        source, target = _zone_names(route.waypoints[0], name), _zone_names(route.waypoints[-1], name)
        if route.is_confirmed:
            found.append((CONDUIT_MISMATCH, _('The confirmed path no longer connects {source} to {target}.').format(
                source=source, target=target,
            )))
        elif route.suggestion is not None:
            found.append((CONDUIT_MISMATCH, _('This path is suggested but not confirmed: {path}').format(
                path=_path_text(route.suggestion, name),
            )))
        else:
            found.append((FLOW_WITHOUT_CONDUIT, _('No conduits connect {source} to {target}.').format(
                source=source, target=target,
            )))
    if dmz := passed_dmz(route.legs()):
        detail = _('The data flow goes through {zones} without stopping there. Enter the proxy or jump host in '
                   'that zone.')
        found.append((PASSES_DMZ, detail.format(zones=_zone_names(dmz, name))))
    return found


def check_flows(flows=None, resolver=None, name=str):
    """
    (flow, key, detail) for every flow finding. `flows` defaults to all
    flows that are not retired. `name` as in flow_findings().
    """
    if flows is None:
        flows = DataFlow.objects.exclude(status=FlowStatusChoices.RETIRED)
    flows = list(with_ends(flows))
    resolver = resolver or ZoneResolver()
    resolver.prime_flows(flows)
    for flow in flows:
        for key, detail in flow_findings(flow, resolver.route(flow), name):
            yield flow, key, detail


def _flows_with(key):
    return [(flow, detail) for flow, found, detail in check_flows() if found == key]


# -- OT systems ---------------------------------------------------------------

def systems_without_owner(queryset=None):
    queryset = OTSystem.objects.all() if queryset is None else queryset
    owners = ContactAssignment.objects.filter(
        object_type=ContentType.objects.get_for_model(OTSystem), role__slug=settings.get('owner_role'),
    ).values('object_id')
    return queryset.exclude(pk__in=owners)


def systems_known_by_name_only(queryset=None):
    """Systems with nothing but a name: no members, no data flows, no operating or recovery notes."""
    queryset = OTSystem.objects.all() if queryset is None else queryset
    system_type = ContentType.objects.get_for_model(OTSystem)
    # Without members, a system's flows can only be at the system itself.
    with_flows = DataFlow.objects.filter(Q(source_type=system_type) | Q(target_type=system_type))
    flow_ends = {pk for pair in with_flows.values_list('source_id', 'target_id') for pk in pair}
    return queryset.filter(
        device_memberships=None, vm_memberships=None, operating_notes='', recovery_notes='',
    ).exclude(pk__in=flow_ends)


def conduits_skipping_level():
    return [
        (conduit, f'{conduit.zone_a} ({conduit.zone_a.get_level_display()}) ↔ '
                  f'{conduit.zone_b} ({conduit.zone_b.get_level_display()})')
        for conduit in Conduit.objects.select_related('zone_a', 'zone_b') if skips_level(conduit)
    ]


def conduits_without_firewall():
    return [(conduit, '') for conduit in Conduit.objects.filter(enforced_by=None, unfiltered=False)]


def conduit_findings(conduit):
    """Finding keys that apply to one conduit."""
    keys = [CONDUIT_SKIPS_LEVEL] if skips_level(conduit) else []
    if not conduit.unfiltered and not conduit.enforced_by.exists():
        keys.append(CONDUIT_WITHOUT_FIREWALL)
    return keys


def _systems(**filters):
    return [(system, '') for system in OTSystem.objects.filter(**filters)]


FINDINGS = (
    Finding(
        FLOW_WITHOUT_CONDUIT, _('No path'), DataFlow,
        _('A data flow leaves its zone, but no conduits connect it to its target.'),
        lambda: _flows_with(FLOW_WITHOUT_CONDUIT),
    ),
    Finding(
        CONDUIT_MISMATCH, _('Path not confirmed'), DataFlow,
        _('The conduits of a data flow are not confirmed, or the confirmed path no longer connects to the '
          'target.'),
        lambda: _flows_with(CONDUIT_MISMATCH),
    ),
    Finding(
        PASSES_DMZ, _('Passes through the DMZ without stopping'), DataFlow,
        _('Traffic between the plant and IT should stop in the DMZ, at a proxy or jump host (Via).'),
        lambda: _flows_with(PASSES_DMZ),
    ),
    Finding(
        CONDUIT_SKIPS_LEVEL, _('Conduit skips a level'), Conduit,
        _('A conduit connects the plant floor (levels 0 to 3) directly to a level above the DMZ.'),
        conduits_skipping_level,
    ),
    Finding(
        FLOW_END_WITHOUT_ZONE, _('No zone'), DataFlow,
        _('An end of a data flow has no zone, so the firewalls that it passes through cannot be checked.'),
        lambda: _flows_with(FLOW_END_WITHOUT_ZONE),
    ),
    Finding(
        CONDUIT_WITHOUT_FIREWALL, _('Unknown firewall'), Conduit,
        _('The conduit has no firewall, and it is not recorded that there is none.'),
        conduits_without_firewall,
    ),
    Finding(
        VENDOR_SUPPORT_ENDED, _('Vendor support ended'), OTSystem,
        _("The vendor no longer supports the system."),
        lambda: _systems(vendor_support=VendorSupportChoices.ENDED),
    ),
    Finding(
        KNOWLEDGE_NAME_ONLY, _('No details recorded'), OTSystem,
        _('Only the name is recorded. There are no devices, data flows or notes.'),
        lambda: [(system, '') for system in systems_known_by_name_only()],
    ),
    Finding(
        NO_OWNER, _('No system owner'), OTSystem,
        _('No contact has the System owner role for this system.'),
        lambda: [(system, '') for system in systems_without_owner()],
    ),
)

#: Findings about the network itself, shown in red. The rest is documentation still to write.
PROBLEMS = frozenset((
    FLOW_WITHOUT_CONDUIT, PASSES_DMZ, CONDUIT_SKIPS_LEVEL, VENDOR_SUPPORT_ENDED,
))

BY_KEY = {finding.key: finding for finding in FINDINGS}


def label(key):
    return BY_KEY[key].label if key in BY_KEY else key


def system_findings(system):
    """Finding keys that apply to one OT system (not its flows)."""
    keys = []
    if system.vendor_support == VendorSupportChoices.ENDED:
        keys.append(VENDOR_SUPPORT_ENDED)
    if systems_known_by_name_only(OTSystem.objects.filter(pk=system.pk)).exists():
        keys.append(KNOWLEDGE_NAME_ONLY)
    if systems_without_owner(OTSystem.objects.filter(pk=system.pk)).exists():
        keys.append(NO_OWNER)
    return keys


@dataclass
class OpenFinding:
    key: str
    object: object
    detail: str

    @property
    def label(self):
        return label(self.key)

    @property
    def is_problem(self):
        return self.key in PROBLEMS


def as_rows(rows):
    """OpenFinding for each (object, key, detail)."""
    return [OpenFinding(key, obj, detail) for obj, key, detail in rows]


def all_findings(keys=None, name=str):
    """Every finding of the given keys (default: all), as OpenFinding rows. `name` as in flow_findings()."""
    wanted = [finding for finding in FINDINGS if keys is None or finding.key in keys]
    rows = []
    # All flow findings come from one pass over the flows.
    if any(finding.model is DataFlow for finding in wanted):
        rows.extend(row for row in check_flows(name=name) if keys is None or row[1] in keys)
    for finding in wanted:
        if finding.model is not DataFlow:
            rows.extend((obj, finding.key, detail) for obj, detail in finding.find())
    return as_rows(rows)
