"""Read-only counters: what the stored data says about one provider's catalogue.

Nothing here fetches or refreshes, and nothing here claims completeness: the
stored rows cannot prove how large a provider's real catalogue is.
"""
from __future__ import annotations

from django.db.models import Exists, Max, OuterRef, Q

from ..domain.enums import (
    AvailabilityEvidence,
    ContentType,
    OfferType,
    SyncMode,
    SyncStatus,
)
from ..models import ContentMapping, ProviderContent, SyncRun
from .identity_policy import trusted_mapping_query
from .query import AvailabilityQueryService

INCLUDED_OFFER_TYPES = frozenset({
    OfferType.SUBSCRIPTION, OfferType.FREE, OfferType.FREE_WITH_ADS,
})
EXTRA_PAYMENT_OFFER_TYPES = frozenset({
    OfferType.RENT, OfferType.BUY, OfferType.ADDON,
})

TITLE_GROUPS = (
    "confirmed_included_or_free",
    "confirmed_extra_payment",
    "source_reported",
    "last_seen_earlier",
    "uncertain",
    "not_available_now",
)


def title_counts(provider, country, *, now=None) -> dict[str, int]:
    """Known titles for one provider and country, each in exactly one group."""
    titles = AvailabilityQueryService().get_reconciled_titles_for_provider_country(
        provider, country, now=now, evidence_only=True,
    )
    counts = dict.fromkeys(TITLE_GROUPS, 0)
    for offers in titles.values():
        counts[_title_group(offers)] += 1
    return {"known": len(titles), **counts}


def _title_group(offers) -> str:
    evidence = {offer.evidence for offer in offers}
    verified_types = {
        offer.offer_type for offer in offers
        if offer.evidence == AvailabilityEvidence.VERIFIED
    }
    if verified_types & INCLUDED_OFFER_TYPES:
        return "confirmed_included_or_free"
    if verified_types & EXTRA_PAYMENT_OFFER_TYPES:
        return "confirmed_extra_payment"
    if AvailabilityEvidence.SOURCE_REPORTED in evidence:
        return "source_reported"
    if AvailabilityEvidence.STALE in evidence:
        return "last_seen_earlier"
    if not offers or verified_types or AvailabilityEvidence.UNKNOWN in evidence:
        return "uncertain"
    return "not_available_now"


def catalogue_entries(provider):
    """The provider's movie and series rows that are marked available."""
    return ProviderContent.objects.filter(
        provider=provider,
        currently_available=True,
        content_type__in=(ContentType.MOVIE, ContentType.SERIES),
    )


def trusted_entry_mappings():
    """Trusted mappings of the outer ``ProviderContent`` row, by native key."""
    return ContentMapping.objects.filter(
        provider_id=OuterRef("provider_id"),
        provider_content_id=OuterRef("provider_content_id"),
    ).filter(trusted_mapping_query(
        provider_lookup="provider__slug", method_lookup="match_method",
        source_lookup="source__slug",
    ))


def unmatched_entry_count(provider) -> int:
    return catalogue_entries(provider).filter(~Exists(trusted_entry_mappings())).count()


def recorded_reads(provider, country) -> dict:
    """Finished runs for one provider and country, summarised per source."""
    succeeded = Q(status=SyncStatus.SUCCEEDED)
    title_check = Q(mode=SyncMode.TARGETED)
    rows = list(
        SyncRun.objects.filter(
            provider=provider, country=country, completed_at__isnull=False,
        )
        .values("source__slug", "source__name")
        .annotate(
            catalogue_at=Max("completed_at", filter=succeeded & ~title_check),
            title_check_at=Max("completed_at", filter=succeeded & title_check),
            succeeded_at=Max("completed_at", filter=succeeded),
            incomplete_at=Max("completed_at", filter=Q(
                status__in=(SyncStatus.PARTIAL, SyncStatus.FAILED),
            )),
        )
        .order_by("source__slug")
    )
    last_catalogue = max(
        (row["catalogue_at"] for row in rows if row["catalogue_at"]), default=None,
    )
    last_title_check = max(
        (row["title_check_at"] for row in rows if row["title_check_at"]), default=None,
    )
    if last_catalogue:
        state = "catalogue_read"
    elif last_title_check:
        state = "title_checks_only"
    else:
        state = "no_recorded_read"
    return {
        "state": state,
        "last_catalogue_read_at": last_catalogue,
        "last_title_check_at": last_title_check,
        "latest_incomplete": any(
            row["incomplete_at"] is not None
            and (row["succeeded_at"] is None or row["incomplete_at"] > row["succeeded_at"])
            for row in rows
        ),
        "sources": [
            {
                "slug": row["source__slug"],
                "name": row["source__name"],
                "last_catalogue_read_at": row["catalogue_at"],
                "last_title_check_at": row["title_check_at"],
            }
            for row in rows if row["succeeded_at"]
        ],
    }
