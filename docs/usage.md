# Using the plugin

Everything is under **OT** in the navigation bar.

## Start with the systems

Add one **OT system** per production system, as people on the floor name
it: a machining centre, an automated storage system, an FMS, an MES
server. Only the name and site are needed. A system known by name only is
valid: set **Knowledge** to *Name only* and write in **Operating notes** how
to start it and who to ask. Detail comes when someone learns it.

Then, as you know more:

- **Location**: the cell, line or hall (a NetBox location).
- **Devices** and **Virtual machines**: the PLC, HMI, IPC, gateway and
  support router are ordinary NetBox devices. A device belongs to at most
  one system. Its NetBox role says what it does there.
- **Contacts**: on the system's **Contacts** tab, with the roles System
  owner, Technical responsible, Production responsible and Vendor support.
  Contacts work best as teams or functions, so they outlive staff changes.
- **Recovery notes**: where backups, install media and licences are.

The system page shows the record, its notes, contacts and a summary. When
knowledge is *Name only*, the operating notes come first. Its tabs:

- **Network**: each member with its role, addresses on the machine network
  and on the plant network, and its zone; the system's NAT.
- **Topology**: the system with its devices in the middle and its data
  flows around it, grouped by the zone at the far end. Remote access paths
  are drawn hop by hop below.
- **Data flows** and **Remote access**: the records that touch the system
  or its members.

## Machine networks and reused addresses

Many machines ship with the same internal LAN. Give each one its own VRF:
**Create internal network** on the system page makes the VRF and its prefix
in one step, puts the prefix in the zone you pick and sets it as the
system's internal network. Searching an address in NetBox then shows every
machine that uses it.

NAT uses NetBox's own fields:

- 1:1 NAT: set **NAT (inside)** on the plant address.
- Everything else leaving the machine behind the gateway: set the system's
  **Gateway**.
- Port forwarding: a data flow whose **Target address** is the outside
  address and whose target is the inside device.

## Zones and conduits

A **zone** is a group of prefixes that share a security level. Internet and
Enterprise IT are zones too, so a flow to "anywhere outside" has an end. A
prefix belongs to at most one zone; addresses in a smaller prefix with no
zone of its own fall into the zone of the containing prefix in the same VRF.

A device is in the zones of its IP addresses, and a system in the zones of
its members.

A **conduit** is the allowed path between two zones. It points at the
firewall that enforces it and says where the rule set is. It does not hold
the rules.

## Data flows

A **data flow** is one kind of conversation, read as "source opens a
connection to target". Each end is an OT system, a device, a virtual
machine, a prefix or a zone. Use the system as the end when the servers
behind it change more often than the machine; use a device when it matters
which one (remote access to one HMI, a NAT target).

**Data moves** says which way the data goes, separately from who opens the
connection. **Needed for production** marks flows production stops without;
other plugins can read those as dependencies.

When the two ends are in different zones, set the **conduit**. The plugin
never refuses a flow, but lists every flow that crosses zones without a
conduit, or with a conduit between other zones, under
**OT → Zone Crossings**. That list is the plant's list of undocumented
holes.

## Remote access

One **remote access** record per way in: method, how it is enabled (always
on, on request, key switch, disabled), the entry point device, the **path**
as data flows from outside in (pick them in order), the procedure, and the
users as contacts (Vendor support, Remote user). A hop that crosses zones
without a conduit shows up in the same report as any other flow.

## Reports

| Report | Shows |
|---|---|
| Zone Crossings | Flows between zones with no conduit or the wrong one, with **Add conduit** for the two zones. |
| Documentation Gaps | Systems known by name only or partly, without a system owner, or out of vendor support. |
| Remote Access Review | Every way in, how it is enabled, who uses it, and its review status with netbox-reviews. |
| Conduit Overview | Every conduit with its zones, firewall, flows, and flows between the same zones that lack a conduit. |
| Findings | Every open finding by kind. With netbox-reviews, **Accept as exception**; an accepted finding shows amber. |
| Audit Report | For one site or zone: zone map, systems, flows crossing zones, remote access, exceptions and gaps, stamped with the date and your name. Print it or save it as PDF from the browser, or download the same sections as a ZIP of CSV files. |

Most reports can be downloaded as CSV. Reports show the state today; keep
the saved audit report as the record of an audit.

**OT → Topology** shows the zone map (zones by level, the conduits between
them and the systems in each) and every system's topology, filtered by
location and zone.

## On NetBox's own pages

- A device or virtual machine shows its OT system and zone.
- A prefix shows its zone; a VRF shows the system it is the internal network
  of.
- A location has an **OT systems** tab with the systems in it and below it,
  and their zones.
