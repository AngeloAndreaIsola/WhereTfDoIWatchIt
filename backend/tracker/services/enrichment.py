"""TMDb enrichment for Movie rows.

Centralises the diff-and-save logic that previously lived in four call sites
(_enrich_movie_from_tmdb in views.py, the inline block in movie_detail, the
inline block in link_tmdb, and the local _enrich in the backfill command).
The field list in _proposed_metadata is the union of every call site — new
fields added there keep them all in sync.

Publication protocol (#112): capture_publication_snapshot *before* the provider
fetch, fetch without holding a lock, then publish only if the locked row is
still in that exact ownership period. There is no unfenced publication path.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from django.conf import settings
from django.db import DEFAULT_DB_ALIAS, transaction
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from .identity_revisions import (
    DISPLAY_TITLE_FIELDS, identity_revisions_available, same_current_revision,
)
from .tmdb import TMDbClient, TMDbItem
from ..models import Movie, MovieIdentityRevision

logger = logging.getLogger(__name__)

_CONTENT_TYPES = ("movie", "series")
# Values recorded at capture, so that an edit made during the fetch is kept.
_OBSERVED_FIELDS = (
    "title", "title_is_override", "canonical_title", "overview", "poster_path", "genres",
    "genre_ids", "cast", "director", "tmdb_rating", "year", "seasons_data",
    *DISPLAY_TITLE_FIELDS,
)


class PublicationOutcome(Enum):
    UPDATED = "updated"
    UNCHANGED = "unchanged"
    STALE_SKIPPED = "stale_skipped"  # ownership changed since capture
    FAILED = "failed"  # nothing verifiable to publish

    def __bool__(self):
        # Every member would otherwise be truthy, counting refusals as success.
        raise TypeError("compare PublicationOutcome members explicitly")


_PUBLISHED = (PublicationOutcome.UPDATED, PublicationOutcome.UNCHANGED)


class MetadataPublicationConflict(Exception):
    """Resolution refused to publish. A retry starts from a new capture."""

    def __init__(self, message: str, outcome: PublicationOutcome):
        super().__init__(message)
        self.outcome = outcome


class StaleTitleIdentity(MetadataPublicationConflict):
    """Ownership moved during the operation. A retry can succeed."""


class UnverifiedTitleIdentity(MetadataPublicationConflict):
    """The title's ownership cannot be verified. A retry cannot help."""


class ProviderIdentityMismatch(MetadataPublicationConflict):
    """TMDb answered for another title or media type than the one asked for."""


@dataclass(frozen=True)
class OwnershipReceipt:
    """The ownership period that resolution acted on.

    A later write checks this exact revision under the row lock. It never takes
    a newer one.
    """

    movie_pk: int
    tmdb_id: int
    content_type: str
    revision_id: int


@dataclass(frozen=True)
class PublicationSnapshot:
    """The ownership period a later provider result must match."""

    movie_pk: int
    tmdb_id: int
    content_type: str
    revision_id: int
    observed: Mapping[str, object]

    def edited_since_capture(self, persisted: Movie, field: str) -> bool:
        return getattr(persisted, field) != self.observed[field]


def _valid_identity(tmdb_id, content_type) -> bool:
    return type(tmdb_id) is int and tmdb_id > 0 and content_type in _CONTENT_TYPES


def _observe_ownership(movie_pk: int) -> Movie | None:
    """Read the visible row and its active revision ID in one statement."""
    active = MovieIdentityRevision.objects.filter(
        movie_id=OuterRef("pk"), retired_at=None,
    ).exclude(origin=MovieIdentityRevision.Origin.UNKNOWN)
    return (
        Movie.objects.using(DEFAULT_DB_ALIAS).visible().filter(pk=movie_pk)
        .annotate(observed_revision_id=Subquery(active.values("pk")[:1]))
        .first()
    )


def _capture_first_revision(observed: Movie) -> MovieIdentityRevision | None:
    """Give a title observed without a revision its first one, or refuse.

    Under the row lock the title must still be visible and hold the observed
    identity. A first revision that a concurrent capture created is shared. Any
    retired revision means ownership has moved on since the observation. The
    unknown bucket is not an ownership period: it and the history attributed to
    it stay as they are, beside the new revision.
    """
    identity = (observed.tmdb_id, observed.content_type)
    with transaction.atomic(using=DEFAULT_DB_ALIAS):
        persisted = (
            Movie.objects.using(DEFAULT_DB_ALIAS)
            .select_for_update().filter(pk=observed.pk).first()
        )
        if (
            persisted is None or persisted.is_quarantined
            or (persisted.tmdb_id, persisted.content_type) != identity
        ):
            return None
        revisions = MovieIdentityRevision.objects.using(DEFAULT_DB_ALIAS)
        known = list(
            revisions.filter(movie_id=persisted.pk)
            .exclude(origin=MovieIdentityRevision.Origin.UNKNOWN)
        )
        if not known:
            return revisions.create(
                movie_id=persisted.pk, origin=MovieIdentityRevision.Origin.CAPTURED,
                tmdb_id=persisted.tmdb_id, content_type=persisted.content_type,
            )
        if any(revision.retired_at is not None for revision in known):
            return None
        return known[0]  # one active revision; the caller checks its identity


def capture_publication_snapshot(movie: Movie) -> PublicationSnapshot | None:
    """Capture *movie*'s ownership. Call this *before* the provider fetch.

    A title that has never had a known revision gets its first one. Returns
    None, which rejects publication, when ownership cannot be verified: the
    instance is not from the default database, its typed identity is invalid or
    stale, the title is deleted or quarantined, the active revision disagrees
    with it, or its known revisions are all retired.
    """
    # The alias check comes first: revisions are only read on the default one.
    if movie._state.db != DEFAULT_DB_ALIAS or movie.pk is None or not identity_revisions_available():
        return None
    identity = (movie.tmdb_id, movie.content_type)
    if not _valid_identity(*identity):
        return None
    observed = _observe_ownership(movie.pk)
    if observed is None or (observed.tmdb_id, observed.content_type) != identity:
        return None
    if observed.observed_revision_id is None:
        revision = _capture_first_revision(observed)
    else:
        revision = MovieIdentityRevision.objects.using(DEFAULT_DB_ALIAS).filter(
            pk=observed.observed_revision_id,
        ).first()
    if revision is None or (revision.tmdb_id, revision.content_type) != identity:
        return None
    # Values come from the first observation, so any later edit counts as newer.
    return PublicationSnapshot(
        movie.pk, *identity, revision.pk,
        {field: getattr(observed, field) for field in _OBSERVED_FIELDS},
    )


def ownership_is_unverifiable(movie: Movie) -> bool:
    """After a refused capture of *movie*, whether a retry cannot help.

    False if the row has since left this identity, or has an active revision a
    new capture would accept.
    """
    if not identity_revisions_available():
        return True
    identity = (movie.tmdb_id, movie.content_type)
    observed = _observe_ownership(movie.pk)
    if observed is None or (observed.tmdb_id, observed.content_type) != identity:
        return False
    return observed.observed_revision_id is None or not same_current_revision(
        movie.pk, observed.observed_revision_id, *identity,
    )


def usable_title(title) -> bool:
    """Whether provider text can be stored as a title without erasing one."""
    return (
        isinstance(title, str) and bool(title.strip())
        and len(title) <= Movie._meta.get_field("title").max_length
    )


def provider_identity_matches(details, tmdb_id: int, content_type: str) -> bool:
    return (
        isinstance(details, TMDbItem) and type(details.tmdb_id) is int
        and (details.tmdb_id, details.content_type) == (tmdb_id, content_type)
    )


def lock_publication_row(snapshot: PublicationSnapshot | OwnershipReceipt) -> Movie | None:
    """Lock the captured row, or return None if its ownership has changed.

    Must run inside a transaction on the default database.
    """
    persisted = (
        Movie.objects.using(DEFAULT_DB_ALIAS).visible()
        .select_for_update().filter(pk=snapshot.movie_pk).first()
    )
    identity = (snapshot.tmdb_id, snapshot.content_type)
    if persisted is None or (persisted.tmdb_id, persisted.content_type) != identity:
        return None
    if not same_current_revision(snapshot.movie_pk, snapshot.revision_id, *identity):
        return None
    return persisted


def _proposed_metadata(details: TMDbItem) -> dict:
    # Canonical evidence is recorded; the display title is never touched here.
    # Legacy titles have unknown provenance, and correcting them requires review.
    proposed = {
        "canonical_title": details.title if usable_title(details.title) else "",
        "overview": details.overview,
        "poster_path": details.poster_path,
        "genres": details.genres,
        "genre_ids": details.genre_ids,
        "cast": details.cast,
        "year": details.year,
        "seasons_data": details.seasons_data,
    }
    proposed = {field: value for field, value in proposed.items() if value}
    if details.director is not None:
        proposed["director"] = details.director
    if details.rating is not None:
        proposed["tmdb_rating"] = details.rating
    return proposed


def apply_publication_metadata(
    persisted: Movie, details: TMDbItem, snapshot: PublicationSnapshot,
) -> list[str]:
    """Set permitted values on the locked row and return the fields to save."""
    changed = []
    for field, value in _proposed_metadata(details).items():
        current = getattr(persisted, field)
        if current == value:
            continue
        # A stored poster has no provenance marker, so it may be a custom one.
        if field == "poster_path" and current:
            continue
        if snapshot.edited_since_capture(persisted, field):
            logger.info("Kept %s edited during TMDb fetch for movie %s", field, persisted.pk)
            continue
        setattr(persisted, field, value)
        changed.append(field)
    return changed + apply_display_titles(persisted, details, snapshot)


def apply_display_titles(
    persisted: Movie, details: TMDbItem, snapshot: PublicationSnapshot,
) -> list[str]:
    """Set the display titles on the locked row and return the fields to save.

    They are one group from one answer. Without a usable translations list, or
    when another fetch stored titles since capture, all of them are left alone.
    """
    if details.translated_titles is None:
        return []
    titles = {
        "original_title": details.original_title,
        "original_language": details.original_language,
        "english_title": details.english_title,
        "translated_titles": details.translated_titles,
    }
    changed = [field for field, value in titles.items() if getattr(persisted, field) != value]
    if not changed and persisted.titles_fetched_at is not None:
        return []
    if any(snapshot.edited_since_capture(persisted, field) for field in DISPLAY_TITLE_FIELDS):
        logger.info("Kept display titles stored during TMDb fetch for movie %s", persisted.pk)
        return []
    for field in changed:
        setattr(persisted, field, titles[field])
    persisted.titles_fetched_at = timezone.now()
    return [*changed, "titles_fetched_at"]


def sync_movie_fields(
    movie: Movie, details: TMDbItem, *, snapshot: PublicationSnapshot | None,
) -> PublicationOutcome:
    """Publish *details* into the ownership period captured in *snapshot*.

    *snapshot* comes from capture_publication_snapshot, taken before *details*
    was fetched. On UPDATED or UNCHANGED, *movie* is reloaded from the persisted
    row; otherwise it is left alone.
    """
    if (
        snapshot is None or movie.is_quarantined
        or movie._state.db != DEFAULT_DB_ALIAS or movie.pk != snapshot.movie_pk
        or not provider_identity_matches(details, snapshot.tmdb_id, snapshot.content_type)
    ):
        logger.warning("TMDb metadata rejected for movie %s: identity not verified", movie.pk)
        return PublicationOutcome.FAILED
    persisted = None
    if (movie.tmdb_id, movie.content_type) == (snapshot.tmdb_id, snapshot.content_type):
        with transaction.atomic(using=DEFAULT_DB_ALIAS):
            persisted = lock_publication_row(snapshot)
            if persisted is not None:
                changed = apply_publication_metadata(persisted, details, snapshot)
                if changed:
                    persisted.save(using=DEFAULT_DB_ALIAS, update_fields=changed)
    if persisted is None:
        logger.warning("TMDb metadata rejected for movie %s: identity changed", movie.pk)
        return PublicationOutcome.STALE_SKIPPED
    for field in Movie._meta.concrete_fields:
        setattr(movie, field.attname, getattr(persisted, field.attname))
    return PublicationOutcome.UPDATED if changed else PublicationOutcome.UNCHANGED


def enrich_movie_from_tmdb(movie: Movie) -> bool:
    """Fetch TMDb details for *movie* and sync changed fields.

    Returns True only if the row was updated. No-op if TMDb is unconfigured,
    ownership cannot be verified, or the fetch fails.
    """
    if movie.is_quarantined or not TMDbClient.is_configured():
        return False
    snapshot = capture_publication_snapshot(movie)
    if snapshot is None:
        return False
    client = TMDbClient(settings.TMDB_API_KEY)
    try:
        details = client.details(snapshot.tmdb_id, content_type=snapshot.content_type)
    except Exception:
        logger.exception("TMDb details fetch failed for movie %s", movie.pk)
        return False
    return sync_movie_fields(movie, details, snapshot=snapshot) is PublicationOutcome.UPDATED


def resolve_or_create_movie(tmdb_id: int, content_type: str = "movie") -> Movie:
    """Fetch TMDb details for tmdb_id, create Movie if needed, and sync fields.

    ``content_type`` selects the TMDb details endpoint: ``movie`` (default) or
    ``series``. Callers that do not know the type keep the movie default.

    An existing row is published into only if its ownership is unchanged since
    before the fetch. A matching row that appears during the fetch is returned
    without publishing.

    Returns the Movie instance. Raises ValueError for an invalid identity,
    Movie.DoesNotExist for a quarantined row, MetadataPublicationConflict when
    the result cannot be attributed, and TMDb fetch errors.

    For reads. A caller that writes against the title afterwards needs
    resolve_movie_for_association.
    """
    return _resolve_movie(tmdb_id, content_type, with_receipt=False)[0]


def resolve_movie_for_association(
    tmdb_id: int, content_type: str = "movie",
) -> tuple[Movie, OwnershipReceipt]:
    """resolve_or_create_movie, plus the ownership a later write must match.

    For an existing row the receipt is the ownership captured before the fetch,
    and for a new row the one it was created with. A matching row that appears
    during the fetch is owned as found under its lock, without publishing.
    """
    return _resolve_movie(tmdb_id, content_type, with_receipt=True)


def _receipt(snapshot: PublicationSnapshot) -> OwnershipReceipt:
    return OwnershipReceipt(
        snapshot.movie_pk, snapshot.tmdb_id, snapshot.content_type, snapshot.revision_id,
    )


def _capture_refused(movie: Movie) -> MetadataPublicationConflict:
    if ownership_is_unverifiable(movie):
        return UnverifiedTitleIdentity(
            "movie identity could not be verified", PublicationOutcome.FAILED,
        )
    return StaleTitleIdentity(
        "movie identity changed during capture; retry", PublicationOutcome.STALE_SKIPPED,
    )


def _resolve_movie(
    tmdb_id: int, content_type: str, *, with_receipt: bool,
) -> tuple[Movie, OwnershipReceipt | None]:
    if type(tmdb_id) is not int or tmdb_id <= 0 or content_type not in _CONTENT_TYPES:
        raise ValueError("a positive integer TMDb ID and a movie or series type are required")
    movies = Movie.objects.using(DEFAULT_DB_ALIAS)
    existing = movies.filter(tmdb_id=tmdb_id, content_type=content_type).first()
    snapshot = None
    if existing is not None:
        if existing.is_quarantined:
            raise Movie.DoesNotExist("Movie is quarantined")
        snapshot = capture_publication_snapshot(existing)
        if snapshot is None:
            if movies.filter(pk=existing.pk, is_quarantined=True).exists():
                raise Movie.DoesNotExist("Movie is quarantined")
            raise _capture_refused(existing)

    details = TMDbClient(settings.TMDB_API_KEY).details(tmdb_id, content_type=content_type)
    if not provider_identity_matches(details, tmdb_id, content_type):
        raise ProviderIdentityMismatch(
            "provider returned a different identity than requested", PublicationOutcome.FAILED,
        )

    if existing is not None:
        outcome = sync_movie_fields(existing, details, snapshot=snapshot)
        if outcome not in _PUBLISHED:
            if movies.filter(pk=snapshot.movie_pk, is_quarantined=True).exists():
                raise Movie.DoesNotExist("Movie is quarantined")
            raise StaleTitleIdentity("movie identity changed during fetch; retry", outcome)
        return existing, _receipt(snapshot)

    # A new row has no earlier ownership. Creating and publishing it in one
    # transaction keeps it from being relinked in between.
    with transaction.atomic(using=DEFAULT_DB_ALIAS):
        movie, created = movies.get_or_create(
            tmdb_id=tmdb_id,
            content_type=content_type,
            defaults={"title": details.title, "year": details.year},
        )
        if movie.is_quarantined:
            raise Movie.DoesNotExist("Movie is quarantined")
        if created:
            snapshot = capture_publication_snapshot(movie)
            outcome = sync_movie_fields(movie, details, snapshot=snapshot)
            if outcome not in _PUBLISHED:
                raise MetadataPublicationConflict("new movie could not be published", outcome)
        elif with_receipt:
            # The row appeared during the fetch: own it as it is, publish nothing.
            movie = movies.select_for_update().filter(pk=movie.pk).first()
            if movie is None or (movie.tmdb_id, movie.content_type) != (tmdb_id, content_type):
                raise StaleTitleIdentity(
                    "movie identity changed during fetch; retry",
                    PublicationOutcome.STALE_SKIPPED,
                )
            if movie.is_quarantined:
                raise Movie.DoesNotExist("Movie is quarantined")
            snapshot = capture_publication_snapshot(movie)
            if snapshot is None:
                raise _capture_refused(movie)
    return movie, _receipt(snapshot) if with_receipt else None
