# Using the plugin

Everything is under **OT** in the navigation bar.

| Menu group | Items | For |
|---|---|---|
| Systems | Plant, OT Systems, Data Flows | Documenting machines, one at a time |
| Plant Network | Zones, Conduits | The network team, when networks or firewalls change |
| Review | Findings, Audit Report | Seeing what needs attention |
| Lists | System Types, Protocols | The choices offered elsewhere |

## Document a system

**Document a System** on the Plant page, the OT Systems list or a location
starts five steps. Each step saves by itself. **Save and Finish** stops
anywhere, the steps can be opened in any order, and the same steps are how a
system is changed later.

### 1. System

The name operators use, and the site. A location that NetBox does not have is
added under the site when you save.

**Copy from** is for similar machines. The roles of its devices, its
connections and its contacts are copied to the next steps, where you can
check and change them. Names and addresses are not copied.

### 2. Devices

One line for each device: name, role and addresses. Only the name is
required. Devices in NetBox are suggested as you type, and **Select From**
lists those at the same location. A new name becomes a device with the type
"Unknown" to fill in later.

- **Plant address**: how the plant reaches it.
- **Internal address**: on the machine's own network. The first
  one makes a VRF for the machine, so many machines can use the same
  addresses.

A network NetBox does not have is listed below with a suggested size and
zone. Check both before saving.

A device can be in several systems, such as a server that many machines
share. The X takes a device out of the system. It stays in NetBox.

### 3. Connections

One line for each connection: who connects, the target, the protocol and
the purpose. The end that starts the connection comes first. Leave an end
blank to use the system as a whole. Do not list connections inside the
machine.

Names NetBox does not have are listed below, to say what each one is: a new
server or device, another OT system, or a **name only** for something that
needs no NetBox object, such as a vendor's service. Select a zone for a name so
that its path can be calculated.

A new protocol asks what carries it: the network, serial or fieldbus, or a
person. Only the network passes zones and firewalls.

**Remote access** has its own lines, with the access method and how access
is enabled.

### 4. Contacts and Notes

The system's contacts by role, and two notes: how to start, stop and use the
machine, and how to bring it back. Teams outlive staff changes better than
names of people.

### 5. Check

The connections are drawn through the zones they pass. Name the firewall
between two zones once and every connection through there follows it, or say
there is no firewall. **Confirm Paths** records that you checked and accepted them.

A connection that goes through a DMZ without stopping is marked. Name the
jump host there to solve it, or save as it is.

**Then Next System** starts the next one at the same location.

## The system page

The picture comes first, then the record, notes, contacts and devices.
**Missing Information** lists what is missing, each line with a button to the step
that solves it. **Edit** on a card opens its step.

## Plant

The zone map: zones from the outside down, the firewalls between them, and
the systems and servers in each. It can be narrowed to a site, location or
zone. Beside it are the open findings and the ways in from outside.

## Network address translation

NAT uses NetBox's own fields:

- 1:1 NAT: set **NAT (inside)** on the plant address.
- Everything else leaving the machine behind the gateway: set the system's
  **Gateway**, under **More** in the Devices step.
- Port forwarding: a data flow whose **Target address** is the outside
  address and whose target is the inside device.

## Zones and conduits

A **zone** is a group of prefixes that share a security level. Internet and
Enterprise IT are zones too, so a flow to "anywhere outside" has an end. A
prefix belongs to at most one zone; addresses in a smaller prefix with no
zone of its own fall into the zone of the containing prefix in the same VRF.

A zone's **Level** is its Purdue level: External (the internet, a vendor's
network), Level 5, Level 4, DMZ, Level 3 down to Level 0. The zone map draws
zones in that order. While there are no zones, the zone list offers
**Create Default Zones**: Internet (External), Enterprise (Level 4),
Industrial DMZ, Site operations (Level 3) and Area control (Level 2). Each is
an ordinary zone to rename or delete.

A device is in the zones of its IP addresses, and a system in the zones of
its members.

Zones group networks, conduits connect zones, and data flows pass through
conduits. A **conduit** is one firewall crossing between two neighboring
zones. It points at the firewall that enforces it and says where the rule set
is, or says that there is no firewall. It does not hold the rules. A flow may
pass several conduits: a PLC in a cell reaching the internet passes the cell
firewall, the core firewall and the edge firewall.

A conduit that joins the plant floor (levels 0 to 3) straight to level 4,
level 5 or the outside skips the DMZ. It is shown as the finding **Conduit
skips a level**.

## Data flows

A **data flow** is one connection, read as "source opens a connection to
target". The Connections step makes them, and the **Data Flows** list shows
all of them, with tabs for **Remote Access** and for those that need
attention.

A flow's own form has more than the step does:

- Each end can also be a prefix or a zone.
- **Data direction** says which way the data goes, separately from who opens the
  connection.
- **Target address** is the address that is used for the connection, when NAT
  makes it different from the target's own.
- **Required for production** marks flows production stops without. Other
  plugins can read those as dependencies.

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

Remote access is a data flow with the purpose **Remote access**. Its form
adds the jump host or vendor router it goes through and the procedure. The
people who use it are contacts on the flow. Its path is checked like any
other flow's.

## Findings and reports

**Findings** lists everything that needs attention, filtered by site, zone,
type and OT system. Most of them are corrected on the same page: name the firewall, the
jump host or the owner, or confirm the path. The rest link to the step that
solves them.

| Finding | On | When |
|---|---|---|
| No path | Data flow | It leaves its zone and no conduits lead to its target. |
| Path not confirmed | Data flow | Nobody confirmed its path, or the confirmed path no longer fits. |
| Passes through the DMZ without stopping | Data flow | Its path goes through a DMZ with no jump host or proxy there. |
| No zone | Data flow | An end has no address in a zone, or is a name with no zone selected. |
| Conduit skips a level | Conduit | It joins levels 0 to 3 straight to level 4, level 5 or External. |
| Unknown firewall | Conduit | It names no firewall and does not say that there is none. |
| Vendor support ended | OT system | Vendor support is Ended. |
| No details recorded | OT system | No devices, data flows or notes. |
| No system owner | OT system | No contact in the owner role. |

Findings warn; nothing is ever refused.

The **Audit Report** covers one site or zone: zone map, systems, flows
crossing zones, remote access and missing information, stamped with the date and your name.
Print it, save it as PDF from the browser, or download it as a ZIP of CSV
files. It shows the state today, so keep the saved copy as the record.

## On NetBox's own pages

Most documenting starts from the page you are already on:

- **Device or virtual machine**: an OT card with its system, zones and the
  conduits it enforces. **Add to OT System** puts it in a system, or starts a new one. A
  device with addresses in two or more zones (a firewall) gets **Add
  conduit**, with itself as the enforcing device. The **Data flows** tab
  lists the flows that start, end or pass via it, with **Add Data Flow**
  (this device as source) and **Add Remote Access** (this device as
  target).
- **Prefix**: its zone and **Set Zone**. The prefix list has a **Set Zone**
  button for every prefix it shows: filter the list (by site, VLAN group,
  tag), click **Set Zone**, pick the zone. Untick a prefix to leave it out.
- **VRF**: the system it is the internal network of.
- **Location**: **Document a System** with the site and location filled in, and
  an **OT systems** tab with the systems in it and below it, and their
  zones.
