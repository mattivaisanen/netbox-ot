"""
The plugin's settings (PLUGINS_CONFIG['netbox_ot']), and a check that warns
about wrong values; see docs/configuration.md.
"""
from django.core.checks import Warning, register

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


@register()
def check_settings(app_configs, **kwargs):
    """Runs with manage.py commands such as migrate. No database queries."""
    problems = []
    if not isinstance(get('create_contact_roles'), bool):
        problems.append(Warning(
            'create_contact_roles must be True or False.', hint='See docs/configuration.md.', id='netbox_ot.W001',
        ))
    if not isinstance(get('owner_role'), str) or not get('owner_role'):
        problems.append(Warning(
            'owner_role must be the slug of a contact role.', hint='See docs/configuration.md.', id='netbox_ot.W002',
        ))
    return problems
