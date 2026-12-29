"""Step 4, Contacts and Notes: who looks after it, and what they should know."""
from django.utils.functional import cached_property
from django.utils.translation import gettext as _

from tenancy.models import ContactRole

from .. import settings
from ..additions import Refused
from .base import StepView
from .rows import ContactRow, NotesForm


class PeopleStep(StepView):
    name = 'people'
    template_name = 'netbox_ot/steps/people.html'

    @cached_property
    def roles(self):
        """The contact roles that say who looks after a system, the owner first, and any other in use on it."""
        slugs = [settings.get('owner_role'), *(slug for slug, _name in settings.CONTACT_ROLES if slug != 'remote-user')]
        order = {slug: number for number, slug in reversed(list(enumerate(slugs)))}
        roles = ContactRole.objects.filter(slug__in=order) | ContactRole.objects.filter(
            pk__in=self.system.contacts.values('role'),
        )
        return sorted(roles.distinct(), key=lambda role: (order.get(role.slug, len(order)), role.name))

    @cached_property
    def assignments(self):
        """The system's contacts as far as the user may view them, by id."""
        found = self.system.contacts.restrict(self.user, 'view').select_related('contact', 'role')
        return {str(assignment.pk): assignment for assignment in found}

    def _make_rows(self, posted, removed):
        self.removed = removed
        self.contact_rows = []
        for role in self.roles:
            row = posted.get(str(role.pk)) or ContactRow({'role': str(role.pk), 'contact': ''}, ident=str(role.pk))
            row.about = role
            row.assignments = [
                (assignment, pk in removed) for pk, assignment in self.assignments.items() if assignment.role == role
            ]
            self.contact_rows.append(row)

    def load(self):
        self._make_rows({}, set())
        self.notes_form = NotesForm(initial={
            'operating_notes': self.system.operating_notes, 'recovery_notes': self.system.recovery_notes,
        })

    def read(self, data):
        self._make_rows(
            {row.value('role'): row for row in ContactRow.from_post(data, key='role')}, set(data.getlist('remove')),
        )
        self.notes_form = NotesForm(data)

    def rows(self):
        return self.contact_rows

    def save(self):
        self.notes_form.is_valid()
        with self.refusing():
            self.change_system(**self.notes_form.cleaned_data)
        for pk in self.removed & set(self.assignments):
            with self.refusing():
                assignment = self.assignments[pk]
                if not self.user.has_perm('tenancy.delete_contactassignment', assignment):
                    raise Refused(_('You do not have permission to remove {name}.').format(name=assignment.contact))
                self.system.contacts.get(pk=pk).delete()
        for row in self.contact_rows:
            if row.value('contact'):
                with self.refusing(row, 'contact'):
                    self.additions.assign_contact(self.system, row.about, row.value('contact'))

    def get_context(self):
        return {'contact_rows': self.contact_rows, 'notes_form': self.notes_form}
