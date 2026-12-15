"""Keep homepage search metadata available to local-only detail reads."""

from tracker.models import Movie, SearchedTitle


def remember_search_titles(results):
    titles = {}
    for result in results:
        content_type = result.content_type or "movie"
        titles[(result.tmdb_id, content_type)] = SearchedTitle(
            tmdb_id=result.tmdb_id,
            content_type=content_type,
            title=result.title,
            year=result.year,
            poster_path=result.poster_path or "",
            overview=result.overview or "",
        )
    SearchedTitle.objects.bulk_create(
        sorted(titles.values(), key=lambda title: (title.tmdb_id, title.content_type)),
        update_conflicts=True,
        unique_fields=["tmdb_id", "content_type"],
        update_fields=["title", "year", "poster_path", "overview"],
    )


def searched_title_metadata(tmdb_id, content_type):
    identity = {"tmdb_id": tmdb_id, "content_type": content_type}
    # Cached search results must not make a quarantined title visible again.
    if Movie.objects.filter(**identity, is_quarantined=True).exists():
        return None
    title = SearchedTitle.objects.filter(**identity).values(
        "tmdb_id", "content_type", "title", "year", "poster_path", "overview",
    ).first()
    if title is None:
        return None
    return {"id": None, **title}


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
