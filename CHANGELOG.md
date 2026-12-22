# Changelog

## Unreleased

New:

- **Document a System**: five steps (System, Devices, Connections, People
  and Notes, Check) that also change a system later. Devices, locations,
  addresses, networks, zones, firewalls, protocols and contacts that NetBox
  doesn't have are added where they are typed.
- **Copy from** and **Then Next System** for machines that are alike or next
  to each other.
- The system page is one page: connections drawn through the zones and
  firewalls they pass, devices, contacts, notes and **Still Open**.
- **Plant**: the zone map with the open findings and the ways in from
  outside.
- Findings are fixed in the list: name a firewall, jump host or owner, or
  confirm a path.
- A device or virtual machine can be in several OT systems.
- Protocols say how they are carried: network, serial or fieldbus, or by
  hand. USB stick, Serial and Fieldbus are added to the list.
- A data flow end given by name can have a zone.
- A conduit can say that there is no firewall.
- New findings: a flow end without a zone, and a conduit whose firewall is
  not known.
- `systems_of()` in `netbox_ot.public`, and `source_zone`, `target_zone`,
  `carried_by` and `unfiltered` in the REST API.

Changed:

- Topology is now Plant, and Remote Access is a tab in Data Flows. The old
  addresses still work.
- Data flow ends given by name get the zone at the Outside level when
  upgrading. New ones have the zone picked for them.

Removed:

- The Network, Topology, Data flows and Remote access tabs on systems, the
  **What Is Documented** card and **Create Internal Network**. The system
  page and the steps cover them.

## 0.1.0 (2026-12-22)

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
  An empty zone list offers **Create Starter Zones**.
- **What Is Documented** on each system: a checklist that fills itself
  (devices, owner, zones, flows, confirmed paths, remote access, notes),
  with a link to close each gap.
- Each data flow has a path: the conduits it passes, in order. The plugin
  suggests it from the conduits that exist and **Confirm Path** stores it;
  a confirmed path that stops fitting shows as a finding again. A flow can
  pass **via** a proxy or jump host. Findings warn when a conduit skips the
  DMZ and when a flow passes the DMZ without stopping.
- Remote access as data flows with the remote access purpose, with method,
  how access is switched on, procedure and users.
- **Create Internal Network** on a system: makes the VRF and prefix for a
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
  VMs with **Add Data Flow** and **Add Remote Access**, **Add to OT
  System** and **Add Conduit** on the device's OT card, **Set Zone** on a
  prefix and for every prefix a filtered prefix list shows, and **Add OT
  System** on locations.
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
- **Create Internal Network**, **Create Starter Zones** and **Confirm
  Path** follow the constraints set on a permission.
- Text in CSV files that would start a formula in a spreadsheet gets a
  leading `'`.
- Button labels, page titles and card headings use capital letters like
  the rest of NetBox. Explanations are under the page title.
- Findings and Topology have the same filter bar, with **Clear**.
- Python 3.12 or later is required, as in NetBox 4.7.
- `migrate` and other `manage.py` commands warn about wrong values in the
  plugin's settings.

Fixed:

- Adding or removing a system's devices and virtual machines, a zone's
  prefixes or a conduit's firewalls is now in the change log.
- `migrate netbox_ot zero` works when there are data flows.
- **Set Zone** returns only to pages of this NetBox.
- Conduits and data flows made through the REST API get their automatic
  name and default ports. An existing conduit without a name gets one.
- The REST API answers with a message when a prefix is already in another
  zone.
- **Clone** on a data flow keeps its source, target and via.
- The filter fields and button on the Findings page are in line.
- Automatic conduit names work for zones with long names.
- A filter in a report's address that is not a number is ignored instead of
  giving a server error.
- Lists and reports load faster when there are many data flows.
