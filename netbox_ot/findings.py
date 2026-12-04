"""
What counts as a finding: something in the OT documentation that a person
should look at. The plugin only warns; it never refuses to save.

Each finding has a fixed key. netbox-reviews stores exceptions against these
keys, so a key is never renamed.

    ot.flow_without_conduit   a data flow leaves its zone and names no conduit
    ot.conduit_mismatch       a data flow's conduit doesn't join its two zones
    ot.vendor_support_ended   an OT system's vendor support has ended
    ot.knowledge_name_only    an OT system is documented by name only
    ot.no_owner               an OT system has no System owner contact
"""
from dataclasses import dataclass
from typing import Callable

from django.contrib.contenttypes.models import ContentType
from django.utils.translation import gettext_lazy as _

from tenancy.models import ContactAssignment

from . import integrations, settings
from .choices import FlowStatusChoices, KnowledgeChoices, VendorSupportChoices
from .models import DataFlow, OTSystem
from .zones import ZoneResolver, conduit_fits, crossing

FLOW_WITHOUT_CONDUIT = 'ot.flow_without_conduit'
CONDUIT_MISMATCH = 'ot.conduit_mismatch'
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

def _zone_names(zones):
    return ', '.join(sorted(str(zone) for zone in zones))


def check_flows(flows=None, resolver=None):
    """
    (flow, key, detail) for every flow finding. `flows` defaults to all
    flows that are not retired.
    """
    if flows is None:
        flows = DataFlow.objects.exclude(status=FlowStatusChoices.RETIRED)
    flows = list(flows.select_related('conduit', 'target_address').prefetch_related('source', 'target'))
    resolver = resolver or ZoneResolver()
    resolver.prime_flows(flows)
    for flow in flows:
        source, target = resolver.flow_zones(flow)
        if flow.conduit_id is None:
            if crossing(source, target):
                yield flow, FLOW_WITHOUT_CONDUIT, f'{_zone_names(source)} › {_zone_names(target)}'
        elif source and target and not conduit_fits(flow.conduit, source, target):
            yield flow, CONDUIT_MISMATCH, (
                f'{flow.conduit} joins {flow.conduit.zone_a} and {flow.conduit.zone_b}, '
                f'the flow goes {_zone_names(source)} › {_zone_names(target)}'
            )


def _flows_with(key):
    return [(flow, detail) for flow, found, detail in check_flows() if found == key]


# -- OT systems ---------------------------------------------------------------

def systems_without_owner(queryset=None):
    queryset = OTSystem.objects.all() if queryset is None else queryset
    owners = ContactAssignment.objects.filter(
        object_type=ContentType.objects.get_for_model(OTSystem), role__slug=settings.get('owner_role'),
    ).values('object_id')
    return queryset.exclude(pk__in=owners)


def _systems(**filters):
    return [(system, '') for system in OTSystem.objects.filter(**filters)]


FINDINGS = (
    Finding(
        FLOW_WITHOUT_CONDUIT, _('Zone crossing without conduit'), DataFlow,
        _('A data flow whose ends are in different zones names no conduit.'),
        lambda: _flows_with(FLOW_WITHOUT_CONDUIT),
    ),
    Finding(
        CONDUIT_MISMATCH, _('Wrong conduit'), DataFlow,
        _("A data flow's conduit does not join the zones of its two ends."),
        lambda: _flows_with(CONDUIT_MISMATCH),
    ),
    Finding(
        VENDOR_SUPPORT_ENDED, _('Vendor support ended'), OTSystem,
        _("The vendor no longer supports the system."),
        lambda: _systems(vendor_support=VendorSupportChoices.ENDED),
    ),
    Finding(
        KNOWLEDGE_NAME_ONLY, _('Documented by name only'), OTSystem,
        _('Nothing but the name of the system is known.'),
        lambda: _systems(knowledge=KnowledgeChoices.NAME_ONLY),
    ),
    Finding(
        NO_OWNER, _('No system owner'), OTSystem,
        _('No contact has the System owner role on the system.'),
        lambda: [(system, '') for system in systems_without_owner()],
    ),
)

BY_KEY = {finding.key: finding for finding in FINDINGS}


def label(key):
    return BY_KEY[key].label if key in BY_KEY else key


def system_findings(system):
    """Finding keys that apply to one OT system (not its flows)."""
    keys = []
    if system.vendor_support == VendorSupportChoices.ENDED:
        keys.append(VENDOR_SUPPORT_ENDED)
    if system.knowledge == KnowledgeChoices.NAME_ONLY:
        keys.append(KNOWLEDGE_NAME_ONLY)
    if systems_without_owner(OTSystem.objects.filter(pk=system.pk)).exists():
        keys.append(NO_OWNER)
    return keys


@dataclass
class OpenFinding:
    key: str
    object: object
    detail: str
    #: The netbox-reviews exception that accepts it, or None.
    exception: object = None

    @property
    def label(self):
        return label(self.key)

    @property
    def accepted(self):
        return self.exception is not None

    @property
    def accept_url(self):
        return None if self.accepted else integrations.exception_add_url(self.object, self.key)


def with_exceptions(rows):
    """OpenFinding for each (object, key, detail), with its exception looked up."""
    return [
        OpenFinding(key, obj, detail, integrations.active_exception(obj, key))
        for obj, key, detail in rows
    ]


def all_findings(keys=None):
    """Every finding of the given keys (default: all), as OpenFinding rows."""
    wanted = [finding for finding in FINDINGS if keys is None or finding.key in keys]
    rows = []
    # Both flow findings come from one pass over the flows.
    if any(finding.model is DataFlow for finding in wanted):
        rows.extend(row for row in check_flows() if keys is None or row[1] in keys)
    for finding in wanted:
        if finding.model is not DataFlow:
            rows.extend((obj, finding.key, detail) for obj, detail in finding.find())
    return with_exceptions(rows)
