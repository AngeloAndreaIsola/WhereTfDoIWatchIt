"""Runtime helpers for typed Movie identity ownership periods."""
from __future__ import annotations

import django
from django.db import connection, transaction
from django.db.models import F, OuterRef, Subquery
from django.utils import timezone

from tracker.models import (BlockedReason, Movie, MovieIdentityRevision, RefreshRequest,
                            RefreshRequestStatus, TitleAvailabilityCheck, TitleRefreshAttempt)

# Display titles describe one TMDb identity, so they are cleared when it changes.
DISPLAY_TITLE_FIELDS = (
    "original_title", "original_language", "english_title", "translated_titles", "titles_fetched_at",
)

# The only Django release whose stock table_names() the query below mirrors.
_AUDITED_DJANGO_VERSION = (5, 2, 20, "final", 0)

# One-name form of stock table_names(): visible ordinary, partitioned and foreign
# tables that are not themselves partitions. The text comparison stops an
# over-long name from being truncated to PostgreSQL's identifier length.
_TABLE_EXISTS_SQL = """
    SELECT EXISTS (
        SELECT 1
        FROM pg_catalog.pg_class c
        LEFT JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relname = %s::name
            AND c.relname::text COLLATE "C" = %s
            AND c.relkind IN ('f', 'p', 'r')
            AND NOT c.relispartition
            AND n.nspname NOT IN ('pg_catalog', 'pg_toast')
            AND pg_catalog.pg_table_is_visible(c.oid)
    )
"""


def identity_revisions_available() -> bool:
    """Whether the Stage 1 schema is present (also used by migration tests)."""
    table = MovieIdentityRevision._meta.db_table
    introspection = connection.introspection
    if (
        connection.vendor != "postgresql"
        or django.VERSION != _AUDITED_DJANGO_VERSION
    ):
        return table in introspection.table_names()
    from django.db.backends.postgresql.introspection import DatabaseIntrospection
    if type(introspection) is not DatabaseIntrospection or table in introspection.ignored_tables:
        return table in introspection.table_names()
    with connection.cursor() as cursor:
        # Read the active connection's libpq metadata, not a cached Django
        # version property or another SQL query. Reconnection may change it.
        version = getattr(getattr(connection.connection, "info", None), "server_version", None)
        if type(version) is int and 160000 <= version < 170000:
            cursor.execute(_TABLE_EXISTS_SQL, (table, table))
            return cursor.fetchone()[0]
    return table in introspection.table_names()


@transaction.atomic
def current_revision(movie, *, lock=False) -> MovieIdentityRevision | None:
    """Return the active revision matching the persisted typed identity.

    The baseline migration normally supplies this row. Creating a captured
    revision here also covers newly inserted Movie rows and older test/import
    paths that predate revision-aware creation.
    """
    if not identity_revisions_available():
        return None
    if not lock:
        observed = MovieIdentityRevision.objects.filter(
            movie_id=movie.pk, retired_at=None, tmdb_id=movie.tmdb_id, content_type=movie.content_type,
        ).exclude(origin=MovieIdentityRevision.Origin.UNKNOWN).first()
        if observed:
            return observed
    persisted = Movie.objects.select_for_update().get(pk=movie.pk)
    if (persisted.tmdb_id, persisted.content_type) != (movie.tmdb_id, movie.content_type):
        from availability.services.refresh import RefreshIdentityChanged
        raise RefreshIdentityChanged("Movie identity changed before revision capture")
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


def movie_revision_snapshot(queryset):
    """Read each Movie and its ownership key in the same PostgreSQL snapshot."""
    active = MovieIdentityRevision.objects.filter(
        movie_id=OuterRef("pk"), retired_at=None,
    ).exclude(origin=MovieIdentityRevision.Origin.UNKNOWN)
    movies = list(queryset.filter(tmdb_id__gt=0, content_type__in=("movie", "series")).annotate(
        observed_revision_id=Subquery(active.values("pk")[:1]),
    ))
    revisions = MovieIdentityRevision.objects.in_bulk(
        {movie.observed_revision_id for movie in movies if movie.observed_revision_id},
    )
    snapshots = {}
    for movie in movies:
        revision = revisions.get(movie.observed_revision_id)
        if revision is None:
            # First use of a new title. If a revision has already come and
            # gone since the snapshot, leave it to the next operation.
            with transaction.atomic():
                persisted = Movie.objects.select_for_update().get(pk=movie.pk)
                if (persisted.tmdb_id, persisted.content_type) != (movie.tmdb_id, movie.content_type):
                    continue
                if MovieIdentityRevision.objects.filter(movie=movie, retired_at__isnull=False).exists():
                    continue
                revision = current_revision(movie, lock=True)
        snapshots[movie.pk] = (movie, revision)
    return snapshots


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


@transaction.atomic
def retire_current_revision(movie) -> MovieIdentityRevision:
    """Retire the current identity before the Movie's typed identity changes."""
    revision = current_revision(movie, lock=True)
    revision.retired_at = max(timezone.now(), revision.recorded_at)
    revision.save(update_fields=["retired_at"])
    # Also on the caller's instance, so a later full save cannot restore them.
    for field in DISPLAY_TITLE_FIELDS:
        setattr(movie, field, Movie._meta.get_field(field).get_default())
    Movie.objects.filter(pk=movie.pk).update(
        **{field: getattr(movie, field) for field in DISPLAY_TITLE_FIELDS})

    now = timezone.now()
    from .title_availability_cache import TITLE_ATTEMPT_EXPIRED_ERROR, record_historical_title_completion

    expired = TitleRefreshAttempt.objects.filter(
        identity_revision=revision, settled_at__isnull=True, expires_at__lte=now,
    ).select_related("identity_revision")
    for attempt in expired:
        record_historical_title_completion(attempt, error=TITLE_ATTEMPT_EXPIRED_ERROR)
    claimed = TitleRefreshAttempt.objects.filter(
        identity_revision=revision, settled_at__isnull=True,
        expires_at__gt=now, request_id__isnull=False,
    ).values("request_id")
    pending = RefreshRequest.objects.filter(identity_revision=revision, status=RefreshRequestStatus.PENDING)
    terminal = dict(status=RefreshRequestStatus.BLOCKED, blocked_reason=BlockedReason.SUPERSEDED,
                    completed_at=now)
    pending.exclude(pk__in=claimed).update(**terminal, last_error="Superseded before claim")
    TitleAvailabilityCheck.objects.filter(identity_revision=revision).update(in_progress=False)
    return revision


def current_evidence(queryset):
    return queryset.filter(
        identity_revision__movie_id=F("movie_id"), identity_revision__retired_at=None,
        identity_revision__tmdb_id=F("movie__tmdb_id"),
        identity_revision__content_type=F("movie__content_type"),
    )


def capture_current_revision(movie) -> MovieIdentityRevision:
    """Capture the Movie's newly persisted typed identity."""
    return current_revision(Movie.objects.get(pk=movie.pk), lock=True)


def same_current_revision(movie_id, revision_id, tmdb_id, content_type) -> bool:
    """Check a refresh's captured ownership against the live identity."""
    return MovieIdentityRevision.objects.filter(
        pk=revision_id, movie_id=movie_id, retired_at__isnull=True,
        tmdb_id=tmdb_id, content_type=content_type,
        movie__tmdb_id=tmdb_id, movie__content_type=content_type,
    ).exists()


def refresh_content_for_revision(service, movie, *, country, revision, attempt):
    return service.refresh_content(movie, country=country, identity_revision_id=revision.pk,
                                   attempt_token=attempt.pk)
