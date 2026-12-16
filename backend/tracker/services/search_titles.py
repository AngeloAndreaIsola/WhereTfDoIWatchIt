"""Keep homepage search metadata available to local-only detail reads."""

import logging

from django.core.cache import caches

from tracker.models import Movie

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
    try:
        title = caches["search_titles"].get(_cache_key(tmdb_id, content_type))
    except Exception:
        logger.exception("Could not read cached search title metadata")
        return None
    # Cached search results must not make a quarantined title visible again.
    if title is not None and Movie.objects.filter(
        tmdb_id=tmdb_id, content_type=content_type, is_quarantined=True,
    ).exists():
        return None
    return title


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
