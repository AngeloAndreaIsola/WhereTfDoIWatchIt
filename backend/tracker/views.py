"""DRF views for Phase 2: search, ranked availability, watchlist, preferences."""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, time, timedelta, timezone as dt_timezone
from typing import Any

from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.db.models import Count, Exists, F, Max, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce, Lower
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_GET
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from .languages import normalize_language_code
from .models import (
    Availability,
    AvailabilityRefresh,
    AvailabilityRefreshStatus,
    AvailabilityRefreshType,
    AvailabilityResolutionReason,
    ExternalProviderMapping,
    LanguageEntry,
    LanguageInfo,
    Movie,
    MovieIdentityAudit,
    MovieIdentityRevision,
    MovieWatchEvent,
    Preference,
    Provider,
    RefreshPriority,
    RefreshRequest,
    RefreshRequestStatus,
    Region,
    ScrapedContentMapping,
    Subscription,
    UserMovieData,
    WatchlistItem,
    provider_domain_root,
    provider_domain_root_expr,
)
from .serializers import (
    LanguageInfoSerializer,
    MovieDetailSerializer,
    MovieSerializer,
    MovieWatchEventSerializer,
    PreferenceSerializer,
    ProviderSerializer,
    ScrapedContentMappingSerializer,
    SubscriptionSerializer,
    UserMovieDataSerializer,
    WatchlistItemSerializer,
    WatchlistReportRowSerializer,
)
from tracker.scrapers import ContentMatcher, ScrapedItem
from tracker.services.catalogue_coverage import catalogue_coverage
from tracker.services.filtering import apply_composable_filters, parse_actor_filters, requested_languages
from tracker.services.unified_catalogue import (
    identity_key,
    matched_catalogue_items,
    unfiltered_matched_count,
    resolve_catalogue_scope,
    unofficial_catalogue_items,
    watched_identity_keys,
)
from tracker.services.watchability import (
    WatchabilityStatus,
)
from tracker.services.access import SubscriptionAccessMode
from availability.models import Country
from availability.services.legacy_ingest import ingest_scraped_mapping
from availability.services.write_barrier import MaintenanceInProgress, deletion_barrier
from availability.sources import DEFAULT_SOURCE_SLUG
import math


def paginate_list(items: list, page: int, page_size: int, *, page_total=None) -> tuple[list, dict]:
    """Helper to paginate any in-memory list."""
    page = max(1, page)
    page_size = max(1, min(page_size, 100))
    total_count = len(items) if page_total is None else page_total
    total_pages = math.ceil(total_count / page_size) if total_count > 0 else 1
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    page_items = items[start_idx:end_idx] if page_total is None else items

    pagination = {
        "count": total_count,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "has_next": page < total_pages,
        "has_previous": page > 1,
    }
    return page_items, pagination
from .services.bulk_refresh import (
    process_watchlist_refresh,
    stale_catalogue_sources,
    title_level_source_slugs,
)
from .services.entitlement_selections import viewer_id
from .services.display_titles import display_title, title_search, tracked_display_titles
from .services.preferences import build_preference
from .services.availability_reads import (
    get_episode_offer_evidence,
    get_local_offers,
    get_title_offer_evidence,
)
from .services.availability_metrics import (
    WINDOW_DAYS,
    availability_metrics as collect_availability_metrics,
)
from .services.availability_report import (
    active_refresh,
    build_run_summary,
    record_run,
    source_label,
    sync_run_progress,
    title_source_report,
)
from .services import source_policy
from .services.refresh_lifecycle import TERMINAL_STATUSES
from .services.provider_status import (
    CATALOGUE,
    SCRAPER,
    provider_card_status,
    refresh_target,
)
from .services.rate_limit import rate_limiter_for
from .services.refresh_requests import (
    refresh_states_for,
    request_availability_refresh,
    request_catalogue_refresh,
    request_manual_title_refresh,
    request_title_refresh,
    request_watchlist_refresh,
)
from .services.scraper_runner import run_provider_scraper
from .services.search_titles import remember_search_titles, searched_title_metadata, unchecked_availability
from .services.membership import get_or_create_watchlist_membership
from .services.manual_review_policy import ManualReviewBlocked
from .services.legacy_manual_review import stored_review, explicit_lookup, confirm_mapping
from availability.candidate_admin_views import verify_operator_mutation_guard
from .services.scraper_selection import (
    ScraperExecutionIneligible,
    select_provider_scraper,
)
from .services.letterboxd import (
    LetterboxdFetchError,
    LetterboxdInvalidURLError,
    LetterboxdProfileNotFound,
    fetch_profile_rows,
    import_rows,
    normalize_profile_url,
    parse_file_or_zip,
)
from .services.ranking import rank_offers
from .services.preferences import resolve_preferences
from .services.identity_revisions import DISPLAY_TITLE_FIELDS, current_evidence
from .services.enrichment import (
    ProviderIdentityMismatch, StaleTitleIdentity, UnverifiedTitleIdentity,
    apply_publication_metadata, capture_publication_snapshot, lock_publication_row,
    ownership_is_unverifiable, provider_identity_matches, resolve_movie_for_association,
    resolve_or_create_movie, usable_title,
)
from .services.tmdb import TMDbClient, TMDbItem, TMDbMovie
from .services.watchlist_export import (
    FILENAME_BOTH,
    FILENAME_WATCHED,
    FILENAME_WATCHLIST,
    CanonicalImportError,
    combined_export_rows,
    csv_response,
    is_canonical_csv,
    parse_canonical_csv,
    watched_export_rows,
    watchlist_export_rows,
)

logger = logging.getLogger(__name__)


@api_view(["GET"])
def health(request):
    """Liveness + DB connectivity check."""
    try:
        connection.ensure_connection()
        db_ok = True
    except Exception:
        db_ok = False
    return Response({"status": "ok", "db": "ok" if db_ok else "unreachable"})


@api_view(["GET"])
def geo_ip(request):
    """Detect current apparent country from client IP/headers."""
    country = (
        request.META.get("HTTP_CF_IPCOUNTRY") or
        request.META.get("HTTP_X_COUNTRY_CODE") or
        request.META.get("HTTP_CLOUDFRONT_VIEWER_COUNTRY") or
        "US"
    ).strip().upper()
    return Response({"country": country, "ip": request.META.get("REMOTE_ADDR")})


@api_view(["GET"])
def search_person(request):
    """Autocomplete person/actor search via TMDb."""
    query = request.GET.get("q") or request.GET.get("query") or ""
    if not query:
        return Response({"results": []})
    try:
        client = TMDbClient(settings.TMDB_API_KEY)
        results = client.search_person(query)
        return Response({"results": results})
    except Exception as exc:
        logger.exception("Person search failed")
        return Response({"error": str(exc)}, status=502)


@api_view(["GET"])
def genres_list(request):
    """Return TMDb genres list."""
    genres = [
        {"id": 28, "name": "Action"},
        {"id": 12, "name": "Adventure"},
        {"id": 16, "name": "Animation"},
        {"id": 35, "name": "Comedy"},
        {"id": 80, "name": "Crime"},
        {"id": 99, "name": "Documentary"},
        {"id": 18, "name": "Drama"},
        {"id": 10751, "name": "Family"},
        {"id": 14, "name": "Fantasy"},
        {"id": 36, "name": "History"},
        {"id": 27, "name": "Horror"},
        {"id": 10402, "name": "Music"},
        {"id": 9648, "name": "Mystery"},
        {"id": 10749, "name": "Romance"},
        {"id": 878, "name": "Sci-Fi"},
        {"id": 10770, "name": "TV Movie"},
        {"id": 53, "name": "Thriller"},
        {"id": 10752, "name": "War"},
        {"id": 37, "name": "Western"},
    ]
    return Response({"results": genres})


@api_view(["GET"])
def homepage_feed(request):
    """GET /api/homepage/ — returns only watchable titles (🟢 Watchable here & 🟡 Watchable with VPN) with pagination."""
    user = viewer_id(request)
    curr_country = _active_country(request)
    pref = build_preference(user)

    movies = Movie.objects.visible().order_by("-id")
    params = request.GET.copy()
    params["watchable"] = "1"
    evaluated, _ = apply_composable_filters(
        movies,
        params,
        pref,
        current_country=curr_country,
    )

    watchable_items = [
        item for item in evaluated
        if item["watchability"].status in ("watchable_here", "watchable_vpn")
    ]

    results = []
    for item in watchable_items:
        m_data = MovieSerializer(item["movie"], context={"preference": pref}).data
        m_data["watchability"] = item["watchability"].to_dict()
        results.append(m_data)

    page = int(request.GET.get("page", 1)) if str(request.GET.get("page", "")).isdigit() else 1
    page_size = int(request.GET.get("page_size", 24)) if str(request.GET.get("page_size", "")).isdigit() else 24
    paged_results, pagination = paginate_list(results, page, page_size)

    return Response({**pagination, "results": paged_results})


@api_view(["GET"])
def unified_catalog(request):
    """GET /api/catalog/unified/ — Unified catalog endpoint merging official and unofficial sources."""
    user = viewer_id(request)
    curr_country = _active_country(request)
    pref = build_preference(user)

    scope = resolve_catalogue_scope(request.GET)
    allowed_provider_slugs = scope.allowed_provider_slugs
    include_official = scope.include_official
    include_scraper = scope.include_scraper

    unified_items = []
    official_ratings = {}
    seen_identities = set()

    # Watched flag for the official half, read once. Official rows are Movie
    # rows, so this is the same UserMovieData source the mark/unmark endpoints
    # write — never the watchlist.
    watched_filter = (
        request.GET.get("watched") or request.GET.get("watched_status") or ""
    ).lower().strip()
    watched_movie_ids: set[int] = set()
    # The official half needs its own watched-id set only when it is queried;
    # a scraper-only request must not pay for an unused read.
    if include_official and watched_filter in ("watched", "unwatched", "all"):
        watched_movie_ids = set(
            UserMovieData.objects.filter(
                user_id=user, is_watched=True
            ).values_list("movie_id", flat=True)
        )

    page = int(request.GET.get("page", 1)) if str(request.GET.get("page", "")).isdigit() else 1
    page_size = int(request.GET.get("page_size", 24)) if str(request.GET.get("page_size", "")).isdigit() else 24
    movie_count = None
    # 1. Fetch Official Catalog Items
    if include_official:
        movies = Movie.objects.visible().order_by("-id")
        # Without filters every visible Movie survives, in id order. Keep all
        # identities for scraper deduplication, but only evaluate the page.
        if set(request.GET) <= {'page', 'page_size', 'current_country'}:
            identities = list(movies.values_list('pk', 'tmdb_id', 'content_type'))
            window, meta = paginate_list(identities, page, page_size)
            if len(window) == meta['page_size']:
                movie_count = len(identities)
                seen_identities.update(identity_key(tmdb, kind) for _, tmdb, kind in identities)
                movies = movies.filter(pk__in=[pk for pk, _, _ in window])
        evaluated, _ = apply_composable_filters(
            movies,
            request.GET,
            pref,
            current_country=curr_country,
            allowed_provider_slugs=allowed_provider_slugs,
        )

        known_providers = {provider.slug: provider for provider in Provider.objects.all()}
        for item in evaluated:
            m = item["movie"]
            watch_res = item["watchability"]
            seen_identities.add(identity_key(m.tmdb_id, m.content_type))

            # Membership already reflects the watched filter (applied inside
            # apply_composable_filters); this only labels the row for display.
            is_watched = (
                m.id in watched_movie_ids
                if watched_filter in ("watched", "unwatched", "all")
                else None
            )

            best_offer = watch_res.best_offer.to_dict() if watch_res.best_offer else None
            watch_url = best_offer.get("url") if best_offer else None

            # Determine provider details from best offer or watchability
            provider_info = None
            p_obj = None
            discovery_offer = item["discovery_offer"]
            if discovery_offer and discovery_offer.service:
                svc_slug = discovery_offer.service
                p_obj = known_providers.get(svc_slug)
                provider_info = {
                    "slug": svc_slug,
                    "name": p_obj.name if p_obj else svc_slug.capitalize(),
                    "category": p_obj.category if p_obj else "official",
                }

            source_ind = p_obj.source_indicator if p_obj else "Official"

            official_id = f"official_{m.id or m.tmdb_id}"
            # Preserve the typed Movie's rating without another lookup or a
            # new response field. Native observations remain unrated.
            official_ratings[official_id] = m.tmdb_rating
            unified_items.append({
                "id": official_id,
                "tmdb_id": m.tmdb_id,
                "source": "official",
                "source_indicator": source_ind,
                "title": display_title(m, pref),
                "year": m.year,
                "poster_path": m.poster_path,
                "content_type": m.content_type or "movie",
                "provider": provider_info,
                "watchability": watch_res.to_dict(),
                "unofficial_details": None,
                "watch_url": watch_url,
                "is_watched": is_watched,
            })

    # 2. Fetch Unofficial Catalog Items (canonical, via the scraper bridge)
    access_status = (request.GET.get("availability_status") or request.GET.get("status") or "").strip().lower()
    requested_access = request.GET.get("access") or request.GET.get("access_type") or ""
    access_filtered = (
        "included" in {part.strip().lower() for part in requested_access.split(",")}
        or access_status in {"watchable", "watchable_any", "watchable_here", "watchable_vpn", "included", "purchase_only"}
        or any(request.GET.get(key) in ("true", "1") for key in
               ("watchable", "watchable_only", "included", "included_in_my_plan"))
    )
    if include_scraper and not access_filtered:
        scraped_items = unofficial_catalogue_items(
            request.GET,
            allowed_provider_slugs=allowed_provider_slugs,
            exclude_identities=seen_identities,
            preference=pref,
        )
        raw_content_type = (
            request.GET.get("content_type") or request.GET.get("type") or ""
        ).strip().lower()
        if raw_content_type in ("movie", "series", "tv"):
            selected_content_type = (
                "series" if raw_content_type in ("series", "tv") else "movie"
            )
            scraped_items = [
                item
                for item in scraped_items
                if (item.get("content_type") or "movie") == selected_content_type
            ]
        if watched_filter in ("watched", "unwatched", "all"):
            # Identity is (TMDb id, media type), not the id alone: TMDb numbers
            # movies and TV in separate namespaces while Movie.tmdb_id is
            # stores the typed identity, so an id-only match could lend a watched
            # movie's state to an unrelated series (or vice versa). Rows with
            # a missing/invalid media type never resolve and are never
            # claimed watched. One batched read serves the whole page.
            watched_ids = watched_identity_keys(scraped_items, user_id=user)
            keep = []
            for item in scraped_items:
                key = identity_key(item.get("tmdb_id"), item.get("content_type"))
                is_watched = key is not None and key in watched_ids
                if watched_filter != "all" and is_watched != (watched_filter == "watched"):
                    continue
                item["is_watched"] = is_watched
                keep.append(item)
            scraped_items = keep
        if movie_count is None:
            unified_items.extend(scraped_items)

    if movie_count is not None:
        extra = scraped_items if include_scraper and not access_filtered else []
        matched = unfiltered_matched_count({
            identity_key(item.get('tmdb_id'), item.get('content_type')) for item in extra
        })
        results, pagination = paginate_list(
            unified_items, page, page_size, page_total=movie_count + len(extra) + matched,
        )
        return Response({**pagination, 'results': results})

    # 3. Matched official-service titles that have no Movie record
    if include_official:
        unified_items.extend(matched_catalogue_items(
            request.GET,
            allowed_provider_slugs=allowed_provider_slugs,
            exclude_identities={
                identity_key(item.get("tmdb_id"), item.get("content_type"))
                for item in unified_items
            },
        ))

    # Sort combined results if sort_by parameter is provided
    sort_by = (request.GET.get("sort_by") or request.GET.get("sort") or "").lower().strip()
    if sort_by:
        def get_item_year(item):
            return item.get("year")

        def get_item_title(item):
            return (item.get("title") or "").lower()

        if sort_by in ("rating_desc", "rating_high", "rating_asc", "rating_low"):
            descending = sort_by in ("rating_desc", "rating_high")

            def rating_sort_key(indexed_item):
                index, item = indexed_item
                rating = official_ratings.get(item["id"])
                year = get_item_year(item)
                # Null ratings and years trail known values in both directions;
                # zero is a known rating. The original position preserves the
                # deterministic order of equally ranked official and native rows.
                return (
                    rating is None,
                    0 if rating is None else (-rating if descending else rating),
                    year is None,
                    0 if year is None else (-year if descending else year),
                    index,
                )

            unified_items = [
                item for _, item in sorted(enumerate(unified_items), key=rating_sort_key)
            ]
        elif sort_by in ("year_desc", "year_newest"):
            unified_items.sort(key=lambda x: get_item_year(x) or -1, reverse=True)
        elif sort_by in ("year_asc", "year_oldest"):
            unified_items.sort(key=lambda x: get_item_year(x) if get_item_year(x) is not None else 9999)
        elif sort_by in ("title_asc", "title"):
            unified_items.sort(key=get_item_title)
        elif sort_by in ("title_desc", "-title"):
            unified_items.sort(key=get_item_title, reverse=True)

    # Language filters use the same canonical ISO codes as offer ingestion.
    # Unknown or absent language data cannot satisfy an active filter.
    audio_filter = requested_languages(request.GET, "audio_languages")
    subtitle_filter = requested_languages(request.GET, "subtitle_languages")
    if audio_filter is not None or subtitle_filter is not None:
        filtered_items = []
        for item in unified_items:
            if item.get("source") == "official":
                matching_offer = True
            else:
                # Each unofficial result is one canonical ProviderContent
                # entry with its own provider identity. Keep both language
                # checks on that same entry; never union across entries.
                details = item.get("unofficial_details") or {}
                available_audio = {
                    code
                    for value in details.get("audio_languages") or []
                    if (code := normalize_language_code(str(value)))
                }
                available_subtitles = {
                    code
                    for value in details.get("subtitle_languages") or []
                    if (code := normalize_language_code(str(value)))
                }
                matching_offer = bool(
                    (item.get("provider") or {}).get("slug")
                    and item.get("id")
                    and (
                        audio_filter is None
                        or audio_filter.intersection(available_audio)
                    )
                    and (
                        subtitle_filter is None
                        or subtitle_filter.intersection(available_subtitles)
                    )
                )

            if not matching_offer:
                continue
            filtered_items.append(item)
        unified_items = filtered_items

    paged_results, pagination = paginate_list(unified_items, page, page_size)

    return Response({**pagination, "results": paged_results})


@api_view(["GET"])
def catalog_coverage(request):
    """GET /api/catalog/coverage/ — What is known about one service in one country."""
    slug = request.GET.get("provider", "").strip()
    code = request.GET.get("country", "").strip().upper()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", slug):
        return Response({"error": "provider must be one service slug"}, status=400)
    if not re.fullmatch(r"[A-Z]{2}", code):
        return Response({"error": "country must be one two-letter code"}, status=400)
    provider = Provider.objects.filter(slug__iexact=slug).first()
    if provider is None:
        return Response({"error": f"Provider '{slug}' not found"}, status=404)
    country = Country.objects.filter(code=code).first()
    if country is None:
        return Response({"error": f"Country '{code}' not found"}, status=404)
    return Response(catalogue_coverage(provider, country))


@api_view(["GET"])
def search(request):
    """Search TMDb by title (and optional year).

    Optional ``type`` (alias ``content_type``) selects the target:
    ``movie`` (default), ``series``/``tv``, or ``all``. Every result carries
    an explicit ``content_type`` of ``movie`` or ``series``.
    """
    query = request.GET.get("q") or request.GET.get("query") or ""
    year = request.GET.get("year")
    year_int = int(year) if year and year.isdigit() else None
    if not query:
        return Response({"error": "query parameter required"}, status=400)

    raw_type = (request.GET.get("type") or request.GET.get("content_type") or "movie").strip().lower()
    if raw_type not in ("movie", "series", "tv", "all"):
        return Response(
            {"error": "invalid type: expected movie, series, tv or all"},
            status=400,
        )
    search_type = "series" if raw_type == "tv" else raw_type

    try:
        client = TMDbClient(settings.TMDB_API_KEY)
        results = client.search(query, year=year_int, content_type=search_type)
    except Exception as exc:  # network or config error
        logger.exception("TMDb search failed")
        return Response({"error": str(exc)}, status=502)

    # "all" runs two TMDb searches; interleave so neither type is starved
    # by the result cap below.
    if search_type == "all":
        movies = [m for m in results if (m.content_type or "movie") == "movie"]
        series = [m for m in results if (m.content_type or "movie") != "movie"]
        merged = []
        for i in range(max(len(movies), len(series))):
            if i < len(movies):
                merged.append(movies[i])
            if i < len(series):
                merged.append(series[i])
        results = merged

    results = results[:10]
    remember_search_titles(results)
    shown = tracked_display_titles(
        [m.tmdb_id for m in results], build_preference(viewer_id(request)),
    )
    return Response(
        {
            "results": [
                {
                    "tmdb_id": m.tmdb_id,
                    "title": shown.get((m.tmdb_id, m.content_type or "movie"), m.title),
                    "year": m.year,
                    "content_type": m.content_type or "movie",
                }
                for m in results
            ]
        }
    )


@api_view(["GET"])
def movie_availability(request, tmdb_id: int):
    """Return ranked, cached availability for a movie."""
    try:
        movie = Movie.objects.visible().get(tmdb_id=tmdb_id)
    except (Movie.DoesNotExist, Movie.MultipleObjectsReturned):
        return Response({"error": "movie not tracked yet"}, status=404)

    user = viewer_id(request)
    preference = build_preference(user)

    country = _active_country(request).strip().upper()
    evidence = get_title_offer_evidence(movie)
    offers, last_known = evidence.current, evidence.last_known
    from .services.access import build_reach, build_user_access
    from .services.offer_pipeline import OfficialOffersPipeline

    provider_map = {provider.slug: provider for provider in Provider.objects.all()}
    access = build_user_access(user, offers=offers + last_known + evidence.source_reported)
    reach = build_reach(preference, country)
    pipeline = OfficialOffersPipeline(user_id=user)

    def present(rows):
        ranked = pipeline.rank_and_present(
            rows, preference, provider_map, current_country=country,
            access=access, reach=reach, classify_preference=preference, display_service=False,
        )
        for row in ranked:
            row.setdefault("available_from", None)
            row.setdefault("available_until", None)
        return ranked

    user_data = UserMovieData.objects.filter(user_id=user, movie=movie).first()
    watch_events = MovieWatchEvent.objects.filter(user_id=user, movie=movie).order_by("-watched_date", "-created_at")

    return Response(
        {
            "movie": {"tmdb_id": movie.tmdb_id, "title": display_title(movie, preference), "year": movie.year, "poster_path": movie.poster_path},
            "user_data": UserMovieDataSerializer(user_data).data if user_data else None,
            "watch_events": MovieWatchEventSerializer(watch_events, many=True).data,
            "cache": {
                "refreshed": False,
                "reason": "local",
                "offers": len(offers),
            },
            "offers": present(offers),
            "source_reported_offers": [
                {**row, **raw.to_dict()}
                for raw in evidence.source_reported if raw.country == country
                for row in present([raw])
            ],
            "last_known_offers": present(last_known),
        }
    )


@api_view(["POST"])
def refresh_availability(request, tmdb_id: int):
    """Queue an explicit refresh of one typed title in the active country."""
    movie, error = _resolve_movie_typed(tmdb_id, request.query_params.get("content_type"))
    if error is not None:
        return error

    country = _active_country(request).strip().upper()
    rows, recently_attempted, authorized = request_manual_title_refresh(movie, country)
    if not authorized:
        return Response({"error": "No availability source is authorized for this title and country."}, status=409)
    pending = current_evidence(RefreshRequest.objects.filter(
        movie=movie, country=country, status=RefreshRequestStatus.PENDING
    )).exists()
    if not pending and not recently_attempted and not rows:
        return Response({"error": "failed to queue availability refresh"}, status=500)

    return Response(
        {
            "message": "Availability refresh queued" if pending else "This scope is on cooldown or needs reconciliation",
            "tmdb_id": movie.tmdb_id,
            "content_type": movie.content_type,
            "refresh_pending": pending,
            "refresh_status": RefreshRequestStatus.PENDING if pending else None,
            "priority": int(RefreshPriority.EXPLICIT),
            "request_id": rows[0].pk if rows else None,
        },
        status=status.HTTP_202_ACCEPTED if pending else status.HTTP_200_OK,
    )


@api_view(["PUT"])
def subscription_market_selection(request, provider_slug: str, billing_country: str):
    from .services.entitlement_selections import SelectionInput, normalize_market, replace_selection, viewer_id

    country = normalize_market(billing_country)
    provider = get_object_or_404(Provider, slug=provider_slug)
    payload = SelectionInput(data=request.data)
    payload.is_valid(raise_exception=True)
    selection, conflict = replace_selection(provider, country, viewer_id(request), payload.validated_data)
    if conflict:
        return Response({"code": "revision_conflict", "selection": selection}, status=409)
    return Response(selection)


@api_view(["GET"])
def providers_list(request):
    """List canonical providers catalog with subscription state for the viewer.

    Also carries every operational field the square source cards render (last
    run, available items, refresh target, refreshing state) so the page can
    paint N cards from one response — see ``tracker.services.provider_status``
    for the batched computation and the refresh-target rules.
    """
    from tracker.models import EntitlementChannel, EntitlementPlan, ViewerMarketSelection
    from .services.entitlement_selections import normalize_market, selection_catalogue

    user = viewer_id(request)
    country = normalize_market(request.GET["billing_country"]) if "billing_country" in request.GET else None
    visible = Q(is_enabled=True) | Q(external_mappings__integration_name="justwatch")
    if country:
        visible |= (
            Q(slug__in=EntitlementPlan.objects.filter(billing_country=country).values("provider_slug"))
            | Q(slug__in=EntitlementChannel.objects.filter(country=country).values("parent_provider"))
            | Q(slug__in=ViewerMarketSelection.objects.filter(
                user_id=user, billing_country=country,
            ).values("provider_slug"))
        )
    category = request.GET.get("category")
    is_major = request.GET.get("is_major")

    qs = (
        # Every service our sources can actually cover: either already active
        # (``is_enabled``) or discovered in the JustWatch catalogue (has a
        # ``justwatch`` external mapping). Including the discovered-but-disabled
        # ones is what makes the service-access manager *catalogue-driven*: a
        # newly found service is visible and selectable, while still defaulting
        # to inactive until the user declares access to it.
        Provider.objects.filter(visible)
        .distinct()
        .prefetch_related("external_mappings")
        # Batched scraped-item count: the serializer prefers this annotation
        # over its per-object fallback count.
        .annotate(scraped_total=Count("scraped_mappings", distinct=True))
        .order_by("id")
    )
    if category:
        qs = qs.filter(category=category.lower())
    if is_major is not None:
        qs = qs.filter(is_major=is_major.lower() in ("true", "1"))

    providers = list(qs)

    user_access_modes = dict(
        Subscription.objects.filter(user_id=user, provider__isnull=False).values_list("provider_id", "access_mode")
    )
    serializer = ProviderSerializer(
        providers,
        many=True,
        context={
            "user_subscribed_ids": set(user_access_modes),
            "user_access_modes": user_access_modes,
            "provider_status": provider_card_status(providers),
        },
    )
    if country is None:
        return Response(serializer.data)
    catalogue = selection_catalogue(
        providers, country, user,
        {pk for pk, mode in user_access_modes.items() if mode == "included"},
        timezone.now(),
    )
    return Response([dict(row, **options) for row, options in zip(serializer.data, catalogue)])


@api_view(["POST"])
def providers_sync(request):
    """Reconcile the local provider catalogue from JustWatch's provider list.

    Idempotent and additive: creates *disabled* ``Provider`` rows for newly
    discovered services and upserts the per-country ``justwatch`` external
    mappings the refresh service resolves offers through. Never touches
    ``Subscription`` rows. ``country`` (body, repeated or comma-separated)
    limits the markets walked; default is every enabled country.
    """
    from .services.provider_catalogue import run_sync_provider_catalogue

    raw = (request.data or {}).get("country") if isinstance(request.data, dict) else None
    if raw is None:
        countries = None
    elif isinstance(raw, (list, tuple)):
        countries = [str(c) for c in raw]
    else:
        countries = [part for part in str(raw).split(",")]

    report = run_sync_provider_catalogue(countries)
    return Response(report)


@api_view(["GET"])
def provider_packages(request):
    """Inspect the persisted JustWatch package catalogue — resolved or not.

    Requirement 4.4: an unresolved package must be *inspectable* with a
    structured reason, not merely absent from a count. Filters: ``country``
    (comma-separated), ``status`` (``mapped``/``alias``/``addon``/``unresolved``),
    ``reason`` (a ``PackageReasonCode``), and ``resolved=true|false``. Read-only;
    it never triggers a sync and never touches availability.
    """
    from tracker.models import (
        PackageResolutionStatus,
        ProviderCataloguePackage,
    )

    qs = ProviderCataloguePackage.objects.all().order_by("country", "technical_name")
    raw_country = request.GET.get("country")
    if raw_country:
        codes = [c.strip().upper() for c in raw_country.split(",") if c.strip()]
        qs = qs.filter(country__in=codes)
    status = (request.GET.get("status") or "").strip().lower()
    if status:
        qs = qs.filter(resolution_status=status)
    reason = (request.GET.get("reason") or "").strip().lower()
    if reason:
        qs = qs.filter(reason_code=reason)
    resolved = (request.GET.get("resolved") or "").strip().lower()
    if resolved in ("true", "1"):
        qs = qs.exclude(resolution_status=PackageResolutionStatus.UNRESOLVED)
    elif resolved in ("false", "0"):
        qs = qs.filter(resolution_status=PackageResolutionStatus.UNRESOLVED)

    rows = [
        {
            "country": row.country,
            "package_id": row.package_id,
            "technical_name": row.technical_name,
            "clear_name": row.clear_name,
            "short_name": row.short_name,
            "monetization_types": row.monetization_types,
            "resolution_status": row.resolution_status,
            "reason_code": row.reason_code,
            "reason": row.reason,
            "resolved_provider_slug": row.resolved_provider_slug,
            "first_seen": row.first_seen,
            "last_seen": row.last_seen,
        }
        for row in qs[:1000]
    ]
    return Response({"count": len(rows), "results": rows})


@api_view(["POST"])
@transaction.atomic
def provider_toggle(request, slug: str):
    """Own/unown a provider, or set the user's *access mode* for it.

    Two contracts share this endpoint so nothing existing breaks:

    * **Bodyless POST** — legacy flip: subscribed → unsubscribe, else
      subscribe as ``included``. What the source cards have always done.
    * **POST with ``access_mode``** — set-mode (idempotent): ``included``,
      ``addon``, ``free``, ``rent_buy`` record *how* the user holds the
      service, while ``none`` removes it. This is the write path behind the
      service-access manager UI, where "subscribe/unsubscribe" is not a toggle
      but a declared state.

    A mapped-but-disabled provider (discovered by catalogue sync, not yet
    active) is addressable here too: declaring access to it flips it to active,
    because owning a service is exactly the signal that its catalogue should be
    collected. Un-declaring leaves ``is_enabled`` alone — the service stays
    browsable, only the user's claim to it is removed.
    """
    provider = get_object_or_404(
        Provider.objects.filter(
            Q(is_enabled=True) | Q(external_mappings__integration_name="justwatch")
        ).distinct(),
        slug__iexact=slug,
    )
    data = request.data if isinstance(request.data, dict) else {}

    def _activate():
        # Idempotent: only touches the row when it is still inactive.
        if not provider.is_enabled:
            provider.is_enabled = True
            provider.save(update_fields=["is_enabled"])

    from .services.entitlement_selections import revoke_selections, viewer_id

    provider = Provider.objects.select_for_update().get(pk=provider.pk)
    user = viewer_id(request)
    sub = Subscription.objects.filter(user_id=user, provider=provider).first()

    if "access_mode" not in data:
        from tracker.models import ViewerMarketSelection

        held = ViewerMarketSelection.objects.filter(user_id=user, provider_slug=provider.slug, holding="yes")
        if sub or held.exists():
            if sub:
                sub.delete()
            revoke_selections(provider.slug, user)
            return Response({
                "provider": provider.slug,
                "is_subscribed": False,
                "access_mode": SubscriptionAccessMode.NONE,
                "message": f"Unsubscribed from {provider.name}",
            })
        Subscription.objects.create(user_id=user, provider=provider, name=provider.name)
        _activate()
        return Response({
            "provider": provider.slug,
            "is_subscribed": True,
            "access_mode": SubscriptionAccessMode.INCLUDED,
            "message": f"Subscribed to {provider.name}",
        })

    requested = str(data.get("access_mode") or "included").lower().strip()
    valid_modes = {choice for choice, _ in SubscriptionAccessMode.CHOICES}
    if requested not in valid_modes:
        return Response(
            {"error": f"Invalid access_mode '{requested}'."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if requested == SubscriptionAccessMode.NONE:
        if sub:
            sub.delete()
        revoke_selections(provider.slug, user)
        return Response({
            "provider": provider.slug,
            "is_subscribed": False,
            "access_mode": SubscriptionAccessMode.NONE,
            "message": f"Marked {provider.name} as not owned",
        })

    if sub:
        sub.access_mode = requested
        sub.save(update_fields=["access_mode"])
        created = False
    else:
        sub = Subscription.objects.create(
            user_id=user, provider=provider, name=provider.name, access_mode=requested
        )
        created = True

    _activate()
    return Response({
        "provider": provider.slug,
        "is_subscribed": True,
        "access_mode": requested,
        "created": created,
        "message": f"{'Subscribed to' if created else 'Updated'} {provider.name}",
    })


@api_view(["POST"])
def provider_refresh(request, slug: str):
    """POST /api/providers/<slug>/refresh/ — run this one source's collector.

    Source-specific by construction: the target comes from the same registry
    mapping the cards use (``provider_status.refresh_target``) and is never a
    request parameter, so one press can only ever run one collector:

    - catalogue sources enqueue (or join) one ``CatalogueSourceWork`` row;
      the running ``refresh_worker`` drains it through
      ``process_catalogue_refresh(source_slug=...)`` under the per-source
      advisory lock. Enqueue-only by contract (202 ``queued: true``), so the
      HTTP request never contacts a provider;
    - scraper providers run their own scraper synchronously through
      ``run_provider_scraper`` — the same execution path
      ``/api/scrapers/run/`` uses (200 with the scraped count).

    Subscription state is deliberately untouched: refreshing and the
    active/inactive toggle are independent concepts, and a failed refresh
    records its error on the source's ``RefreshRun`` instead of pretending
    it succeeded.
    """
    provider = get_object_or_404(Provider, slug__iexact=slug, is_enabled=True)
    refresh_kind, source_slug = refresh_target(provider)

    if refresh_kind == CATALOGUE:
        try:
            work, = request_catalogue_refresh([source_slug])
        except DatabaseError:
            return Response({'error': 'catalogue admission unconfirmed'}, status=503)
        return Response(
            {
                "provider": provider.slug,
                "kind": CATALOGUE,
                "source": source_slug,
                "queued": True,
                "refreshing": True,
                "work_id": work.id,
                "status": work.status,
            },
            status=status.HTTP_202_ACCEPTED,
        )

    if refresh_kind == SCRAPER:
        try:
            items = run_provider_scraper(provider)
        except ScraperExecutionIneligible as exc:
            return Response(exc.payload(), status=status.HTTP_409_CONFLICT)
        except Exception as exc:  # noqa: BLE001 - surface the collector error to the card
            logger.exception(
                "provider_refresh_scraper_failed provider=%s error=%s",
                provider.slug, exc,
            )
            return Response(
                {
                    "provider": provider.slug,
                    "kind": SCRAPER,
                    "queued": False,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        # run_provider_scraper stamps provider.last_scraped_at on this same
        # instance as part of its persistence pass.
        return Response(
            {
                "provider": provider.slug,
                "kind": SCRAPER,
                "queued": False,
                "count": len(items),
                "last_run": provider.last_scraped_at,
            }
        )

    # A registry entry can disappear between the card read and this request.
    # Ask the shared selector for the same fail-closed contract instead of
    # letting a retired named scraper fall through to GenericURLAdapter.
    try:
        select_provider_scraper(provider)
    except ScraperExecutionIneligible as exc:
        return Response(exc.payload(), status=status.HTTP_409_CONFLICT)
    return Response(
        {
            "code": "refresh_target_unavailable",
            "error": f"No refresh target is registered for '{provider.slug}'.",
            "provider": provider.slug,
            "alternative": None,
        },
        status=status.HTTP_409_CONFLICT,
    )


@api_view(["GET", "POST"])
def subscriptions_list_create(request):
    """List or create the viewer's subscriptions."""
    from .services.entitlement_selections import viewer_id

    user = viewer_id(request)
    if request.method == "GET":
        subs = Subscription.objects.filter(user_id=user).order_by("id")
        return Response(SubscriptionSerializer(subs, many=True, context={"viewer_id": user}).data)

    serializer = SubscriptionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    validated = serializer.validated_data
    resolved_p = validated.get("resolved_provider")
    access_mode = validated.get("access_mode") or "included"

    if resolved_p:
        sub, created = Subscription.objects.get_or_create(
            user_id=user,
            provider=resolved_p,
            defaults={"name": resolved_p.name, "access_mode": access_mode},
        )
        if not created and sub.access_mode != access_mode:
            sub.access_mode = access_mode
            sub.save(update_fields=["access_mode"])
    else:
        name_clean = (validated.get("name") or "").strip()
        sub, created = Subscription.objects.get_or_create(
            user_id=user,
            name=name_clean,
            defaults={"access_mode": access_mode},
        )
        if not created and sub.access_mode != access_mode:
            sub.access_mode = access_mode
            sub.save(update_fields=["access_mode"])

    return Response(
        SubscriptionSerializer(sub, context={"viewer_id": user}).data,
        status=status.HTTP_201_CREATED,
    )


from urllib.parse import urlparse
from django.utils import timezone


def detect_provider_from_url(url: str) -> tuple[Provider, str]:
    """Dynamically get or create a scraper provider from any URL.

    The lookup goes through the provider's *domain root* first, so a URL on a
    site that already has a provider row (e.g. bbc.co.uk/iplayer) reuses it
    instead of minting a second row from the domain's first label — the
    historical source of duplicate provider cards.
    """
    parsed = urlparse(url.strip())
    domain = parsed.netloc.lower() or parsed.path.split("/")[0].lower()
    domain_clean = domain.replace("www.", "")

    if not domain_clean:
        raise ValueError("Invalid URL: domain could not be parsed.")

    # Derive slug and display name
    slug = domain_clean.split(".")[0]
    name = domain_clean.capitalize()

    existing = (
        Provider.objects.annotate(_domain_root=provider_domain_root_expr())
        .filter(_domain_root=provider_domain_root(domain_clean))
        .order_by("id")
        .first()
    )
    if existing is not None:
        if not existing.domain:
            existing.domain = domain_clean
            existing.save()
        provider = existing
    else:
        provider, _ = Provider.objects.get_or_create(
            slug=slug,
            defaults={
                "name": name,
                "category": "scraper",
                "is_major": False,
                "is_enabled": True,
                "icon_name": slug,
                "domain": domain_clean,
            },
        )
        if not provider.domain:
            provider.domain = domain_clean
            provider.save()

    parts = [p for p in parsed.path.split("/") if p]
    query = parts[-1].replace("-", " ").replace("_", " ") if parts else name
    return provider, query


@api_view(["POST"])
def scraper_import_url(request):
    """Import a small provider/source by URL, trigger the scraper, and register source."""
    data = request.data if isinstance(request.data, dict) else {}
    url = (data.get("url") or "").strip()
    if not url:
        return Response({"error": "URL is required"}, status=400)

    try:
        provider, query = detect_provider_from_url(url)
    except Exception as exc:
        return Response({"error": str(exc)}, status=400)

    try:
        scraper = select_provider_scraper(provider).scraper
    except ScraperExecutionIneligible as exc:
        return Response(exc.payload(), status=status.HTTP_409_CONFLICT)

    items = scraper.run(query=query)

    provider.last_scraped_at = timezone.now()
    provider.save()

    # Automatically subscribe/register user to this small provider source
    user = viewer_id(request)
    Subscription.objects.get_or_create(
        user_id=user,
        provider=provider,
        defaults={"name": provider.name},
    )

    matcher = ContentMatcher()
    results = []
    for item in items:
        if not item.source_url:
            item.source_url = url
        movie, score, candidates, is_confirmed = matcher.match_item(item)
        results.append({
            "scraped_item": {
                "title": item.title,
                "year": item.year,
                "content_type": item.content_type,
                "provider_slug": item.provider_slug,
                "source_url": item.source_url,
                "audio_languages": item.audio_languages,
                "subtitle_languages": item.subtitle_languages,
                "quality": item.quality,
            },
            "matched_movie": MovieSerializer(movie).data if movie else None,
            "confidence_score": score,
            "is_confirmed": is_confirmed,
            "candidates": candidates,
        })

    return Response({
        "imported_url": url,
        "provider": ProviderSerializer(provider, context={"viewer_id": user}).data,
        "query": query,
        "count": len(results),
        "results": results,
    }, status=status.HTTP_201_CREATED)


@api_view(["POST"])
def scraper_run(request):
    """Trigger a scraper run for a given scraper provider slug."""
    data = request.data if isinstance(request.data, dict) else {}
    provider_slug = data.get("provider_slug") or data.get("slug") or ""
    query = data.get("query")
    if query is not None and not str(query).strip():
        query = None

    if not provider_slug:
        return Response({"error": "provider_slug is required"}, status=400)

    provider = Provider.objects.filter(slug__iexact=provider_slug).first()
    if not provider:
        return Response({"error": f"Provider '{provider_slug}' not found"}, status=404)

    # Shared with POST /api/providers/<slug>/refresh/: same scraper
    # execution, same persistence, same bridge onto the canonical catalogue.
    try:
        items = run_provider_scraper(provider, query=query)
    except ScraperExecutionIneligible as exc:
        return Response(exc.payload(), status=status.HTTP_409_CONFLICT)

    matcher = ContentMatcher()
    results = []
    # Match first 30 items against TMDb to keep HTTP response fast
    for item in items[:30]:
        movie, score, candidates, is_confirmed = matcher.match_item(item)
        results.append({
            "scraped_item": {
                "title": item.title,
                "year": item.year,
                "content_type": item.content_type,
                "provider_slug": item.provider_slug,
                "source_url": item.source_url,
                "audio_languages": item.audio_languages,
                "subtitle_languages": item.subtitle_languages,
                "quality": item.quality,
            },
            "matched_movie": MovieSerializer(movie).data if movie else None,
            "confidence_score": score,
            "is_confirmed": is_confirmed,
            "candidates": candidates,
        })

    return Response({
        "provider": provider.slug,
        "query": query,
        "count": len(results),
        "results": results,
    })


@api_view(["DELETE"])
def provider_delete(request, slug: str):
    """Delete a custom scraper provider and its scraped mappings."""
    from availability.models import (
        ContentMapping,
        Offer as AvailabilityOffer,
        ProviderContent,
        SyncCursor,
        SyncRun,
    )

    provider = get_object_or_404(Provider, slug__iexact=slug)
    if provider.is_major:
        return Response({"error": "Major canonical providers cannot be deleted."}, status=400)

    # The availability tables PROTECT their provider, so the canonical rows
    # this provider owns are removed first (the legacy mappings cascade away
    # with the provider itself). The exclusive barrier covers the transaction
    # and its nested deletion mirror. Subscription changes take no barrier,
    # so lock the provider before touching any dependent rows, as they do.
    try:
        with deletion_barrier(f"provider deletion for {provider.slug}"):
            with transaction.atomic():
                provider = Provider.objects.select_for_update().filter(pk=provider.pk).first()
                if provider is None:
                    return Response({"error": "Provider not found."}, status=404)
                if provider.is_major:
                    return Response({"error": "Major canonical providers cannot be deleted."}, status=400)
                ContentMapping.objects.filter(provider=provider).delete()
                ProviderContent.objects.filter(provider=provider).delete()
                AvailabilityOffer.objects.filter(provider=provider).delete()
                SyncRun.objects.filter(provider=provider).delete()
                SyncCursor.objects.filter(provider=provider).delete()
                provider.delete()
    except MaintenanceInProgress as exc:
        logger.warning(
            "provider_delete_refused provider=%s reason=%s", provider.slug, exc
        )
        return Response(
            {"error": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE
        )
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET"])
def catalog_list(request):
    """GET /api/catalog/ — List all tracked catalog items with composable filters, watchability & pagination."""
    user = viewer_id(request)
    curr_country = _active_country(request)
    pref = build_preference(user)

    movies = Movie.objects.visible().order_by("-id")
    evaluated, _ = apply_composable_filters(
        movies,
        request.GET,
        pref,
        current_country=curr_country,
    )

    results = []
    for item in evaluated:
        m_data = MovieSerializer(item["movie"], context={"preference": pref}).data
        m_data["watchability"] = item["watchability"].to_dict()
        results.append(m_data)

    page = int(request.GET.get("page", 1)) if str(request.GET.get("page", "")).isdigit() else 1
    page_size = int(request.GET.get("page_size", 24)) if str(request.GET.get("page_size", "")).isdigit() else 24
    paged_results, pagination = paginate_list(results, page, page_size)

    return Response({**pagination, "results": paged_results})


@api_view(["GET"])
def scraper_unresolved(request):
    """List unconfirmed/ambiguous scraped mappings for review."""
    unresolved = ScrapedContentMapping.objects.filter(
        is_confirmed=False
    ).select_related("provider", "movie").order_by("-updated_at")

    # Review is a read-only projection of saved observations. Opening this
    # list must never perform an implicit TMDb search (or change a mapping).
    user = viewer_id(request)
    out = []
    for mapping in unresolved:
        data = ScrapedContentMappingSerializer(mapping, context={"viewer_id": user}).data
        data.update(stored_review(mapping))
        out.append(data)

    return Response(out)


def _manual_review_id(value):
    # Older JSON clients may serialize form input as decimal strings.
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            raise ManualReviewBlocked("invalid_review_identity", 400) from None
    if type(value) is not int or not 0 < value <= 2147483647:
        raise ManualReviewBlocked("invalid_review_identity", 400)
    return value


@api_view(["POST"])
def scraper_candidate_lookup(request):
    """Explicit TMDb-only lookup, disabled without a separate reviewed grant."""
    allowed, error = verify_operator_mutation_guard(request)
    if not allowed:
        return error
    data = request.data if isinstance(request.data, dict) else {}
    try:
        mapping_id = _manual_review_id(data.get("mapping_id"))
        tmdb_id = _manual_review_id(data["tmdb_id"]) if data.get("tmdb_id") is not None else None
        mapping = get_object_or_404(ScrapedContentMapping, pk=mapping_id)
        return Response(explicit_lookup(mapping, tmdb_id=tmdb_id))
    except ManualReviewBlocked as exc:
        return Response(exc.payload(), status=exc.status)


@api_view(["POST"])
def scraper_confirm_match(request):
    """Explicit stored-evidence identity review; no collection or availability."""
    allowed, error = verify_operator_mutation_guard(request)
    if not allowed:
        return error
    data = request.data if isinstance(request.data, dict) else {}
    try:
        mapping_id, tmdb_id = _manual_review_id(data.get("mapping_id")), _manual_review_id(data.get("tmdb_id"))
    except ManualReviewBlocked as exc:
        return Response(exc.payload(), status=exc.status)
    content_type = data.get("content_type")
    if content_type is not None and (not isinstance(content_type, str) or content_type not in {"movie", "series"}):
        return Response({"error": "content_type must be 'movie' or 'series'"}, status=400)
    mapping = get_object_or_404(ScrapedContentMapping, pk=mapping_id)
    if content_type and content_type != mapping.scraped_content_type:
        return Response({"code": "manual_review_content_type_conflict"}, status=409)
    try:
        mapping = confirm_mapping(mapping_id, tmdb_id, content_type,
                                  expected_updated_at=data.get("expected_updated_at"))
    except MaintenanceInProgress:
        return Response({"error": "Review temporarily unavailable. Please try again."}, status=503)
    except ManualReviewBlocked as exc:
        return Response(exc.payload(), status=exc.status)
    return Response(ScrapedContentMappingSerializer(
        mapping, context={"viewer_id": viewer_id(request)},
    ).data)


@api_view(["DELETE"])
@transaction.atomic
def subscription_detail(request, pk: int):
    from .services.entitlement_selections import revoke_selections, viewer_id

    user = viewer_id(request)
    sub = get_object_or_404(Subscription, pk=pk, user_id=user)
    if sub.provider_id:
        provider = Provider.objects.select_for_update().get(pk=sub.provider_id)
        revoke_selections(provider.slug, user)
    sub.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET", "PUT"])
def preferences(request):
    """Read or update the viewer's preferences.

    In v0 the source of truth is server-side (settings.DEFAULT_PREFERENCE).
    On GET, if no Preference row exists, returns the hardcoded defaults
    via resolve_preferences() instead of creating an empty row.
    """
    from .services.preferences import resolve_preferences
    user = viewer_id(request)
    if request.method == "GET":
        pref_dict = resolve_preferences(user_id=user)
        return Response(pref_dict)
    # PUT — update an existing or new preference row
    pref_dict = resolve_preferences(user_id=user)
    preference, _ = Preference.objects.get_or_create(
        user_id=user,
        defaults=pref_dict,
    )
    if pref_dict["audio_languages"] != list(preference.audio_languages) or \
       pref_dict["subtitle_languages"] != list(preference.subtitle_languages) or \
        pref_dict["candidate_countries"] != list(preference.candidate_countries) or \
        pref_dict["current_country"] != preference.current_country:
        # No existing row (we used defaults) — sync DB to defaults
        preference.audio_languages = pref_dict["audio_languages"]
        preference.subtitle_languages = pref_dict["subtitle_languages"]
        preference.candidate_countries = pref_dict["candidate_countries"]
        preference.current_country = pref_dict["current_country"]
        preference.save()
    serializer = PreferenceSerializer(preference, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(["GET", "POST"])
@parser_classes([MultiPartParser])
def watchlist(request):
    """List or import watchlist items."""
    user = viewer_id(request)
    if request.method == "GET":
        try:
            items = (
                WatchlistItem.objects.select_related("movie")
                .filter(user_id=user, movie__is_quarantined=False)
                .order_by("-added_at")
            )
            return Response(WatchlistItemSerializer(
                items, many=True, context={"preference": build_preference(user)},
            ).data)
        except Exception as exc:
            logger.exception("Failed to fetch watchlist")
            return Response([], status=status.HTTP_200_OK)

    upload = request.FILES.get("file")
    if upload is None:
        return Response({"error": "file field required"}, status=400)
    file_bytes = upload.read()
    filename = upload.name or ""
    if is_canonical_csv(file_bytes):
        try:
            rows = parse_canonical_csv(file_bytes)
        except CanonicalImportError as exc:
            return Response({"error": str(exc)}, status=400)
    else:
        rows = parse_file_or_zip(file_bytes, filename=filename)
    result = import_rows(rows, user_id=user)
    return Response(
        {
            "resolved": WatchlistItemSerializer(result.resolved, many=True).data,
            "ambiguous": result.ambiguous,
            "skipped": result.skipped,
            "watched_count": result.watched_count,
            "ratings_count": result.ratings_count,
            "reviews_count": result.reviews_count,
            "diary_events_count": result.diary_events_count,
        }
    )


@require_GET
def export_watchlist(request):
    """Download the watchlist as a canonical WhereTfDoIWatchIt CSV backup."""
    return csv_response(FILENAME_WATCHLIST, watchlist_export_rows(user_id=viewer_id(request)))


@require_GET
def export_watched(request):
    """Download explicitly watched movies as a canonical CSV backup."""
    return csv_response(FILENAME_WATCHED, watched_export_rows(user_id=viewer_id(request)))


@require_GET
def export_combined(request):
    """Download watchlist and watched movies in one canonical CSV backup."""
    return csv_response(FILENAME_BOTH, combined_export_rows(user_id=viewer_id(request)))


@api_view(["POST"])
def watchlist_resolve(request):
    """Resolve selected movies into Movie and WatchlistItem database records.

    Membership is idempotent per (user, movie) (#106): a selection that already
    has a watchlist row (any source) reuses it and preserves its provenance.
    Return 201 when at least one membership is created, or 200 otherwise.
    """
    selections = request.data.get("selections") if isinstance(request.data, dict) else None
    if not selections or not isinstance(selections, list):
        return Response(
            {"error": "selections parameter is required and must not be empty"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Validate each item has a valid integer tmdb_id
    for item in selections:
        if not isinstance(item, dict) or "tmdb_id" not in item:
            return Response(
                {"error": "selections parameter is required and must not be empty"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        tmdb_id = item.get("tmdb_id")
        if tmdb_id is None or isinstance(tmdb_id, bool) or not isinstance(tmdb_id, int):
            return Response(
                {"error": "selections parameter is required and must not be empty"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (item.get("content_type") or "movie") not in {"movie", "series"}:
            return Response({"error": "content_type must be movie or series"}, status=400)

    # Deduplicate selections by TMDb namespace while maintaining order
    unique_selections = []
    seen_ids = set()
    for item in selections:
        identity = (item["tmdb_id"], item.get("content_type") or "movie")
        if identity not in seen_ids:
            seen_ids.add(identity)
            unique_selections.append(item)

    user = viewer_id(request)
    watchlist_items = []
    created_count = 0
    for sel in unique_selections:
        movie, created = Movie.objects.get_or_create(
            tmdb_id=sel["tmdb_id"],
            content_type=sel.get("content_type") or "movie",
            defaults={
                "title": sel.get("original_title") or "",
                "year": sel.get("year"),
                "poster_path": sel.get("poster_path") or "",
            },
        )
        if movie.is_quarantined:
            continue
        if not created and sel.get("poster_path") and not movie.poster_path:
            movie.poster_path = sel.get("poster_path")
            movie.save()
        # Reuse the user's existing membership regardless of source (#106):
        # resolving an ambiguous import for a manually-added title must not
        # create a second row. Provenance of the first entry is preserved.
        item, item_created = get_or_create_watchlist_membership(
            movie, user_id=user, source="letterboxd_resolved"
        )
        if item_created:
            created_count += 1
        # Event-driven refresh: resolved selections become eligible for
        # canonical availability refresh (idempotent, local-only).
        request_availability_refresh(movie, priority=RefreshPriority.WATCHLIST, country=_active_country(request))
        watchlist_items.append(item)

    return Response(
        {
            "resolved_count": len(watchlist_items),
            # Idempotency contract (#106): resolved_count counts selections
            # mapped to a membership; created_count counts only memberships
            # actually created. Re-resolving an already-listed title returns
            # the existing row (created_count=0), never a duplicate.
            "created_count": created_count,
            "items": WatchlistItemSerializer(watchlist_items, many=True).data,
        },
        status=status.HTTP_201_CREATED if created_count else status.HTTP_200_OK,
    )


@api_view(["GET"])
def watchlist_report(request):
    """Return an aggregated report for the viewer’s watchlist."""
    user = viewer_id(request)
    curr_country = _active_country(request)
    preference = build_preference(user)

    items = (
        WatchlistItem.objects.select_related("movie")
        .filter(user_id=user, movie__is_quarantined=False)
        .order_by("-added_at")
    )
    watchlist_movies = [item.movie for item in items]

    # What the refresh queue knows about each title (pending/checked/failed/
    # never_checked): threaded into the watchability evaluation so a title
    # with no offers reads 🔵 Checking… while its refresh is queued, ⚫ Not
    # available once checked, and ⚪ Unknown only when never fetched.
    refresh_states = refresh_states_for({m.id for m in watchlist_movies})

    # Apply composable filters to the watchlist movies
    evaluated_filtered, _ = apply_composable_filters(
        watchlist_movies,
        request.GET,
        preference,
        current_country=curr_country,
        refresh_states=refresh_states,
    )

    report = []
    country_movie_sets: dict[str, set[int]] = {}
    service_movie_sets: dict[str, set[int]] = {}
    available_movies_count = 0
    needs_recheck_movies_count = 0
    user_data_by_movie = {
        row.movie_id: row
        for row in UserMovieData.objects.filter(
            user_id=user,
            movie_id__in=[item["movie"].id for item in evaluated_filtered],
        )
    }

    for eval_item in evaluated_filtered:
        movie = eval_item["movie"]
        watch_res = eval_item["watchability"]

        # Check if movie is marked as watched for watchlist status
        user_data = user_data_by_movie.get(movie.id)
        is_watched = bool(user_data and user_data.is_watched)

        # ``apply_composable_filters`` already performed one bulk canonical
        # read for this report.  Reusing that same list keeps report summaries
        # in lockstep with the badge and avoids a second N+1 reconciliation.
        raw_offers = eval_item["offers"]
        ranked = rank_offers(raw_offers, preference, current_country=curr_country)

        countries = sorted(list({r.country.upper() for r in ranked if r.country}))
        best = watch_res.best_offer
        best_country = best.country.upper() if best else None
        best_service = best.service if best else None

        if countries or watch_res.status in ("watchable_here", "watchable_vpn"):
            available_movies_count += 1
        elif watch_res.status == WatchabilityStatus.NEEDS_RECHECK:
            needs_recheck_movies_count += 1

        for c in countries:
            country_movie_sets.setdefault(c, set()).add(movie.id)

        movie_services = {r.service for r in ranked if r.service}
        for s in movie_services:
            service_movie_sets.setdefault(s, set()).add(movie.id)

        report.append(
            {
                "movie": MovieSerializer(movie, context={"preference": preference}).data,
                "available_countries": countries,
                "best_country": best_country,
                "best_service": best_service,
                "watchability": watch_res.to_dict(),
                "is_watched": is_watched,
                "user_data": UserMovieDataSerializer(user_data).data if user_data else None,
            }
        )

    total_movies = len(report)
    unavailable_movies_count = (
        total_movies - available_movies_count - needs_recheck_movies_count
    )

    country_list = [
        {"country": c, "count": len(m_set)}
        for c, m_set in country_movie_sets.items()
    ]
    country_list.sort(key=lambda x: (-x["count"], x["country"]))

    service_list = [
        {"service": s, "count": len(m_set)}
        for s, m_set in service_movie_sets.items()
    ]
    service_list.sort(key=lambda x: (-x["count"], x["service"]))

    summary = {
        "total_movies": total_movies,
        "available_movies": available_movies_count,
        "unavailable_movies": unavailable_movies_count,
        # Only stale/unverified evidence: neither available nor unavailable.
        "needs_recheck_movies": needs_recheck_movies_count,
        "countries": country_list,
        "services": service_list,
    }

    page = int(request.GET.get("page", 1)) if str(request.GET.get("page", "")).isdigit() else 1
    page_size = int(request.GET.get("page_size", 24)) if str(request.GET.get("page_size", "")).isdigit() else 24
    paged_report, pagination = paginate_list(report, page, page_size)

    return Response(
        {
            "report": paged_report,
            "pagination": pagination,
            "summary": summary,
        }
    )


@api_view(["GET"])
def watched_report(request):
    """GET /api/watched/report/ — the Watchlist report scoped to watched titles.

    Same evaluation, filters (including actor multi-AND and duration min/max)
    and pagination as /api/watchlist/report/; the only difference is the source
    of titles: ``UserMovieData.is_watched`` rows (the same watch state the
    mark/unmark endpoints write), so there is no second watched-list model.
    Ordered most-recently-watched first, undated rows last.
    """
    user = viewer_id(request)
    curr_country = _active_country(request)
    preference = build_preference(user)
    def positive_int(name, default, maximum=None):
        raw = request.GET.get(name, str(default))
        try:
            value = max(1, int(raw)) if raw.isdecimal() else default
        except (ValueError, TypeError):
            value = default
        return min(value, maximum) if maximum else value

    page = positive_int("page", 1)
    page_size = positive_int("page_size", 24, 100)
    events = (
        MovieWatchEvent.objects.filter(user_id=user, movie_id=OuterRef("movie_id"))
        .order_by().values("movie_id")
        .annotate(watch_count=Count("pk"), last_watched_at=Max("watched_date"))
    )
    watched_qs = UserMovieData.objects.filter(
        user_id=user, is_watched=True, movie__is_quarantined=False
    ).select_related("movie")
    if (request.GET.get("watched") or request.GET.get("watched_status") or "").strip().lower() == "unwatched":
        watched_qs = watched_qs.none()
    watched_qs = watched_qs.annotate(
        watch_count=Coalesce(Subquery(events.values("watch_count")), 1),
        last_watched_at=Coalesce(Subquery(events.values("last_watched_at")), F("watched_date")),
    )

    # Apply the common predicates before counting/slicing. The report only
    # hydrates and evaluates the requested page for ordinary browsing.
    search = (request.GET.get("q") or request.GET.get("query") or "").strip()
    if search:
        watched_qs = watched_qs.filter(title_search(search, "movie__") | Q(movie__overview__icontains=search))
    content_type = (request.GET.get("content_type") or request.GET.get("type") or "").lower()
    if content_type in ("movie", "series", "tv"):
        watched_qs = watched_qs.filter(movie__content_type="series" if content_type == "tv" else content_type)
    year_exact = request.GET.get("year")
    if year_exact and year_exact.isdigit():
        watched_qs = watched_qs.filter(movie__year=int(year_exact))
    else:
        year_min = request.GET.get("year_min") or request.GET.get("year_start")
        year_max = request.GET.get("year_max") or request.GET.get("year_end")
        if year_min and year_min.isdigit(): watched_qs = watched_qs.filter(movie__year__gte=int(year_min))
        if year_max and year_max.isdigit(): watched_qs = watched_qs.filter(movie__year__lte=int(year_max))
    score = request.GET.get("score_min") or request.GET.get("min_score") or request.GET.get("rating_min")
    if score:
        try: watched_qs = watched_qs.filter(movie__tmdb_rating__gte=float(score))
        except (ValueError, TypeError): pass
    dur_min, dur_max = request.GET.get("duration_min"), request.GET.get("duration_max")
    try: dur_min = int(dur_min) if dur_min not in (None, "") and int(dur_min) >= 0 else None
    except (ValueError, TypeError): dur_min = None
    try: dur_max = int(dur_max) if dur_max not in (None, "") and int(dur_max) >= 0 else None
    except (ValueError, TypeError): dur_max = None
    if dur_min is not None and dur_max is not None and dur_min > dur_max:
        # Preserve the shared filter contract: an invalid interval is ignored.
        dur_min = dur_max = None
    if dur_min is not None or dur_max is not None:
        watched_qs = watched_qs.filter(movie__content_type="movie", movie__runtime_minutes__gt=0)
        if dur_min is not None: watched_qs = watched_qs.filter(movie__runtime_minutes__gte=dur_min)
        if dur_max is not None: watched_qs = watched_qs.filter(movie__runtime_minutes__lte=dur_max)

    actor_ids, actor_names = parse_actor_filters(request.GET)
    # PostgreSQL JSONB containment keeps repeated numeric actor selections
    # entirely in SQL, with AND semantics and no duplicate candidate rows.
    for actor_id in set(actor_ids):
        watched_qs = watched_qs.filter(movie__cast__contains=[{"id": actor_id}])

    availability_dependent = any(request.GET.get(key) for key in (
        "country", "availability_status", "status", "watchable", "watchable_only",
        "providers", "provider", "service", "quality", "access", "access_type",
        "included", "included_in_my_plan", "audio_languages", "subtitle_languages",
    ))
    # Remaining metadata filters (actor names/genre) and availability filters
    # need Python evaluation. Bound this exceptional path explicitly; never
    # silently paginate before filtering or return a misleading total.
    requires_candidate_scan = availability_dependent or bool(actor_names) or bool(request.GET.get("genre") or request.GET.get("genre_id"))
    candidate_limit = 5000
    total_candidates = watched_qs.count()
    if requires_candidate_scan and total_candidates > candidate_limit:
        return Response({"error": "This filter combination matches too many watched titles; narrow the filters and try again."}, status=400)

    sort = (request.GET.get("sort_by") or request.GET.get("sort") or "").lower().strip()
    title_tiebreakers = (Lower("movie__title"), "movie__title", "movie__tmdb_id")
    if sort in ("watched_rating_desc", "personal_rating_desc", "rating"):
        ordering = (F("rating").desc(nulls_last=True), *title_tiebreakers)
    elif sort in ("rating_desc", "rating_high"):
        ordering = (F("movie__tmdb_rating").desc(nulls_last=True), *title_tiebreakers)
    elif sort in ("year_desc", "year_newest"):
        ordering = (F("movie__year").desc(nulls_last=True), *title_tiebreakers)
    elif sort in ("year_asc", "year_oldest"):
        ordering = (F("movie__year").asc(nulls_last=True), *title_tiebreakers)
    elif sort in ("title_desc", "-title"):
        ordering = (Lower("movie__title").desc(), "movie__title", "movie__tmdb_id")
    elif sort in ("title_asc", "title"):
        ordering = (Lower("movie__title").asc(), "movie__title", "movie__tmdb_id")
    else:
        # Empty/default and legacy last-watched keys share the event-based order.
        ordering = (F("last_watched_at").desc(nulls_last=True), *title_tiebreakers)
    watched_qs = watched_qs.order_by(*ordering)

    # Sorting is owned by the queryset/candidate stage, so the shared filter
    # evaluator must not re-sort an already paginated ordinary page.
    filter_params = request.GET.copy()
    filter_params.pop("sort_by", None)
    filter_params.pop("sort", None)

    if requires_candidate_scan:
        watched = list(watched_qs)
        watched_movies = [row.movie for row in watched]
        filtered, _ = apply_composable_filters(
            watched_movies, filter_params, preference, current_country=curr_country,
            refresh_states=refresh_states_for({m.id for m in watched_movies}),
        )
        allowed = {entry["movie"].id for entry in filtered}
        filtered_rows = [row for row in watched if row.movie_id in allowed]
        # SQL ordering on the unfiltered candidates is not sufficient here:
        # filters can remove arbitrary rows, so apply the same global key to
        # the complete (bounded) matching set before page slicing.
        def sort_candidate_rows(rows, value_for, *, descending=False):
            rows.sort(key=lambda row: (row.movie.title.lower(), row.movie.title, row.movie.tmdb_id))
            dated = [row for row in rows if value_for(row) is not None]
            undated = [row for row in rows if value_for(row) is None]
            dated.sort(key=value_for, reverse=descending)
            return dated + undated

        if sort in ("watched_rating_desc", "personal_rating_desc", "rating"):
            filtered_rows = sort_candidate_rows(filtered_rows, lambda row: row.rating, descending=True)
        elif sort in ("rating_desc", "rating_high"):
            filtered_rows = sort_candidate_rows(filtered_rows, lambda row: row.movie.tmdb_rating, descending=True)
        elif sort in ("year_desc", "year_newest"):
            filtered_rows = sort_candidate_rows(filtered_rows, lambda row: row.movie.year, descending=True)
        elif sort in ("year_asc", "year_oldest"):
            filtered_rows = sort_candidate_rows(filtered_rows, lambda row: row.movie.year)
        elif sort in ("title_desc", "-title"):
            filtered_rows = sort_candidate_rows(filtered_rows, lambda row: row.movie.title.lower(), descending=True)
        elif sort in ("title_asc", "title"):
            filtered_rows = sort_candidate_rows(filtered_rows, lambda row: row.movie.title.lower())
        else:
            filtered_rows = sort_candidate_rows(filtered_rows, lambda row: row.last_watched_at, descending=True)
        total_movies = len(filtered_rows)
        start = (page - 1) * page_size
        watched = filtered_rows[start:start + page_size]
        watched_movies = [row.movie for row in watched]
        evaluated_filtered = [entry for entry in filtered if entry["movie"].id in {m.id for m in watched_movies}]
    else:
        total_movies = total_candidates
        start = (page - 1) * page_size
        watched = list(watched_qs[start:start + page_size])
        watched_movies = [row.movie for row in watched]

    watched_by_id = {row.movie_id: row for row in watched}
    watch_counts = {row.movie_id: row.watch_count for row in watched}
    refresh_states = refresh_states_for({m.id for m in watched_movies})

    # Apply composable filters (actor multi-AND, duration min/max, content
    # type, year, genre, score, country, provider, watchable, status, quality,
    # watched) to the watched titles.
    if not requires_candidate_scan:
        evaluated_filtered, _ = apply_composable_filters(
            watched_movies,
            filter_params,
            preference,
            current_country=curr_country,
            refresh_states=refresh_states,
        )

    report = []
    country_movie_sets: dict[str, set[int]] = {}
    service_movie_sets: dict[str, set[int]] = {}
    available_movies_count = 0
    needs_recheck_movies_count = 0

    for eval_item in evaluated_filtered:
        movie = eval_item["movie"]
        watch_res = eval_item["watchability"]

        raw_offers = eval_item["offers"]
        ranked = rank_offers(raw_offers, preference, current_country=curr_country)

        countries = sorted(list({r.country.upper() for r in ranked if r.country}))
        best = watch_res.best_offer
        best_country = best.country.upper() if best else None
        best_service = best.service if best else None

        if countries or watch_res.status in ("watchable_here", "watchable_vpn"):
            available_movies_count += 1
        elif watch_res.status == WatchabilityStatus.NEEDS_RECHECK:
            needs_recheck_movies_count += 1

        for c in countries:
            country_movie_sets.setdefault(c, set()).add(movie.id)

        movie_services = {r.service for r in ranked if r.service}
        for s in movie_services:
            service_movie_sets.setdefault(s, set()).add(movie.id)

        report.append(
            {
                "movie": MovieSerializer(movie, context={"preference": preference}).data,
                "available_countries": countries,
                "best_country": best_country,
                "best_service": best_service,
                "watchability": watch_res.to_dict(),
                "is_watched": True,
                "user_data": {
                    "is_watched": True,
                    "rating": watched_by_id[movie.id].rating,
                    "review": watched_by_id[movie.id].review,
                    "watched_date": (
                        watched_by_id[movie.id].watched_date.isoformat()
                        if watched_by_id[movie.id].watched_date else None
                    ),
                },
                "watch_count": watch_counts.get(movie.id, 1),
                "last_watched_at": (
                    watched_by_id[movie.id].last_watched_at.isoformat()
                    if watched_by_id[movie.id].last_watched_at else None
                ),
            }
        )

    # The legacy watched page sorted by the user's own rating. Keep that
    # ordering distinct from TMDb title-score sorting on the shared FilterBar.
    unavailable_movies_count = (
        len(report) - available_movies_count - needs_recheck_movies_count
    )

    country_list = [
        {"country": c, "count": len(m_set)}
        for c, m_set in country_movie_sets.items()
    ]
    country_list.sort(key=lambda x: (-x["count"], x["country"]))

    service_list = [
        {"service": s, "count": len(m_set)}
        for s, m_set in service_movie_sets.items()
    ]
    service_list.sort(key=lambda x: (-x["count"], x["service"]))

    summary = {
        "total_movies": total_movies,
        "available_movies": available_movies_count,
        "unavailable_movies": unavailable_movies_count,
        "needs_recheck_movies": needs_recheck_movies_count,
        "countries": country_list,
        "services": service_list,
    }

    total_pages = max(1, (total_movies + page_size - 1) // page_size)
    pagination = {
        "count": total_movies, "page": page, "page_size": page_size,
        "total_pages": total_pages, "has_next": page < total_pages,
        "has_previous": page > 1,
    }

    return Response(
        {
            "report": report,
            "pagination": pagination,
            "summary": summary,
        }
    )


def _canonical_provider(provider: str) -> str:
    """Resolve a provider string to the slug Regions are keyed by.

    Offer cards show display names ("Prime Video"), and the manual-entry modal
    sends that display name back, while the cache writes Regions keyed by
    service id ("prime"). Resolve through the Provider table so a manual
    language entry lands on the same row the offers pipeline reads; unknown
    strings pass through unchanged so the endpoint keeps working for
    providers with no Provider row.
    """
    prov = Provider.objects.filter(slug__iexact=provider).first()
    if prov is None:
        prov = Provider.objects.filter(name__iexact=provider).first()
    return prov.slug if prov else provider


@api_view(["GET", "PUT"])
def movie_language_info(request, tmdb_id: int):
    """Read or update LanguageInfo for a movie/region pair (show-level)."""
    try:
        movie = Movie.objects.visible().get(tmdb_id=tmdb_id)
    except (Movie.DoesNotExist, Movie.MultipleObjectsReturned):
        return Response({"error": "movie not tracked yet"}, status=404)

    if request.method == "GET":
        provider = request.GET.get("provider") or ""
        country = request.GET.get("country") or ""
        if not provider.strip() or not country.strip():
            return Response(
                {"error": "provider and country parameters required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        provider_clean = provider.strip()
        country_clean = country.strip().upper()

        info = (
            LanguageInfo.objects.filter(
                movie=movie,
                region__provider__iexact=_canonical_provider(provider_clean),
                region__country__iexact=country_clean,
                season__isnull=True,
            )
            .prefetch_related("entries")
            .first()
        )

        audio = []
        subs = []
        if info:
            for entry in info.entries.all():
                norm = normalize_language_code(entry.language_code) or entry.language_code.upper()
                if entry.kind == "audio" and norm not in audio:
                    audio.append(norm)
                elif entry.kind == "subtitle" and norm not in subs:
                    subs.append(norm)

        return Response(
            {
                "movie_tmdb_id": tmdb_id,
                "provider": provider_clean,
                "country": country_clean,
                "audio_languages": audio,
                "subtitle_languages": subs,
            }
        )

    # PUT request
    serializer = LanguageInfoSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    validated = serializer.validated_data

    provider = validated["provider"]
    country = validated["country"]
    audio_languages = validated["audio_languages"]
    subtitle_languages = validated["subtitle_languages"]

    with transaction.atomic():
        region, _ = Region.objects.get_or_create(
            provider=_canonical_provider(provider),
            country=country,
        )
        info, _ = LanguageInfo.objects.get_or_create(
            movie=movie,
            region=region,
            season=None,
        )
        info.entries.all().delete()
        for code in audio_languages:
            LanguageEntry.objects.create(
                language_info=info,
                kind="audio",
                language_code=code,
            )
        for code in subtitle_languages:
            LanguageEntry.objects.create(
                language_info=info,
                kind="subtitle",
                language_code=code,
            )

    return Response(
        {
            "movie_tmdb_id": tmdb_id,
            "provider": provider,
            "country": country,
            "audio_languages": audio_languages,
            "subtitle_languages": subtitle_languages,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
def watchlist_refresh(request):
    """Trigger budgeted availability refresh of the viewer's watchlist."""
    data = request.data if isinstance(request.data, dict) else {}
    budget_raw = data.get("budget", 10)

    if isinstance(budget_raw, bool) or not isinstance(budget_raw, int):
        return Response(
            {"error": "budget must be a positive integer"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if budget_raw <= 0:
        return Response(
            {"error": "budget must be greater than 0"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if budget_raw > 90:
        return Response(
            {"error": "budget cannot exceed 90"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    summary = process_watchlist_refresh(budget=budget_raw, user_id=viewer_id(request))

    if summary.get("rate_limited"):
        return Response(summary, status=status.HTTP_429_TOO_MANY_REQUESTS)

    return Response(summary, status=status.HTTP_200_OK)


@api_view(["POST"])
def watchlist_refresh_explicit(request):
    """POST /api/watchlist/refresh-explicit/ — queue a bulk explicit refresh.

    Backend for the watchlist page's "Refresh all availability" action. The
    single-title refresh endpoint does one title; this one enqueues every
    watchlisted title at ``RefreshPriority.EXPLICIT`` in one local pass and
    answers immediately — enqueue-only by contract, so the HTTP request
    never contacts a provider and never spends API budget. The existing
    ``refresh_worker`` drains the queue under the shared rate limit and
    daily budget; the frontend polls ``refresh-status`` for progress.

    The run owns a ``batch`` uuid stamped onto every request it touches, so
    the progress endpoint counts *this run's* backlog — repeated clicks and
    rows opened earlier by other events collapse into the same batch.

    Catalogue-capable sources (the scheduled whole-catalogue syncers) are
    not per-title work: each one that reads stale gets a
    ``CatalogueSourceWork`` row too and the worker syncs
    those whole catalogues after the title queue — so "Refresh all" genuinely
    covers every source, not only the default title-targeted one.
    ``catalogue_queued`` reports which.

    ``now`` is the server epoch captured *before* the enqueue pass, so every
    completion this run produces (including ones racing the response) counts
    toward the status endpoint's progress, while earlier refreshes never do.
    """
    started_at = timezone.now()
    user = viewer_id(request)
    result = request_watchlist_refresh(user_id=user, country=_active_country(request))

    if result["total_watchlist"] and not result["queued"]:
        # request_watchlist_refresh swallows enqueue failures (same contract
        # as the per-title path); for an explicit user action a total
        # failure must surface instead of reporting a phantom success.
        return Response(
            {"error": "failed to queue availability refresh"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    # Record the run before the catalogue marker so the marker can be
    # attributed to it. ``/api/availability/refreshes/`` already does this; the
    # explicit watchlist path did not, which is why an explicit "Refresh all"
    # left 601 RefreshRequests whose batch had no AvailabilityRefresh row.
    movie_ids = _watchlist_movie_ids(user)
    refresh = record_run(
        AvailabilityRefreshType.WATCHLIST,
        batch=result.get("batch"),
        movie_ids=movie_ids,
        source_policy=title_level_source_slugs(),
        country=_active_country(request),
    )

    catalogue = {}
    try:
        stale_catalogue = stale_catalogue_sources()
        if stale_catalogue:
            request_catalogue_refresh(stale_catalogue, availability_refresh=refresh)
    except DatabaseError:
        stale_catalogue = []
        catalogue['catalogue_error'] = 'catalogue admission unconfirmed'

    return Response(
        {
            **result,
            "refresh_id": refresh.pk,
            "now": started_at.timestamp(),
            "catalogue_queued": stale_catalogue,
            **catalogue,
        },
        status=status.HTTP_202_ACCEPTED,
    )


def _next_utc_midnight_ts() -> float:
    """Epoch seconds of the next UTC midnight — where the daily quota resets."""
    now = datetime.now(dt_timezone.utc)
    tomorrow = now.date() + timedelta(days=1)
    midnight = datetime.combine(tomorrow, time.min, tzinfo=dt_timezone.utc)
    return midnight.timestamp()


@api_view(["GET"])
def watchlist_refresh_status(request):
    """GET /api/watchlist/refresh-status/?since=<epoch>[&batch=<uuid>] — bulk progress.

    Counts the watchlist titles' refresh requests, split into ``pending``
    (still queued for the worker) plus ``refreshed`` (done) and ``failed``.

    **Source fan-out.** Refresh All now queues one request per (title, source)
    across every registered title-level source, so a run's unit of work is a
    *source check*, not a title — ``total`` and the three counts are all in
    checks, and ``titles``/``checks_per_title`` let the UI say so honestly
    instead of implying one check per title. With ``batch`` (the enqueue
    response's ``batch`` uuid) every count is scoped to that run's stamped
    rows across **all** sources: ``pending`` then means "this button's
    backlog", never unrelated requests queued elsewhere — repeated clicks
    re-stamp rows, so the newest batch always sees the full queue it owns.
    Without ``batch`` the legacy unscoped behavior stands.

    Legacy ``source=""`` batches keep working: those rows are counted like any
    other source-scoped row, so an in-flight batch queued before source
    fan-out still reports real progress rather than zero.

    **Rate limiting is per source**, so the response names the blocked sources
    (``rate_limited_sources``) instead of claiming the whole watchlist is
    blocked. ``rate_limited`` stays for backwards compatibility and means
    "at least one source is waiting for its quota" — it is never used to claim
    nothing else is progressing. ``source_quotas`` reports the remaining
    budget per source and omits unmetered sources entirely (there is no quota
    to report for them, so none is invented).
    """
    since_raw = request.GET.get("since")
    try:
        since_ts = float(since_raw)
        since = datetime.fromtimestamp(since_ts, tz=dt_timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return Response(
            {"error": "since must be an epoch timestamp"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    batch_raw = request.GET.get("batch")
    batch_id = None
    if batch_raw:
        try:
            batch_id = uuid.UUID(batch_raw)
        except ValueError:
            return Response(
                {"error": "batch must be a UUID"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    watchlist_movie_ids = WatchlistItem.objects.filter(
        user_id=viewer_id(request)
    ).values("movie_id")
    # No ``source`` filter: a run owns one row per (title, source), and this
    # endpoint must aggregate all of them — the legacy ``source=""`` rows and
    # every explicit slug alike.
    scope = RefreshRequest.objects.filter(
        movie_id__in=Subquery(watchlist_movie_ids),
    )
    if batch_id is not None:
        batch_scope = scope.filter(batch=batch_id)
        pending = batch_scope.filter(status=RefreshRequestStatus.PENDING).count()
        refreshed = batch_scope.filter(status=RefreshRequestStatus.DONE).count()
        failed = batch_scope.filter(status=RefreshRequestStatus.FAILED).count()
        total = batch_scope.count()
    else:
        # No run boundary was supplied, so this endpoint is reporting global
        # progress. "Outstanding" must therefore mean *outstanding work some
        # live run still owns* — not "any pending row that ever existed".
        #
        # These are different, and conflating them is a live defect. Two runs
        # (5 and 6) were recorded `partial` under the pre-P6a contract while
        # still owning 476 pending rows. Those rows are historical and runnable:
        # no source is out of budget, so they were never legitimately settled,
        # and inventing an outcome for them would falsify the record. They are
        # left untouched — but they must not be counted as work in flight,
        # because there is no active run and the frontend would render 382
        # pending requests as a refresh currently progressing.
        #
        # A row belongs to live work if either (a) a non-terminal refresh owns
        # it, or (b) it has no batch at all.
        #
        # Case (b) matters and was missed in the first pass of this fix. A
        # single-title refresh — the detail page, an import, cron — is queued
        # with `batch=NULL` and is genuinely outstanding work that no run
        # "owns". Excluding it made the endpoint report zero pending for a
        # watchlist with a real queued title, which is the mirror image of the
        # bug being fixed. So: exclude rows sitting behind a *terminal* run, and
        # keep everything else.
        #
        # `since` still bounds *completion* counts; ownership bounds pending.
        scope = current_evidence(scope)
        terminal_batches = AvailabilityRefresh.objects.filter(
            status__in=TERMINAL_STATUSES
        ).exclude(batch=None).values_list("batch", flat=True)

        pending = scope.filter(status=RefreshRequestStatus.PENDING).exclude(
            batch__in=terminal_batches
        ).count()
        refreshed = scope.filter(
            status=RefreshRequestStatus.DONE, completed_at__gte=since
        ).count()
        failed = scope.filter(
            status=RefreshRequestStatus.FAILED, completed_at__gte=since
        ).count()
        # Without a batch there is no run boundary, so the comparable total is
        # everything still outstanding plus what completed since ``since``.
        total = pending + refreshed + failed

    # Which sources are out of budget, and what is left for each. Computed
    # from the limiters themselves so this endpoint can never disagree with
    # the worker about what is blocked.
    source_quotas = {}
    for slug in title_level_source_slugs():
        limiter = rate_limiter_for(slug)
        remaining = limiter.remaining()
        monthly_remaining = limiter.monthly_remaining()
        if remaining is None and monthly_remaining is None:
            continue  # unmetered: no quota to report, none invented
        monthly_resets_at = limiter.monthly_resets_at()
        accounting_since = limiter.monthly_accounting_since()
        source_quotas[slug] = {
            # Kept for existing clients: this is the daily headroom.
            "remaining": remaining,
            "limit": limiter.daily_limit,
            "exhausted": limiter.is_exhausted(),
            "monthly_used": limiter.monthly_used(),
            "monthly_remaining": monthly_remaining,
            "monthly_limit": limiter.monthly_limit,
            "monthly_window_days": limiter.monthly_window_days,
            "monthly_accounting_since": (
                accounting_since.isoformat() if accounting_since else None
            ),
            "monthly_resets_at": (
                monthly_resets_at.timestamp() if monthly_resets_at else None
            ),
        }
    rate_limited_sources = sorted(
        slug for slug, quota in source_quotas.items() if quota["exhausted"]
    )

    # How many titles this run covers, so the UI can distinguish "3 of 29
    # titles" from "60 of 87 checks". Only meaningful for a batched run.
    #
    # ``checks_per_title`` counts the distinct sources actually queued per
    # title rather than dividing total by titles: rows settle over time, so a
    # mean would drift mid-run (571/191 = 2.98) even though nothing about the
    # fan-out changed. The distinct-source count is the actual fan-out width
    # and stays exact.
    titles = 0
    checks_per_title = 0
    if batch_id is not None:
        batched = scope.filter(batch=batch_id)
        titles = batched.values("movie_id").distinct().count()
        per_title_sources = (
            batched.values("movie_id")
            .annotate(n=Count("source", distinct=True))
            .aggregate(m=Max("n"))["m"]
        )
        checks_per_title = per_title_sources or 0

    return Response(
        {
            "total": total,
            "pending": pending,
            "refreshed": refreshed,
            "failed": failed,
            "titles": titles,
            "checks_per_title": checks_per_title,
            "since": since_ts,
            "batch": str(batch_id) if batch_id else None,
            # "at least one source is waiting for its quota" — never "the whole
            # refresh is blocked".
            "rate_limited": bool(rate_limited_sources),
            "rate_limited_sources": rate_limited_sources,
            "source_quotas": source_quotas,
            "resets_at": _next_utc_midnight_ts(),
        },
        status=status.HTTP_200_OK,
    )


# --- source-first availability observability ------------------------------


def _watchlist_movie_ids(user: int) -> list[int]:
    return list(
        WatchlistItem.objects.filter(user_id=user).values_list("movie_id", flat=True)
    )


def _serialize_refresh(refresh) -> dict:
    """One refresh run as the UI consumes it, with live per-source progress.

    **Progress counters are recomputed on read; the run *status* is not.**
    That split is deliberate and is the fix for the design this replaced.

    Recomputing the per-source and title counters is what makes a poll after
    a browser reload show exactly what the button showed before it, and it is
    derived purely from persisted state, so it cannot be wrong. But
    ``status`` is a *lifecycle* fact written by the worker (see
    :mod:`tracker.services.refresh_lifecycle`) and is read straight off the
    row. A reader that inferred "no pending requests, therefore completed"
    would be making the transition itself — which is how a run gets marked
    COMPLETED by a GET request, and how a crashed run gets quietly reported
    as a success.

    Progress covers the titles frozen when the run started, never the reader's
    watchlist: runs are visible to every viewer, and reading must not change
    one. A run that recorded no scope keeps its stored counters.
    """
    if refresh.status not in TERMINAL_STATUSES and (refresh.title_filter or refresh.source_policy):
        # Not terminal yet: refresh the progress rows so the UI can show what
        # is moving, but leave the status to the worker.
        sync_run_progress(refresh, refresh.title_filter, batch=refresh.batch)
    return {
        "id": refresh.pk,
        "type": refresh.run_type,
        "status": refresh.status,
        "batch": str(refresh.batch) if refresh.batch else None,
        "created_at": refresh.created_at,
        "started_at": refresh.started_at,
        "finished_at": refresh.finished_at,
        "is_active": refresh.is_active,
        "total_titles": refresh.total_titles,
        "completed_titles": refresh.completed_titles,
        "available_titles": refresh.available_titles,
        "unavailable_titles": refresh.unavailable_titles,
        "unknown_titles": refresh.unknown_titles,
        "failed_titles": refresh.failed_titles,
        "unknown_reasons": refresh.unknown_reasons,
        "policy": source_policy.policy_description(),
        "sources": [
            {
                "source": row.source,
                "label": source_label(row.source),
                "tier": row.tier,
                "kind": row.kind,
                "status": row.status,
                "reason": row.reason,
                "total": row.total,
                "completed": row.completed,
                "successful": row.successful,
                "failed": row.failed,
                "unknown": row.unknown,
                "queued": row.queued,
                "error": row.error,
            }
            for row in refresh.sources.all()
        ],
    }


@api_view(["GET"])
def availability_report(request):
    """GET /api/availability/report/ — the source-first availability picture.

    Answers, in one read, the two questions the old button-state could not:

    - "what is running, what is queued, what succeeded, and which source
      produced the result" — ``sources`` (per-title checks) and ``collectors``
      (whole-catalogue syncs, reported separately because a catalogue source
      cannot answer a question about one film);
    - "why are these titles still unknown" — ``unknown_reasons``, a
      ``{reason: count}`` map over the same evidence the per-title breakdown
      uses.

    Also returns ``policy`` and ``counterfactual`` so the source hierarchy
    is never implicit: the user can see which ladder is active and what
    switching it would cost before switching it.
    """
    batch_raw = request.GET.get("batch")
    batch_id = None
    if batch_raw:
        try:
            batch_id = uuid.UUID(batch_raw)
        except ValueError:
            return Response(
                {"error": "batch must be a UUID"},
                status=status.HTTP_400_BAD_REQUEST,
            )

    user = viewer_id(request)
    movie_ids = _watchlist_movie_ids(user)
    country = (
        request.GET.get("current_country")
        or request.GET.get("country")
        or resolve_preferences(user_id=user).get("current_country")
        or None
    )
    summary = build_run_summary(movie_ids, batch=batch_id, country=country)
    counterfactual = source_policy.counterfactual(
        summary.pop("_states"), summary.pop("_resolved_sources")
    )
    return Response(
        {
            **summary,
            "policy": source_policy.policy_description(),
            "counterfactual": counterfactual,
            "resets_at": _next_utc_midnight_ts(),
        },
        status=status.HTTP_200_OK,
    )


@api_view(["GET"])
def availability_metrics(request):
    """GET /api/availability/metrics/ — seven-day operational metrics.

    Separate from ``/api/availability/report/`` on purpose. The report answers
    "what is true about availability right now, per title"; this answers "how
    has the refresh machinery itself been behaving lately". Mixing them would
    make the report heavier for every consumer just to serve a dashboard.

    Entirely observational: ``availability_metrics`` reads persisted state and
    makes no upstream call, so this endpoint is safe to poll and costs no quota.

    Three presentation rules, applied here rather than left to the dashboard,
    because a client that cannot see the difference will render it wrongly:

    * ``null`` means *no data*, ``0`` means *measured zero*. A window with no
      runs reports ``completion_rate: null``, not ``0.0``.
    * Sources that never executed are returned with ``never_executed: true`` and
      null counters, so "never ran" is never confused with "ran and found
      nothing".
    * Refresh failure is read from ``status='failed'`` alone, never inferred
      from unknown-title counts.
    """
    days_param = request.GET.get("days")
    days = WINDOW_DAYS
    if days_param:
        try:
            days = max(1, min(int(days_param), 90))
        except (TypeError, ValueError):
            return Response(
                {"error": f"days must be an integer; got {days_param!r}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
    return Response(
        collect_availability_metrics(days=days), status=status.HTTP_200_OK
    )


@api_view(["GET"])
def availability_title_report(request, tmdb_id: int):
    """GET /api/availability/report/<tmdb_id>/ — one title's per-source verdicts.

    The per-title half of the plan's "Availability sources checked" panel:

        ✓ JustWatch          checked 14:32
        ✓ YouTube            checked 14:31
        — BBC iPlayer        not applicable (catalogue source)
        ⏳ Streaming API      queued — quota exhausted

        Result: Available on BBC iPlayer

    The headline is the *title's* state, which is ``available`` if **any**
    source produced an offer regardless of how many others are silent — the
    one behaviour the old single ``unknown`` could not express, and the one
    that stops a blocked source from being reported as absence of
    availability.
    """
    movie = _unique_movie_for_tmdb(tmdb_id)
    if movie is None:
        return Response(
            {"error": "movie not found"}, status=status.HTTP_404_NOT_FOUND
        )
    access_country = (
        request.query_params.get("current_country")
        or request.query_params.get("country")
        or resolve_preferences(user_id=viewer_id(request)).get("current_country")
        or ""
    )
    report = title_source_report([movie.pk], country=str(access_country).upper() if access_country else None).get(movie.pk, {})
    from .services.availability_report import catalogue_progress

    return Response(
        {
            "tmdb_id": movie.tmdb_id,
            "title": display_title(movie, build_preference(viewer_id(request))),
            **report,
            "collectors": catalogue_progress(),
        },
        status=status.HTTP_200_OK,
    )


@api_view(["GET"])
def availability_refresh_list(request):
    """GET /api/availability/refreshes/?active=true — runs a page load can resume.

    This is the endpoint that makes a browser reload harmless. The frontend
    does not own the state of a long-running refresh: it asks for the active
    run, redraws it, and keeps polling.

    ``results`` is always the recent history, newest first, and ``active`` is
    the newest non-terminal run (or ``null``). The two are deliberately
    independent: the frontend's *job* is "attach to whatever is running", and
    a page load that also wants to show the last finished run must not have
    to make a second request. Filtering ``results`` down to active-only would
    mean a reload after the run finished shows an empty list and no outcome
    at all — losing exactly the information the panel exists to surface.

    Reading this endpoint never changes a run's status. The worker owns the
    lifecycle; see ``refresh_lifecycle.AvailabilityRefreshLifecycle``.
    """
    runs = AvailabilityRefresh.objects.all()[:20]
    current = active_refresh()
    return Response(
        {
            "results": [_serialize_refresh(run) for run in runs],
            "active": _serialize_refresh(current) if current else None,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["GET"])
def availability_refresh_detail(request, pk: int):
    """GET /api/availability/refreshes/<pk>/ — one run, reconstructable from the DB."""
    refresh = AvailabilityRefresh.objects.filter(pk=pk).first()
    if refresh is None:
        return Response(
            {"error": "refresh not found"}, status=status.HTTP_404_NOT_FOUND
        )
    return Response(
        _serialize_refresh(refresh),
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
def availability_refresh_start(request):
    """POST /api/availability/refresh/ — queue a run and return its id.

    Enqueue-only by contract, exactly like the existing
    ``refresh-explicit`` endpoint: the HTTP request never contacts a
    provider. It returns ``{refresh_id, batch, ...}`` and the client polls
    ``GET /api/availability/refreshes/<refresh_id>/`` — so a reload resumes
    from the id rather than losing the run.
    """
    started_at = timezone.now()
    user = viewer_id(request)
    result = request_watchlist_refresh(user_id=user, country=_active_country(request))

    if result["total_watchlist"] and not result["queued"]:
        return Response(
            {"error": "failed to queue availability refresh"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    movie_ids = _watchlist_movie_ids(user)
    # The run's frozen policy is the union of sources it may consult across
    # its titles — the same set the enqueue just decided from. Note this is
    # `title_level_source_slugs()`, not the role set: a catalogue-driven
    # source has no per-title request row, so recording it as run scope would
    # be a claim about scheduling the queue cannot honour.
    refresh = record_run(
        AvailabilityRefreshType.WATCHLIST,
        batch=result.get("batch"),
        movie_ids=movie_ids,
        source_policy=title_level_source_slugs(),
    )
    catalogue = {}
    try:
        stale_catalogue = stale_catalogue_sources()
        if stale_catalogue:
            request_catalogue_refresh(stale_catalogue, availability_refresh=refresh)
    except DatabaseError:
        stale_catalogue = []
        catalogue['catalogue_error'] = 'catalogue admission unconfirmed'

    sync_run_progress(refresh, movie_ids, batch=refresh.batch)
    return Response(
        {
            "refresh_id": refresh.pk,
            **result,
            "now": started_at.timestamp(),
            "catalogue_queued": stale_catalogue,
            **catalogue,
            "refresh": _serialize_refresh(refresh),
        },
        status=status.HTTP_202_ACCEPTED,
    )


@api_view(["GET"])
def health_full(request):
    """Alias kept for legacy; identical to health."""
    return health(request._request)


# --- Prime Video MVP endpoints (v0) ---

# TMDb genre IDs → readable category labels (subset for homepage chips).
GENRE_LOOKUP: dict[int, str] = {
    28: "Action", 12: "Adventure", 16: "Animation", 35: "Comedy",
    80: "Crime", 18: "Drama", 99: "Documentary", 10751: "Family",
    14: "Fantasy", 27: "Horror", 10749: "Romance", 878: "Sci-Fi",
    53: "Thriller", 10752: "War", 37: "Western",
}

# Simple in-memory cache for the popular endpoint (10-minute TTL).
_POPULAR_CACHE: dict[str, Any] = {}
_POPULAR_SERIES_CACHE: dict[str, Any] = {}
_POPULAR_TTL = 600  # seconds


@api_view(["GET"])
def prime_popular(request):
    """GET /api/prime/popular/ — trending movies for the homepage grid.

    Returns a small set of {tmdb_id, title, year, poster_path, overview, categories}.
    Cached in-memory for 10 minutes to avoid hitting TMDb on every page load.
    """
    import time as _time
    limit = request.GET.get("limit", "24")
    try:
        limit_int = max(1, min(int(limit), 30))
    except (TypeError, ValueError):
        limit_int = 24

    cached = _POPULAR_CACHE.get("data")
    ts = _POPULAR_CACHE.get("ts")
    now = _time.time()
    if cached is not None and ts is not None and (now - ts) < _POPULAR_TTL:
        data = cached
    else:
        client = TMDbClient(settings.TMDB_API_KEY)
        try:
            movies = client.popular(limit=limit_int)
            data = {
                "results": [_popular_movie_dict(m) for m in movies],
                "count": len(movies),
                "cached": False,
                "source": "tmdb_trending",
            }
            _POPULAR_CACHE["data"] = data
            _POPULAR_CACHE["ts"] = now
        except Exception as exc:
            logger.exception("TMDb popular fetch failed")
            if cached is not None:
                # Serve stale cache if available
                data = cached
            else:
                return Response(
                    {"error": f"TMDb fetch failed: {exc}", "results": [], "count": 0, "cached": False, "source": "error"},
                    status=502,
                )

    # Return a shallow copy so callers can't mutate the cache.
    return Response({
        "results": _with_display_titles(request, data["results"], "movie"),
        "count": data["count"],
        "cached": cached is not None,
        "source": data["source"],
    })


@api_view(["GET"])
def prime_popular_series(request):
    """GET /api/prime/popular-series/ — series across all active providers (up to limit).

    Combines tracked series from active providers in the database with TMDb series
    up to limit (default 48, max 100).
    """
    import time as _time
    limit = request.GET.get("limit", "48")
    try:
        limit_int = max(1, min(int(limit), 100))
    except (TypeError, ValueError):
        limit_int = 48

    cache_key = f"data_{limit_int}"
    cached = _POPULAR_SERIES_CACHE.get(cache_key)
    ts = _POPULAR_SERIES_CACHE.get(f"ts_{limit_int}")
    now = _time.time()
    if cached is not None and ts is not None and (now - ts) < _POPULAR_TTL:
        data = cached
    else:
        # Fetch series in DB across active providers
        db_series_qs = Movie.objects.visible().filter(content_type="series").order_by("-id")[:limit_int]
        results = [
            _popular_movie_dict(
                TMDbItem(
                    tmdb_id=m.tmdb_id,
                    title=m.title,
                    year=m.year,
                    content_type="series",
                    poster_path=m.poster_path,
                    overview=m.overview,
                    genre_ids=m.genre_ids,
                )
            )
            for m in db_series_qs
        ]
        seen_tmdb_ids = {m.tmdb_id for m in db_series_qs}

        # Fill remaining slots with trending TV series from TMDb if below limit
        if len(results) < limit_int:
            client = TMDbClient(settings.TMDB_API_KEY)
            try:
                tmdb_series = client.popular_series(limit=limit_int)
                for s in tmdb_series:
                    if s.tmdb_id not in seen_tmdb_ids:
                        results.append(_popular_movie_dict(s))
                        seen_tmdb_ids.add(s.tmdb_id)
                        if len(results) >= limit_int:
                            break
            except Exception as exc:
                logger.warning("TMDb popular_series fallback failed: %s", exc)

        data = {
            "results": results[:limit_int],
            "count": len(results[:limit_int]),
            "cached": False,
            "source": "active_providers_and_tmdb",
        }
        _POPULAR_SERIES_CACHE[cache_key] = data
        _POPULAR_SERIES_CACHE[f"ts_{limit_int}"] = now

    return Response({
        "results": _with_display_titles(request, data["results"], "series"),
        "count": data["count"],
        "cached": cached is not None,
        "source": data["source"],
    })


def _with_display_titles(request, results: list[dict], content_type: str) -> list[dict]:
    """Copies with this viewer's titles; the popular caches are shared by all viewers."""
    shown = tracked_display_titles(
        [row["tmdb_id"] for row in results], build_preference(viewer_id(request)),
    )
    return [
        {**row, "title": shown.get((row["tmdb_id"], content_type), row["title"])}
        for row in results
    ]


def _popular_movie_dict(movie: TMDbMovie) -> dict:
    """Convert a TMDbMovie to the homepage dict shape."""
    categories = [
        GENRE_LOOKUP[gid] for gid in (movie.genre_ids or []) if gid in GENRE_LOOKUP
    ]
    return {
        "tmdb_id": movie.tmdb_id,
        "title": movie.title,
        "year": movie.year,
        "poster_path": movie.poster_path,
        "overview": movie.overview,
        "content_type": movie.content_type,
        "categories": categories,
    }


def _active_country(request, *, default="US") -> str:
    """Resolve the viewing country for title detail and list surfaces."""
    return (
        request.GET.get("current_country")
        or request.GET.get("country")
        or resolve_preferences(user_id=viewer_id(request)).get("current_country")
        or default
    )


def _load_content_item(tmdb_id: int, content_type: str) -> Movie | None:
    """Look up the tracked title in its own TMDb namespace locally."""
    return Movie.objects.visible().filter(tmdb_id=tmdb_id, content_type=content_type).first()


def _requested_season(request, content_type: str) -> int | None:
    """Season filter from ``?season=N`` for series only.

    A non-integer value is treated as absent (ignored), matching how other
    optional params behave here. A well-formed but unknown season number is
    kept: the detail payload echoes it back as ``selected_season`` and the
    offers list comes out empty, so a stale URL degrades instead of erroring.
    """
    if content_type != "series":
        return None
    raw = request.query_params.get("season")
    if raw is None or raw.strip() == "":
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _season_summaries(item: Movie) -> list[dict]:
    """Series season list for the UI, straight from TMDb's ``seasons_data``.

    The selector is metadata-driven (not cache-driven) so a season the streaming
    catalog has no option for still shows up; selecting it simply yields no
    offers.
    """
    out: list[dict] = []
    for entry in item.seasons_data or []:
        if not isinstance(entry, dict):
            continue
        number = entry.get("season_number")
        if not isinstance(number, int) or isinstance(number, bool):
            continue
        out.append(
            {
                "season": number,
                "name": entry.get("name") or "",
                "episode_count": entry.get("episode_count") or 0,
                "poster_path": entry.get("poster_path") or "",
            }
        )
    out.sort(key=lambda row: row["season"])
    return out


def _build_prime_offers(
    request, movie: Movie, season: int | None = None, *, current_country: str, reach,
    offers=None, access=None, classify_pref=None,
) -> list[dict]:
    """Ranked official + BVOD offers for one tracked movie or series.

    ``season`` (series only) restricts the official result set to rows that
    recorded that season; the scraped BVOD block is skipped because scraper
    rows are show-level and carry no season signal.
    """
    from tracker.models import ProviderCategory
    from tracker.services.presentation import present_offer
    from tracker.services.ranking import rank_offers
    from tracker.services.scraped_offers import BVOD_CATEGORIES, get_scraped_offers
    from tracker.services.access import build_user_access, classify_offer
    from tracker.services.preferences import build_preference

    from .services.offer_pipeline import OfficialOffersPipeline

    user = viewer_id(request)
    pipeline = OfficialOffersPipeline(
        user_id=user,
        default_provider_slug=getattr(settings, "DEFAULT_PREFERENCE_PROVIDER", "prime"),
        provider_category_set={ProviderCategory.OFFICIAL, ProviderCategory.BVOD, ProviderCategory.AVOD, ProviderCategory.TVOD, ProviderCategory.FAST},
    )
    offers_out = pipeline.run(
        movie, current_country=current_country, season=season,
        offers=offers, access=access, classify_pref=classify_pref, reach=reach,
    ).offers_out

    if season is not None:
        return offers_out

    # Include BVOD scraped offers in the main offers list — read through the
    # canonical catalogue (provider observations + ContentMapping resolution)
    # instead of the legacy ScrapedContentMapping table.
    bvod_offers, provider_map = get_scraped_offers(
        movie, provider_categories=BVOD_CATEGORIES
    )
    if bvod_offers:
        preference = build_preference(user)
        classify_pref = build_preference(user)
        access = build_user_access(user, offers=bvod_offers)
        ranked = rank_offers(bvod_offers, preference, current_country=current_country)
        for offer in ranked:
            presented = present_offer(offer, provider_map)
            offer_dict = offer.to_dict()
            offer_dict["service"] = presented.service_display
            offer_dict["source_indicator"] = presented.source_indicator
            offer_dict["country"] = presented.country
            classified = classify_offer(
                offer, access=access, preference=classify_pref,
                reach=reach, provider_map=provider_map,
            )
            offer_dict.update(classified.entitlement_fields())
            offers_out.append(offer_dict)

    return offers_out


def _prime_title_metadata(item: Movie, user: int) -> dict:
    user_data = UserMovieData.objects.filter(user_id=user, movie=item).first()
    watch_events = MovieWatchEvent.objects.filter(user_id=user, movie=item).order_by("-watched_date", "-created_at")
    payload = {
        item.content_type: MovieDetailSerializer(item, context={"viewer_id": user}).data,
        "user_data": UserMovieDataSerializer(user_data).data if user_data else None,
        "is_in_watchlist": WatchlistItem.objects.filter(user_id=user, movie=item).exists(),
        "watch_events": MovieWatchEventSerializer(watch_events, many=True).data,
    }
    if item.content_type == "series":
        payload["seasons"] = _season_summaries(item)
    return payload


def _prime_offer_sections(request, item: Movie, *, season, selected_country: str, country: str):
    """The stored offers of one title as the detail page shows them.

    ``item`` may be an unsaved ``Movie`` that only names a title. Reads the
    database only. Returns the sections, and the preference and reach used.
    """
    user = viewer_id(request)
    from tracker.services.access import (
        build_reach, build_user_access, classify_offer, resolve_title as access_resolve_title,
    )
    from tracker.services.preferences import build_preference

    from tracker.services.watchability import describe_last_known, qualify_watchability_dict

    access_pref = build_preference(user)
    evidence = get_title_offer_evidence(item, season=season)
    current_offers, last_known_offers = evidence.current, evidence.last_known
    providers = {provider.slug: provider for provider in Provider.objects.all()}
    reports = [offer for offer in evidence.source_reported if offer.country == country]
    access = build_user_access(user, offers=current_offers + last_known_offers + reports)
    reach = build_reach(access_pref, country)
    access_verdict = access_resolve_title(
        item,
        current_offers or reports,
        access_pref,
        current_country=country, access=access, provider_map=providers,
        refresh_state=(
            None if last_known_offers or item.pk is None
            else refresh_states_for({item.pk}, country=country).get(item.pk)
        ),
    )
    last_known = describe_last_known(
        item, last_known_offers, access_pref, current_country=country,
        access=access, provider_map=providers,
    )

    from tracker.services.presentation import present_offer

    source_reported = []
    for offer in reports:
        presented = present_offer(offer, providers)
        classified = classify_offer(
            offer, access=access, preference=access_pref, reach=reach, provider_map=providers,
        )
        source_reported.append({**classified.entitlement_fields(), **offer.to_dict(), "service": presented.service_display})

    offers = {
        "offers": _build_prime_offers(
            request, item, season=season, current_country=selected_country,
            offers=[offer for offer in current_offers if offer.offer_type not in {"rent", "buy"}],
            access=access, classify_pref=access_pref, reach=reach,
        ),
        "source_reported_offers": source_reported,
        # The single access verdict for this title, computed by the same
        # resolver the watchlist badge uses (tracker.services.access). The
        # detail page and the watchlist can therefore never disagree about
        # whether a title is watchable, reachable via VPN, purchase-only or
        # genuinely unavailable.
        "watchability": qualify_watchability_dict(
            access_verdict.to_watchability_dict(), last_known,
            current=bool(reports) or any(offer.offer_type not in {"rent", "buy"} for offer in current_offers),
        ),
        # Stale ("last seen") or uncorroborated positive offers, classified by
        # the same resolver. History only: never part of ``offers``/counts.
        "last_known_offers": last_known.offers if last_known else [],
        # Keep the discovered transactional alternatives in their existing section.
        "purchase_offers": [
            row.to_dict() for row in access_verdict.offers
            if current_offers and row.requires_payment and row.is_current_country
        ],
    }
    return offers, access_pref, reach


def _prime_detail_response(request, item: Movie) -> Response:
    """Build the detail payload for a tracked movie or series."""
    # Refresh-on-view (Phase B): this is the title detail page the frontend
    # opens. Local offers are returned immediately; a stale/missing title
    # gets an asynchronous refresh request, never a synchronous fetch.
    #
    # Fan out to every eligible title-level source, exactly as ``movie_detail``
    # does, so both detail entry points schedule the same targeted lookups
    # (capability-driven — catalogue-only collectors are structurally excluded
    # and no catalogue crawl can happen). Reusing ``request_title_refresh``
    # keeps the dedup, cooldown and metered-source policy identical here.
    user = viewer_id(request)
    # An unset market retains neutral ranking and the global source summary.
    selected_country = _active_country(request, default="").strip().upper()
    country = selected_country or "US"
    request_title_refresh(
        item,
        priority=RefreshPriority.RECENTLY_VIEWED,
        country=country,
    )

    season = _requested_season(request, item.content_type)
    pending = current_evidence(RefreshRequest.objects.filter(
        movie=item, country=country, status=RefreshRequestStatus.PENDING
    )).exists()
    latest = (
        current_evidence(RefreshRequest.objects.filter(movie=item, country=country))
        .order_by("-requested_at", "-pk")
        .first()
    )
    from tracker.services.access import build_user_access

    offer_sections, access_pref, reach = _prime_offer_sections(
        request, item, season=season, selected_country=selected_country, country=country,
    )
    payload = {
        **_prime_title_metadata(item, user),
        **offer_sections,
        # The canonical availability verdict for this title, exactly as the
        # availability report computes it. Present so an empty ``offers`` list
        # is never ambiguous: the detail page can tell "checked and genuinely
        # unavailable" apart from "the evidence never resolved" without
        # inventing a second classifier. Absence of this field is read by the
        # frontend as unknown, never as unavailable.
        "availability": title_source_report(
            [item.pk], country=selected_country or None,
        ).get(item.pk),
        # True while this title still waits in the refresh queue — the
        # frontend polls on it ("Checking availability…") until the worker
        # drains the request and canonical offers land.
        "refresh_pending": pending,
        # Status of the newest request for this title ("pending" / "done" /
        # "failed", null when never requested) straight off the same
        # RefreshRequest rows the queue maintains — so the frontend can tell
        # a completed refresh from one the worker gave up on, without a
        # second status system.
        "refresh_status": latest.status if latest else None,
    }
    if item.content_type == "series":
        payload["selected_season"] = season
        if season is not None:
            episode_evidence = get_episode_offer_evidence(
                item, season=season, country=country,
            )
            episode_offers = [
                offer for offer in episode_evidence.current
                if offer.country == country
                and offer.episode_number is not None
            ]
            payload["episode_offers"] = _build_prime_offers(
                request, item, season=season, current_country=country,
                offers=episode_offers,
                access=build_user_access(user, offers=episode_offers),
                classify_pref=access_pref, reach=reach,
            )
    return Response(payload)


def _unknown_prime_title(tmdb_id: int, content_type: str) -> Response:
    return Response({
        content_type: {"tmdb_id": tmdb_id, "title": None, "year": None},
        "offers": [],
        "message": f"{content_type.capitalize()} not tracked.",
        "code": "title_not_found",
    }, status=404)


def _prime_detail(request, tmdb_id: int, content_type: str) -> Response:
    item = _load_content_item(tmdb_id, content_type)
    if item is not None:
        return _prime_detail_response(request, item)

    metadata = searched_title_metadata(tmdb_id, content_type)
    if metadata is None:
        return _unknown_prime_title(tmdb_id, content_type)

    # Known to a search or a service, but without a record: show what is stored.
    # Nothing is created and no refresh is queued.
    season = _requested_season(request, content_type)
    selected_country = _active_country(request, default="").strip().upper()
    sections, _preference, _reach = _prime_offer_sections(
        request, Movie(tmdb_id=tmdb_id, content_type=content_type, title=metadata["title"]),
        season=season, selected_country=selected_country, country=selected_country or "US",
    )
    payload = {content_type: metadata, "offers": [], "availability": unchecked_availability()}
    if any(sections[name] for name in ("offers", "source_reported_offers", "last_known_offers", "purchase_offers")):
        payload.update(sections)
    if content_type == "series":
        payload.update(seasons=[], selected_season=season)
    return Response(payload)


@api_view(["GET"])
def prime_title_metadata(request, content_type: str, tmdb_id: int):
    """Read title metadata independently of availability and refresh scheduling."""
    if content_type not in ("movie", "series"):
        return Response({"code": "title_not_found"}, status=404)
    item = _load_content_item(tmdb_id, content_type)
    if item is not None:
        return Response(_prime_title_metadata(item, viewer_id(request)))
    metadata = searched_title_metadata(tmdb_id, content_type)
    if metadata is None:
        return _unknown_prime_title(tmdb_id, content_type)
    return Response({content_type: metadata})


@api_view(["GET"])
def prime_movie(request, tmdb_id: int):
    """GET /api/prime/movie/<tmdb_id>/ — ranked Prime Video offers for one movie.
    Filters to subscription/free offers only.
    """
    return _prime_detail(request, tmdb_id, "movie")


@api_view(["GET"])
def prime_series(request, tmdb_id: int):
    """GET /api/prime/series/<tmdb_id>/ — ranked Prime Video offers for one series.

    Mirrors prime_movie for local series rows. The response is keyed on
    ``series`` so callers can tell movies and series apart.

    Series responses also carry ``seasons`` (TMDb season metadata for the
    selector) and ``selected_season``. The optional ``?season=N`` query param
    narrows ``offers`` to the rows recorded for that season; with no param the
    unfiltered, show-level result is returned unchanged.
    """
    return _prime_detail(request, tmdb_id, "series")


def _tmdb_missing_id(exc: BaseException) -> bool:
    """True when a TMDb details fetch failed with an actual HTTP 404."""
    response = getattr(exc, "response", None)
    return getattr(response, "status_code", None) == 404


def _title_identity_error(code: str, *, retryable: bool) -> Response:
    """409 for a write refused because title ownership moved or is unverifiable."""
    body = {"error": "Movie identity changed or could not be verified",
            "code": code, "retryable": retryable}
    return Response(body, status=409)


def _refused_capture_error(movie: Movie) -> Response:
    """The 409 for *movie* after capture_publication_snapshot returned None."""
    if ownership_is_unverifiable(movie):
        return _title_identity_error("TITLE_IDENTITY_UNVERIFIED", retryable=False)
    return _title_identity_error("STALE_TITLE_IDENTITY", retryable=True)


def _provider_identity_error() -> Response:
    """502 for a TMDb answer about another title or media type; nothing is stored."""
    body = {"error": "TMDb returned a different identity than requested",
            "code": "PROVIDER_IDENTITY_MISMATCH", "retryable": False}
    return Response(body, status=502)


def _link_refused(error: str, code: str, **details) -> Response:
    """409 for a link that the same request cannot get past."""
    return Response({"error": error, "code": code, "retryable": False, **details}, status=409)


def _resolve_watch_item(tmdb_id: int) -> Movie | None:
    """Load the tracked row behind /watch/<tmdb_id>/, resolving via TMDb if missing.

    An existing row is always used as-is — it carries the only signal of
    whether the id is a movie or a series. When no row exists yet the movie
    details endpoint is tried first (historical behavior), then, if TMDb
    reports that the id does not exist as a movie, the TV endpoint. Returns
    None when nothing could be resolved (each failure is logged). Raises
    ProviderIdentityMismatch, without trying the other media type.
    """
    try:
        return Movie.objects.visible().get(tmdb_id=tmdb_id)
    except Movie.MultipleObjectsReturned:
        return None
    except Movie.DoesNotExist:
        pass

    if Movie.objects.filter(tmdb_id=tmdb_id, is_quarantined=True).exists():
        return None

    try:
        return resolve_or_create_movie(tmdb_id)
    except ProviderIdentityMismatch:
        raise
    except Exception as movie_exc:
        logger.exception("TMDb movie resolve failed for watch redirect %s", tmdb_id)
        if not _tmdb_missing_id(movie_exc):
            return None

    try:
        return resolve_or_create_movie(tmdb_id, content_type="series")
    except ProviderIdentityMismatch:
        raise
    except Exception:
        logger.exception("TMDb series resolve failed for watch redirect %s", tmdb_id)
        return None


@api_view(["GET"])
def watch_redirect(request, tmdb_id: int):
    """Resolve top ranked watch destination for a movie or series."""
    try:
        movie = _resolve_watch_item(tmdb_id)
    except ProviderIdentityMismatch:
        logger.warning("TMDb identity mismatch for watch redirect %s", tmdb_id)
        return _provider_identity_error()
    if movie is None:
        return Response(
            {
                "found": False,
                "movie": {"tmdb_id": tmdb_id, "title": None, "year": None},
                "message": "Movie not found",
            },
            status=404,
        )

    from .services.access import resolve_title
    from .services.preferences import build_preference

    preference = build_preference(viewer_id(request))
    result = resolve_title(movie, get_local_offers(movie), preference, current_country=_active_country(request))
    top_offer = next((offer for offer in result.accessible_offers if offer.url.strip()), None)

    movie_payload = {
        "tmdb_id": movie.tmdb_id,
        "title": display_title(movie, preference),
        "year": movie.year,
        "poster_path": movie.poster_path,
        "content_type": movie.content_type,
    }

    if top_offer:
        return Response(
            {
                "found": True,
                "watch_url": top_offer.url,
                "movie": movie_payload,
                "offer": top_offer.to_dict(),
            }
        )

    return Response(
        {
            "found": False,
            "movie": movie_payload,
            "message": "Not currently available to watch on your subscribed services.",
        }
    )


@api_view(["GET", "PATCH"])
def movie_detail(request, pk: int):
    """GET /api/movie/<int:pk>/ — full movie detail with TMDB metadata, availability, and user data.

    PATCH on the same path is the manual-edit contract (#112): the frontend
    sends PATCH /api/movie/<tmdb_id>/, which the URLconf otherwise shadows
    with this GET-only detail route (HTTP 405). Delegate PATCH to
    update_movie with tmdb_id semantics; GET keeps local-pk semantics.
    """
    if request.method == "PATCH":
        return _update_movie_impl(request, tmdb_id=pk)
    try:
        movie = Movie.objects.visible().get(pk=pk)
    except Movie.DoesNotExist:
        return Response({"error": "movie not found"}, status=404)

    # Refresh-on-view (Phase B): opening a title is meaningful user intent.
    # The local availability is served above; a stale/missing title only
    # *requests* an asynchronous refresh here — the response never waits.
    #
    # Fan out to every eligible title-level source (capability-driven, so
    # catalogue-only collectors are structurally excluded and no catalogue
    # crawl is triggered). One default-scope check cannot answer a market only
    # JustWatch covers, which is why an opened title used to stay unknown.
    request_title_refresh(
        movie,
        priority=RefreshPriority.RECENTLY_VIEWED,
        country=_active_country(request),
    )

    user = viewer_id(request)
    user_data = UserMovieData.objects.filter(user_id=user, movie=movie).first()
    watch_events = MovieWatchEvent.objects.filter(user_id=user, movie=movie).order_by("-watched_date", "-created_at")

    return Response(
        {
            "movie": MovieDetailSerializer(movie, context={"viewer_id": user}).data,
            "user_data": UserMovieDataSerializer(user_data).data if user_data else None,
            "watch_events": MovieWatchEventSerializer(watch_events, many=True).data,
        }
    )


def _resolve_movie_typed(tmdb_id: int, content_type):
    """Resolve a Movie by canonical identity (tmdb_id, content_type) (#112).

    Movie and TV TMDb IDs live in separate namespaces. When both types exist
    for one numeric ID the caller must disambiguate; guessing is forbidden.
    Returns (movie, error_response).
    """
    qs = Movie.objects.visible().filter(tmdb_id=tmdb_id)
    if content_type in ("movie", "series"):
        qs = qs.filter(content_type=content_type)
    elif content_type not in (None, ""):
        return None, Response({"error": "content_type must be 'movie' or 'series'"}, status=400)
    matches = list(qs[:2])
    if not matches:
        return None, Response({"error": "movie not found"}, status=404)
    if len(matches) > 1:
        return None, Response(
            {
                "error": "content_type is required: multiple titles share this TMDb ID",
                "content_types": sorted({m.content_type for m in qs}),
            },
            status=409,
        )
    return matches[0], None


@api_view(["POST"])
def link_tmdb(request, pk: int):
    """POST /api/movie/<int:pk>/link-tmdb/ — manually link a TMDB movie to an existing DB movie.

    Request body:
        tmdb_id (int, required): the TMDb ID to link
        title (str or null, optional): a non-blank string sets an override;
            null or blank resets to the TMDb title; omitting it also resets,
            but keeps a title edited while the link was in progress.

    Every 409 carries ``code`` and ``retryable``. A TMDb answer for another
    identity is 502 PROVIDER_IDENTITY_MISMATCH.
    """
    try:
        movie = Movie.objects.visible().get(pk=pk)
    except Movie.DoesNotExist:
        return Response({"error": "movie not found"}, status=404)

    data = request.data if isinstance(request.data, dict) else {}
    tmdb_id = data.get("tmdb_id")
    if type(tmdb_id) is not int:
        return Response({"error": "tmdb_id is required and must be an integer"}, status=400)

    title = data.get("title")
    if title is not None and not isinstance(title, str):
        return Response({"error": "title must be a string or null"}, status=400)
    override_title = (title or "").strip()
    if len(override_title) > Movie._meta.get_field("title").max_length:
        return Response({"error": "title is too long"}, status=400)
    # A sent title, even null or blank, is a choice that must not lose a race.
    explicit_title = "title" in data

    requested_type = data.get("content_type", movie.content_type)
    if (tmdb_id, requested_type) != (movie.tmdb_id, movie.content_type):
        conflict = Movie.objects.filter(tmdb_id=tmdb_id, content_type=requested_type).exclude(pk=pk).first()
        if conflict:
            return _link_refused(
                "target identity already exists on another record", "TARGET_IDENTITY_CONFLICT",
                existing_movie_id=conflict.pk, tmdb_id=tmdb_id, content_type=requested_type,
            )
        return _link_refused("Identity-changing relinks are disabled", "IDENTITY_RELINK_DISABLED")

    snapshot = capture_publication_snapshot(movie)
    if snapshot is None:
        return _refused_capture_error(movie)

    client = TMDbClient(settings.TMDB_API_KEY)
    try:
        details = client.details(tmdb_id, content_type=requested_type)
    except Exception as exc:
        logger.exception("TMDb details fetch failed for tmdb_id=%s", tmdb_id)
        return Response({"error": f"TMDb fetch failed: {exc}"}, status=502)
    if not provider_identity_matches(details, tmdb_id, requested_type):
        return _provider_identity_error()

    if not override_title and not usable_title(details.title):
        return Response({"error": "TMDb returned no usable title; nothing was changed"}, status=502)

    with transaction.atomic():
        movie = lock_publication_row(snapshot)
        if movie is None:
            return _title_identity_error("STALE_TITLE_IDENTITY", retryable=True)
        title_edited = any(
            snapshot.edited_since_capture(movie, field)
            for field in ("title", "title_is_override")
        )
        # Refuse before any write, so metadata and audit are rejected together.
        if title_edited and explicit_title:
            return Response({"error": "Title changed during the link; review the current title and retry",
                             "code": "TITLE_EDIT_CONFLICT", "retryable": True}, status=409)
        fields = [field.attname for field in Movie._meta.concrete_fields
                  if field.attname not in DISPLAY_TITLE_FIELDS]
        before = {field: getattr(movie, field) for field in fields}
        update_fields = apply_publication_metadata(movie, details, snapshot)
        # An omitted title resets to the TMDb one, but yields to a newer edit.
        if not title_edited:
            movie.title = override_title or details.title
            movie.title_is_override = bool(override_title)
            update_fields += ["title", "title_is_override"]
        if update_fields:
            movie.save(update_fields=update_fields)
            movie.refresh_from_db()
        # Audits name the override flag "title_override", unlike its column.
        changes = {
            ("title_override" if field == "title_is_override" else field):
                {"old": before[field], "new": getattr(movie, field)}
            for field in fields if before[field] != getattr(movie, field)
        }
        MovieIdentityAudit.objects.create(
            movie=movie,
            movie_pk=movie.pk,
            operation="link",
            changes=changes,
            provenance="manual_link",
        )

    return Response({
        "message": f"Linked to TMDB {details.tmdb_id}",
        "movie": MovieDetailSerializer(movie, context={"viewer_id": viewer_id(request)}).data,
    }, status=status.HTTP_200_OK)


def _manual_movie_edits(data) -> tuple[dict, str | None]:
    """Validate the fields a manual PATCH asks to change; null means not sent.

    Returns (edits, error_message).
    """
    edits = {}
    for field in ("title", "poster_path"):
        value = data.get(field)
        if value is None:
            continue
        kind = "a non-empty string" if field == "title" else "a string"
        if not isinstance(value, str) or "\x00" in value:
            return {}, f"{field} must be {kind}"
        value = value.strip()
        if field == "title" and not value:
            return {}, f"{field} must be {kind}"
        if len(value) > Movie._meta.get_field(field).max_length:
            return {}, f"{field} is too long"
        edits[field] = value

    rating = data.get("tmdb_rating")
    if rating is not None:
        try:
            # Form bodies send numbers as text; booleans are not ratings.
            number = float(rating) if type(rating) in (int, float, str) else math.nan
        except (ValueError, OverflowError):
            number = math.nan
        if not 0 <= number <= 10:  # also refuses NaN
            return {}, "tmdb_rating must be a number from 0 to 10"
        edits["tmdb_rating"] = number
    return edits, None


def _update_movie_impl(request, tmdb_id: int):
    """PATCH /api/movie/<tmdb_id>/ — update title, poster_path and/or tmdb_rating.

    Identity-safe (#112): lookup is typed when movie/series share a TMDb ID
    (``content_type`` query param or body field). The edit applies only to the
    ownership period observed before the row lock, and is computed from the
    locked row. A title edit is stored as a flagged user override (never
    confused with the canonical TMDb title) and every change is recorded in
    MovieIdentityAudit.
    """
    data = request.data
    if not isinstance(data, dict):
        return Response({"error": "Expected a JSON object"}, status=400)
    content_type = request.GET.get("content_type") or data.get("content_type")
    movie, err = _resolve_movie_typed(tmdb_id, content_type)
    if err is not None:
        if err.status_code == 409:  # the shared helper also serves other endpoints
            err.data.update(code="CONTENT_TYPE_REQUIRED", retryable=False)
        return err
    assert movie is not None  # err/movie are mutually exclusive

    edits, problem = _manual_movie_edits(data)
    if problem:
        return Response({"error": problem}, status=400)

    snapshot = capture_publication_snapshot(movie)
    if snapshot is None:
        return _refused_capture_error(movie)

    with transaction.atomic():
        movie = lock_publication_row(snapshot)
        if movie is None:
            return _title_identity_error("STALE_TITLE_IDENTITY", retryable=True)
        changes = {
            field: {"old": getattr(movie, field), "new": value}
            for field, value in edits.items() if getattr(movie, field) != value
        }
        for field, change in changes.items():
            setattr(movie, field, change["new"])
        # A manual title is a display override, distinct from canonical TMDb
        # identity; enrichment preserves it until explicitly relinked.
        update_fields = list(changes)
        if "title" in changes and not movie.title_is_override:
            changes["title_override"] = {"old": False, "new": True}
            movie.title_is_override = True
            update_fields.append("title_is_override")
        if changes:
            movie.save(update_fields=update_fields)
            MovieIdentityAudit.objects.create(
                movie=movie,
                movie_pk=movie.pk,
                operation="update",
                changes=changes,
                provenance="manual_api",
            )
    return Response({
        "tmdb_id": movie.tmdb_id,
        "content_type": movie.content_type,
        "title": movie.title,
        "title_is_override": movie.title_is_override,
        "poster_path": movie.poster_path,
        "tmdb_rating": movie.tmdb_rating,
    })


@api_view(["POST"])
def movie_poster(request, tmdb_id: int):
    """Hydrate a title card using typed poster metadata only."""
    from tracker.services.posters import hydrate_poster

    params = request.data
    if not isinstance(params, dict):
        return Response({"error": "Expected a JSON object"}, status=400)
    kind = params.get("content_type")
    observed = params.get("poster_path", "")
    if kind not in ("movie", "series") or not isinstance(observed, str) or len(observed) > 500:
        return Response({"error": "Invalid poster identity or path"}, status=400)
    poster, status_code, retry_after = hydrate_poster(tmdb_id, kind, observed)
    headers = {"Retry-After": str(retry_after)} if retry_after else {}
    return Response({"poster_path": poster}, status=status_code, headers=headers)


@api_view(["POST"])
def scraper_poster(request):
    """Hydrate a typed, unresolved scraper card with a safe display poster."""
    from tracker.services.posters import hydrate_scraper_card_poster

    params = request.data
    if not isinstance(params, dict):
        return Response({"error": "Expected a JSON object"}, status=400)
    if params.get("source") != "scraper":
        return Response({"error": "Only scraper cards are supported"}, status=400)
    title = params.get("title")
    year = params.get("year")
    kind = params.get("content_type")
    if (not isinstance(title, str) or not title.strip() or len(title) > 255
            or type(year) is not int or not 1870 <= year <= 2100
            or kind not in ("movie", "series")):
        return Response({"error": "Invalid typed scraper card"}, status=400)
    poster, status_code, retry_after = hydrate_scraper_card_poster(title, year, kind)
    headers = {"Retry-After": str(retry_after)} if retry_after else {}
    return Response({"poster_path": poster}, status=status_code, headers=headers)


@api_view(["PATCH"])
def update_movie(request, tmdb_id: int):
    """Direct PATCH route (also reachable via movie_detail's PATCH dispatch)."""
    return _update_movie_impl(request, tmdb_id)


# ---------------------------------------------------------------------------
# Manual watchlist management endpoints (new functionality)
# ---------------------------------------------------------------------------

@api_view(["POST"])
def add_to_watchlist(request):
    """POST /api/watchlist/add/ — manually add a movie or series to the watchlist.

    Request body:
        tmdb_id (int, required): the TMDb ID of the movie/series to add
        content_type (str, optional): "movie" (default) or "series"

    Idempotent per (user, movie) (#106): if the title already has a watchlist
    membership from any source (import or resolution), that row is reused and
    HTTP 200 is returned instead of creating a duplicate.

    Two phases (#112). Title metadata is published first, and stays even if the
    second phase fails. Membership, personal state and the refresh request then
    commit together, under the row lock, only for the ownership resolved here.
    Otherwise the response is 409 STALE_TITLE_IDENTITY (retry) or
    TITLE_IDENTITY_UNVERIFIED (a retry cannot help).
    """
    data = request.data if isinstance(request.data, dict) else {}
    tmdb_id = data.get("tmdb_id")
    if type(tmdb_id) is not int or tmdb_id <= 0:  # bool is an int subclass
        return Response({"error": "tmdb_id is required and must be a positive integer"}, status=400)

    content_type = data.get("content_type", "movie")
    if not isinstance(content_type, str) or content_type not in ("movie", "series"):
        return Response({"error": "content_type must be 'movie' or 'series'"}, status=400)

    try:
        movie, receipt = resolve_movie_for_association(tmdb_id, content_type=content_type)
    except Movie.DoesNotExist:
        return Response({"error": "Movie not found"}, status=404)
    except StaleTitleIdentity:
        return _title_identity_error("STALE_TITLE_IDENTITY", retryable=True)
    except UnverifiedTitleIdentity:
        return _title_identity_error("TITLE_IDENTITY_UNVERIFIED", retryable=False)
    except ProviderIdentityMismatch:
        logger.warning("TMDb identity mismatch for watchlist add %s", tmdb_id)
        return _provider_identity_error()
    except Exception as exc:
        logger.exception("Failed to resolve/create movie for tmdb_id=%s", tmdb_id)
        return Response({"error": f"Movie lookup failed: {exc}"}, status=502)

    # One logical membership per (user, movie): source is provenance, not
    # identity (#106). Reuse any existing row regardless of how the title
    # entered the watchlist (manual add, import, or ambiguity resolution).
    user = viewer_id(request)
    try:
        with transaction.atomic():
            movie = lock_publication_row(receipt)
            if movie is None:
                return _title_identity_error("STALE_TITLE_IDENTITY", retryable=True)
            watchlist_item, created = get_or_create_watchlist_membership(
                movie, user_id=user, source="manual"
            )
            watchlist_item.movie = movie
            if created:
                user_data, _ = UserMovieData.objects.get_or_create(
                    user_id=user,
                    movie=movie,
                    defaults={"is_watched": False},
                )
                # Event-driven refresh (Phase B): local insert in the same
                # transaction — the response never waits for a provider; the
                # budgeted refresh run drains it later.
                request_availability_refresh(
                    movie,
                    priority=RefreshPriority.WATCHLIST,
                    country=_active_country(request),
                    expected_revision=MovieIdentityRevision.objects.get(pk=receipt.revision_id),
                )

        if not created:
            return Response({
                "message": "Movie already in watchlist",
                "watchlist_item": WatchlistItemSerializer(
                    watchlist_item, context={"preference": build_preference(user)},
                ).data,
            })

        return Response({
            "message": "Movie added to watchlist",
            "watchlist_item": WatchlistItemSerializer(
                watchlist_item, context={"preference": build_preference(user)},
            ).data,
            "user_data": UserMovieDataSerializer(user_data).data,
        }, status=status.HTTP_201_CREATED)
    except Exception as exc:
        logger.exception("Failed to add movie to watchlist for tmdb_id=%s", tmdb_id)
        return Response({"error": f"Failed to add to watchlist: {exc}"}, status=502)

@api_view(["GET"])
def watched_list(request):
    """GET /api/watched/ — Paginated list of titles the user has watched."""
    user_id = viewer_id(request)

    def positive_int(name, default):
        raw = request.GET.get(name, str(default))
        try:
            return max(1, int(raw)) if raw.isdecimal() else default
        except ValueError:
            # Python also rejects decimal strings beyond its integer digit limit.
            return default

    page = positive_int("page", 1)
    page_size = min(positive_int("page_size", 24), 100)

    qs = UserMovieData.objects.filter(
        user_id=user_id, is_watched=True, movie__is_quarantined=False
    ).select_related("movie")

    # This endpoint is already scoped to watched rows. Keep the shared
    # watched selector semantics: "watched" and "all" are equivalent here,
    # while "unwatched" intersects this scope to an empty result.
    watched_filter = (request.GET.get("watched") or "all").strip().lower()
    if watched_filter == "unwatched":
        qs = qs.none()

    content_type = request.GET.get("content_type")
    if content_type in ("movie", "series"):
        qs = qs.filter(movie__content_type=content_type)

    search = (request.GET.get("search") or "").strip()
    if search:
        qs = qs.filter(title_search(search, "movie__"))

    total_count = qs.count()
    total_pages = max(1, (total_count + page_size - 1) // page_size)
    pagination = {
        "count": total_count,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "has_next": page < total_pages,
        "has_previous": page > 1,
    }
    start = (page - 1) * page_size
    # Avoid sending an arbitrarily large OFFSET to the database.
    if start >= total_count:
        return Response({"results": [], "pagination": pagination})

    # Isolate event aggregation from watchlist sources to avoid join fan-out.
    events = (
        MovieWatchEvent.objects.filter(user_id=user_id, movie_id=OuterRef("movie_id"))
        .order_by()
        .values("movie_id")
        .annotate(watch_count=Count("pk"), last_watched_at=Max("watched_date"))
    )
    qs = qs.annotate(
        watch_count=Coalesce(Subquery(events.values("watch_count")), 1),
        last_watched_at=Coalesce(Subquery(events.values("last_watched_at")), F("watched_date")),
        is_in_watchlist=Exists(
            WatchlistItem.objects.filter(user_id=user_id, movie_id=OuterRef("movie_id"))
        ),
    )
    sort = request.GET.get("sort", "last_watched")
    secondary_order = ("movie__title", "movie__tmdb_id")
    if sort == "title":
        qs = qs.order_by(*secondary_order)
    elif sort == "rating":
        qs = qs.order_by(F("rating").desc(nulls_last=True), *secondary_order)
    else:
        qs = qs.order_by(F("last_watched_at").desc(nulls_last=True), *secondary_order)

    watched_rows = list(qs[start:start + page_size])
    movies = [row.movie for row in watched_rows]
    preference = build_preference(user_id)
    country = request.GET.get("current_country") or request.GET.get("country") or preference.current_country or "US"
    evaluations, _ = apply_composable_filters(
        movies, {}, preference, current_country=country,
        refresh_states=refresh_states_for({movie.pk for movie in movies}),
    )
    watchability = {entry["movie"].pk: entry["watchability"].to_dict() for entry in evaluations}
    results = []
    for r in watched_rows:
        m = r.movie
        results.append({
            "movie": {
                "tmdb_id": m.tmdb_id,
                "title": display_title(m, preference),
                "year": m.year,
                "content_type": m.content_type,
                "poster_path": getattr(m, "poster_path", None),
            },
            "user_data": {
                "is_watched": r.is_watched,
                "rating": r.rating,
                "review": r.review,
                "watched_date": r.watched_date.isoformat() if r.watched_date else None,
            },
            "watch_count": r.watch_count,
            "watchability": watchability.get(m.pk),
            "last_watched_at": r.last_watched_at.isoformat() if r.last_watched_at else None,
            "is_in_watchlist": r.is_in_watchlist,
        })

    return Response({"results": results, "pagination": pagination})


def _queue_watched_refresh(receipt, revision, request) -> None:
    """Best-effort refresh request for a watch that has already committed.

    A separate transaction holds the Movie row lock while ownership is checked
    and the request is written, so ownership cannot move in between. A deleted,
    quarantined or changed title is skipped without capturing a revision.
    Failures are logged: the watch stands.
    """
    try:
        country = _active_country(request)
        with transaction.atomic():
            movie = lock_publication_row(receipt)
            if movie is None:
                return
            # Freshness-guarded (a title checked within the stale window
            # queues nothing); never-fetched titles bump to NEW. Local only.
            request_availability_refresh(
                movie,
                priority=RefreshPriority.WATCHED,
                country=country,
                expected_revision=revision,
            )
    except Exception:
        logger.exception("Failed to queue refresh for watched movie %s", receipt.movie_pk)


@api_view(["POST"])
def mark_movie_watched(request, tmdb_id: int):
    """POST /api/watched/<int:tmdb_id>/ — mark a title as watched.

    Use content_type=movie|series to identify the title when IDs collide.
    A title known only from recent search requires an explicit content type.

    Request body (optional):
        watched_date (str, optional): ISO date string (e.g., "2024-01-15")
        rating (float, optional): rating 1-10
        review (str, optional): review text
        rewatch (bool, optional): whether this is a rewatch (default false)

    Personal state and the watch event are written only for the ownership seen
    before the write transaction, with the Movie row locked first (#112).
    Otherwise the response is 409 STALE_TITLE_IDENTITY (retry) or
    TITLE_IDENTITY_UNVERIFIED (a retry cannot help).
    """
    content_type = request.query_params.get("content_type")
    movie, error = _resolve_movie_typed(tmdb_id, content_type)
    metadata = None
    if error is not None:
        if error.status_code != 404 or content_type not in ("movie", "series"):
            return error
        metadata = searched_title_metadata(tmdb_id, content_type)
        if metadata is None:
            return error

    user = viewer_id(request)
    data = request.data if isinstance(request.data, dict) else {}
    watched_date = data.get("watched_date")
    rating = data.get("rating")
    if rating is not None:
        try:
            rating = float(rating) if type(rating) in (int, float, str) else math.nan
        except (ValueError, OverflowError):
            rating = math.nan
        if not 1 <= rating <= 10:
            return Response(
                {"error": "rating must be a number from 1 to 10"},
                status=status.HTTP_400_BAD_REQUEST,
            )
    review = data.get("review")
    rewatch = data.get("rewatch", False)
    if isinstance(watched_date, str):
        from datetime import date

        try:
            watched_date_value = date.fromisoformat(watched_date)
        except ValueError:
            return Response(
                {"error": "watched_date must be an ISO date"},
                status=status.HTTP_400_BAD_REQUEST,
            )
    elif watched_date:
        watched_date_value = watched_date
    else:
        watched_date_value = timezone.now().date()

    try:
        snapshot = None
        if metadata is None:
            snapshot = capture_publication_snapshot(movie)
            if snapshot is None:
                return _refused_capture_error(movie)

        with transaction.atomic():
            # The Movie row is locked before any dependent row, as watchlist add
            # does. Writing personal state first deadlocks against it.
            if metadata is None:
                movie = lock_publication_row(snapshot)
                if movie is None:
                    return _title_identity_error("STALE_TITLE_IDENTITY", retryable=True)
            else:
                # The watch action, its events and the new local title commit together.
                title = metadata["title"][:255]
                movie, _ = Movie.objects.select_for_update().get_or_create(
                    tmdb_id=tmdb_id,
                    content_type=content_type,
                    defaults={
                        "title": title,
                        "canonical_title": title,
                        "year": metadata["year"],
                        "poster_path": metadata["poster_path"][:255],
                        "overview": metadata["overview"],
                    },
                )
                # Cover a quarantined row inserted while the search cache was read.
                if movie.is_quarantined:
                    return error
                snapshot = capture_publication_snapshot(movie)
                if snapshot is None:
                    refusal = _refused_capture_error(movie)
                    transaction.set_rollback(True)
                    return refusal
            revision = MovieIdentityRevision.objects.get(pk=snapshot.revision_id)

            # Get or create UserMovieData
            user_data, created = UserMovieData.objects.get_or_create(
                user_id=user,
                movie=movie,
                defaults={
                    "is_watched": True,
                    "rating": rating,
                    "review": review or "",
                    "watched_date": watched_date_value,
                    "updated_at": timezone.now(),
                },
            )

            if not created:
                # Update existing UserMovieData
                if watched_date:
                    user_data.watched_date = watched_date_value
                if rating is not None:
                    user_data.rating = rating
                if review is not None:
                    user_data.review = review
                user_data.is_watched = True

                user_data.updated_at = timezone.now()
                user_data.save()

            # Create watch event
            watch_event_data = {
                "user_id": user,
                "movie": movie,
                "rating": rating,
                "review": review or "",
                "rewatch": rewatch,
                "watched_date": watched_date_value,
            }

            # Add letterboxd_uri from UserMovieData if available
            if hasattr(user_data, 'letterboxd_uri') and user_data.letterboxd_uri:
                watch_event_data["letterboxd_uri"] = user_data.letterboxd_uri

            MovieWatchEvent.objects.update_or_create(
                user_id=user,
                movie=movie,
                watched_date=watch_event_data["watched_date"],
                letterboxd_uri=watch_event_data.get("letterboxd_uri", ""),
                defaults={
                    "rating": rating,
                    "review": review or "",
                    "rewatch": rewatch,
                },
            )

        # Refresh-on-watch, for the ownership the watch was recorded under. The
        # response never waits for a fetch.
        _queue_watched_refresh(snapshot, revision, request)

        return Response({
            "message": "Movie marked as watched",
            "user_data": UserMovieDataSerializer(user_data).data,
        })
    except Exception as exc:
        logger.exception("Failed to mark movie as watched for tmdb_id=%s", tmdb_id)
        return Response({"error": f"Failed to mark as watched: {exc}"}, status=502)


@api_view(["POST"])
def unmark_movie_watched(request, tmdb_id: int):
    """POST /api/unwatched/<int:tmdb_id>/ — unmark a movie as watched (remove from watched list).

    This removes the movie from the watched status but keeps it in watchlist.
    Use content_type=movie|series to identify the title when IDs collide.
    """
    movie, error = _resolve_movie_typed(tmdb_id, request.query_params.get("content_type"))
    if error is not None:
        return error

    try:
        with transaction.atomic():
            # Get UserMovieData for this movie
            user_data = UserMovieData.objects.get(user_id=viewer_id(request), movie=movie)

            # Update the watched status
            user_data.is_watched = False
            user_data.updated_at = timezone.now()
            # Only these fields: a full save could undo a rating saved meanwhile.
            user_data.save(update_fields=["is_watched", "updated_at"])

        return Response({
            "message": "Movie unmarked as watched",
            "user_data": UserMovieDataSerializer(user_data).data,
        })
    except UserMovieData.DoesNotExist:
        return Response({"error": "Movie not found in watchlist or not marked as watched"}, status=404)
    except Exception as exc:
        logger.exception("Failed to unmark movie as watched for tmdb_id=%s", tmdb_id)
        return Response({"error": f"Failed to unmark as watched: {exc}"}, status=502)


@api_view(["DELETE"])
def remove_from_watchlist(request, tmdb_id: int):
    """DELETE /api/watchlist/remove/<int:tmdb_id>/ — remove a movie from the watchlist.

    This only removes wishlist/watchlist membership. Watched state, ratings,
    reviews, and watch history are intentionally preserved. Lookup is typed
    when movie/series share a TMDb ID (#112).
    """
    movie, err = _resolve_movie_typed(tmdb_id, request.GET.get("content_type"))
    if err is not None:
        return err
    assert movie is not None  # err/movie are mutually exclusive

    try:
        with transaction.atomic():
            WatchlistItem.objects.filter(user_id=viewer_id(request), movie=movie).delete()

        return Response({
            "message": "Movie removed from watchlist",
        })
    except Exception as exc:
        logger.exception("Failed to remove movie from watchlist for tmdb_id=%s", tmdb_id)
        return Response({"error": f"Failed to remove from watchlist: {exc}"}, status=502)


# ---------------------------------------------------------------------------
# Google Interests importer endpoint
# ---------------------------------------------------------------------------


@api_view(["GET"])
def search_movie_matches(request, tmdb_id: int):
    """GET /api/movie/<tmdb_id>/search-matches/?q= — search TMDb for poster/title matches."""
    query = request.GET.get("q", "")
    if not query:
        return Response({"error": "q parameter is required"}, status=400)

    client = TMDbClient(settings.TMDB_API_KEY)
    try:
        results = client.search(query)
    except Exception as exc:
        return Response({"error": f"TMDb search failed: {exc}"}, status=502)

    return Response({
        "query": query,
        "results": [
            {
                "tmdb_id": r.tmdb_id,
                "title": r.title,
                "year": r.year,
                "poster_path": r.poster_path,
                "overview": r.overview,
                "rating": r.rating,
            }
            for r in results[:10]
        ],
    })


# ---------------------------------------------------------------------------
# Google Interests importer endpoint
# ---------------------------------------------------------------------------

@api_view(["POST"])
def google_interests_import(request):
    """POST /api/importers/google-interests/ — import Google Interests saved lists.

    Request body (JSON):
        cookies (dict, required): Google cookies keyed by cookie name, e.g.
            {"CONSENT": "...", "NID": "...", "SOCS": "..."}.
        urls (list[str], required): one or more Interest list page URLs.
        user_id (optional): accepted for compatibility and ignored; the import
            always belongs to the viewer.

    Returns the same import shape as the Letterboxd importer so the frontend
    watchlist UI can reuse it with a different source label.
    """
    from tracker.services.tmdb import TMDbClient

    data = request.data if isinstance(request.data, dict) else {}
    raw_cookies = data.get("cookies") or {}
    urls = data.get("urls") or []
    user_id = viewer_id(request)

    if not isinstance(raw_cookies, dict):
        return Response({"error": "cookies must be a JSON object (or omitted for public pages)"}, status=400)
    if not isinstance(urls, list) or not urls:
        return Response({"error": "urls list is required"}, status=400)

    cookies: dict[str, str] = {str(k): str(v) for k, v in raw_cookies.items() if v is not None}

    from tracker.services import google_interests as gi

    client = TMDbClient(settings.TMDB_API_KEY, timeout=3)
    all_resolved: list = []
    all_ambiguous: list = []
    all_skipped: list = []
    total_watchlist_count = 0

    for url in urls:
        url_stripped = (url or "").strip()
        if not url_stripped:
            continue
        try:
            # Follows Google's own pagination ("1-200 of 256") so a long list
            # imports completely instead of only its first chunk.
            html_pages = gi.fetch_list_pages(url_stripped, cookies=cookies)
        except Exception as exc:
            logger.warning("Google Interests fetch failed for %s: %s", url_stripped, exc)
            all_skipped.append({"url": url_stripped, "reason": f"fetch_failed: {exc}"})
            continue

        rows = []
        for html in html_pages:
            rows.extend(gi.parse_page(html, url_stripped))

        result = gi.import_interests(rows, client=client, user_id=user_id)
        if not rows:
            # Never report a silent 0/0/0: an empty parse means the page was
            # not a list we understand (consent page, empty list, untitled
            # cards) and the caller should see why.
            logger.warning("No titles parsed from %s", url_stripped)
            all_skipped.append(
                {
                    "url": url_stripped,
                    "reason": (
                        "no_items_found: page contained no list entries "
                        "(empty list, consent page, or cards without titles)"
                    ),
                }
            )
        all_resolved.extend(result.resolved)
        all_ambiguous.extend(result.ambiguous)
        all_skipped.extend(result.skipped)
        total_watchlist_count += result.watchlist_count

    return Response(
        {
            "resolved": WatchlistItemSerializer(all_resolved, many=True).data,
            "ambiguous": all_ambiguous,
            "skipped": all_skipped,
            "watchlist_count": total_watchlist_count,
        }
    )


# ---------------------------------------------------------------------------
# Letterboxd public-profile URL importer endpoint
# ---------------------------------------------------------------------------

@api_view(["POST"])
def letterboxd_url_import(request):
    """POST /api/importers/letterboxd-url/ — import a public Letterboxd URL.

    Request body (JSON):
        url (str, required): profile / watchlist / films URL, e.g.
            https://letterboxd.com/USERNAME/ or .../USERNAME/watchlist/
        type (str, optional): "watchlist" or "watched". Required when the URL
            is a bare profile URL; optional otherwise (the URL path wins only
            when ``type`` is omitted).
        user_id (optional): accepted for compatibility and ignored; the import
            always belongs to the viewer.

    Fetches public paginated HTML (no Letterboxd login/cookies), normalizes it
    into LetterboxdRow objects and reuses import_rows() — the exact same TMDb
    matching / ambiguity / idempotency behaviour as the CSV importer.

    Errors are application-level only: 400 for bad input, 404 for a missing
    profile/list, 502 for upstream Letterboxd failures (timeout, blocked,
    non-2xx). Raw exception traces are never returned.
    """
    data = request.data if isinstance(request.data, dict) else {}
    url = str(data.get("url") or "").strip()
    requested_type = str(data.get("type") or "").strip().lower()
    user_id = viewer_id(request)

    if not url:
        return Response({"error": "url is required"}, status=400)
    if requested_type and requested_type not in ("watchlist", "watched"):
        return Response(
            {"error": "type must be 'watchlist' or 'watched'"}, status=400
        )

    try:
        username, url_type = normalize_profile_url(url)
    except LetterboxdInvalidURLError as exc:
        return Response({"error": str(exc)}, status=400)

    file_type = requested_type or url_type
    if not file_type:
        return Response(
            {
                "error": "type is required for a bare profile URL — "
                "pass \"watchlist\" or \"watched\"."
            },
            status=400,
        )

    try:
        rows, pages_fetched = fetch_profile_rows(username, file_type)
    except LetterboxdProfileNotFound as exc:
        return Response({"error": str(exc)}, status=404)
    except LetterboxdFetchError as exc:
        return Response({"error": str(exc)}, status=502)
    except Exception:
        logger.exception("Letterboxd URL import failed for %s (%s)", url, file_type)
        return Response(
            {"error": "Letterboxd request failed. Try again later."}, status=502
        )

    client = TMDbClient(settings.TMDB_API_KEY, timeout=3)
    result = import_rows(rows, client=client, user_id=user_id)

    return Response(
        {
            "source": "letterboxd_url",
            "username": username,
            "import_type": file_type,
            "pages_fetched": pages_fetched,
            "rows_found": len(rows),
            "resolved": WatchlistItemSerializer(result.resolved, many=True).data,
            "ambiguous": result.ambiguous,
            "skipped": result.skipped,
            "watched_count": result.watched_count,
            "ratings_count": result.ratings_count,
            "reviews_count": result.reviews_count,
            "diary_events_count": result.diary_events_count,
        }
    )


def _unique_movie_for_tmdb(tmdb_id):
    """Numeric-only legacy reads fail closed when media namespaces overlap."""
    candidates = list(Movie.objects.visible().filter(tmdb_id=tmdb_id)[:2])
    return candidates[0] if len(candidates) == 1 else None
