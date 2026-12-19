"""Hydrate posters using the existing typed TMDb details and quota gates."""

from datetime import timedelta
from math import ceil
import re

from django.utils import timezone
import requests

from availability.models import TmdbDetailsCache
from availability.persistence.repositories import ProviderContentRepository
from availability.services.candidate_gateway import CandidateDiscoveryBudget, TMDbCandidateGateway
from tracker.models import Movie
from tracker.services.bulk_refresh import release_source_lock, try_source_lock
from tracker.services.rate_limit import RateLimitExceeded, RateLimiter
from tracker.services.tmdb import TMDbClient


POSTER_PATH = re.compile(r"/[a-zA-Z0-9_-]+\.(?:jpg|jpeg|png|webp)")
POSTER_CACHE = "v3-poster"
POSTER_LOCK = "tmdb-poster-enrichment"
POSTER_DAILY_LIMIT = 100
# TMDb identities are positive. Reserve this cache key for provider backoff.
BACKOFF_CACHE_ID = 0


class _PosterBackoff(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after


def _start_backoff(retry_after):
    # Called under the same advisory lock that protects budget reservations.
    TmdbDetailsCache.objects.update_or_create(
        tmdb_id=BACKOFF_CACHE_ID, content_type="movie", locale="en-US",
        endpoint_version=POSTER_CACHE,
        defaults={
            "details": {"backoff": True},
            "is_negative": True,
            "expires_at": timezone.now() + timedelta(seconds=retry_after),
        },
    )
    return retry_after


def _rate_limit_delay(error):
    if error.response is None or error.response.status_code != 429:
        return 0
    seconds = TMDbCandidateGateway._parse_retry_after(error.response.headers.get("Retry-After"))
    return _start_backoff(60 if seconds is None else ceil(min(86400, max(1, seconds))))


class _PosterBudget(CandidateDiscoveryBudget):
    def reserve(self, label=""):
        # The gateway reserves only on cache misses. Read both the shared
        # marker and any still-active per-title backoff from earlier releases.
        now = timezone.now()
        backoff_until = (
            TmdbDetailsCache.objects.filter(
                endpoint_version=POSTER_CACHE, expires_at__gt=now,
                is_negative=True, details__backoff=True,
            ).order_by("-expires_at").values_list("expires_at", flat=True).first()
        )
        if backoff_until:
            raise _PosterBackoff(ceil((backoff_until - now).total_seconds()))
        super().reserve(label)
        try:
            RateLimiter(POSTER_LOCK, daily_limit=POSTER_DAILY_LIMIT).acquire()
        except RateLimitExceeded:
            raise _PosterBackoff(_start_backoff(3600)) from None


class _PosterDetailsGateway(TMDbCandidateGateway):
    max_retries = 0
    stop_on_rate_limit = True


def _lookup(tmdb_id, content_type, year):
    now = timezone.now()
    identity = {
        "tmdb_id": tmdb_id,
        "content_type": content_type,
    }
    poster_cache = TmdbDetailsCache.objects.filter(endpoint_version=POSTER_CACHE, expires_at__gt=now)
    cached = poster_cache.filter(**identity).first()
    if cached and cached.details.get("movie_year") == year and not cached.details.get("backoff"):
        return cached.details.get("poster_path") or None, 0

    gateway = _PosterDetailsGateway(
        client=TMDbClient(timeout=3), budget=_PosterBudget(1), allow_cache_writes=False,
    )
    poster = None
    ttl = timedelta(hours=24)
    try:
        details = gateway.get_details(
            tmdb_id, content_type, authorize_network=TMDbClient.is_configured(),
        )
    except _PosterBackoff as error:
        return None, error.retry_after
    except requests.RequestException as error:
        retry_after = _rate_limit_delay(error)
        if retry_after:
            return None, retry_after
        ttl = timedelta(minutes=15)
    except (KeyError, TypeError, ValueError):
        ttl = timedelta(minutes=15)
    else:
        if (details and details.get("tmdb_id") == tmdb_id
                and details.get("content_type") == content_type
                and (year is None or details.get("year") == year)):
            path = details.get("poster_path")
            if isinstance(path, str) and POSTER_PATH.fullmatch(path):
                poster, ttl = path, timedelta(days=7)
    if TMDbClient.is_configured() or poster:
        TmdbDetailsCache.objects.update_or_create(
            **identity, locale="en-US", endpoint_version=POSTER_CACHE,
            defaults={
                "details": {"poster_path": poster, "movie_year": year},
                "is_negative": not poster,
                "expires_at": timezone.now() + ttl,
            },
        )
    return poster, 0


def hydrate_poster(tmdb_id, content_type, observed):
    """Return poster path, HTTP status and client retry delay in seconds."""
    if not 0 < tmdb_id <= 2_147_483_647:
        return None, 404, 0
    movies = Movie.objects.filter(tmdb_id=tmdb_id, content_type=content_type)
    movie = movies.first()
    if movie and movie.is_quarantined:
        return None, 404, 0
    if movie and movie.poster_path != observed:
        return movie.poster_path or None, 200, 0
    if movie is None and not ProviderContentRepository().has_mapped_unofficial_identity(
        tmdb_id=tmdb_id, content_type=content_type,
    ):
        return None, 404, 0
    if not try_source_lock(POSTER_LOCK):
        return None, 503, 1
    try:
        movie = movies.first()
        if movie and movie.is_quarantined:
            return None, 404, 0
        if movie and movie.poster_path != observed:
            return movie.poster_path or None, 200, 0
        if movie is None and not ProviderContentRepository().has_mapped_unofficial_identity(
            tmdb_id=tmdb_id, content_type=content_type,
        ):
            return None, 404, 0
        # The trusted mapping establishes identity. An untracked title's
        # scraped year is display metadata and may differ from TMDb's year.
        poster, retry_after = _lookup(tmdb_id, content_type, movie.year if movie else None)
        if movie is None and movies.filter(is_quarantined=True).exists():
            return None, 404, 0
        if retry_after:
            return None, 429, retry_after
        if not poster or poster == observed:
            return None, 200, 0
        if movie is None:
            return poster, 200, 0
        current = movies.visible().filter(pk=movie.pk, year=movie.year)
        if not observed:
            current.filter(poster_path="").update(poster_path=poster)
        result = current.values_list("poster_path", flat=True).first()
        if result is None:
            return None, 404, 0
        # A valid alternate can be displayed after an image error. A saved
        # manual or pre-existing path remains the authoritative stored value.
        return (poster if result == observed else result or None), 200, 0
    finally:
        release_source_lock(POSTER_LOCK)


def hydrate_scraper_card_poster(title, year, content_type):
    """Find a safe poster for a scraper-only card without resolving the title.

    The only accepted result is a unique exact title and year match in the
    requested movie/series namespace. This returns a display value only: it
    does not create or update a Movie, mapping, offer, or scraper observation.
    The candidate gateway owns positive and negative search caching.
    """
    if (not isinstance(title, str) or not title.strip() or len(title) > 255
            or type(year) is not int or not 1870 <= year <= 2100
            or content_type not in ("movie", "series")):
        return None, 400, 0

    if not try_source_lock(POSTER_LOCK):
        return None, 503, 1

    try:
        gateway = _PosterDetailsGateway(
            client=TMDbClient(timeout=3), budget=_PosterBudget(1),
            allow_cache_writes=True,
        )
        try:
            results = gateway.search(
                title.strip(), year=year, content_type=content_type,
                authorize_network=TMDbClient.is_configured(),
            )
        except _PosterBackoff as error:
            return None, 429, error.retry_after
        except requests.RequestException as error:
            retry_after = _rate_limit_delay(error)
            return None, 429 if retry_after else 200, retry_after

        if any(isinstance(item, dict) and item.get("search_truncated") for item in results):
            return None, 200, 0
        normalized = TMDbCandidateGateway._normalize_query
        query = normalized(title)
        exact = [
            item for item in results
            if isinstance(item, dict)
            and item.get("content_type") == content_type
            and item.get("year") == year
            and query in {
                normalized(item.get("title") or ""),
                normalized(item.get("original_title") or ""),
            }
        ]
        ids = [item.get("tmdb_id") for item in exact]
        if any(type(tmdb_id) is not int or tmdb_id <= 0 for tmdb_id in ids) or len(set(ids)) != 1:
            return None, 200, 0
        poster = next((
            path for item in exact
            if isinstance(path := item.get("poster_path"), str) and POSTER_PATH.fullmatch(path)
        ), None)
        if not poster or Movie.objects.filter(
            tmdb_id=ids[0], content_type=content_type, is_quarantined=True,
        ).exists():
            return None, 200, 0
        return poster, 200, 0
    finally:
        release_source_lock(POSTER_LOCK)
