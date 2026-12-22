"""
The OT menu. Two kinds of work, two groups: Systems is documented one
machine at a time by OT engineers; Plant network is set up once, usually by
the network team, and changes when firewalls change.
"""
from django.utils.translation import gettext_lazy as _

from netbox.plugins import PluginMenu, PluginMenuButton, PluginMenuItem


def _add(link, permission):
    return (PluginMenuButton(link=link, title=_('Add'), icon_class='mdi mdi-plus-thick', permissions=[permission]),)


def _item(model, text):
    return PluginMenuItem(
        link=f'plugins:netbox_ot:{model}_list',
        link_text=text,
        permissions=[f'netbox_ot.view_{model}'],
        buttons=_add(f'plugins:netbox_ot:{model}_add', f'netbox_ot.add_{model}'),
    )


def _page(name, text, permission):
    return PluginMenuItem(link=f'plugins:netbox_ot:{name}', link_text=text, permissions=[permission])


# Its own tab in the navigation bar, like "IPAM" or "Virtualization".
menu = PluginMenu(
    label=_('OT'),
    icon_class='mdi mdi-factory',
    groups=(
        (_('Systems'), (
            _page('plant', _('Plant'), 'netbox_ot.view_zone'),
            _item('otsystem', _('OT Systems')),
            _item('dataflow', _('Data Flows')),
        )),
        (_('Plant Network'), (
            _item('zone', _('Zones')),
            _item('conduit', _('Conduits')),
        )),
        (_('Review'), (
            _page('report_findings', _('Findings'), 'netbox_ot.view_otsystem'),
            _page('report_audit', _('Audit Report'), 'netbox_ot.view_otsystem'),
        )),
        (_('Lists'), (
            _item('systemkind', _('System Kinds')),
            _item('protocol', _('Protocols')),
        )),
    ),
)
