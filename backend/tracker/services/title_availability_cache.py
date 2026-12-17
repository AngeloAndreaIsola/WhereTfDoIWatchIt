"""Title refresh scheduling. Check timestamps never qualify offer evidence."""

from contextlib import ExitStack, contextmanager
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from availability.domain.enums import ContentType
from availability.freshness import TITLE_AGGREGATORS, title_refresh_interval
from availability.models import Offer, Source
from availability.services.departures import confirmed_expiry, recorded_presence
from availability.services.query import AvailabilityQueryService
from availability.services.source_permissions import title_source_is_authorized
from availability.sources import DEFAULT_SOURCE_SLUG

from tracker.models import Movie, RefreshRequest, TitleAvailabilityCheck, TitleRefreshAttempt

from .source_policy import SOURCE_ROLES, AvailabilityRole

TRACKED_SOURCES = TITLE_AGGREGATORS | {DEFAULT_SOURCE_SLUG}
DEPARTURE_HORIZON = timedelta(days=7)
DEPARTURE_INTERVAL = timedelta(days=1)
ATTEMPT_COOLDOWN = timedelta(minutes=10)
PROVIDER_SOURCES = {slug for slug, role in SOURCE_ROLES.items() if role == AvailabilityRole.COLLECTOR}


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


def title_check_is_due(source, configuration, observed_at, check, departures, now):
    """Use successful checks for the cache and actual attempts for priority caps."""
    if check and check.in_progress:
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
    return set(queryset.filter(
        Q(in_progress=True) | Q(last_attempted_at__gt=timezone.now() - ATTEMPT_COOLDOWN)
    ).values_list("source", flat=True))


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
