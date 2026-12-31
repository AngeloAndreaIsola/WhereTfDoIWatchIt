"""Read-side assembly for ``GET /api/catalog/unified/``.

Three responsibilities, all deliberately outside the view:

- ``resolve_catalogue_scope`` — which halves a request asks for (official
  vs unofficial), derived from the ``providers=`` / ``provider_categories=``
  parameters and the provider taxonomy (major, bvod/free, scraper/unofficial,
  individual slugs);
- ``unofficial_catalogue_items`` — the unofficial half of the response,
  served through the availability catalogue read boundary
  (``ProviderCatalogueQueryService.list_unofficial``) over the canonical
  ``ProviderContent`` / ``ContentMapping`` tables and shaped to the API
  contract;
- ``matched_catalogue_items`` — official-service entries with a trusted
  mapping but no ``Movie`` record, shown with their last-seen date.

This module never reads ``tracker.ScrapedContentMapping``. Legacy scraper
rows reach this response only through the availability ingestion bridge
(``availability.services.legacy_ingest``), so the unified catalogue is a
pure read model: local canonical data only, no HTTP, no scraper execution,
no refresh — a stale row is answered as-is until the scheduled refresh
updates it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from django.db.models import Exists, OuterRef, Q, Subquery
from django.db.models.fields.json import KeyTextTransform
from django.utils import timezone

from availability.domain.enums import ContentType, OfferType
from availability.models import LEGACY_SCRAPER_SOURCE_SLUG, Offer, ProviderContent
from availability.services.catalogue_query import ProviderCatalogueQueryService
from availability.services.coverage import trusted_entry_mappings
from availability.services.normalize import normalize_content_type as _normalize_source_content_type

from ..models import Movie, Preference, Provider, ProviderCategory, UserMovieData
from .display_titles import display_title
from .filtering import cast_matches_actors, parse_actor_filters
from .identity_revisions import DISPLAY_TITLE_FIELDS

# Season and episode mappings carry their series' TMDb id.
MAPPING_TYPES_BY_MEDIA_TYPE = {
    ContentType.MOVIE: (ContentType.MOVIE,),
    ContentType.SERIES: (ContentType.SERIES, ContentType.SEASON, ContentType.EPISODE),
}

# Filters on facts that a stored catalogue entry does not carry.
UNANSWERABLE_FILTERS = (
    "genre", "genre_id", "score_min", "min_score", "rating_min",
    "duration_min", "duration_max", "audio_languages", "subtitle_languages", "quality",
)
ACCESS_FLAGS = ("watchable", "watchable_only", "included", "included_in_my_plan")


@dataclass(frozen=True)
class CatalogueScope:
    """Which halves of the unified response a request wants."""

    allowed_provider_slugs: Optional[set[str]]
    include_official: bool
    include_scraper: bool


def resolve_catalogue_scope(params) -> CatalogueScope:
    """Resolve ``providers=`` / ``provider_categories=`` into query scope.

    Categories map onto the provider taxonomy: ``major`` selects major
    providers, ``bvod``/``free`` the non-major BVOD set, ``scraper``/
    ``unofficial`` the scraper set, and any other value is taken as a raw
    provider category. When an explicit selection matches official providers
    only (or scraper providers only), only that half of the catalogue is
    queried — exactly the historical behavior of the endpoint.
    """
    raw_providers = params.get("providers") or params.get("provider") or ""
    raw_categories = params.get("provider_categories") or ""

    requested_slugs: set[str] = set()
    if raw_providers:
        for p in raw_providers.split(","):
            if p.strip():
                requested_slugs.add(p.strip().lower())

    if raw_categories:
        cats = [c.strip().lower() for c in raw_categories.split(",") if c.strip()]
        cat_providers = Provider.objects.filter(is_enabled=True)
        cat_slugs = set()
        for c in cats:
            if c == "major":
                cat_slugs.update(cat_providers.filter(is_major=True).values_list("slug", flat=True))
            elif c in ("bvod", "free"):
                cat_slugs.update(cat_providers.filter(category="bvod", is_major=False).values_list("slug", flat=True))
            elif c in ("scraper", "unofficial"):
                cat_slugs.update(cat_providers.filter(category="scraper").values_list("slug", flat=True))
            else:
                cat_slugs.update(cat_providers.filter(category=c).values_list("slug", flat=True))
        requested_slugs.update({s.lower() for s in cat_slugs})

    allowed_provider_slugs = requested_slugs if (raw_providers or raw_categories) else None

    # Determine whether official or scraper or both should be queried
    include_official = True
    include_scraper = True
    if allowed_provider_slugs is not None:
        official_providers = set(
            Provider.objects.filter(is_enabled=True)
            .filter(is_major=True)
            .values_list("slug", flat=True)
        ) | set(
            Provider.objects.filter(is_enabled=True, category__in=["bvod", "avod", "tvod", "fast"])
            .values_list("slug", flat=True)
        )
        scraper_providers = set(
            Provider.objects.filter(is_enabled=True, category="scraper")
            .values_list("slug", flat=True)
        )

        # Also include any provider matching allowed_provider_slugs
        matched_official = False
        matched_scraper = False

        for slug in allowed_provider_slugs:
            if slug in official_providers or Provider.objects.filter(slug__iexact=slug, category__in=["official", "bvod", "avod", "tvod", "fast"]).exists():
                matched_official = True
            if slug in scraper_providers or Provider.objects.filter(slug__iexact=slug, category="scraper").exists():
                matched_scraper = True

        # If user explicitly selected provider(s), only query matching source types
        if matched_official or matched_scraper:
            include_official = matched_official
            include_scraper = matched_scraper

    return CatalogueScope(
        allowed_provider_slugs=allowed_provider_slugs,
        include_official=include_official,
        include_scraper=include_scraper,
    )


def unofficial_catalogue_items(
    params,
    *,
    allowed_provider_slugs: Optional[set[str]],
    exclude_identities: Optional[set[tuple[int, str]]] = None,
    preference: Optional[Preference] = None,
) -> list[dict]:
    """The unofficial half of the unified catalogue, canonically sourced.

    Reads through ``ProviderCatalogueQueryService`` (local canonical
    ``ProviderContent`` / ``ContentMapping`` rows) and maps each entry onto
    the existing response shape, so the frontend contract is unchanged.
    ``exclude_identities`` carries typed identities already presented by the
    official half so one title never appears twice.

    Display follows the historical response: for a resolved title the
    ``Movie`` row wins (canonical title/year/poster/content type), for an
    unresolved one the scraped values do. The batched ``Movie`` lookup is
    the only extra query, and only runs when something resolved.
    """
    search = (params.get("q") or params.get("query") or "").strip()
    country = (params.get("country") or "").strip().upper()

    entries = ProviderCatalogueQueryService().list_unofficial(
        providers=allowed_provider_slugs,
        search=search or None,
        country=country or None,
        year_min=_digit(params.get("year_min")),
        year_max=_digit(params.get("year_max")),
        require_typed_mapping=True,
    )
    if exclude_identities:
        entries = [
            entry for entry in entries
            if identity_key(entry.tmdb_id, entry.content_type) not in exclude_identities
        ]
    movies = _movies_by_identity(entries)
    quarantined = {key for key, movie in movies.items() if movie.is_quarantined}
    entries = [entry for entry in entries
               if identity_key(entry.tmdb_id, entry.content_type) not in quarantined]

    def resolved_movie(entry):
        key = identity_key(entry.tmdb_id, entry.content_type)
        return movies.get(key) if key is not None else None

    actor_ids, actor_names = parse_actor_filters(params)
    if actor_ids or actor_names:
        entries = [
            entry
            for entry in entries
            if (movie := resolved_movie(entry)) is not None
            and cast_matches_actors(movie.cast, actor_ids, actor_names)
        ]
    return [
        _as_api_item(entry, resolved_movie(entry), preference)
        for entry in entries
    ]


def listable_matched_entries(entries, media_type):
    """The entries of one media type that the catalogue lists without a ``Movie``.

    The catalogue list and the ``entries_not_listed`` counter share this rule.
    Any ``Movie`` blocks the entry: a visible one is already listed, and a
    quarantined one must stay hidden.
    """
    mapping = trusted_entry_mappings().filter(
        content_type__in=MAPPING_TYPES_BY_MEDIA_TYPE[media_type],
    )
    movie = Movie.objects.filter(tmdb_id=OuterRef("mapped_tmdb_id"), content_type=media_type)
    return (
        entries.filter(
            content_type=media_type, currently_available=True, provider__is_enabled=True,
        )
        .exclude(provider__category=ProviderCategory.SCRAPER)
        .exclude(source__slug=LEGACY_SCRAPER_SOURCE_SLUG)
        .exclude(title="")
        .annotate(mapped_tmdb_id=Subquery(mapping.values("tmdb_id")[:1]))
        .filter(~Exists(movie), mapped_tmdb_id__gt=0)
    )


def unfiltered_matched_count(exclude_identities):
    """Count the matched tail when the requested page is entirely Movie rows."""
    total = 0
    for kind in MAPPING_TYPES_BY_MEDIA_TYPE:
        rows = listable_matched_entries(ProviderContent.objects.all(), kind)
        excluded = {key[0] for key in exclude_identities if key and key[1] == kind}
        if excluded:
            rows = rows.exclude(mapped_tmdb_id__in=excluded)
        total += rows.order_by().values('mapped_tmdb_id').distinct().count()
    return total


def matched_catalogue_items(params, *, allowed_provider_slugs, exclude_identities) -> list[dict]:
    """Matched titles without a ``Movie``: one item each, from the service that saw it last."""
    watched = _text(params, "watched", "watched_status")
    if watched == "watched" or _has_unanswerable_filter(params):
        return []
    slugs = allowed_provider_slugs
    if slugs is None and (service := _text(params, "service")):
        slugs = {slug.strip() for slug in service.split(",") if slug.strip()}
    providers = {
        provider.pk: provider for provider in Provider.objects.filter(is_enabled=True)
        if slugs is None or provider.slug.lower() in slugs
    }
    items: dict[tuple[int, str], dict] = {}
    for media_type in _media_types(params):
        for row in _matched_rows(params, media_type, providers):
            key = (row["mapped_tmdb_id"], str(media_type))
            year = row["release_date"].year if row["release_date"] else None
            if key in exclude_identities or not _year_matches(params, year):
                continue
            if key not in items:
                items[key] = _as_matched_item(
                    row, key, providers[row["provider_id"]],
                    is_watched=False if watched in ("unwatched", "all") else None,
                )
            item = items[key]
            item["year"] = item["year"] or year
            item["poster_path"] = item["poster_path"] or row["poster"] or ""
    return list(items.values())


def _matched_rows(params, media_type, providers):
    rows = listable_matched_entries(
        ProviderContent.objects.filter(provider__in=list(providers)), media_type,
    )
    if search := (params.get("q") or params.get("query") or "").strip():
        rows = rows.filter(title__icontains=search)
    if country := _text(params, "country").upper():
        now = timezone.now()
        # Read separately: joining offers on the computed number is very slow.
        offered = set(
            Offer.objects.filter(
                Q(available_from__isnull=True) | Q(available_from__lte=now),
                Q(available_until__isnull=True) | Q(available_until__gt=now),
                provider__in=list(providers), country__code=country, currently_available=True,
                content_type__in=MAPPING_TYPES_BY_MEDIA_TYPE[media_type],
            ).exclude(offer_type__in=(OfferType.RENT, OfferType.BUY))
            .values_list("provider_id", "tmdb_id")
        )
    rows = rows.order_by("-last_seen", "identity").values(
        "provider_id", "mapped_tmdb_id", "title", "release_date", "last_seen",
        poster=KeyTextTransform("poster", "metadata"),
    )
    if country:
        return [row for row in rows if (row["provider_id"], row["mapped_tmdb_id"]) in offered]
    return rows


def _as_matched_item(row, key, provider, *, is_watched) -> dict:
    tmdb_id, media_type = key
    return {
        "id": f"matched_{media_type}_{tmdb_id}",
        "tmdb_id": tmdb_id,
        "source": "matched",
        "source_indicator": provider.source_indicator,
        "title": row["title"],
        "year": None,
        "poster_path": "",
        "content_type": media_type,
        "provider": {
            "slug": provider.slug, "name": provider.name, "category": provider.category,
        },
        "watchability": None,
        "unofficial_details": None,
        "watch_url": None,
        "is_watched": is_watched,
        "last_seen": row["last_seen"],
    }


def _text(params, *names) -> str:
    return next((value for name in names if (value := params.get(name))), "").strip().lower()


def _media_types(params):
    requested = _text(params, "content_type", "type")
    requested = "series" if requested == "tv" else requested
    if requested in MAPPING_TYPES_BY_MEDIA_TYPE:
        return (ContentType(requested),)
    return tuple(MAPPING_TYPES_BY_MEDIA_TYPE)


def _year_matches(params, year) -> bool:
    exact = _digit(params.get("year"))
    if exact is not None:
        return year == exact
    low = _digit(params.get("year_min") or params.get("year_start"))
    high = _digit(params.get("year_max") or params.get("year_end"))
    if year is None:
        return low is None and high is None
    return (low is None or year >= low) and (high is None or year <= high)


def _has_unanswerable_filter(params) -> bool:
    access = {part.strip() for part in _text(params, "access", "access_type").split(",")} - {""}
    return (
        any((params.get(name) or "").strip() for name in UNANSWERABLE_FILTERS)
        or any(parse_actor_filters(params))
        or any(params.get(name) in ("true", "1") for name in ACCESS_FLAGS)
        or _text(params, "availability_status", "status") not in ("", "all")
        or bool(access and "all" not in access)
    )


def _digit(value) -> Optional[int]:
    if value is None or not str(value).isdigit():
        return None
    return int(value)


def identity_media_type(value) -> Optional[str]:
    """Normalize a media type for identity comparisons.

    Only movie/series identify a title. Season and episode rows describe a
    series' children, and an unknown token is not evidence of either kind, so
    both are deliberately unresolved rather than guessed.
    """
    try:
        normalized = _normalize_source_content_type(str(value or ""))
    except (TypeError, ValueError):
        return None
    if normalized in (ContentType.MOVIE, ContentType.SERIES):
        return str(normalized)
    return None


def identity_key(tmdb_id, content_type) -> Optional[tuple[int, str]]:
    """The full identity of a catalogue row: ``(tmdb_id, media_type)``.

    TMDb assigns movie and TV ids from separate namespaces while
    ``Movie`` stores the typed identity. An id without a known media type is
    therefore not an identity and must never inherit another title's state.
    """
    media_type = identity_media_type(content_type)
    if media_type is None:
        return None
    try:
        parsed_id = int(tmdb_id)
    except (TypeError, ValueError):
        return None
    if parsed_id <= 0:
        return None
    return (parsed_id, media_type)


def watched_identity_keys(items, *, user_id: int = 1) -> set[tuple[int, str]]:
    """Batched watched-state lookup for unofficial catalogue rows.

    Returns the identities (id + media type) this user has actually watched.
    One query regardless of the number of rows, and no lookup at all for rows
    with a missing or invalid media type.
    """
    keys = {identity_key(item.get("tmdb_id"), item.get("content_type")) for item in items}
    keys.discard(None)
    if not keys:
        return set()
    rows = UserMovieData.objects.filter(
        user_id=user_id, is_watched=True, movie__tmdb_id__in={key[0] for key in keys}
    ).values_list("movie__tmdb_id", "movie__content_type")
    watched: set[tuple[int, str]] = set()
    for tmdb_id, raw_type in rows:
        media_type = identity_media_type(raw_type)
        if media_type is not None:
            watched.add((tmdb_id, media_type))
    return watched


def _movies_by_identity(entries) -> dict[tuple[int, str], Movie]:
    """One batched ``Movie`` lookup keyed by full identity, never id alone."""
    keys = {
        identity_key(entry.tmdb_id, entry.content_type)
        for entry in entries
    }
    keys.discard(None)
    if not keys:
        return {}
    movies = Movie.objects.filter(
        tmdb_id__in={key[0] for key in keys}
    ).only("tmdb_id", "title", "year", "poster_path", "content_type", "cast", "is_quarantined",
           "title_is_override", *DISPLAY_TITLE_FIELDS)
    resolved: dict[tuple[int, str], Movie] = {}
    for movie in movies:
        media_type = identity_media_type(movie.content_type)
        if media_type is not None:
            resolved[(movie.tmdb_id, media_type)] = movie
    return resolved


def _as_api_item(entry, movie: Optional[Movie] = None, preference: Optional[Preference] = None) -> dict:
    """Shape one canonical entry to the unified catalogue response contract.

    ``movie`` is the resolved ``Movie`` (if any); when present it supplies
    the display fields exactly as the legacy response did — a resolved title
    shows its canonical name, year, poster and type, never the scraped
    string.
    """
    if movie is not None:
        title = display_title(movie, preference)
        year = movie.year
        poster_path = movie.poster_path
        content_type = movie.content_type
    else:
        title = entry.title
        year = entry.year
        poster_path = entry.poster_path
        content_type = entry.content_type

    return {
        "id": f"scraper_{entry.content_id}",
        "tmdb_id": entry.tmdb_id,
        "source": "scraper",
        "source_indicator": entry.source_indicator or "Scraper",
        "title": title,
        "year": year,
        "poster_path": poster_path,
        "content_type": content_type,
        "provider": {
            "slug": entry.provider,
            "name": entry.provider_name,
            "category": entry.provider_category,
        },
        "watchability": None,
        "unofficial_details": {
            "scraped_url": entry.provider_url,
            "confidence_score": entry.confidence if entry.confidence is not None else 0.0,
            "is_confirmed": entry.match_method == "manual",
            "audio_languages": list(entry.audio_languages),
            "subtitle_languages": list(entry.subtitle_languages),
        },
        "watch_url": entry.provider_url,
    }
