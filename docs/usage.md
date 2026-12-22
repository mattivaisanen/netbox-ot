# Using the plugin

Everything is under **OT** in the navigation bar, in two kinds of work:

- **Plant Network**, set up once, usually by the network team, and changed
  when firewalls change: zones and their levels, which prefixes are in which
  zone, and conduits (one per firewall crossing).
- **Systems**, documented one machine at a time by OT engineers: the OT
  system, its devices, contacts and notes, its data flows ("X talks to Y
  over Z, for W") and remote access.

Documenting a machine never means editing zones or conduits: the plugin
tells you which zone each device is in and which conduits a flow passes.

| Menu group | Items |
|---|---|
| Systems | OT Systems, Data Flows, Remote Access |
| Plant Network | Zones, Conduits, Topology |
| Review | Findings, Audit Report |
| Lists | System Types, Protocols |

## Start with the systems

The kinds of system and the protocols are lists you can change under
**OT → Lists** (System Types, Protocols). A protocol's **default ports**
(OPC UA 4840, Modbus TCP 502, ...) are filled in on a data flow that gives
no ports of its own.

Add one **OT system** per production system, as people on the floor name
it: a machining centre, an automated storage system, an FMS, an MES
server. Only the name and site are needed. A system known by name only is
valid: write in **Operating notes** how to start it and who to ask. Detail
comes when someone learns it.

Then, as you know more:

- **Location**: the cell, line or hall (a NetBox location).
- **Devices** and **Virtual machines**: the PLC, HMI, IPC, gateway and
  support router are ordinary NetBox devices. A device belongs to at most
  one system. Its NetBox role says what it does there.
- **Contacts**: on the system's **Contacts** tab, with the roles System
  owner, Technical responsible, Production responsible and Vendor support.
  Contacts work best as teams or functions, so they outlive staff changes.
- **Recovery notes**: where backups, install media and licences are.

The system page shows the record, its notes, contacts and a summary, and a
**Documentation Status** card: a checklist that fills itself from what is
recorded (devices, system owner, zones, data flows, confirmed paths, remote
access, operating and recovery notes). Each open line links to the form
that closes it. A system with no devices, data flows or notes is shown as
the finding **No details recorded**. Its tabs:

- **Network**: each member with its role, addresses on the machine network
  and on the plant network, and its zone; the system's NAT.
- **Topology**: the system with its devices in the middle and its data
  flows around it, grouped by the zone at the far end.
- **Data flows** and **Remote access**: the flows that touch the system or
  its members; the remote access tab shows those with the remote access
  purpose.

## Machine networks and reused addresses

Many machines ship with the same internal LAN. Give each one its own VRF:
**Create Internal Network** on the system page makes the VRF and its prefix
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

A zone's **Level** is its Purdue level: Outside (the internet, a vendor's
network), Level 5, Level 4, DMZ, Level 3 down to Level 0. The zone map draws
zones in that order. While there are no zones, the zone list offers
**Create Default Zones**: Internet (Outside), Enterprise (Level 4),
Industrial DMZ, Site operations (Level 3) and Area control (Level 2). Each is
an ordinary zone to rename or delete.

A device is in the zones of its IP addresses, and a system in the zones of
its members.

Zones group networks, conduits connect zones, and data flows pass through conduits. A **conduit** is
one firewall crossing between two neighbouring zones. It points at the
firewall that enforces it and says where the rule set is. It does not hold
the rules. A flow may pass several conduits: a PLC in a cell reaching the
internet passes the cell firewall, the core firewall and the edge firewall.

A conduit that joins the plant floor (levels 0 to 3) straight to level 4,
level 5 or the outside skips the DMZ. It is shown as the finding **Conduit
skips a level**.

## Data flows

A **data flow** is one kind of conversation, read as "source opens a
connection to target". Each end is an OT system, a device, a virtual
machine, a prefix or a zone. An end outside the plant (a vendor's cloud
service, a remote engineer) needs no NetBox object: leave the object empty
and type its name under **Outside source** or **Outside target**. Ends given
by name are in the zones at the **External** level, so their path can be
checked. Use the system as the end when the servers
behind it change more often than the machine; use a device when it matters
which one (remote access to one HMI, a NAT target).

The form reads like the flow's sentence: the **source** talks to the
target, **over** a protocol and ports, **for** a purpose. **Data direction**
says which way the data goes (source to target, target to source, both
ways), separately from who opens the connection: the source always opens
it, and data can still flow back. **Target address** (under NAT) is the
address actually dialled when it is not the target's own. **Required for production** marks flows production stops without;
other plugins can read those as dependencies.

### Path

When the two ends are in different zones, the flow's page shows its
**Path**: the zones and conduits it passes, in order.

- **Suggested**: the plugin found the shortest way through the conduits
  that exist. Nobody has vouched for it yet, so it is a finding (**Path not
  confirmed**) until someone clicks **Confirm Path**.
- **Confirmed**: someone looked and agreed. The page says when and who.
- **No path**: no conduits lead from the source's zone to the target's.
  **Add Conduit** opens the conduit form with the zones filled in.
- **No longer valid**: a conduit on the confirmed path was deleted or moved
  to other zones, or an end moved to another zone. Confirm the new
  suggestion or edit the path.

**Edit Path** lets you pick the conduits by hand, in any order; the plugin
puts them in order from the source. A conduit's page lists every flow that
passes it, which is what a firewall owner reviews.

**Via** is a device or virtual machine the connection ends at on the way,
such as a proxy or jump host in the DMZ. The path then runs from the source
to the via, then from the via to the target. A flow whose path goes
through the DMZ without a via there is shown as **Passes through the DMZ without stopping**: traffic between the plant and IT should end in the DMZ.

The plugin never refuses a flow; these are warnings.

## Remote access

Remote access is a data flow whose purpose is **Remote access**, usually
from an end outside the plant to the support router, gateway or system it
reaches. Its **Remote access** fields say how: the method, how it is
switched on (always on, on request, key switch, disabled) and the procedure.
Its users are contacts on the flow (Vendor support, Remote user). **Add
Remote Access** on a system's Remote access tab starts one with the system
as target. Its path is checked like any other flow's.

Remote access has its own short form (**Add Remote Access**): who connects
(a device, or an outside end by name), to what, via which jump host or
vendor router, the method, how it is switched on and the procedure. Add
the people who use it as contacts on the flow afterwards. The ordinary data
flow form leaves these fields out.

## Findings and reports

Each finding shows on the object it is about: the system page (with its
flows' findings), the data flow, the conduit and the zone. The conduit list
has a **Findings** column and a **Data flows** column.

| Page | Shows |
|---|---|
| Findings | Every open finding in the plant, grouped by kind, filtered by site, zone and OT system. |
| Remote Access | Every way in, how it is enabled and who uses it. |
| Audit Report | For one site or zone: zone map, systems, flows crossing zones, remote access and gaps, stamped with the date and your name. Print it or save it as PDF from the browser, or download the same sections as a ZIP of CSV files. |

| Finding | On | When |
|---|---|---|
| No path | Data flow | It leaves its zone and no conduits lead to its target. |
| Path not confirmed | Data flow | Nobody confirmed its path, or the confirmed path no longer fits. |
| Passes through the DMZ without stopping | Data flow | Its path goes through the DMZ with no via there. |
| Conduit skips a level | Conduit | It joins levels 0 to 3 straight to level 4, level 5 or Outside. |
| Vendor support ended | OT system | Vendor support is Ended. |
| No details recorded | OT system | No devices, data flows or notes. |
| No system owner | OT system | No contact in the owner role. |

Findings warn; nothing is ever refused. These pages can be downloaded as
CSV. They show the state today; keep the saved audit report as the record
of an audit.

**OT → Topology** shows the zone map (zones by level, the conduits between
them and the systems in each) and every system's topology, filtered by
location and zone.

## On NetBox's own pages

Most documenting starts from the page you are already on:

- **Device or virtual machine**: an OT card with its system, zones and the
  conduits it enforces. **Add to OT System** when it belongs to none. A
  device with addresses in two or more zones (a firewall) gets **Add
  conduit**, with itself as the enforcing device. The **Data flows** tab
  lists the flows that start, end or pass via it, with **Add Data Flow**
  (this device as source) and **Add Remote Access** (this device as
  target).
- **Prefix**: its zone and **Set Zone**. The prefix list has a **Set Zone**
  button for every prefix it shows: filter the list (by site, VLAN group,
  tag), click **Set Zone**, pick the zone. Untick a prefix to leave it out.
- **VRF**: the system it is the internal network of.
- **Location**: **Add OT System** with the site and location filled in, and
  an **OT systems** tab with the systems in it and below it, and their
  zones.
