from netbox.search import SearchIndex

from .models import Conduit, DataFlow, OTSystem, RemoteAccess, Zone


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
        ('description', 500),
        ('comments', 5000),
    )
    display_attrs = ('protocol', 'purpose', 'status')


class RemoteAccessIndex(SearchIndex):
    model = RemoteAccess
    fields = (
        ('name', 100),
        ('description', 500),
        ('procedure', 5000),
    )
    display_attrs = ('method', 'enabled')


indexes = (OTSystemIndex, ZoneIndex, ConduitIndex, DataFlowIndex, RemoteAccessIndex)
