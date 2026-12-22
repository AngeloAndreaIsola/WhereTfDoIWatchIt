"""Title refresh scheduling. Check timestamps never qualify offer evidence."""

from contextlib import ExitStack, contextmanager
from datetime import timedelta

from django.db import connection, transaction
from django.db.models import F, Q
from django.utils import timezone

from availability.domain.enums import ContentType
from availability.freshness import TITLE_AGGREGATORS, title_refresh_interval
from availability.models import Offer, Source
from availability.services.departures import confirmed_expiry, recorded_presence
from availability.services.query import AvailabilityQueryService
from availability.services.source_permissions import title_source_is_authorized
from availability.sources import DEFAULT_SOURCE_SLUG

from tracker.models import (
    Movie, RefreshPriority, RefreshRequest, RefreshRequestOutcome, RefreshRequestStatus,
    TitleAvailabilityCheck, TitleRefreshAttempt,
)

from .source_policy import SOURCE_ROLES, AvailabilityRole

TRACKED_SOURCES = TITLE_AGGREGATORS | {DEFAULT_SOURCE_SLUG}
DEPARTURE_HORIZON = timedelta(days=7)
DEPARTURE_INTERVAL = timedelta(days=1)
ATTEMPT_COOLDOWN = timedelta(minutes=10)
PROVIDER_SOURCES = {slug for slug, role in SOURCE_ROLES.items() if role == AvailabilityRole.COLLECTOR}
TITLE_ATTEMPT_EXPIRED_ERROR = "Interrupted: title refresh attempt expired"
TITLE_ATTEMPT_INTERRUPTED_ERROR = "Interrupted before completion"
MAX_HISTORICAL_ERROR_LENGTH = 500


def eligible_aggregator_sources(sources, country, content_type=None, *, configurations=None):
    """An explicitly disabled aggregator or an unsupported market is ineligible."""
    from availability.sources import source_registry

    candidates = TITLE_AGGREGATORS.intersection(sources)
    if not country or not candidates:
        return set()
    if configurations is None:
        source_rows = Source.objects.filter(slug__in=candidates, enabled=True)
    else:
        enabled = Source.objects.filter(slug__in=candidates, enabled=True).values_list("slug", flat=True)
        source_rows = (Source(slug=slug, configuration=configurations.get(slug, {})) for slug in enabled)
    return {
        source.slug for source in source_rows
        if (not (markets := source_registry.get(source.slug).capabilities.supported_countries)
            or country in markets)
        and title_source_is_authorized(source.slug, country, content_type, source=source)
    }


def title_departures(tmdb_id, content_type, country, now):
    """Confirmed dates from title-specific, first-party evidence in this market."""
    return departures_for_titles({(tmdb_id, content_type)}, country, now).get((tmdb_id, content_type), {})


def departures_for_titles(identities, country, now):
    if not country or not identities:
        return {}
    horizon = now + DEPARTURE_HORIZON
    parents = {ContentType.SEASON: ContentType.SERIES}
    candidate_keys = set(Offer.objects.filter(
        tmdb_id__in={tmdb_id for tmdb_id, _ in identities},
        content_type__in=[ContentType.MOVIE, ContentType.SERIES, ContentType.SEASON],
        country__code=country, source__slug__in=PROVIDER_SOURCES, currently_available=True,
        available_until__gt=now, available_until__lte=horizon,
    ).values_list("tmdb_id", "content_type").distinct())
    keys = {
        (tmdb_id, kind) for tmdb_id, kind in candidate_keys
        if (tmdb_id, parents.get(kind, kind)) in identities
    }
    if not keys:
        return {}

    offers = AvailabilityQueryService().get_reconciled_for_contents(keys, country=country, now=now)
    presence = recorded_presence(offers, country)
    dates = {}
    for (tmdb_id, kind), results in offers.items():
        for offer in results:
            if offer.available_until is None or offer.available_until > horizon:
                continue
            expiry, supporters = confirmed_expiry(offer, now, presence=presence)
            if expiry and any(obs.source in PROVIDER_SOURCES for obs in supporters):
                scopes = dates.setdefault((tmdb_id, parents.get(kind, kind)), {})
                scopes[kind] = min(expiry, scopes.get(kind, expiry))
    return dates


def departure_for_source(source, departures):
    if source not in TITLE_AGGREGATORS or not departures:
        return None
    dates = (date for kind, date in departures.items()
             if source == "justwatch" or kind != ContentType.SEASON)
    return min(dates, default=None)


def _expired_attempt_releases_in_progress_check(check, now):
    """Only a linked expired token, with no active token in scope, clears the block."""
    if check is None or not check.in_progress:
        return False
    evidence = TitleRefreshAttempt.objects.filter(
        Q(settled_at__isnull=True, expires_at__lte=now)
        | Q(
            settled_at__isnull=False,
            expires_at__lte=now,
            settled_at__gte=F("expires_at"),
        ),
        title_check_id=check.pk,
        source=check.source,
        country=check.country or "",
    )
    if check.identity_revision_id is not None:
        evidence = evidence.filter(identity_revision_id=check.identity_revision_id)
    if not evidence.exists():
        return False
    active = TitleRefreshAttempt.objects.filter(
        source=check.source,
        country=check.country or "",
        settled_at__isnull=True,
        expires_at__gt=now,
    )
    if check.identity_revision_id is not None:
        active = active.filter(identity_revision_id=check.identity_revision_id)
    return not active.exists()


def title_check_is_due(source, configuration, observed_at, check, departures, now):
    """Use successful checks for the cache and actual attempts for priority caps."""
    if check and check.in_progress and not _expired_attempt_releases_in_progress_check(check, now):
        return False
    attempted = check.last_attempted_at if check else None
    succeeded = check.last_succeeded_at if check else None
    observed = max(filter(None, (succeeded, observed_at)), default=None)
    departure = departure_for_source(source, departures)
    if departure is not None:
        last_activity = max(filter(None, (attempted, observed)), default=None)
        if last_activity is None:
            return True
        if departure - now <= DEPARTURE_INTERVAL:
            return last_activity < departure - DEPARTURE_INTERVAL
        return now - last_activity >= DEPARTURE_INTERVAL

    if attempted is not None and now - attempted < ATTEMPT_COOLDOWN:
        return False
    return observed is None or now - observed >= title_refresh_interval(source, configuration)


def title_attempted_recently(movie, country, *, sources=TRACKED_SOURCES):
    from .identity_revisions import compatible_revision_ids, current_revision
    revision = current_revision(movie)
    queryset = TitleAvailabilityCheck.objects.filter(
        movie=movie, tmdb_id=movie.tmdb_id, content_type=movie.content_type,
        country=country or "", source__in=sources,
    )
    if revision is not None:
        queryset = queryset.filter(identity_revision_id__in=compatible_revision_ids(revision))
    now = timezone.now()
    recent_cutoff = now - ATTEMPT_COOLDOWN
    attempted = set()
    for check in queryset.filter(
        Q(in_progress=True) | Q(last_attempted_at__gt=recent_cutoff)
    ).only("pk", "source", "country", "identity_revision_id", "in_progress", "last_attempted_at"):
        if check.last_attempted_at is not None and check.last_attempted_at > recent_cutoff:
            attempted.add(check.source)
        elif check.in_progress and not _expired_attempt_releases_in_progress_check(check, now):
            attempted.add(check.source)
    return attempted


def reconcile_expired_retired_attempts(*, limit=64):
    """Settle a bounded batch of retired attempts that expired after retirement.

    This is execution-history maintenance only. Each settlement rechecks the
    committed retired revision under the established Movie/attempt locks; no
    current offer, check, freshness, retry or provider budget is touched.
    """
    # Migration 0067 deliberately precedes the attempt table (0070). No
    # historical attempt reconciliation is possible at that schema boundary.
    if limit <= 0 or TitleRefreshAttempt._meta.db_table not in connection.introspection.table_names():
        return 0
    now = timezone.now()
    expired = list(TitleRefreshAttempt.objects.filter(
        identity_revision__retired_at__isnull=False,
        settled_at__isnull=True,
        expires_at__lte=now,
    ).select_related("identity_revision").order_by("expires_at", "pk")[:limit])
    return sum(
        record_historical_title_completion(attempt, error=TITLE_ATTEMPT_EXPIRED_ERROR) is True
        for attempt in expired
    )


@transaction.atomic
def reconcile_expired_current_attempts(movie, revision, source, country, now):
    """Settle expired tokens for the exact current revision and scope.

    The caller-side lock is re-established here so retirement and replacement
    revisions are checked against the committed row. Expired attempts are
    settled once; only their bounded interruption is recorded on a still-pending
    linked request, and its existing retry cap can make that request terminal.
    In-progress checks are cleared only when linked to a settled expired token
    and no active unexpired token remains in the scope.
    """
    from .identity_revisions import current_revision

    country = country or ""
    outcome = {
        "reconciled": False,
        "settled_attempts": 0,
        "settled_attempt_ids": [],
        "cleared_check_ids": [],
        "updated_request_ids": [],
        "terminal_request_ids": [],
    }
    if movie is None or revision is None or getattr(revision, "pk", None) is None:
        return outcome

    locked_movie = Movie.objects.select_for_update().filter(pk=movie.pk).first()
    if locked_movie is None:
        return outcome
    current = current_revision(locked_movie, lock=True)
    if (
        current is None
        or current.pk != revision.pk
        or getattr(current, "retired_at", None) is not None
        or getattr(revision, "retired_at", None) is not None
    ):
        return outcome
    outcome["reconciled"] = True

    expired = list(
        TitleRefreshAttempt.objects.select_for_update().filter(
            identity_revision_id=revision.pk,
            source=source,
            country=country,
            settled_at__isnull=True,
            expires_at__lte=now,
        ).only("pk", "title_check_id", "request_id")
    )
    settled = []
    for attempt in expired:
        if TitleRefreshAttempt.objects.filter(
            pk=attempt.pk,
            identity_revision_id=revision.pk,
            source=source,
            country=country,
            settled_at__isnull=True,
            expires_at__lte=now,
        ).update(settled_at=now):
            settled.append(attempt)

    outcome["settled_attempts"] = len(settled)
    outcome["settled_attempt_ids"] = [attempt.pk for attempt in settled]
    request_counts = {}
    check_ids = set()
    for attempt in settled:
        if attempt.title_check_id is not None:
            check_ids.add(attempt.title_check_id)
        if attempt.request_id is not None:
            request_counts[attempt.request_id] = request_counts.get(attempt.request_id, 0) + 1

    from .refresh_requests import MAX_ATTEMPTS

    expiry_error = TITLE_ATTEMPT_EXPIRED_ERROR[:MAX_HISTORICAL_ERROR_LENGTH]
    for request_id in sorted(request_counts):
        pending = RefreshRequest.objects.select_for_update().filter(
            pk=request_id,
            movie_id=movie.pk,
            identity_revision_id=revision.pk,
            status=RefreshRequestStatus.PENDING,
        ).first()
        if pending is None:
            continue
        attempts = (pending.attempts or 0) + request_counts[request_id]
        terminal = attempts >= MAX_ATTEMPTS
        updates = {"attempts": attempts, "last_error": expiry_error}
        if terminal:
            updates.update(
                status=RefreshRequestStatus.FAILED,
                outcome=RefreshRequestOutcome.UNKNOWN,
                completed_at=now,
                blocked_reason="",
            )
        if RefreshRequest.objects.filter(
            pk=pending.pk,
            movie_id=movie.pk,
            identity_revision_id=revision.pk,
            status=RefreshRequestStatus.PENDING,
        ).update(**updates):
            outcome["updated_request_ids"].append(pending.pk)
            if terminal:
                outcome["terminal_request_ids"].append(pending.pk)

    if check_ids:
        active = TitleRefreshAttempt.objects.filter(
            identity_revision_id=revision.pk,
            source=source,
            country=country,
            settled_at__isnull=True,
            expires_at__gt=now,
        ).exists()
        if not active:
            clearable = list(
                TitleAvailabilityCheck.objects.select_for_update().filter(
                    pk__in=check_ids,
                    identity_revision_id=revision.pk,
                    in_progress=True,
                ).values_list("pk", flat=True)
            )
            if clearable:
                TitleAvailabilityCheck.objects.filter(
                    pk__in=clearable,
                    identity_revision_id=revision.pk,
                    in_progress=True,
                ).update(in_progress=False)
                outcome["cleared_check_ids"] = clearable
    return outcome


@transaction.atomic
def record_title_attempt(movie, source, country, *, identity_revision=None, request=None, track_cache=True):
    """Register exclusive ownership before releasing the Movie lock for I/O."""
    from availability.services.refresh import RefreshIdentityChanged
    from .identity_revisions import current_revision

    revision = current_revision(movie, lock=True)
    if revision is None or (identity_revision is not None and revision.pk != identity_revision.pk):
        raise RefreshIdentityChanged("Stale revision at claim")
    if request and not RefreshRequest.objects.filter(
        pk=request.pk, identity_revision=revision, status="pending",
    ).exists():
        raise RefreshIdentityChanged("Request no longer pending")
    now = timezone.now()
    reconcile_expired_current_attempts(movie, revision, source, country, now)
    if request:
        request.refresh_from_db()
        if (
            request.status != RefreshRequestStatus.PENDING
            or request.identity_revision_id != revision.pk
        ):
            raise RefreshIdentityChanged("Request no longer pending")
    scope = dict(identity_revision=revision, source=source, country=country or "")
    live = TitleRefreshAttempt.objects.filter(**scope, settled_at=None)
    live.filter(expires_at__lte=now).update(settled_at=now)
    if live.exists():
        raise RefreshIdentityChanged("Title scope already claimed")
    check = None
    if track_cache and source in TRACKED_SOURCES:
        check, _ = TitleAvailabilityCheck.objects.update_or_create(
            **scope, movie=movie, tmdb_id=movie.tmdb_id, content_type=movie.content_type,
            defaults={"last_attempted_at": now, "in_progress": True},
        )
    return TitleRefreshAttempt.objects.create(
        **scope, request=request, title_check=check, last_attempted_at=now, expires_at=now + timedelta(hours=1),
    )


@contextmanager
def reserved_title_attempt(movie, source, country, revision, limiter, *, request=None):
    """Commit ownership and quota reservation together before entering provider code."""
    from .rate_limit import source_budget

    with ExitStack() as budget:
        with transaction.atomic():
            attempt = record_title_attempt(movie, source, country, identity_revision=revision, request=request)
            budget.enter_context(source_budget(limiter, source=source))
        yield attempt


def owned_attempts(movie_id, revision_id, token):
    """Caller holds the Movie row lock through the guarded mutation."""
    return TitleRefreshAttempt.objects.filter(
        pk=token, identity_revision_id=revision_id, identity_revision__movie_id=movie_id,
        identity_revision__retired_at=None, settled_at=None, expires_at__gt=timezone.now(),
    ).filter(Q(request=None) | Q(request__status="pending", request__identity_revision_id=revision_id))


@transaction.atomic
def record_title_completion(attempt, result=None, *, succeeded=False):
    if attempt is None:
        return False
    movie_id = attempt.identity_revision.movie_id
    Movie.objects.select_for_update().get(pk=movie_id)
    now = timezone.now()
    if not owned_attempts(movie_id, attempt.identity_revision_id, attempt.pk).update(settled_at=now):
        return False
    if attempt.title_check_id is None:
        return True
    updates = {"in_progress": False, "successful_run_ids": []}
    if succeeded:
        updates["last_succeeded_at"] = now
        runs = getattr(result, "sync_runs", ())
        if isinstance(runs, list):
            updates["successful_run_ids"] = [run.pk for run in runs if run.pk]
    TitleAvailabilityCheck.objects.filter(
        pk=attempt.title_check_id, identity_revision_id=attempt.identity_revision_id,
    ).update(**updates)
    return True


def _is_title_not_found_error(error):
    from .streaming_api import UpstreamTitleNotFound

    return isinstance(error, UpstreamTitleNotFound)


def _fetch_completed_error(error):
    if error is None:
        return False
    from availability.services.refresh import RefreshIdentityChanged

    return isinstance(error, RefreshIdentityChanged) and bool(getattr(error, "fetch_completed", False))


def _bounded_error(error, limit=MAX_HISTORICAL_ERROR_LENGTH):
    text = error if isinstance(error, str) else str(error)
    text = text.strip()
    if not text:
        text = type(error).__name__
    return text[:limit]


def _historical_completion_outcome(attempt, *, succeeded, error, now):
    if (
        attempt.expires_at <= now
        or (isinstance(error, str) and error == TITLE_ATTEMPT_EXPIRED_ERROR)
    ):
        return RefreshRequestStatus.FAILED, RefreshRequestOutcome.UNKNOWN, TITLE_ATTEMPT_EXPIRED_ERROR
    if _is_title_not_found_error(error):
        return RefreshRequestStatus.DONE, RefreshRequestOutcome.TITLE_NOT_FOUND, ""
    if succeeded or _fetch_completed_error(error):
        return RefreshRequestStatus.DONE, RefreshRequestOutcome.INCONCLUSIVE, ""
    if error is None or (isinstance(error, str) and not error.strip()):
        return RefreshRequestStatus.FAILED, RefreshRequestOutcome.UNKNOWN, TITLE_ATTEMPT_INTERRUPTED_ERROR
    return RefreshRequestStatus.FAILED, RefreshRequestOutcome.UNKNOWN, _bounded_error(error)


@transaction.atomic
def record_historical_title_completion(attempt, *, succeeded=False, error=None):
    """Settle a retired revision's attempt without touching current evidence."""
    if attempt is None:
        return None
    from django.core.exceptions import ObjectDoesNotExist

    attempt_id = getattr(attempt, "pk", None)
    revision_id = getattr(attempt, "identity_revision_id", None)
    try:
        movie_id = attempt.identity_revision.movie_id
    except (AttributeError, ObjectDoesNotExist):
        return False
    if attempt_id is None or revision_id is None or movie_id is None:
        return False

    if Movie.objects.select_for_update().filter(pk=movie_id).first() is None:
        return False
    stored = TitleRefreshAttempt.objects.select_for_update().select_related("identity_revision").filter(
        pk=attempt_id,
        identity_revision_id=revision_id,
        identity_revision__movie_id=movie_id,
    ).first()
    if stored is None:
        return False
    if stored.identity_revision.retired_at is None:
        return None

    now = timezone.now()
    status, outcome, last_error = _historical_completion_outcome(
        stored, succeeded=succeeded, error=error, now=now,
    )
    attempt_filter = TitleRefreshAttempt.objects.filter(
        pk=stored.pk,
        identity_revision_id=revision_id,
        identity_revision__movie_id=movie_id,
        identity_revision__retired_at__isnull=False,
        settled_at__isnull=True,
    )
    if stored.request_id is None:
        request = RefreshRequest.objects.create(
            movie_id=movie_id,
            identity_revision_id=revision_id,
            source=stored.source,
            country=stored.country or "",
            priority=RefreshPriority.BACKGROUND,
            status=status,
            outcome=outcome,
            last_error=last_error,
            attempts=1,
            blocked_reason="",
            requested_at=stored.last_attempted_at,
            completed_at=now,
        )
        if not attempt_filter.filter(request_id__isnull=True).update(
            settled_at=now, request_id=request.pk,
        ):
            transaction.set_rollback(True)
            return False
        return True

    if not attempt_filter.update(settled_at=now):
        return False
    RefreshRequest.objects.filter(
        pk=stored.request_id,
        movie_id=movie_id,
        identity_revision_id=revision_id,
        status=RefreshRequestStatus.PENDING,
    ).update(
        status=status,
        outcome=outcome,
        last_error=last_error,
        completed_at=now,
        attempts=F("attempts") + 1,
        blocked_reason="",
    )
    return True
