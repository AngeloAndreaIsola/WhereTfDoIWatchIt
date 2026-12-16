"""Runtime helpers for typed Movie identity ownership periods."""
from __future__ import annotations

import inspect

import inspect

from django.db import connection
from django.utils import timezone

from tracker.models import Movie, MovieIdentityRevision


def identity_revisions_available() -> bool:
    """Whether the Stage 1 schema is present (also used by migration tests)."""
    return MovieIdentityRevision._meta.db_table in connection.introspection.table_names()


def current_revision(movie, *, lock=False) -> MovieIdentityRevision | None:
    """Return the active revision matching the persisted typed identity.

    The baseline migration normally supplies this row. Creating a captured
    revision here also covers newly inserted Movie rows and older test/import
    paths that predate revision-aware creation.
    """
    if not identity_revisions_available():
        return None
    qs = Movie.objects
    if lock:
        qs = qs.select_for_update()
    persisted = qs.get(pk=movie.pk)
    revision = MovieIdentityRevision.objects.filter(
        movie_id=persisted.pk, retired_at__isnull=True,
    ).exclude(origin=MovieIdentityRevision.Origin.UNKNOWN).first()
    if revision:
        if (revision.tmdb_id, revision.content_type) != (persisted.tmdb_id, persisted.content_type):
            raise RuntimeError("active identity revision does not match Movie")
        return revision
    if persisted.tmdb_id is None or persisted.tmdb_id <= 0 or persisted.content_type not in ("movie", "series"):
        raise ValueError("cannot capture an invalid Movie identity")
    return MovieIdentityRevision.objects.create(
        movie_id=persisted.pk, origin=MovieIdentityRevision.Origin.CAPTURED,
        tmdb_id=persisted.tmdb_id, content_type=persisted.content_type,
    )


def current_revision_id(movie_id: int) -> int | None:
    if not identity_revisions_available():
        return None
    return MovieIdentityRevision.objects.filter(
        movie_id=movie_id, retired_at__isnull=True,
    ).exclude(origin=MovieIdentityRevision.Origin.UNKNOWN).values_list("pk", flat=True).first()


def compatible_revision_ids(revision: MovieIdentityRevision | None) -> list[int]:
    """Return only rows attributable to this identity ownership period."""
    if revision is None:
        return []
    return [revision.pk]


def retire_current_revision(movie) -> MovieIdentityRevision:
    """Retire the current identity before the Movie's typed identity changes."""
    revision = current_revision(movie, lock=True)
    revision.retired_at = max(timezone.now(), revision.recorded_at)
    revision.save(update_fields=["retired_at"])
    return revision


def capture_current_revision(movie) -> MovieIdentityRevision:
    """Capture the Movie's newly persisted typed identity."""
    return current_revision(movie, lock=True)


def same_current_revision(movie_id, revision_id, tmdb_id, content_type) -> bool:
    """Check a refresh's captured ownership against the live identity."""
    return MovieIdentityRevision.objects.filter(
        pk=revision_id, movie_id=movie_id, retired_at__isnull=True,
        tmdb_id=tmdb_id, content_type=content_type,
        movie__tmdb_id=tmdb_id, movie__content_type=content_type,
    ).exists()


def refresh_content_for_revision(service, movie, *, country, revision):
    """Pass the fence token to publication-aware services, keep legacy test adapters compatible."""
    kwargs = {"country": country}
    try:
        parameters = inspect.signature(service.refresh_content).parameters
    except (TypeError, ValueError):
        parameters = {}
    if "identity_revision_id" in parameters:
        kwargs["identity_revision_id"] = revision.pk if revision is not None else None
    return service.refresh_content(movie, **kwargs)


def refresh_content_for_revision(service, movie, *, country, revision):
    """Pass the fence token to publication-aware services, keep legacy test adapters compatible."""
    kwargs = {"country": country}
    try:
        parameters = inspect.signature(service.refresh_content).parameters
    except (TypeError, ValueError):
        parameters = {}
    if "identity_revision_id" in parameters:
        kwargs["identity_revision_id"] = revision.pk if revision is not None else None
    return service.refresh_content(movie, **kwargs)
