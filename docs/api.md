# REST API

All objects are under `/api/plugins/ot/` and behave like NetBox's own
endpoints: filtering, `brief`, bulk changes and the same permissions.

| Endpoint | Objects |
|---|---|
| `/api/plugins/ot/systems/` | OT systems. `devices` and `virtual_machines` are lists of IDs when writing. |
| `/api/plugins/ot/zones/` | Zones. `prefixes` is a list of prefix IDs. |
| `/api/plugins/ot/conduits/` | Conduits. `enforced_by` is a list of device IDs. |
| `/api/plugins/ot/data-flows/` | Data flows. Each end is `source_type` + `source_id` and `target_type` + `target_id`, with the type one of `netbox_ot.otsystem`, `netbox_ot.zone`, `dcim.device`, `virtualization.virtualmachine` or `ipam.prefix`. |
| `/api/plugins/ot/remote-access/` | Remote access. `path` is read-only: the data flow IDs in order. Set the path in the web UI. |

Useful filters: `systems/?location_id=`, `systems/?zone_id=`,
`data-flows/?system_id=` (flows at a system or its members),
`conduits/?zone_id=`.

Example, a flow from a system to a device:

```bash
curl -X POST -H "Authorization: Token $TOKEN" -H "Content-Type: application/json" \
  https://netbox.example.com/api/plugins/ot/data-flows/ --data '{
    "source_type": "netbox_ot.otsystem", "source_id": 12,
    "target_type": "dcim.device", "target_id": 345,
    "protocol": "opc_ua", "ports": [4840], "purpose": "production_data",
    "needed_for_production": true
  }'
```
