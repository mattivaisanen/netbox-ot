"""
NetBox plugin for documenting OT systems: what each production system is made
of, where it sits, who answers for it, what it talks to, and how it is
reached from outside. See README.md and docs/.
"""
from netbox.plugins import PluginConfig


class NetBoxOTConfig(PluginConfig):
    name = 'netbox_ot'
    verbose_name = 'OT'
    description = 'OT systems, zones, conduits, data flows and remote access, with findings and an audit report.'
    version = '0.2.0b1'
    author = 'Matti'
    base_url = 'ot'
    # The oldest NetBox release the tests run on.
    min_version = '4.7.0'

    # See docs/configuration.md.
    default_settings = {
        # Make the plugin's contact roles (System owner, Vendor support, ...)
        # after migrate, when no role with that slug or name exists.
        'create_contact_roles': True,
        # Slug of the contact role whose holder answers for a system. A
        # system without one shows up as a documentation gap.
        'owner_role': 'system-owner',
    }

    menu = 'navigation.menu'
    template_extensions = 'template_content.template_extensions'

    def ready(self):
        super().ready()

        # settings registers the settings check, views the Location tab.
        from . import settings, signals, views  # noqa: F401
        from .steps import system  # noqa: F401
        signals.connect(self)


config = NetBoxOTConfig
