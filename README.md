# netbox-ot

A NetBox plugin for documenting the production systems (OT) of a factory or
plant: what each machine is made of, who answers for it, what it talks to,
and how someone outside the plant can reach it. It is for the OT and network
people who keep a plant running, and for anyone who has to answer an
auditor's questions about it.

![An OT system's page](docs/images/system.png)

## What it does

- **OT systems**: one record per machine or application, with its devices,
  contacts, operating notes and recovery notes. A name is enough to start.
- **Documentation Status**: a checklist on each system that shows what is
  still missing.
- **Zones**: networks that share a level of protection. A device's zone
  follows from its IP addresses.
- **Conduits**: the firewall crossings between zones.
- **Data flows**: who connects to whom, over which protocol, and why.
- **Paths**: the conduits each flow passes, suggested by the plugin and
  confirmed by a person.
- **Remote access**: every way in from outside, how it is switched on and
  who uses it.
- **Create Internal Network**: a separate VRF for each machine's own LAN, so
  machines can reuse the same addresses.
- **Topology**: a picture of each system and a zone map of the plant.
- **Findings and audit report**: what needs attention, and a printable
  report per site or zone.
- **On NetBox's own pages**: OT details and shortcuts on devices, virtual
  machines, prefixes, VRFs and locations.

[Using the plugin](docs/usage.md) explains each of these.

## Requirements

- NetBox 4.7 or later (tested on 4.7.0 and 4.7.7). On an older NetBox the
  plugin is skipped with a warning and NetBox starts without it.
- No other plugins or Python packages.

## Installation

In NetBox's virtual environment:

```bash
pip install git+https://github.com/mattivaisanen/netbox-ot.git@v0.1.0
```

Add it to `configuration.py`:

```python
PLUGINS = ['netbox_ot']
```

Create the tables and restart NetBox:

```bash
cd /opt/netbox/netbox && python manage.py migrate netbox_ot
sudo systemctl restart netbox netbox-rq
```

Then give users the `netbox_ot` permissions they need. See
[docs/installation.md](docs/installation.md#permissions).

## Upgrading

Install the new version's tag the same way, run `migrate` and restart
NetBox. The [changelog](CHANGELOG.md) lists what changed.

## Uninstalling

This deletes the OT data, so make a backup first if you may need it. NetBox's
own devices, addresses, VRFs and contacts stay.

```bash
cd /opt/netbox/netbox
python manage.py prepare_ot_uninstall
python manage.py migrate netbox_ot zero
```

Then take `netbox_ot` out of `PLUGINS`, restart NetBox and run
`pip uninstall netbox-ot`.

## Documentation

- [Installation, permissions and uninstalling](docs/installation.md)
- [Using the plugin](docs/usage.md)
- [Configuration](docs/configuration.md)
- [REST API](docs/api.md)
- [Integrating with other plugins](docs/integrating.md)
- [Developer guide](DEVELOPER.md)
- [Changelog](CHANGELOG.md)

## License

Apache License 2.0, see [LICENSE](LICENSE).
