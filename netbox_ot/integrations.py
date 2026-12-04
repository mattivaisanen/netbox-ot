"""
Optional integration with netbox-reviews, which stores periodic reviews and
accepted exceptions for any NetBox object.

The two plugins meet only through netbox_reviews.public, imported guarded,
so this plugin works the same without it: findings simply stay open and no
review status is shown. Every call is wrapped, so a reviews version with
other names logs an error instead of breaking OT pages.
"""
import logging

from django.apps import apps
from django.urls import NoReverseMatch, reverse
from django.utils.http import urlencode

logger = logging.getLogger('netbox_ot.integrations')

REVIEWS = 'netbox_reviews'
#: The netbox_reviews.public API_VERSION this plugin was written for.
REVIEWS_API_VERSION = 1

try:
    from netbox_reviews import public as _reviews
except ImportError:
    _reviews = None


def reviews():
    """netbox_reviews.public when that plugin is installed and speaks our version, else None."""
    if _reviews is None or not apps.is_installed(REVIEWS):
        return None
    if getattr(_reviews, 'API_VERSION', None) != REVIEWS_API_VERSION:
        return None
    return _reviews


def register_findings(findings):
    """Offer our findings to netbox-reviews, for its plant-wide reports. Called from ready()."""
    public = reviews()
    if public is None:
        return
    for finding in findings:
        try:
            public.register_finding(
                finding.key, finding.label, finding.model, finding.find, description=finding.description,
            )
        except Exception:
            logger.exception('Could not register finding %s with netbox-reviews', finding.key)


def active_exception(obj, finding_key):
    """The accepted exception covering this finding on obj, or None."""
    public = reviews()
    if public is None:
        return None
    try:
        return public.active_exception_for(obj, finding_key)
    except Exception:
        logger.exception('Could not read exceptions from netbox-reviews')
        return None


def review_status(obj):
    """The object's review status rows (see netbox_reviews.public.review_status), or []."""
    public = reviews()
    if public is None:
        return []
    try:
        return list(public.review_status(obj))
    except Exception:
        logger.exception('Could not read review status from netbox-reviews')
        return []


def exception_add_url(obj, finding_key):
    """A link that opens netbox-reviews' form for accepting this finding as an exception, or None."""
    if reviews() is None:
        return None
    try:
        url = reverse('plugins:netbox_reviews:exception_add')
    except NoReverseMatch:
        return None
    from django.contrib.contenttypes.models import ContentType

    params = {
        'assigned_object_type': ContentType.objects.get_for_model(obj).pk,
        'assigned_object_id': obj.pk,
        'finding_key': finding_key,
        'return_url': obj.get_absolute_url(),
    }
    return f'{url}?{urlencode(params)}'
