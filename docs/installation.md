# Installation

## Install

1. Install the package into NetBox's virtual environment:

   ```bash
   source /opt/netbox/venv/bin/activate
   pip install git+https://github.com/mattivaisanen/netbox-ot.git@v0.2.0
   ```

   To keep it across NetBox upgrades, add the same line to
   `/opt/netbox/local_requirements.txt`.

2. Enable it in `configuration.py`, with any settings from
   [configuration.md](configuration.md):

   ```python
   PLUGINS = ['netbox_ot']
   ```

3. Create the tables (this also adds the plugin's contact roles):

   ```bash
   cd /opt/netbox/netbox
   python manage.py migrate netbox_ot
   ```

4. Restart NetBox and its worker:

   ```bash
   sudo systemctl restart netbox netbox-rq
   ```

## Permissions

| To do this | A user needs |
|---|---|
| See OT systems, the Plant page and Findings | `view_otsystem`, `view_dataflow` |
| See zones and conduits, also in pictures and paths | `view_zone`, `view_conduit` |
| See the audit report | view on all of the plugin's models |
| Use the steps | `add_otsystem`, `change_otsystem`, and add, change and delete on `dataflow` |
| Name firewalls and confirm paths | `add_conduit`, `change_conduit`, `change_dataflow` |
| Set the zone of a prefix or a new network | `change_zone` |

The steps add NetBox's own objects too, with the user's own permissions.
Without one of these, the step says what is not allowed and everything else
can still be saved:

| To add in a step | A user needs |
|---|---|
| Locations | `dcim.add_location` |
| Devices | `dcim.add_device`, `dcim.add_interface`, and for new roles `dcim.add_devicerole` |
| The "Unknown" device type, once | `dcim.add_manufacturer`, `dcim.add_devicetype` |
| Addresses and networks | `ipam.add_ipaddress`, `ipam.add_prefix`, `ipam.add_vrf`, `dcim.change_device` |
| Contacts | `tenancy.add_contact`, `tenancy.add_contactassignment` |

Pages, lists and reports show only the objects the user may view. This
goes for what a page gathers from elsewhere too: a system's page
needs `dcim.view_device` and `ipam.view_ipaddress` to show devices and
addresses, and contacts need `tenancy.view_contactassignment`. Where
leaving something out would mislead, such as a step in a path, the page
says **Hidden**.

An object shows its own fields as elsewhere in NetBox: a data flow names
its two ends, and a conduit its two zones.

## Upgrading

```bash
pip install --upgrade git+https://github.com/mattivaisanen/netbox-ot.git@vX.Y.Z
cd /opt/netbox/netbox && python manage.py migrate
sudo systemctl restart netbox netbox-rq
```

### Going back from 0.2 to 0.1

Undo the database changes while 0.2 is still installed, then install 0.1.
It has no release of its own, so it is installed from its commit:

```bash
python manage.py migrate netbox_ot 0012
pip install git+https://github.com/mattivaisanen/netbox-ot.git@2e990c1794322e4092649e61d49963b53a916285
```

Systems, zones, conduits and data flows are kept. Lost are what 0.1 has no
place for: a device's second and later systems, how a protocol is carried,
the zone of a name, and that a conduit has no firewall.

## Uninstalling

If the plugin is simply taken out of `PLUGINS`, NetBox keeps working: its
own tables are untouched, and none of them hold a database constraint on
NetBox's tables. Some rows NetBox keeps about the plugin's objects (change
log entries, contact assignments, bookmarks, tag assignments) would then
point at nothing and can break the pages that list them. Remove it in this
order instead:

1. `python manage.py prepare_ot_uninstall` removes those rows. Add
   `--dry-run` to only list them.
2. `python manage.py migrate netbox_ot zero` deletes the plugin's tables and
   all OT data in them. Make a database backup first if you may need it.
3. Take `netbox_ot` out of `PLUGINS` and restart NetBox.
4. `pip uninstall netbox-ot`.

Everything the steps added to NetBox itself stays: devices, locations,
addresses, networks and contacts, and the contact roles.
