"""TMDb metadata for Movie enrichment and explicit relinks."""
from __future__ import annotations

import logging

from django.conf import settings

from .tmdb import TMDbClient, TMDbItem
from ..models import Movie

logger = logging.getLogger(__name__)


def tmdb_movie_fields(details: TMDbItem, *, replace_missing: bool = False) -> dict:
    """Map TMDb details to Movie fields, including empty values on a rekey."""
    fields = {
        "canonical_title": details.title or "",
        "overview": details.overview or "",
        "poster_path": details.poster_path or "",
        "genres": details.genres,
        "genre_ids": details.genre_ids,
        "cast": details.cast,
        "director": details.director,
        "tmdb_rating": details.rating,
        "year": details.year,
        "seasons_data": details.seasons_data,
    }
    if replace_missing:
        return fields
    return {
        field: value
        for field, value in fields.items()
        if value or (field in ("director", "tmdb_rating") and value is not None)
    }


def sync_movie_fields(movie: Movie, details: TMDbItem) -> bool:
    """Diff *details* against *movie* and persist any changes.

    Returns True if at least one field was updated.
    """
    if movie.is_quarantined:
        return False
    # Capture canonical evidence while preserving existing display titles.
    # Legacy titles have unknown provenance, and correcting them requires review.
    changes = {
        field: value for field, value in tmdb_movie_fields(details).items()
        if getattr(movie, field) != value
    }
    if not changes:
        return False
    for field, value in changes.items():
        setattr(movie, field, value)
    return bool(Movie.objects.using(movie._state.db).visible().filter(pk=movie.pk).update(**changes))


def enrich_movie_from_tmdb(movie: Movie) -> bool:
    """Fetch TMDb details for *movie* and sync changed fields.

    No-op (returns False) if TMDb is unconfigured or the fetch fails.
    Callers that already fetched details should use sync_movie_fields instead.
    """
    if movie.is_quarantined or not TMDbClient.is_configured():
        return False
    client = TMDbClient(settings.TMDB_API_KEY)
    try:
        details = client.details(movie.tmdb_id, content_type=movie.content_type)
    except Exception:
        logger.exception("TMDb details fetch failed for movie %s", movie.pk)
        return False
    if not isinstance(details, TMDbItem):
        return False
    return sync_movie_fields(movie, details)


def resolve_or_create_movie(tmdb_id: int, content_type: str = "movie") -> Movie:
    """Fetch TMDb details for tmdb_id, create Movie if needed, and sync fields.

    ``content_type`` selects the TMDb details endpoint: ``movie`` (default) or
    ``series``. The fetched ``details.content_type`` lands on the row, so a
    series is stored with ``content_type="series"``. Callers that do not know
    the type keep the movie default.

    Returns the Movie instance. Raises exceptions on TMDb fetch failure.
    """
    if Movie.objects.filter(tmdb_id=tmdb_id, content_type=content_type, is_quarantined=True).exists():
        raise Movie.DoesNotExist("Movie is quarantined")
    client = TMDbClient(settings.TMDB_API_KEY)
    details = client.details(tmdb_id, content_type=content_type)
    movie, _ = Movie.objects.get_or_create(
        tmdb_id=details.tmdb_id,
        content_type=details.content_type or content_type,
        defaults={
            "title": details.title,
            "year": details.year,
            "content_type": details.content_type,
        },
    )
    if movie.is_quarantined:
        raise Movie.DoesNotExist("Movie is quarantined")
    sync_movie_fields(movie, details)
    return movie
