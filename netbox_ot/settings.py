"""The plugin's settings (PLUGINS_CONFIG['netbox_ot']); see docs/configuration.md."""
from netbox.plugins import get_plugin_config

#: Contact roles the plugin offers, as (slug, name). Made on install when
#: `create_contact_roles` is on; existing roles with the same slug or name are left as they are.
CONTACT_ROLES = (
    ('system-owner', 'System owner'),
    ('technical-responsible', 'Technical responsible'),
    ('production-responsible', 'Production responsible'),
    ('vendor-support', 'Vendor support'),
    ('remote-user', 'Remote user'),
)


def get(key):
    return get_plugin_config('netbox_ot', key)
