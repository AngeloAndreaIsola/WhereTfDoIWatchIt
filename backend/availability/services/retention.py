"""Delete data that a source lets us keep only for a limited time."""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from ..models import ContentMapping, Offer, OfferEvidence, OfferPrice, ProviderContent
from .write_barrier import MaintenanceInProgress, deletion_barrier

logger = logging.getLogger(__name__)

#: Watchmode's free plan: "you may cache non-image data for up to 30 days,
#: after which it must be refreshed or deleted". Two days are left for a
#: computer that is switched off or a busy database.
RETENTION = {"watchmode": timedelta(days=28)}


def delete_expired_source_data(*, now=None) -> dict[str, int]:
    """Delete rows not seen again within their source's limit.

    Each row is judged by its own last sighting, so a refreshed title keeps
    what was confirmed and loses only what was not. Other sources' rows are
    never touched. If another writer is busy, nothing happens until next time.
    """
    now = now or timezone.now()
    deleted = {}
    for slug, limit in RETENTION.items():
        expired = {"source__slug": slug, "last_seen__lt": now - limit}
        models = (Offer, OfferEvidence, OfferPrice, ProviderContent)
        if not any(model.objects.filter(**expired).exists() for model in models):
            continue
        try:
            with deletion_barrier(f"{slug} retention"), transaction.atomic():
                # Matches describe the entry they belong to and go with it.
                mappings = ContentMapping.objects.filter(source__slug=slug).filter(
                    Q(content__in=ProviderContent.objects.filter(**expired))
                    | Q(content=None, updated_at__lt=now - limit)
                )
                count = mappings.delete()[0]
                count += sum(model.objects.filter(**expired).delete()[0] for model in models)
        except MaintenanceInProgress:
            logger.info("source_retention_deferred source=%s", slug)
            continue
        deleted[slug] = count
        logger.info("source_retention_deleted source=%s rows=%d", slug, count)
    return deleted
