"""
What a NetBox with nothing in it yet is offered: a common set of zones, and
names for device roles. Both are ordinary NetBox objects once they are made.
"""
from django.utils.translation import gettext_lazy as _

from .choices import ZoneLevelChoices
from .models import Zone

#: (name, level), top down. Made together, so paths between them can be worked out.
ZONES = (
    (_('Internet'), ZoneLevelChoices.OUTSIDE),
    (_('Enterprise'), '4'),
    (_('Industrial DMZ'), ZoneLevelChoices.DMZ),
    (_('Site operations'), ZoneLevelChoices.OPERATIONS),
    (_('Area control'), ZoneLevelChoices.AREA),
)

FIREWALL_ROLE = _('Firewall')
JUMP_HOST_ROLE = _('Jump host')
SERVER_ROLE = _('Server')

#: Suggested while typing a role, next to the roles NetBox has.
ROLES = (
    _('Controller'), _('HMI'), _('Industrial PC'), _('Drive'), _('Remote I/O'), _('Switch'), _('VPN router'),
    SERVER_ROLE, FIREWALL_ROLE, JUMP_HOST_ROLE,
)


def missing_zones():
    """The starter zones whose name is still free, unsaved."""
    taken = set(Zone.objects.values_list('name', flat=True))
    return [Zone(name=str(name), level=level) for name, level in ZONES if str(name) not in taken]
