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


def _report(name, text, permission):
    return PluginMenuItem(link=f'plugins:netbox_ot:{name}', link_text=text, permissions=[permission])


# Its own tab in the navigation bar, like "IPAM" or "Virtualization".
menu = PluginMenu(
    label=_('OT'),
    icon_class='mdi mdi-factory',
    groups=(
        (_('Systems'), (
            _item('otsystem', _('OT Systems')),
            _report('report_remote_access', _('Remote Access'), 'netbox_ot.view_dataflow'),
        )),
        (_('Network'), (
            _item('zone', _('Zones')),
            _item('conduit', _('Conduits')),
            _item('dataflow', _('Data Flows')),
            _report('topology', _('Topology'), 'netbox_ot.view_zone'),
        )),
        (_('Setup'), (
            _item('systemkind', _('System Kinds')),
            _item('protocol', _('Protocols')),
        )),
        (_('Reports'), (
            _report('report_crossings', _('Zone Crossings'), 'netbox_ot.view_dataflow'),
            _report('report_gaps', _('Documentation Gaps'), 'netbox_ot.view_otsystem'),
            _report('report_conduits', _('Conduit Overview'), 'netbox_ot.view_conduit'),
            _report('report_findings', _('Findings'), 'netbox_ot.view_otsystem'),
            _report('report_audit', _('Audit Report'), 'netbox_ot.view_otsystem'),
        )),
    ),
)
