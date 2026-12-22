# Installation

## Install

1. Install the package into NetBox's virtual environment:

   ```bash
   source /opt/netbox/venv/bin/activate
   pip install git+https://github.com/mattivaisanen/netbox-ot.git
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
| See OT systems, their tabs and the Findings list | `view_otsystem`, `view_dataflow` |
| See zones, conduits and the topology | `view_zone`, `view_conduit`, `view_dataflow` |
| See remote access | `view_dataflow` |
| Record or change any of them | `add_`, `change_`, `delete_` on that model |
| Create internal network | `change_otsystem`, `ipam.add_vrf`, `ipam.add_prefix` (and `change_zone` to put it in a zone) |
| Set zone on prefixes | `change_zone` |
| Confirm path | `change_dataflow` |
| The audit report | view on all five models |

Pages, lists and reports show only the objects the user may view. This
goes for what a page gathers from elsewhere too: a system's Network tab
needs `dcim.view_device` and `ipam.view_ipaddress` to show devices and
addresses, and contacts need `tenancy.view_contactassignment`. Where
leaving something out would mislead, such as a step in a path, the page
says **Hidden**.

An object shows its own fields as elsewhere in NetBox: a data flow names
its two ends, and a conduit its two zones.

## Upgrading

```bash
pip install --upgrade --force-reinstall --no-deps git+https://github.com/mattivaisanen/netbox-ot.git
cd /opt/netbox/netbox && python manage.py migrate
sudo systemctl restart netbox netbox-rq
```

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

Devices, IP addresses, VRFs and prefixes made with **Create internal
network**, contacts and the contact roles stay.
