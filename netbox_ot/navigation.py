"""
The OT menu. Two kinds of work, two groups: Systems is documented one
machine at a time by OT engineers; Plant network is set up once, usually by
the network team, and changes when firewalls change.
"""
from django.utils.translation import gettext_lazy as _

from netbox.plugins import PluginMenu, PluginMenuButton, PluginMenuItem


def _add(link, permission):
    return (PluginMenuButton(link=link, title=_('Add'), icon_class='mdi mdi-plus-thick', permissions=[permission]),)


def _item(model, text, add=None):
    return PluginMenuItem(
        link=f'plugins:netbox_ot:{model}_list',
        link_text=text,
        permissions=[f'netbox_ot.view_{model}'],
        buttons=_add(add or f'plugins:netbox_ot:{model}_add', f'netbox_ot.add_{model}'),
    )


def _report(name, text, permission, buttons=()):
    return PluginMenuItem(link=f'plugins:netbox_ot:{name}', link_text=text, permissions=[permission], buttons=buttons)


# Its own tab in the navigation bar, like "IPAM" or "Virtualization".
menu = PluginMenu(
    label=_('OT'),
    icon_class='mdi mdi-factory',
    groups=(
        (_('Systems'), (
            _item('otsystem', _('OT Systems')),
            _item('dataflow', _('Data Flows')),
            _report(
                'report_remote_access', _('Remote Access'), 'netbox_ot.view_dataflow',
                _add('plugins:netbox_ot:dataflow_add_remote_access', 'netbox_ot.add_dataflow'),
            ),
        )),
        (_('Plant network'), (
            _item('zone', _('Zones')),
            _item('conduit', _('Conduits')),
            _report('topology', _('Topology'), 'netbox_ot.view_zone'),
        )),
        (_('Review'), (
            _report('report_findings', _('Findings'), 'netbox_ot.view_otsystem'),
            _report('report_audit', _('Audit Report'), 'netbox_ot.view_otsystem'),
        )),
        (_('Lists'), (
            _item('systemkind', _('System Kinds')),
            _item('protocol', _('Protocols')),
        )),
    ),
)
