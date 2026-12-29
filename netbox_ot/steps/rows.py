"""
The rows people fill in in the steps.

A row is a small form. Rows of one kind post the same field names, once per
row and in order, so the page can add and remove rows without counting them;
Row.from_post() puts them back together.
"""
import secrets
from dataclasses import dataclass

from django import forms
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from .. import starters
from ..choices import AccessEnabledChoices, AccessMethodChoices, CarriedByChoices, PurposeChoices, ZoneLevelChoices
from ..models import Zone

#: Keeps a text field as it is while the card around it is fetched again, so nothing typed meanwhile is lost.
KEEP = {'hx-preserve': 'true'}


def _text(label, placeholder='', names='', **attrs):
    """A text field; `names` is the id of the <datalist> with suggestions."""
    attrs |= {'class': f'form-control {attrs.pop("css", "")}'.strip(), 'aria-label': label, 'autocomplete': 'off'}
    if placeholder:
        attrs['placeholder'] = placeholder
    if names:
        attrs['list'] = names
    return forms.CharField(label=label, required=False, widget=forms.TextInput(attrs=attrs))


def _select(label, choices=(), css=''):
    # no-ts: a plain select, since a search box is of no use in short lists.
    attrs = {'class': f'form-select no-ts {css}'.strip(), 'aria-label': label}
    return forms.CharField(label=label, required=False, widget=forms.Select(attrs=attrs, choices=choices))


def _hidden():
    return forms.CharField(required=False, widget=forms.HiddenInput())


class Row(forms.Form):
    """One row of a step. Every field is optional; what is missing or refused is said on the row."""
    #: Goes before each field name, so two kinds of row can be on one page.
    section = ''
    #: Fields that don't count as typed: a row with only these is blank.
    silent = ()
    #: Worked out by the plugin and not on the page yet when it was saved, so nobody has seen it.
    is_unseen = False

    def __init__(self, values=None, initial=None, ident=''):
        """
        `values` are posted, `initial` filled in to start with. `ident` keeps
        the ids of a row the same when the page fetches it again, so the
        cursor stays where it was.
        """
        data = {f'{self.section}-{name}': value for name, value in values.items()} if values is not None else None
        # Rows are added one by one while the page is open, so ids are random rather than numbered.
        self.ident = f'{self.section}-{slugify(ident)}' if ident else f'{self.section}-{secrets.token_hex(3)}'
        super().__init__(data, initial=initial, prefix=self.section, auto_id=f'{self.ident}-%s')

    @classmethod
    def from_post(cls, data, key=None):
        """The rows that were posted, leaving out empty ones. `key` names the field a row is recognised by."""
        columns = {name: data.getlist(f'{cls.section}-{name}') for name in cls.base_fields}
        count = max((len(column) for column in columns.values()), default=0)
        rows = []
        for number in range(count):
            values = {name: column[number].strip() if number < len(column) else '' for name, column in columns.items()}
            row = cls(values, ident=values[key] if key else '')
            if not row.is_empty:
                rows.append(row)
        return rows

    def value(self, name):
        """What is in a field now: typed, or filled in to start with."""
        return (self[name].value() or '') if name in self.fields else ''

    @property
    def is_empty(self):
        """Is there nothing in it to see, and nothing in NetBox it is about?"""
        return not self.value('ref') and not any(self.value(field.name) for field in self.visible_fields())

    @property
    def is_blank(self):
        """Does it hold nothing worth saving?"""
        return not any(self.value(name) for name in self.fields if name not in self.silent)

    def refuse(self, message, field=None):
        if not self.is_bound:
            # Made by the plugin, so not posted. Django keeps errors only on what was.
            self.data = {self.add_prefix(name): self.value(name) for name in self.fields}
            self.is_bound, self._errors = True, None
        self.add_error(field, message)

    @property
    def problems(self):
        return [message for messages in self.errors.values() for message in messages]


# -- zones ---------------------------------------------------------------------

@dataclass
class ZoneChoice:
    """A zone picked in a row: one that exists, one of the starter zones, or a new one."""
    zone: Zone = None
    starter: str = ''
    new_name: str = ''
    new_level: str = ''

    def __bool__(self):
        return bool(self.zone or self.starter or self.new_name)


class ZoneOptions:
    """The zones one user can pick from. While NetBox has none, the starter zones are offered."""
    NEW = 'new'
    STARTER = 'starter:'
    #: Posted by a row that did not ask for a zone, so a later question starts at the suggestion.
    UNSET = 'unset'

    def __init__(self, user):
        self.zones = sorted(Zone.objects.restrict(user, 'view'), key=lambda zone: (zone.level_rank, zone.name))
        self.may_add = user.has_perm('netbox_ot.add_zone')
        self.starters = starters.missing_zones() if self.may_add and not Zone.objects.exists() else []

    @staticmethod
    def _label(zone):
        return f'{zone.name} ({zone.get_level_display()})' if zone.level else zone.name

    @property
    def choices(self):
        choices = [('', _('Not known'))]
        choices += [(str(zone.pk), self._label(zone)) for zone in self.zones]
        choices += [(f'{self.STARTER}{zone.name}', self._label(zone)) for zone in self.starters]
        return choices + ([(self.NEW, _('New zone…'))] if self.may_add else [])

    def guess(self, level):
        """The value for the only zone on a level, or '' when there is none or a choice to make."""
        found = [str(zone.pk) for zone in self.zones if zone.level == level]
        found += [f'{self.STARTER}{zone.name}' for zone in self.starters if zone.level == level]
        return found[0] if len(found) == 1 else ''

    def read(self, row):
        """The ZoneChoice of a ZoneRow."""
        value = row.value('zone')
        if value == self.NEW and self.may_add:
            return ZoneChoice(new_name=row.value('zone_name'), new_level=row.value('zone_level'))
        if value.startswith(self.STARTER):
            return ZoneChoice(starter=value.removeprefix(self.STARTER))
        return ZoneChoice(zone=next((zone for zone in self.zones if str(zone.pk) == value), None))


class ZoneRow(Row):
    """A row that ends in a zone. The name and level are for a new zone only."""
    #: Is there a zone to pick? Not when the network is in one already.
    asks_zone = False
    #: The zone the network is in already.
    in_zone = None
    #: Said in place of a zone when neither applies.
    zone_note = ''

    zone = _select(_('Zone'), css='ot-zone-choice')
    zone_name = _text(_('Name of the new zone'), _('Name'), **KEEP)
    zone_level = _select(_('Level of the new zone'), [('', _('Level')), *ZoneLevelChoices])

    def ask_zone(self, options, suggestion=''):
        """Show the zones to pick from, starting at `suggestion` unless someone picked already."""
        self.asks_zone = True
        self.fields['zone'].widget.choices = options.choices
        if self.is_bound and self.value('zone') == options.UNSET:
            self.is_unseen = True
            self.data[self.add_prefix('zone')] = suggestion
        elif not self.is_bound:
            self.initial.setdefault('zone', suggestion)

    @property
    def is_new_zone(self):
        return self.value('zone') == ZoneOptions.NEW


# -- Devices ---------------------------------------------------------------------

class DeviceRow(Row):
    section = 'device'
    silent = ('role',)

    ref = _hidden()
    name = _text(_('Name'), _('Add or find a device'), 'ot-devices')
    role = _text(_('Role'), _('Role'), 'ot-roles')
    plant = _text(_('Plant address'), _('Optional'), css='ot-address')
    inside = _text(_('Internal address'), _('Optional'), css='ot-address')

    #: The members.Member it is about, when the device is in the system already.
    member = None
    #: Said next to a row that is not in the system yet; see devices.state_of().
    state = None

    def link_only(self, side):
        """A side with several addresses, or one from another VRF, is shown but not edited here."""
        ips = self.member.sides[side] if self.member else []
        return ips if len(ips) > 1 or any(ip.vrf_id and side == 'plant' for ip in ips) else []

    @property
    def plant_links(self):
        return self.link_only('plant')

    @property
    def inside_links(self):
        return self.link_only('inside')


class NetworkRow(ZoneRow):
    section = 'network'

    key = _hidden()
    network = _text(_('Network'), **KEEP)

    #: The addresses.Network it is about.
    about = None


# -- Connections ------------------------------------------------------------------

class EndsRow(Row):
    """What connections and remote access share: two ends and a protocol."""
    silent = ('ref', 'source_ref', 'target_ref')

    #: The data flow's id, when it is saved already.
    ref = _hidden()
    # What each end was when the page was made, so an unchanged name means the same object.
    source_ref = _hidden()
    target_ref = _hidden()
    source = _text(_('Who connects'), _('Add a connection'), 'ot-ends', css='ot-end')
    target = _text(_('Target'), _('Target'), 'ot-ends', css='ot-end')
    protocol = _text(_('Protocol'), _('Protocol'), 'ot-protocols', css='ot-end')
    port = _text(_('Port'), _('Default'))


class ConnectionRow(EndsRow):
    section = 'flow'
    silent = (*EndsRow.silent, 'purpose')

    purpose = _select(_('Purpose'))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Remote access has rows of its own.
        self.fields['purpose'].widget.choices = [('', _('Purpose'))] + [
            (value, label) for value, label in PurposeChoices if value != PurposeChoices.REMOTE_ACCESS
        ]


class AccessRow(EndsRow):
    section = 'access'
    silent = (*EndsRow.silent, 'access_method', 'access_enabled')

    access_method = _select(_('Access method'))
    access_enabled = _select(_('Access enabled'), [('', _('Access enabled')), *AccessEnabledChoices])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['access_method'].widget.choices = [('', _('Access method')), *AccessMethodChoices]
        self.fields['source'].widget.attrs['placeholder'] = _('Add remote access')


class NameRow(ZoneRow):
    """What a name used in a connection is, when NetBox doesn't know it."""
    section = 'name'

    SERVER, DEVICE, MEMBER, SYSTEM, NAME_ONLY = 'server', 'device', 'member', 'system', 'name'
    NEW = (
        (SERVER, _('New server')),
        (DEVICE, _('New device')),
        (MEMBER, _('New device in this system')),
        (SYSTEM, _('New OT system')),
        (NAME_ONLY, _('Name only')),
    )

    name = _hidden()
    #: What the plugin suggested for `what`, to tell a suggestion from an answer.
    guess = _hidden()
    what = _select(_('Type'))
    address = _text(_('Address'), _('Optional'), **KEEP)

    #: The connections.UsedName it is about, and the addresses.Network its address is in.
    about = None
    network = None

    def offer_what(self, found):
        """`found` are NetBox objects with this name, to pick from before anything new."""
        self.fields['what'].widget.choices = [*found, *self.NEW]
        return self

    def suggest(self, guess):
        """Follow a new suggestion, unless a person picked something else than the last one. Did it change?"""
        if self.value('what') != self.value('guess') or guess == self.value('guess'):
            return False
        self.data = {**self.data, self.add_prefix('what'): guess, self.add_prefix('guess'): guess}
        return True

    @property
    def is_device(self):
        return self.value('what') in (self.SERVER, self.DEVICE, self.MEMBER)

    @property
    def is_name_only(self):
        return self.value('what') == self.NAME_ONLY


class ProtocolRow(Row):
    """How a protocol travels, when NetBox doesn't know it yet."""
    section = 'protocol'

    name = _hidden()
    carried_by = _select(_('Carried by'), CarriedByChoices)


# -- Contacts and Notes --------------------------------------------------------------

class ContactRow(Row):
    section = 'contact'
    silent = ('role',)

    role = _hidden()
    contact = _text(_('Contact'), _('Find or add a contact'), 'ot-contacts')

    #: The ContactRole, and the assignments it has already.
    about = None
    assignments = ()


class NotesForm(forms.Form):
    operating_notes = forms.CharField(
        label=_('Operating notes'), required=False, widget=forms.Textarea(attrs={'rows': 6, 'class': 'form-control'}),
        help_text=_('How to start, stop and use the system, and who to contact. Markdown is supported.'),
    )
    recovery_notes = forms.CharField(
        label=_('Recovery notes'), required=False, widget=forms.Textarea(attrs={'rows': 4, 'class': 'form-control'}),
        help_text=_('Where to find backups, installation media and licenses. Markdown is supported.'),
    )


# -- Check -------------------------------------------------------------------------------

class CrossingRow(Row):
    """The firewall between two zones."""
    section = 'crossing'
    silent = ('key', 'firewalled')

    KNOWN, NONE = '', 'none'

    key = _hidden()
    firewall = _text(_('Firewall'), _('Find or add a firewall'), 'ot-devices')
    firewalled = _select(_('Firewall status'), [(KNOWN, _('Has a firewall')), (NONE, _('No firewall'))])

    #: The check.Crossing it is about.
    about = None


class JumpHostRow(Row):
    """The jump host or proxy a connection stops at in the DMZ."""
    section = 'jump'
    silent = ('flow',)

    flow = _hidden()
    host = _text(_('Jump host in the DMZ'), _('Jump host in the DMZ'), 'ot-devices')
    address = _text(_('Address'), _('Address, if it is new'))

    about = None
