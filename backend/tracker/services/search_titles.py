"""Title metadata for local-only detail reads of titles without a ``Movie``."""

import logging

from django.core.cache import caches

from availability.domain.enums import ContentType
from availability.models import ProviderContent
from tracker.models import Movie

from .unified_catalogue import listable_matched_entries

logger = logging.getLogger(__name__)


def _cache_key(tmdb_id, content_type):
    return f"{content_type}:{tmdb_id}"


def remember_search_titles(results):
    if not results:
        return
    try:
        tracked = set(
            Movie.objects.filter(tmdb_id__in=[result.tmdb_id for result in results])
            .values_list("tmdb_id", "content_type")
        )
        titles = {}
        for result in results:
            content_type = result.content_type or "movie"
            if (result.tmdb_id, content_type) in tracked:
                continue
            titles[_cache_key(result.tmdb_id, content_type)] = {
                "id": None,
                "tmdb_id": result.tmdb_id,
                "content_type": content_type,
                "title": result.title,
                "year": result.year,
                "poster_path": result.poster_path or "",
                "overview": result.overview or "",
            }
        if titles:
            caches["search_titles"].set_many(titles)
    except Exception:
        logger.exception("Could not cache search title metadata")


def searched_title_metadata(tmdb_id, content_type):
    """What a recent search, or else a service's stored entry, says about a title."""
    try:
        title = caches["search_titles"].get(_cache_key(tmdb_id, content_type))
    except Exception:
        logger.exception("Could not read cached search title metadata")
        title = None
    if title is None:
        return _matched_title_metadata(tmdb_id, content_type)
    # Cached search results must not make a quarantined title visible again.
    if title is not None and Movie.objects.filter(
        tmdb_id=tmdb_id, content_type=content_type, is_quarantined=True,
    ).exists():
        return None
    return title


def _matched_title_metadata(tmdb_id, content_type):
    """The newest stored entry of a title that the catalogue lists as matched."""
    if content_type not in (ContentType.MOVIE, ContentType.SERIES):
        return None
    entries = ProviderContent.objects.filter(mappings__tmdb_id=tmdb_id)
    entry = (
        listable_matched_entries(entries, ContentType(content_type))
        .filter(mapped_tmdb_id=tmdb_id).order_by("-last_seen", "identity").first()
    )
    if entry is None:
        return None
    metadata = entry.metadata if isinstance(entry.metadata, dict) else {}
    return {
        "id": None,
        "tmdb_id": tmdb_id,
        "content_type": str(content_type),
        "title": entry.title,
        "year": entry.release_date.year if entry.release_date else None,
        "poster_path": metadata.get("poster") or "",
        "overview": metadata.get("description") or "",
    }


def unchecked_availability():
    return {
        "state": "unknown",
        "reason": "not_checked",
        "evidence": "none",
        "offer_count": 0,
        "resolved_sources": [],
        "unresolved_sources": [],
        "sources": [],
    }
