# netbox-ot

A NetBox plugin for documenting OT: the production systems of a plant, what
each one is made of, who answers for it, what it talks to, and how someone
outside the plant reaches it.

It answers the questions asked when a machine stops or an auditor calls:

- **What is this machine, and how do I run it?** One record per production
  system, with its devices, its operating and recovery notes and its
  contacts. A system can be recorded with nothing but its name and added to
  later.
- **Which networks can reach the shop floor?** Zones and conduits in the
  IEC 62443 sense, data flows between systems, and for each flow the
  firewalls it passes, confirmed by a person.
- **How does the vendor get in?** Every way in from outside, with
  how it is switched on and who uses it.

## How it works

**Zones are places, conduits are doors, flows are journeys.** A zone is a
group of networks with the same protection (a cell, the plant floor, the
office, the internet). A conduit is one firewall crossing between two
neighbouring zones. A data flow is one conversation, "X talks to Y over Z,
for W", and passes as many conduits as it takes to get there.

The plant network (zones, which prefixes are in them, conduits) is set up
once, usually by the network team. Systems (machines, their devices, flows
and remote access) are documented one at a time by OT engineers, often
from the device's own NetBox page. Documenting a machine never means
editing zones or conduits: the plugin works out which zone each device is
in and which conduits a flow passes, and asks a person to confirm.

## What it adds

- **OT systems**: a machine, a storage system, an FMS or a server
  application, as people on the floor name it. Member devices and virtual
  machines, the machine's own network (VRF) and its gateway, kind, status,
  criticality, vendor support, operating and recovery notes, and contacts
  by role (System owner, Technical
  responsible, Production responsible, Vendor support).
- **Zones** made of prefixes, each at a Purdue level (Outside for the
  internet). A device's zone follows from its IP addresses, so moving it to
  another subnet moves it to another zone. A new plant can start from a
  set of starter zones.
- **What is documented**: a checklist on each system that fills itself from
  what is recorded and links to the form that closes each gap.
- **Conduits**: one firewall crossing between two neighbouring zones, and
  the firewall that enforces it.
- **Data flows**: who opens a connection to whom, protocol, ports, purpose,
  and whether production needs it. An end outside the plant, such as a
  vendor's cloud service, is just a name.
- **Paths**: the conduits a flow passes, in order. The plugin suggests the
  path from the conduits that exist and a person confirms it with one
  click; nothing is assumed silently. A flow can also pass **via** a proxy
  or jump host. Two Purdue checks warn when a conduit joins the plant floor
  straight to a level above the DMZ, and when a flow goes through the DMZ
  without stopping there.
- **Remote access** is a data flow with that purpose: it also records the
  method, how access is switched on, the procedure and its users.
- **Create internal network**: the VRF and prefix for a machine's own LAN in
  one step, so machines that reuse the same addresses stay apart.
- **Topology**: a tab on every system (its flows grouped by zone around its
  devices) and **OT → Topology** with the plant-wide zone map.
- **Findings** on the object they are about, and one plant-wide Findings
  list filtered by site, zone and system. A **Remote access** list and a
  printable **audit report** per site or zone (also as a ZIP of CSV
  files).
- On NetBox's own pages, so most documenting starts where you already are:
  a **Data flows** tab and an OT card on devices and VMs (**Add to OT
  system**, **Add conduit** on firewalls), **Set zone** on a prefix and on
  the filtered prefix list, **Add OT system** and an **OT systems** tab on
  locations.

Places, devices, addresses, VRFs, NAT, cables and contacts are NetBox's own
objects, used as they are.

## Works with

All optional, none required:

- **netbox-relationships**: reads the data flows marked "needed for
  production" through `netbox_ot.public` (see
  [docs/integrating.md](docs/integrating.md)).
- **netbox-calendar**: add `netbox_ot.otsystem` to its card models to see
  maintenance events on system pages.

## Requirements

- NetBox 4.7 or later (tested on 4.7.0).
- No other plugins or Python packages.

## Installation

```bash
pip install git+https://github.com/mattivaisanen/netbox-ot.git
```

```python
# configuration.py
PLUGINS = ['netbox_ot']
```

```bash
cd /opt/netbox/netbox && python manage.py migrate netbox_ot
sudo systemctl restart netbox netbox-rq
```

Give users the `netbox_ot` permissions they need under
**Admin → Permissions**. See [docs/installation.md](docs/installation.md).

## Upgrading

```bash
pip install --upgrade --force-reinstall --no-deps git+https://github.com/mattivaisanen/netbox-ot.git
cd /opt/netbox/netbox && python manage.py migrate
```

Then restart NetBox. The [changelog](CHANGELOG.md) lists what each version
needs.

## Uninstalling

The plugin never changes NetBox's own tables, so devices, addresses, VRFs
and contacts stay. The OT data itself is deleted, so make a backup first if
you may need it. To remove the plugin cleanly:

```bash
cd /opt/netbox/netbox
python manage.py prepare_ot_uninstall
python manage.py migrate netbox_ot zero
```

Then take `netbox_ot` out of `PLUGINS`, restart NetBox and
`pip uninstall netbox-ot`.

## Documentation

- [Installation, upgrading and uninstalling](docs/installation.md)
- [Using the plugin](docs/usage.md)
- [Configuration](docs/configuration.md)
- [REST API](docs/api.md)
- [Integrating with other plugins](docs/integrating.md)
- [Developer notes](DEVELOPER.md)
- [Changelog](CHANGELOG.md)

## License

Apache License 2.0, see [LICENSE](LICENSE).
