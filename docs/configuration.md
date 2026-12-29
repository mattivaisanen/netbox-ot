# Configuration

Settings go in `PLUGINS_CONFIG` in `configuration.py`:

```python
PLUGINS_CONFIG = {
    'netbox_ot': {
        'owner_role': 'system-owner',
    },
}
```

| Key | Type | Default | Description |
|---|---|---|---|
| `create_contact_roles` | bool | `True` | After `migrate`, add the contact roles System owner, Technical responsible, Production responsible, Vendor support and Remote user. A role whose slug or name already exists is left as it is. |
| `owner_role` | str | `system-owner` | Slug of the contact role that answers for a system. A system without a contact in this role is shown as the finding No system owner. |

NetBox's `manage.py` commands, such as `migrate`, warn when a setting has a
wrong value.

## Your own words

**System kinds** and **protocols** are lists you edit in the web UI under
**OT → Lists**, like device roles: rename, add or delete entries there. The
plugin starts with a common set (production machine, material handling,
control system, server or application; OPC UA, Modbus TCP, S7, EtherNet/IP,
MQTT, SMB, FTP, HTTPS, RDP, VNC, SSH, NTP, IPsec, OpenVPN, and TCP (other)
and UDP (other) for applications with their own protocol on a port of their
own; give that port on the data flow; USB stick, Serial and Fieldbus for
what the network doesn't carry).

The lists below can be replaced or extended with NetBox's `FIELD_CHOICES`
setting, so a plant can use its own terms. Add `+` to the key to extend the
list instead of replacing it.

| Key | List |
|---|---|
| `netbox_ot.OTSystem.status` | System status |
| `netbox_ot.Zone.level` | Zone levels, top down (the zone map draws them in this order). Keep `outside`: it is suggested for whoever comes in by remote access. Only `outside`, `5`, `4`, `dmz` and `0` to `3` are used by the Purdue checks. |
| `netbox_ot.DataFlow.purpose` | Purposes (keep `remote_access`: those flows are the remote access list) |
| `netbox_ot.DataFlow.access_method` | Remote access methods |

```python
FIELD_CHOICES = {
    'netbox_ot.DataFlow.purpose+': (
        ('safety', 'Safety'),
    ),
}
```

A value already stored keeps working when its choice is removed, but shows
as its raw value.
