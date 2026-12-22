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
  only connects signals.
- **No other plugin is imported.** Other plugins use ours through
  `public.py`.

## Module map

| Module | Responsibility |
|---|---|
| `models.py` | `SystemKind` and `Protocol` (lists edited in the UI), `OTSystem`, `Zone`, `Conduit`, `DataFlow` and their through tables (`SystemDevice`, `SystemVirtualMachine`, `ZonePrefix`, `ConduitDevice`). |
| `zones.py` | `ZoneResolver`: which zones an address, device, VM, system or prefix is in, and each flow's `Route`. Loads all zoned prefixes and conduits once and addresses in bulk. |
| `access.py` | `Access`: which of the objects behind a page the user may view. Zones, paths and findings are worked out from all data, then filtered with it. |
| `documentation.py` | The "What is documented" checklist on a system page, derived from what is recorded. |
| `paths.py` | Flow paths: suggest the shortest path through the conduits, check a confirmed path still fits, order conduits picked by hand, the Purdue checks. No database access of its own. |
| `findings.py` | The finding keys and how each is found. `check_flows()` is the one pass over data flows. |
| `public.py` | The stable interface for other plugins (docs/integrating.md). |
| `topology.py` | Data for the system topology and the zone map. |
| `reports.py` | The Findings list (with its site, zone and system filter), Remote access, Topology and the audit report with its ZIP. |
| `signals.py` | Contact roles after migrate, deleting flows whose device/VM/prefix end is deleted, `links_changed`. |
| `template_content.py` | Cards and buttons on device, VM, prefix, prefix list, VRF and location pages. |
| `views.py` | Model views, the system tabs, Create internal network, the Data flows tab on devices and VMs, Add to OT system, Set zone, Confirm path and the location tab. |
| `forms.py`, `filtersets.py`, `tables.py`, `urls.py`, `navigation.py`, `search.py`, `api/` | Standard NetBox UI and REST API. |
| `settings.py`, `choices.py` | Settings access, the settings check and contact roles; choice sets (several extendable through `FIELD_CHOICES`). |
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

## Paths

A flow's path is the conduits it passes, stored in `DataFlow.path` as a list
of conduit IDs in order from the source, with `path_confirmed` (when) and
`path_confirmed_by` (username, as text so no user table is referenced).

- **Why a list of IDs and not a through table:** the order matters, a
  path may pass the same conduit twice (out to a DMZ proxy and back), and
  the list is part of the flow's own change log entry. A deleted conduit
  leaves its ID behind, so the path visibly stops fitting instead of
  silently getting shorter.
- **Suggest, never store unconfirmed:** `paths.suggest()` does a
  breadth-first search over the zone graph (zones as nodes, conduits as
  edges) from the source's zones to the via's, then to the target's. Only
  **Confirm path**, the form, the import or the API store a path.
- **Checked on every view:** `paths.walk()` follows the stored path from
  the source; it fits when it reaches the target through the via. A conduit
  moved to other zones or an end that changed zone shows up immediately.
- **Purdue checks** use `ZoneLevelChoices.PLANT`, `DMZ` and `ABOVE_DMZ`.
  Levels added through `FIELD_CHOICES` are drawn but not checked.
- Migration 0009 turned each flow's single conduit into a one-step
  confirmed path.

`models.with_flow_count()` annotates conduits with the flows whose path
passes them, through an array-contains subquery.

## Data flow ends

Ends are generic foreign keys limited to `models.FLOW_END_TYPES`, or a
name for an end outside the plant (`DataFlow.clean()` wants exactly one per
end, and at least one end in NetBox). Flows at
an OT system or zone are deleted with it through `GenericRelation`; flows at
a device, VM or prefix are deleted by a `pre_delete` receiver, one by one so
each lands in the change log. A flow whose via (a device or VM, generic like
the ends) is deleted loses the via instead.

## Entry points on NetBox's pages

Everything is added through documented extension points: `buttons()`,
`list_buttons()` and `right_page()` in `template_content.py`, and tabs
registered with `register_model_view()` on `Device`, `VirtualMachine` and
`Location`. NetBox's bulk action menu can't be extended by a plugin, so the
prefix list's **Set zone** is a list button that carries the list's filters
to `SetZoneView`, which lists those prefixes with a checkbox each.

**Add conduit** shows on devices with addresses in two or more zones,
because that is what a firewall between zones looks like without relying on
any site's role names.

## Remote access

Remote access has no model of its own: it is a `DataFlow` whose purpose is
`PurposeChoices.REMOTE_ACCESS`, with `access_method`, `access_enabled`,
`procedure` and contacts. It has its own form (`RemoteAccessForm`, views
`add_remote_access` and `edit_remote_access`); the ordinary edit view
redirects remote access there, and `DataFlowForm` leaves the remote access
purpose and fields out. An end outside the plant has no object: its
`*_type` and `*_id` are empty and `*_external` holds a name. `ZoneResolver`
puts such an end in the zones at level `ZoneLevelChoices.OUTSIDE`. Migration 0003 moved the
earlier remote access records onto data flows.

## Findings

`findings.FINDINGS` lists each finding with its key, model and a `find()`
callable returning `(object, detail)` pairs. Findings only warn; nothing is
refused on save. Keys are never renamed.

## Tests

```bash
cd /opt/netbox/netbox
python manage.py test netbox_ot --keepdb
```

`tests/utils.Plant` builds a small plant: two zones, a server, and a
machine with a PLC on its own VRF and a gateway on the cell network.
Every behaviour change gets a test. Pull requests run the suite on the
newest supported NetBox; a manual run also covers the oldest.

## Releases

Keep `version` in `pyproject.toml` and `NetBoxOTConfig.version` the same.
Move `## Unreleased` in `CHANGELOG.md` to `## X.Y.Z (YYYY-MM-DD)`, and
update the tag in the installation commands. After the merge, run the Test
workflow by hand, then tag the commit `vX.Y.Z` and publish a release with
that changelog entry.
