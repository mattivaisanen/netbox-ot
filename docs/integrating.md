# Integrating with other plugins

Other plugins and scripts use the OT plugin through one module,
`netbox_ot.public`. Its names are stable: they keep their name and meaning
until `API_VERSION` goes up, which the [changelog](../CHANGELOG.md)
announces under its own heading. Every other module is internal and may
change in any release.

Import it guarded, so your plugin also works without netbox-ot:

```python
try:
    from netbox_ot import public as ot
except ImportError:
    ot = None
```

The module can be imported before Django's apps are loaded; it only looks up
models when a function is called. Check `ot.API_VERSION` and switch your
integration off with a warning on a version you don't know.

## What it offers

| Name | What it gives |
|---|---|
| `API_VERSION` | `1`. Raised only on a breaking change. |
| `dependency_links(since=None)` | Active data flows marked "needed for production", as `(source, target, flow)` tuples: the source needs the target. With `since` (a datetime), only flows changed since then. |
| `system_of(obj)` | The OT system a device or virtual machine belongs to, or `None`. |
| `members(system)` | The devices and virtual machines of a system. |
| `links_changed` | A Django signal sent when data flows or memberships change, so you can refresh what you built from them. |

## netbox-relationships

netbox-relationships can show OT data flows as derived "depends on" links,
built only from `dependency_links()`, and use `system_of()` to group
member devices under their system on its service map. Until it does,
relationships to OT systems can be added by hand: OT systems are ordinary
NetBox objects.

## netbox-reviews

The OT plugin uses `netbox_reviews.public` (API version 1) the same way,
guarded. It registers its findings there, so they also appear in that
plugin's reports:

| Finding key | Raised on | When |
|---|---|---|
| `ot.flow_without_conduit` | Data flow | Its ends are in different zones and no conduit is set. |
| `ot.conduit_mismatch` | Data flow | Its conduit does not join the flow's two zones. |
| `ot.vendor_support_ended` | OT system | Vendor support is Ended. |
| `ot.knowledge_name_only` | OT system | Knowledge is Name only. |
| `ot.no_owner` | OT system | No contact in the owner role. |

Keys never change, because exceptions refer to them.
