"""
What one user may see.

Zones, paths and findings are worked out from everything that is recorded, so
the answer is the same for everyone. Access decides afterwards which of the
objects behind the answer the user may view, following NetBox's object
permissions. The rest is left out of lists, or shown as HIDDEN where leaving
it out would be misleading, such as a step in the middle of a path.

An object the user may view shows its own fields as elsewhere in NetBox: a
data flow names its two ends, a conduit its two zones.
"""
from collections import defaultdict

from django.utils.translation import gettext_lazy as _

from .models import Conduit, Zone

#: Shown in place of an object the user may not view.
HIDDEN = _('Hidden')

#: Models with a few dozen rows, checked with one query for all of them.
SMALL_MODELS = (Zone, Conduit)


class Access:
    def __init__(self, user):
        self.user = user
        # Per model: the IDs asked about so far, and those the user may view.
        self._checked = defaultdict(set)
        self._viewable = defaultdict(set)
        self._conduits = None

    def _check(self, model, ids):
        """Find out which of `ids` the user may view, unless that is known already."""
        ids = ids - self._checked[model]
        if not ids:
            return
        queryset = model.objects.all()
        if model in SMALL_MODELS:
            ids |= set(queryset.values_list('pk', flat=True))
        else:
            queryset = queryset.filter(pk__in=ids)
        self._viewable[model].update(queryset.restrict(self.user, 'view').values_list('pk', flat=True))
        self._checked[model] |= ids

    def visible(self, objects):
        """The objects the user may view, of any mix of models, in the order given."""
        objects = list(objects)
        ids = defaultdict(set)
        for obj in objects:
            ids[type(obj)].add(obj.pk)
        for model, model_ids in ids.items():
            self._check(model, model_ids)
        return [obj for obj in objects if obj.pk in self._viewable[type(obj)]]

    def visible_rows(self, rows):
        """The findings whose object the user may view."""
        rows = list(rows)
        shown = {(type(obj), obj.pk) for obj in self.visible(row.object for row in rows)}
        return [row for row in rows if (type(row.object), row.object.pk) in shown]

    def shown(self, obj):
        """The object itself, or HIDDEN. None stays None."""
        return obj if obj is None or self.visible([obj]) else HIDDEN

    def name(self, obj):
        """The object's name, or HIDDEN, for use inside a sentence."""
        return str(self.shown(obj))

    def path(self, flow):
        """A flow's stored path for display: conduits, HIDDEN, and None for a deleted conduit."""
        if self._conduits is None and flow.path:
            self._conduits = Conduit.objects.in_bulk()
        return [self.shown(self._conduits.get(pk)) for pk in flow.path]
