"""Read-side assembly for ``GET /api/catalog/coverage/``."""
from __future__ import annotations

from django.db.models import Exists, OuterRef
from django.utils import timezone

from availability.domain.enums import ContentType
from availability.models import LEGACY_SCRAPER_SOURCE_SLUG
from availability.services.coverage import (
    catalogue_entries,
    recorded_reads,
    title_counts,
    trusted_entry_mappings,
    unmatched_entry_count,
)

from ..models import Movie, ProviderCategory

# Season and episode mappings carry their series' TMDb id.
MAPPING_TYPES_BY_MEDIA_TYPE = {
    ContentType.MOVIE: (ContentType.MOVIE,),
    ContentType.SERIES: (ContentType.SERIES, ContentType.SEASON, ContentType.EPISODE),
}


def entries_not_listed_count(provider) -> int:
    """Stored entries that neither half of the unified catalogue can show."""
    if provider.category == ProviderCategory.SCRAPER:
        return 0
    entries = catalogue_entries(provider).exclude(source__slug=LEGACY_SCRAPER_SOURCE_SLUG)
    total = 0
    for media_type, mapping_types in MAPPING_TYPES_BY_MEDIA_TYPE.items():
        visible_movie = Movie.objects.visible().filter(
            tmdb_id=OuterRef("tmdb_id"), content_type=media_type,
        )
        listed = trusted_entry_mappings().filter(
            Exists(visible_movie), content_type__in=mapping_types,
        )
        total += entries.filter(~Exists(listed), content_type=media_type).count()
    return total


def catalogue_coverage(provider, country, *, now=None) -> dict:
    """What the app knows about one provider in one country, without a fetch."""
    now = now or timezone.now()
    return {
        "provider": {"slug": provider.slug, "name": provider.name},
        "country": country.code,
        "generated_at": now,
        "titles": title_counts(provider, country, now=now),
        "service_wide": {
            "catalogue_entries": catalogue_entries(provider).count(),
            "unmatched_entries": unmatched_entry_count(provider),
            "entries_not_listed": entries_not_listed_count(provider),
        },
        "reads": recorded_reads(provider, country),
    }
