from netbox.search import SearchIndex

from .models import Conduit, DataFlow, OTSystem, Protocol, SystemKind, Zone


class OTSystemIndex(SearchIndex):
    model = OTSystem
    fields = (
        ('name', 100),
        ('description', 500),
        ('operating_notes', 5000),
        ('recovery_notes', 5000),
        ('comments', 5000),
    )
    display_attrs = ('kind', 'site', 'location', 'status')


class ZoneIndex(SearchIndex):
    model = Zone
    fields = (
        ('name', 100),
        ('description', 500),
    )
    display_attrs = ('level',)


class ConduitIndex(SearchIndex):
    model = Conduit
    fields = (
        ('name', 100),
        ('policy', 300),
        ('description', 500),
    )
    display_attrs = ('zone_a', 'zone_b')


class DataFlowIndex(SearchIndex):
    model = DataFlow
    fields = (
        ('source_external', 300),
        ('target_external', 300),
        ('description', 500),
        ('procedure', 5000),
        ('comments', 5000),
    )
    display_attrs = ('protocol', 'purpose', 'status')


class SystemKindIndex(SearchIndex):
    model = SystemKind
    fields = (
        ('name', 100),
        ('description', 500),
    )


class ProtocolIndex(SearchIndex):
    model = Protocol
    fields = (
        ('name', 100),
        ('description', 500),
    )


indexes = (OTSystemIndex, ZoneIndex, ConduitIndex, DataFlowIndex, SystemKindIndex, ProtocolIndex)
