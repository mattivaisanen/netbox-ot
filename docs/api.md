# REST API

All objects are under `/api/plugins/ot/` and behave like NetBox's own
endpoints: filtering, `brief`, bulk changes and the same permissions.

| Endpoint | Objects |
|---|---|
| `/api/plugins/ot/system-kinds/`, `/api/plugins/ot/protocols/` | The editable lists of system kinds and protocols. A protocol's `carried_by` is `network`, `serial` or `hand`. |
| `/api/plugins/ot/systems/` | OT systems. `devices` and `virtual_machines` are lists of IDs when writing. |
| `/api/plugins/ot/zones/` | Zones. `prefixes` is a list of prefix IDs. |
| `/api/plugins/ot/conduits/` | Conduits. `enforced_by` is a list of device IDs; `unfiltered` says there is no firewall. |
| `/api/plugins/ot/data-flows/` | Data flows, remote access included (`purpose` `remote_access`). Each end is `source_type` + `source_id` (or `target_type` + `target_id`), with the type one of `netbox_ot.otsystem`, `netbox_ot.zone`, `dcim.device`, `virtualization.virtualmachine` or `ipam.prefix`; or a name in `source_external` (or `target_external`), with its zone in `source_zone` (or `target_zone`). `via_type` + `via_id` is an optional device or VM on the way. `path` is the list of conduit IDs the flow passes, in order from the source; writing it records it as confirmed by you (`path_confirmed`, `path_confirmed_by`, read-only). |

Useful filters: `systems/?location_id=`, `systems/?zone_id=`,
`data-flows/?system_id=` (flows at a system or its members),
`data-flows/?purpose=remote_access`, `data-flows/?attention=true` (flows with a finding), `data-flows/?outside=true`,
`data-flows/?conduit_id=` (flows whose path passes a conduit), `conduits/?zone_id=`.

Example, a flow from a system to a device:

```bash
curl -X POST -H "Authorization: Token $TOKEN" -H "Content-Type: application/json" \
  https://netbox.example.com/api/plugins/ot/data-flows/ --data '{
    "source_type": "netbox_ot.otsystem", "source_id": 12,
    "target_type": "dcim.device", "target_id": 345,
    "protocol": 1, "ports": [4840], "purpose": "production_data",
    "needed_for_production": true
  }'
```
