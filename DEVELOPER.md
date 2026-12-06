# Developer guide

How the plugin is put together, and why.

## Ground rules

- **NetBox 4.7+ only**, through documented plugin extension points:
  generic views, `register_model_view`, `PluginTemplateExtension`,
  `get_model_urls`, NetBox's form, table, filter set and REST API base
  classes. No monkey-patching, no patched NetBox internals.
- **No dependencies** beyond NetBox. No JavaScript or CSS of its own: pages
  use NetBox's templates, cards, tables, badges and colour classes, so every
  theme works. The topology views are plain HTML with Bootstrap utility
  classes.
- **NetBox's own tables are never changed.** Every foreign key to a NetBox
  table has `db_constraint=False`, so tables left behind after removal can't
  block deleting a site, device or prefix. Data flow ends are generic
  (content type + ID).
- **No database queries at startup.** Form querysets are lazy; `ready()`
  only connects signals and registers findings with netbox-reviews.
- **Other plugins only through guarded public modules**: our
  `public.py` for others, `netbox_reviews.public` for reviews. No other
  plugin's internals are imported.

## Module map

| Module | Responsibility |
|---|---|
| `models.py` | `SystemKind` and `Protocol` (lists edited in the UI), `OTSystem`, `Zone`, `Conduit`, `DataFlow` and their through tables (`SystemDevice`, `SystemVirtualMachine`, `ZonePrefix`, `ConduitDevice`). |
| `zones.py` | `ZoneResolver`: which zones an address, device, VM, system or prefix is in. Loads all zoned prefixes once and addresses in bulk. |
| `findings.py` | The finding keys and how each is found. `check_flows()` is the one pass over data flows. |
| `integrations.py` | Optional netbox-reviews support: register findings, read exceptions and review status. |
| `public.py` | The stable interface for other plugins (docs/integrating.md). |
| `topology.py` | Data for the system topology and the zone map. |
| `reports.py` | Report views, CSV export, the audit report and its ZIP. |
| `signals.py` | Contact roles after migrate, deleting flows whose device/VM/prefix end is deleted, `links_changed`. |
| `template_content.py` | Cards on device, VM, prefix and VRF pages. |
| `views.py` | Model views, the system tabs, Create internal network and the location tab. |
| `forms.py`, `filtersets.py`, `tables.py`, `urls.py`, `navigation.py`, `search.py`, `api/` | Standard NetBox UI and REST API. |
| `settings.py`, `choices.py` | Settings access and contact roles; choice sets (several extendable through `FIELD_CHOICES`). |
| `management/commands/prepare_ot_uninstall.py` | Clears NetBox rows pointing at the plugin's objects before removal. |

## Zones

Zones are assigned to prefixes, never to devices. An address is in the zone
of the most specific zoned prefix containing it in the same VRF (global is
VRF `None`). Device zones come from addresses on its interfaces; VM zones
from addresses on its VM interfaces; a system's from its members.

A flow **crosses** zones when both ends have zones and share none. An end
that spans zones (a system with members on two networks) may talk inside
one, so it isn't flagged. The target's zone comes from `target_address`
when set, because that is the address the firewall sees.

Zone lookups happen in Python, not SQL: the number of zoned prefixes is
small, and prefix containment across VRFs is awkward in one query.
`ZoneResolver.prime*()` loads what a page needs in a few queries.

## Data flow ends

Ends are generic foreign keys limited to `models.FLOW_END_TYPES`, or a
name for an end outside the plant (`DataFlow.clean()` wants exactly one per
end, and at least one end in NetBox). Flows at
an OT system or zone are deleted with it through `GenericRelation`; flows at
a device, VM or prefix are deleted by a `pre_delete` receiver, one by one so
each lands in the change log.

## Remote access

Remote access has no model of its own: it is a `DataFlow` whose purpose is
`PurposeChoices.REMOTE_ACCESS`, with `access_method`, `access_enabled`,
`procedure` and contacts. An end outside the plant has no object: its
`*_type` and `*_id` are empty and `*_external` holds a name. `ZoneResolver`
puts such an end in the zones marked `outside`. Migration 0003 moved the
earlier remote access records onto data flows.

## Findings and netbox-reviews

`findings.FINDINGS` lists each finding with its key, model and a `find()`
callable returning `(object, detail)` pairs. On startup they are offered to
`netbox_reviews.public.register_finding()` when that plugin is installed and
its `API_VERSION` is 1. Every call into it is wrapped, so a reviews version
with other names logs an error instead of breaking OT pages. Keys are never
renamed: exceptions refer to them.

## Tests

```bash
cd /opt/netbox/netbox
python manage.py test netbox_ot --keepdb
```

`tests/utils.Plant` builds a small plant: two zones, a server, and a
machine with a PLC on its own VRF and a gateway on the cell network.
Every behaviour change gets a test; CI runs the suite on the oldest
supported NetBox.

## Releases

Keep `version` in `pyproject.toml` and `NetBoxOTConfig.version` the same.
Move `## Unreleased` in `CHANGELOG.md` to `## X.Y.Z (YYYY-MM-DD)`.
