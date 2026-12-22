# Changelog

## Unreleased

New:

- OT systems with member devices and virtual machines, internal network,
  gateway, kind, status, criticality, vendor support,
  operating and recovery notes, and contacts by role. Contact roles System
  owner, Technical responsible, Production responsible, Vendor support and
  Remote user are added on install.
- Zones made of prefixes, conduits between zones, and data flows between
  OT systems, devices, virtual machines, prefixes and zones. An end outside
  the plant is given by name only and belongs to the zones at the Outside
  level.
- Zone levels run from Outside through Level 5 to Level 0, with the DMZ.
  An empty zone list offers **Create starter zones**.
- **What is documented** on each system: a checklist that fills itself
  (devices, owner, zones, flows, confirmed paths, remote access, notes),
  with a link to close each gap.
- Each data flow has a path: the conduits it passes, in order. The plugin
  suggests it from the conduits that exist and **Confirm path** stores it;
  a confirmed path that stops fitting shows as a finding again. A flow can
  pass **via** a proxy or jump host. Findings warn when a conduit skips the
  DMZ and when a flow passes the DMZ without stopping.
- Remote access as data flows with the remote access purpose, with method,
  how access is switched on, procedure and users.
- **Create internal network** on a system: makes the VRF and prefix for a
  machine's own LAN and puts the prefix in a zone.
- Topology tab on each system and **OT → Topology** with the plant-wide
  zone map.
- Findings shown on the system, data flow, conduit and zone they are
  about, and one plant-wide **Findings** list filtered by site, zone and
  system. A **Remote access** list and a printable audit report per site
  or zone with a ZIP of CSV files.
- The OT menu is split into Systems (documented per machine), Plant network
  (set up once), Review and Lists. A data flow reads as "X talks to Y over
  Z, for W"; **Data goes** replaces **Data moves**.
- Protocols have default ports, filled in on data flows that give none.
- A conduit's name can be left empty; it becomes "Zone A ↔ Zone B".
- OT system and zone shown on device, virtual machine, prefix and VRF
  pages; an **OT systems** tab on locations.
- Document from NetBox's own pages: a **Data flows** tab on devices and
  VMs with **Add data flow** and **Add remote access**, **Add to OT
  system** and **Add conduit** on the device's OT card, **Set zone** on a
  prefix and for every prefix a filtered prefix list shows, and **Add OT
  system** on locations.
- Remote access has a short form of its own; the data flow form no longer
  shows the remote access fields.
- System kinds and protocols are lists edited in the web UI under
  **OT → Lists**, starting with a common set. TCP (other) and UDP (other)
  cover applications that use their own port; the data flow's ports say
  which.
- A **+** button next to Vendor and Kind on systems and Protocol on data
  flows adds a new entry without leaving the form.
- REST API for all objects, and `netbox_ot.public` for other plugins
  (API version 1).
- `prepare_ot_uninstall` command for removing the plugin cleanly.

Changed:

- System pages, topology, the zone map, reports and the OT cards on
  NetBox's own pages leave out members, addresses, zones, conduits, data
  flows and contacts the user has no permission to view. Users with limited
  permissions may see less than before; see
  [Permissions](docs/installation.md#permissions).

Fixed:

- Adding or removing a system's devices and virtual machines, a zone's
  prefixes or a conduit's firewalls is now in the change log.
- `migrate netbox_ot zero` works when there are data flows.
- **Set zone** returns only to pages of this NetBox.
