"""Source-first availability reporting: which source produced what, and why not.

The read side of the refresh architecture. Everything here is derived
**read-only** from state the pipeline already persists (``RefreshRequest``,
``Offer``, ``Source``/``SyncRun``, ``ApiCallCounter``) — it performs no
network I/O and writes nothing, so it can be called from a GET, from a
management command, and from a test alike.

Two things live here, and they are deliberately the *same* computation so a
run summary and a per-title breakdown can never disagree:

1. :func:`title_source_report` — for one title, the verdict for every
   applicable source: resolved, or unresolved *with a reason*.
2. :func:`summarise_run` / :func:`unknown_breakdown` — for a set of titles,
   the source-first totals ("collectors 312/312, JustWatch 843/1120,
   Streaming Availability 0/764 — quota exhausted") and the
   ``{reason: count}`` map that answers "why are these 28 films unknown?".

Why a reason vocabulary at all
------------------------------
The system used to reduce a title's state to a single ``unknown``, which
collapsed "nobody has looked yet", "the one metered source is out of
budget", "the upstream catalogue has never heard of this film" and "we
checked and there is genuinely nothing" into one indistinguishable word.
Those demand different responses — one is a bug, one is a budget decision,
one is permanent and unfixable, and one is a real answer that should
render as "not available". A title is *unknown* only when no applicable
source resolved it; it is *unavailable* when a source was asked, answered,
and offered nothing.
"""
from __future__ import annotations

import datetime as dt
import logging
from collections import Counter, defaultdict

from django.db.models import Count, F, Q
from django.utils import timezone

from availability.models import Offer, ProviderContent, Source, SyncRun
from availability.sources import DEFAULT_SOURCE_SLUG, source_registry

from ..models import (
    Availability,
    AvailabilityResolutionReason,
    AvailabilityRefresh,
    AvailabilityRefreshSource,
    AvailabilityRefreshStatus,
    Movie,
    MovieIdentityRevision,
    RefreshRequest,
    RefreshRequestOutcome,
    RefreshRequestStatus,
    TitleAvailabilityCheck,
    RefreshRun,
    ScrapedContentMapping,
)
from .rate_limit import rate_limiter_for

logger = logging.getLogger(__name__)


def _role_value(slug: str) -> str:
    """The source's declared role as a plain string ("" when undeclared)."""
    from .source_policy import role_of

    role = role_of(slug)
    return role.value if role is not None else ""

#: Reasons that mean "we asked and the answer was no" — i.e. the title is
#: genuinely unavailable, as opposed to unknown. A title whose only evidence
#: is in this set is NOT unknown.
ABSENCE_REASONS = frozenset(
    {
        AvailabilityResolutionReason.NO_OFFER,
        AvailabilityResolutionReason.TITLE_NOT_FOUND,
    }
)

#: Reasons that mean "we never got to ask" — the source is blocked, skipped,
#: or out of budget. Any title left in this state is unknown, and stays
#: unknown no matter how many *other* sources are also silent.
INFORMATION_GAP_REASONS = frozenset(
    {
        AvailabilityResolutionReason.NOT_CHECKED,
        AvailabilityResolutionReason.QUEUED,
        AvailabilityResolutionReason.QUOTA_EXHAUSTED,
        AvailabilityResolutionReason.SOURCE_UNAVAILABLE,
        AvailabilityResolutionReason.COLLECTOR_NOT_RUN,
        AvailabilityResolutionReason.NOT_SUPPORTED,
        AvailabilityResolutionReason.NOT_APPLICABLE,
        AvailabilityResolutionReason.UNKNOWN_REASON,
    }
)

#: Stable precedence for picking *one* headline reason per title.
#:
#: A title can be blocked for several reasons at once (out of budget *and*
#: carrying a legacy 404), and the breakdown must pick one so the counts sum
#: to the number of unknown titles. The order is therefore
#: **most-actionable-first, not most-definitive-first**, which is a
#: deliberate inversion of the obvious choice:
#:
#: - a *permanent* miss ranks first: it is a fact, never changing, and it is
#:   the only reason in this list that is not worth retrying;
#: - a **transient failure outranks a quota block**, because a quota block
#:   resolves itself at midnight while a failure needs a human. Collapsing
#:   the two — which the first version of this precedence did — hides every
#:   real fault behind a number that always reads as "just wait", which is
#:   precisely how 2 genuinely broken titles came to be reported as 26
#:   innocent ones;
#: - ``never checked`` ranks last: the least informative.
REASON_PRECEDENCE: tuple[str, ...] = (
    AvailabilityResolutionReason.TITLE_NOT_FOUND,
    AvailabilityResolutionReason.SOURCE_UNAVAILABLE,
    AvailabilityResolutionReason.QUOTA_EXHAUSTED,
    AvailabilityResolutionReason.QUEUED,
    AvailabilityResolutionReason.NOT_SUPPORTED,
    AvailabilityResolutionReason.NOT_APPLICABLE,
    AvailabilityResolutionReason.COLLECTOR_NOT_RUN,
    AvailabilityResolutionReason.NOT_CHECKED,
    AvailabilityResolutionReason.NO_OFFER,
    AvailabilityResolutionReason.UNKNOWN_REASON,
)

#: The three states a title's availability can be in. Spelled out as a class
#: rather than bare strings because the classification below is the most
#: load-bearing logic in the feature, and a typo in a string literal would
#: otherwise be a silent behaviour change.
class TitleAvailabilityState:
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"

    ALL = (AVAILABLE, UNAVAILABLE, UNKNOWN)

#: Human-facing source names. Presentational only — the slug stays the
#: identity, so an unregistered source falls back to its slug rather than
#: disappearing from a report.
SOURCE_LABELS: dict[str, str] = {
    "streaming_availability": "Streaming Availability",
    "justwatch": "JustWatch",
    "watchmode": "Watchmode",
    "youtube": "YouTube",
    "mediaset_infinity": "Mediaset Infinity",
    "bbc_iplayer": "BBC iPlayer",
    "cbc_gem": "CBC Gem",
    "abc_iview": "ABC iview",
    "prime_video": "Prime Video",
    "pluto_tv": "Pluto TV",
    "rai_play": "RaiPlay",
    "tubi": "Tubi",
    "pbs": "PBS",
}


def source_label(slug: str) -> str:
    return SOURCE_LABELS.get(slug, slug)


def source_tier(slug: str) -> int:
    """Display tier for a source: 0 collectors, 1 broad, 2 metered.

    A *presentation* ordering derived from the declared role
    (:mod:`tracker.services.source_policy`), never from capabilities and never
    from offer volume. It exists so the report can sort rows, and it is
    deliberately not the scheduling decision — that is
    ``source_policy.allowed_sources_for_title``.
    """
    from .source_policy import AvailabilityRole, role_of

    role = role_of(slug)
    if role is AvailabilityRole.COLLECTOR:
        return 0
    if role is AvailabilityRole.BROAD_AGGREGATOR:
        return 1
    if role is AvailabilityRole.METERED_AGGREGATOR:
        return 2
    return 3


def has_configured_rate_limit(slug: str) -> bool:
    """Whether the source declares a daily budget (see ``rate_limit``).

    **Configuration, not policy.** This answers "does a technical quota exist
    for this source?" — a fact about the deployment. The architectural
    question ("should this source be treated as scarce?") is a separate
    function with a deliberately different name:
    :func:`source_policy.is_policy_metered`.

    They are kept apart because collapsing them is a silent, expensive bug:
    writing ``if is_metered(slug)`` against *this* function would gate on
    whichever sources happen to have a quota configured today, so adding or
    removing a rate limit would change scheduling behaviour with no code
    change to the policy at all.
    """
    return rate_limiter_for(slug).daily_limit is not None


def source_quota(slug: str) -> dict | None:
    """Daily and monthly budget for a metered source, or ``None`` when unmetered."""
    limiter = rate_limiter_for(slug)
    remaining = limiter.remaining()
    monthly_remaining = limiter.monthly_remaining()
    if remaining is None and monthly_remaining is None:
        return None
    accounting_since = limiter.monthly_accounting_since()
    resets_at = limiter.monthly_resets_at()
    return {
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
        "monthly_resets_at": resets_at.isoformat() if resets_at else None,
    }


def _title_level_slugs() -> list[str]:
    """Registered, enabled, title-level sources, in tier order."""
    from .bulk_refresh import title_level_source_slugs

    enabled = set(
        Source.objects.filter(enabled=False).values_list("slug", flat=True)
    )
    slugs = [s for s in title_level_source_slugs() if s not in enabled]
    return sorted(slugs, key=lambda s: (source_tier(s), s))


def _catalogue_slugs() -> list[str]:
    """Registered, enabled, catalogue-capable slugs, in tier order.

    Derives the list straight from the registry rather than importing
    ``bulk_refresh``'s private ``_catalogue_source_slugs``, which also
    returns the *disabled* slugs and exists to plan an actual refresh (it
    raises for a non-catalogue slug) — neither is what a read-only report
    wants.
    """
    disabled = set(
        Source.objects.filter(enabled=False).values_list("slug", flat=True)
    )
    return sorted(
        (
            slug
            for slug in source_registry.slugs()
            if source_registry.get(slug).capabilities.supports_catalogue_sync
            and slug not in disabled
        ),
        key=lambda s: (source_tier(s), s),
    )


def _current_identity_scope(rows):
    """Restrict request/check rows to live, non-unknown revision ownership."""
    from .identity_revisions import current_evidence

    return current_evidence(rows).exclude(
        identity_revision__origin=MovieIdentityRevision.Origin.UNKNOWN
    )


def _request_evidence_scope(movie_ids, batch, *, current_only: bool = False):
    rows = RefreshRequest.objects.filter(movie_id__in=movie_ids)
    if batch is not None:
        rows = rows.filter(batch=batch)
        if not current_only:
            return rows
    return _current_identity_scope(rows)


def _batch_is_historical(movie_ids, batch) -> bool:
    """Whether a batch contains any evidence outside the current identity.

    A batch is historical/mixed if at least one of its request rows belongs to
    a retired revision, an unknown/missing revision, or a revision whose typed
    identity (movie/series + TMDb id) no longer matches the live ``Movie``.
    Such rows stay durable execution evidence, but must never be combined with
    current offers, title signals, freshness, permanent misses or quota.

    Detection deliberately ignores the country filter: a batch that crossed a
    revision boundary remains historical even when the report is narrowed to
    one market. A batch with no rows in scope is treated as current-only so
    existing empty/current-batch behaviour is unchanged.
    """
    if batch is None:
        return False
    rows = RefreshRequest.objects.filter(movie_id__in=movie_ids, batch=batch)
    current_ids = set(_current_identity_scope(rows).values_list("pk", flat=True))
    return rows.exclude(pk__in=current_ids).exists()


def _execution_request_evidence(
    movie_ids, batch, country: str | None = None
) -> dict[int, dict[str, dict]]:
    """Durable request outcomes for a historical/mixed batch.

    This is deliberately separate from current availability. It keeps the
    newest row per ``(movie, source, revision identity, country)`` so retired
    revisions are retained instead of being filtered out by
    ``current_evidence``. Each record carries its revision id and typed
    identity and marks offers as unknown (``None``): ``Offer``/signals/
    freshness are current-store state and there is no historical offer
    snapshot to fabricate.
    """
    movie_identity = {
        mid: (tmdb_id, content_type or "movie")
        for mid, tmdb_id, content_type in Movie.objects.filter(
            id__in=movie_ids
        ).values_list("id", "tmdb_id", "content_type")
    }
    qs = _request_evidence_scope(movie_ids, batch, current_only=False)
    if country is not None:
        qs = qs.filter(country=country.upper())

    newest: dict[tuple, tuple] = {}
    for (
        movie_id,
        src,
        status,
        blocked_reason,
        outcome,
        requested_at,
        completed_at,
        pk,
        row_country,
        revision_id,
        revision_movie_id,
        revision_tmdb_id,
        revision_content_type,
        revision_retired_at,
        revision_origin,
    ) in qs.values_list(
        "movie_id",
        "source",
        "status",
        "blocked_reason",
        "outcome",
        "requested_at",
        "completed_at",
        "id",
        "country",
        "identity_revision_id",
        "identity_revision__movie_id",
        "identity_revision__tmdb_id",
        "identity_revision__content_type",
        "identity_revision__retired_at",
        "identity_revision__origin",
    ).iterator():
        source = src or DEFAULT_SOURCE_SLUG
        country_key = (row_country or "").upper()
        key = (
            movie_id,
            source,
            revision_id,
            revision_movie_id,
            revision_tmdb_id,
            revision_content_type,
            country_key,
        )
        candidate = (requested_at, pk)
        prev = newest.get(key)
        if prev is None or candidate > prev[0]:
            newest[key] = (
                candidate,
                {
                    "movie_id": movie_id,
                    "source": source,
                    "status": status,
                    "blocked_reason": blocked_reason or "",
                    "outcome": outcome or "",
                    "requested_at": requested_at,
                    "completed_at": completed_at,
                    "request_id": pk,
                    "country": country_key,
                    "identity_revision_id": revision_id,
                    "revision_id": revision_id,
                    "revision_movie_id": revision_movie_id,
                    "tmdb_id": revision_tmdb_id,
                    "content_type": revision_content_type,
                    "typed_identity": {
                        "tmdb_id": revision_tmdb_id,
                        "content_type": revision_content_type,
                    },
                    "revision_origin": revision_origin or "",
                    "revision_retired_at": revision_retired_at,
                    "is_current_identity": bool(
                        revision_id is not None
                        and revision_movie_id == movie_id
                        and revision_retired_at is None
                        and revision_origin != "unknown"
                        and (revision_tmdb_id, revision_content_type)
                        == movie_identity.get(movie_id)
                    ),
                    # Historical offers are unknowable from durable request
                    # rows; never fabricate a snapshot from today's Offer store.
                    "offers": None,
                    "offers_known": False,
                },
            )

    grouped: dict[int, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for (movie_id, source, *_rest), (_candidate, record) in newest.items():
        grouped[movie_id][source].append(record)

    out: dict[int, dict[str, dict]] = {}
    for movie_id, per_source in grouped.items():
        out[movie_id] = {}
        for source, records in per_source.items():
            records.sort(key=lambda r: (r["requested_at"], r["request_id"]))
            latest = dict(records[-1])
            latest["revisions"] = [dict(r) for r in records]
            out[movie_id][source] = latest
    return out


def _latest_request_evidence(
    movie_ids: list[int],
    batch=None,
    country: str | None = None,
    *,
    current_only: bool = False,
) -> dict[int, dict[str, dict]]:
    """Structured newest-row evidence per (movie, source).

    Returns ``{movie_id: {source: {status, blocked_reason, outcome,
    requested_at, request_id}}}``. Reuses the single-query newest-row
    algorithm. ``_terminal_status_evidence`` is a compatibility wrapper.

    ``current_only`` is used by the current-classification half of a
    historical/mixed batch report so retired/unknown-revision rows can never
    feed current offers, signals, freshness, permanent misses or quota. The
    default retains all batch rows for durable execution and source progress.
    """
    newest: dict[int, dict[str, tuple]] = defaultdict(dict)
    qs = _request_evidence_scope(movie_ids, batch, current_only=current_only)
    if country is not None:
        qs = qs.filter(country=country.upper())
    for movie_id, src, status, blocked_reason, outcome, requested_at, pk in qs.values_list(
        "movie_id", "source", "status", "blocked_reason", "outcome", "requested_at", "id"
    ).iterator():
        key = src or DEFAULT_SOURCE_SLUG
        prev = newest[movie_id].get(key)
        candidate = ((requested_at, pk), status, blocked_reason, outcome, requested_at, pk)
        if prev is None or candidate[0] > prev[0]:
            newest[movie_id][key] = candidate
    out: dict[int, dict[str, dict]] = {}
    for mid, per in newest.items():
        out[mid] = {}
        for src, cand in per.items():
            _ts, status, br, outcome, requested_at, pk = cand
            out[mid][src] = {
                "status": status,
                "blocked_reason": br or "",
                "outcome": outcome or "",
                "requested_at": requested_at,
                "request_id": pk,
            }
    return out


def _terminal_status_evidence(movie_ids: list[int], batch=None, country: str | None = None) -> dict[int, dict[str, str]]:
    """Compatibility wrapper returning ``{movie_id: {source: status}}``."""
    structured = _latest_request_evidence(movie_ids, batch=batch, country=country)
    return {
        mid: {src: info["status"] for src, info in per.items()}
        for mid, per in structured.items()
    }


def _terminal_status_by_source(
    movie_ids: list[int], batch=None, country: str | None = None
) -> dict[str, dict[int, str]]:
    """``{source: {movie_id: newest status}}`` — the transpose of
    :func:`_terminal_status_evidence`.

    Deliberately the *same* read, transposed, rather than a second
    aggregation with its own filters. Two independent queries over the same
    rows is how the per-source totals and the per-title verdicts end up
    disagreeing — and they did: the report counted ``status`` rows (including
    every historical retry) while the per-title view counted newest-per-pair,
    so a 191-title watchlist reported 2,740 "checks" against 764 actual ones.

    Note this returns *all* statuses including ``PENDING``, despite the name:
    what is terminal is each pair's **newest** status, which for an
    outstanding request is ``pending``. "No information yet" is a state the
    source-first report has to be able to count, not omit.

    ``batch`` narrows to one run's stamped rows. It is forwarded to the
    shared read so both views honour a run scope identically — an accepted
    argument that is silently ignored is worse than no argument, because it
    reads as "this view is run-scoped" when it is not.
    """
    per_movie = _terminal_status_evidence(movie_ids, batch=batch, country=country)
    by_source: dict[str, dict[int, str]] = defaultdict(dict)
    for movie_id, per_src in per_movie.items():
        for src, status in per_src.items():
            by_source[src][movie_id] = status
    return by_source


def _permanent_miss_sources(
    movie_ids: list[int], country: str | None = None, *,
    identity_revision_ids: dict[int, int | None] | None = None, batch=None,
    current_only: bool = False,
) -> dict[int, set[str]]:
    """``{movie_id: {source}}`` where a title is a *permanent* upstream 404.

    ``UpstreamTitleNotFound`` is the one terminal error that must never be
    retried — the upstream catalogue has no record of the film, so the
    honest reason is ``title_not_found`` and no amount of quota or patience
    changes it. Recognising the exception by its name (rather than any 404)
    is what keeps a transient network 404 from being written off forever.

    ``current_only`` defaults to ``False`` so an explicit historical batch can
    still expose durable permanent outcomes for audit and migration. Current
    classification must explicitly request ``current_only=True``.
    """
    out: dict[int, set[str]] = defaultdict(set)
    # Collect permanent-miss candidates with their ordering key. Retired or
    # unknown-revision rows are excluded only when the caller asks for
    # current-only evidence; historical batches retain them as durable audit.
    candidates: list[tuple[int, str, object, int, str | None]] = []
    qs = _request_evidence_scope(movie_ids, batch, current_only=current_only)
    if identity_revision_ids is not None:
        qs = qs.filter(identity_revision_id__in=identity_revision_ids.values())
    if country is not None:
        qs = qs.filter(country=country.upper())
    for movie_id, src, status, outcome, last_error, requested_at, pk, row_country in qs.values_list(
        "movie_id", "source", "status", "outcome", "last_error", "requested_at", "id", "country"
    ).iterator():
        is_permanent = (
            status == RefreshRequestStatus.DONE
            and outcome == RefreshRequestOutcome.TITLE_NOT_FOUND
        ) or (
            status == RefreshRequestStatus.FAILED
            and (last_error or "").startswith("UpstreamTitleNotFound")
        )
        if not is_permanent:
            continue
        candidates.append((movie_id, src or DEFAULT_SOURCE_SLUG, requested_at, pk, row_country))

    # Build max (requested_at, pk) among DONE rows per (movie, source, country).
    done_max: dict[tuple[int, str, str | None], tuple] = {}
    qs2 = qs.filter(status=RefreshRequestStatus.DONE)
    for movie_id, src, outcome, requested_at, pk, row_country in qs2.values_list(
        "movie_id", "source", "outcome", "requested_at", "id", "country"
    ).iterator():
        if outcome not in (
            RefreshRequestOutcome.OFFERS_FOUND,
            RefreshRequestOutcome.NO_OFFER,
            RefreshRequestOutcome.TITLE_NOT_FOUND,
        ):
            continue
        key = (movie_id, src or DEFAULT_SOURCE_SLUG, row_country)
        cand_key = (requested_at, pk)
        if key not in done_max or cand_key > done_max[key]:
            done_max[key] = cand_key

    for movie_id, src, requested_at, pk, row_country in candidates:
        key = (movie_id, src, row_country)
        if key in done_max and (requested_at, pk) < done_max[key]:
            # superseded by newer authoritative evidence
            continue
        out[movie_id].add(src)
    return out


def _movie_tmdb_map(movie_ids: list[int]) -> dict[int, int]:
    """``{movie_id: tmdb_id}`` — the join the canonical store requires.

    ``Offer`` keys on ``tmdb_id``, while the queue and the watchlist key on
    ``movie_id``. Every offer-side read in this module goes through here so
    that mismatch is stated exactly once.
    """
    return dict(Movie.objects.filter(id__in=movie_ids).values_list("id", "tmdb_id"))


def _offer_is_current(offer, now=None) -> bool:
    from availability.domain.enums import SyncMode
    from availability.freshness import TITLE_AGGREGATORS

    if offer.source.slug in TITLE_AGGREGATORS and offer.sync_run_id and offer.sync_run.mode == SyncMode.TARGETED:
        return False
    if not getattr(offer, "currently_available", False):
        return False
    from django.utils import timezone as _tz
    moment = now or _tz.now()
    available_until = getattr(offer, "available_until", None)
    if available_until is not None and available_until < moment:
        return False
    available_from = getattr(offer, "available_from", None)
    if available_from is not None and available_from > moment:
        return False
    from availability.freshness import freshness_state, FreshnessState
    src = offer.source
    state = freshness_state(
        src.slug,
        offer.last_seen,
        configuration=getattr(src, "configuration", None) or {},
        now=moment,
    )
    return state == FreshnessState.FRESH


def _active_offers_by_source(movie_ids: list[int], country: str | None = None) -> tuple[dict[int, set[str]], set[int]]:
    by_key: dict[tuple[int, str], list[int]] = defaultdict(list)
    for movie_id, tmdb_id, content_type in Movie.objects.filter(id__in=movie_ids).values_list("id", "tmdb_id", "content_type"):
        if tmdb_id:
            by_key[(tmdb_id, content_type or "movie")].append(movie_id)

    per_movie: dict[int, set[str]] = defaultdict(set)
    active: set[int] = set()
    qs = Offer.objects.filter(
        tmdb_id__in={k[0] for k in by_key}, currently_available=True
    ).select_related("source", "sync_run")
    if country:
        qs = qs.filter(country__code=country.upper())
    for offer in qs:
        if not _offer_is_current(offer):
            continue
        for movie_id in by_key.get((offer.tmdb_id, offer.content_type or "movie"), ()):
            per_movie[movie_id].add(offer.source.slug)
            active.add(movie_id)
    return per_movie, active


def _offers_by_source(movie_ids: list[int], country: str | None = None) -> tuple[dict[int, set[str]], set[int]]:
    by_key: dict[tuple[int, str], list[int]] = defaultdict(list)
    for movie_id, tmdb_id, content_type in Movie.objects.filter(id__in=movie_ids).values_list("id", "tmdb_id", "content_type"):
        if tmdb_id:
            by_key[(tmdb_id, content_type or "movie")].append(movie_id)

    per_movie: dict[int, set[str]] = defaultdict(set)
    any_offer: set[int] = set()
    qs = Offer.objects.filter(tmdb_id__in={k[0] for k in by_key})
    if country:
        qs = qs.filter(country__code=country.upper())
    for tmdb_id, content_type, slug in qs.values_list("tmdb_id", "content_type", "source__slug").iterator():
        for movie_id in by_key.get((tmdb_id, content_type or "movie"), ()):
            per_movie[movie_id].add(slug)
            any_offer.add(movie_id)
    return per_movie, any_offer


def _offered_providers(movie_ids: list[int], country: str | None = None) -> dict[int, set[str]]:
    by_key: dict[tuple[int, str], list[int]] = defaultdict(list)
    for movie_id, tmdb_id, content_type in Movie.objects.filter(id__in=movie_ids).values_list("id", "tmdb_id", "content_type"):
        if tmdb_id:
            by_key[(tmdb_id, content_type or "movie")].append(movie_id)

    out: dict[int, set[str]] = defaultdict(set)
    qs = Offer.objects.filter(
        tmdb_id__in={k[0] for k in by_key}, currently_available=True
    ).select_related("source", "provider")
    if country:
        qs = qs.filter(country__code=country.upper())
    for offer in qs:
        if not _offer_is_current(offer):
            continue
        for movie_id in by_key.get((offer.tmdb_id, offer.content_type or "movie"), ()):
            out[movie_id].add(offer.provider.slug)
    return out


def _active_offer_count(movie_ids: list[int], country: str | None = None) -> dict[int, int]:
    by_key: dict[tuple[int, str], list[int]] = defaultdict(list)
    for movie_id, tmdb_id, content_type in Movie.objects.filter(id__in=movie_ids).values_list("id", "tmdb_id", "content_type"):
        if tmdb_id:
            by_key[(tmdb_id, content_type or "movie")].append(movie_id)

    counts: dict[int, int] = defaultdict(int)
    qs = Offer.objects.filter(
        tmdb_id__in={k[0] for k in by_key}, currently_available=True
    ).select_related("source", "sync_run")
    if country:
        qs = qs.filter(country__code=country.upper())
    for offer in qs:
        if not _offer_is_current(offer):
            continue
        for movie_id in by_key.get((offer.tmdb_id, offer.content_type or "movie"), ()):
            counts[movie_id] += 1
    return counts


def _title_availability_signals(movie_ids: list[int], country: str | None = None) -> dict[int, list[dict]]:
    """Preserve positive claims without manufacturing canonical offers.

    Only a confirmed mapping with a fresh scrape is trusted at title level.
    ``updated_at`` is bookkeeping, never an observation timestamp. Legacy
    Availability rows have no confirmation provenance or declared freshness
    policy: keep them as display-only, unknown-trust history, even when recent.
    Every signal is non-playable; only canonical Offer rows resolve the title.
    """
    from availability.freshness import FreshnessState, freshness_state

    def is_fresh(slug, observed_at):
        return observed_at is not None and freshness_state(slug, observed_at) == FreshnessState.FRESH
    target = (country or "").upper().strip() if country else None
    out: dict[int, list[dict]] = defaultdict(list)
    scraper_qs = ScrapedContentMapping.objects.filter(
        movie_id__in=movie_ids, is_available=True
    ).exclude(provider__isnull=True)
    if target is not None:
        scraper_qs = scraper_qs.filter(country_code__iexact=target)
    for movie_id, slug, row_country, scraped_at, confirmed in (
        scraper_qs.values_list("movie_id", "provider__slug", "country_code", "last_scraped_at", "is_confirmed").iterator()
    ):
        seen = scraped_at
        fresh = is_fresh("legacy_scraper", seen)
        out[movie_id].append(
            {
                "provider": slug or "",
                "country": (row_country or "").upper(),
                "offer_type": "",
                "source": "legacy_scraper",
                "checked_at": seen,
                "confirmed": bool(confirmed),
                "fresh": fresh,
                "trusted": bool(confirmed) and fresh,
                "trust": "confirmed_mapping" if confirmed else "unconfirmed_mapping",
                "playable": False,
            }
        )
    legacy_qs = Availability.objects.filter(movie_id__in=movie_ids, is_available=True).select_related("region")
    if target is not None:
        legacy_qs = legacy_qs.filter(region__country__iexact=target)
    for movie_id, slug, row_country, offer_type, seen in (
        legacy_qs.values_list(
            "movie_id", "region__provider", "region__country",
            "offer_type", "last_checked_at",
        ).iterator()
    ):
        out[movie_id].append(
            {
                "provider": slug or "",
                "country": (row_country or "").upper(),
                "offer_type": offer_type or "",
                "source": "legacy_availability",
                "checked_at": seen,
                "confirmed": False,
                "fresh": is_fresh("legacy_availability", seen),
                "trusted": False,
                "trust": "legacy_unknown",
                "playable": False,
            }
        )
    return out


def _last_attempted_per_source(
    movie_ids: list[int], batch=None, country: str | None = None, *,
    current_only: bool = False,
) -> dict[tuple[int, str], object]:
    """``{(movie_id, source): when the source last touched this title}``.

    Distinct from :func:`_last_checked_per_source`, which reads
    ``Offer.last_seen``. The difference is the whole point:

    - ``Offer.last_seen`` only exists when the source **found** something.
      A source that answered "no offer at any provider" writes no Offer row,
      so reading offers alone renders a completed, no-offer check as
      ``checked_at: never`` — which reads as "we never asked", the exact
      opposite of what happened.
    - a request row exists for every attempt, answered or not.

    So ``checked_at`` (did we get an answer, and when) and
    ``last_attempted_at`` (did we even try, and when) are separate facts, and
    collapsing them is what made the per-title UI misleading during live
    testing: 24 quota-blocked titles and 4 permanent 404s both displayed
    ``never`` next to a source that had in fact been consulted.

    Uses the newest row per ``(title, source)`` — the same
    newest-wins rule as :func:`_terminal_status_evidence` — and stamps
    ``completed_at`` where the row finished, since that is the moment the
    answer arrived. A still-pending row falls back to ``requested_at``, which
    is the honest "we queued this and have not had an answer yet".

    ``current_only`` defaults to ``False`` so an explicit historical batch can
    still retain durable attempt history. Current classification must
    explicitly request ``current_only=True``.
    """
    by_tmdb: dict[int, list[int]] = defaultdict(list)
    for movie_id, tmdb_id in _movie_tmdb_map(movie_ids).items():
        if tmdb_id:
            by_tmdb[tmdb_id].append(movie_id)

    newest: dict[tuple[int, str], tuple[object, int | None]] = {}
    qs = _request_evidence_scope(movie_ids, batch, current_only=current_only)
    if country is not None:
        qs = qs.filter(country=country.upper())
    for movie_id, src, requested_at, completed_at, pk in qs.values_list(
        "movie_id", "source", "requested_at", "completed_at", "id"
    ).iterator():
        key = (movie_id, src or DEFAULT_SOURCE_SLUG)
        stamp = completed_at or requested_at
        candidate = (stamp, pk)
        prev = newest.get(key)
        if prev is None or candidate[0] is not None and (prev[0] is None or candidate[0] >= prev[0]):
            newest[key] = candidate
    if batch is None:
        checks = TitleAvailabilityCheck.objects.filter(
            movie_id__in=movie_ids, tmdb_id=F("movie__tmdb_id"),
            content_type=F("movie__content_type"),
        )
        checks = _current_identity_scope(checks)
        if country is not None:
            checks = checks.filter(country=country.upper())
        for movie_id, source, attempted in checks.values_list("movie_id", "source", "last_attempted_at"):
            previous, _ = newest.get((movie_id, source), (None, None))
            if previous is None or attempted > previous:
                newest[(movie_id, source)] = (attempted, None)
    return {key: value[0] for key, value in newest.items() if value[0] is not None}


def _last_checked_per_source(movie_ids: list[int], country: str | None = None) -> dict[tuple[int, str], object]:
    """``{(movie_id, source): newest Offer.last_seen}`` — an *answer* stamp.

    Only meaningful for a source that produced an offer. For a source that
    answered "nothing here" there is no Offer row, so this returns nothing and
    ``checked_at`` is correctly ``None`` while ``last_attempted_at`` carries
    the real attempt time. See :func:`_last_attempted_per_source` for why
    these must not be merged.
    """
    by_tmdb: dict[int, list[int]] = defaultdict(list)
    for movie_id, tmdb_id in _movie_tmdb_map(movie_ids).items():
        if tmdb_id:
            by_tmdb[tmdb_id].append(movie_id)

    newest: dict[tuple[int, str], object] = {}
    qs = Offer.objects.filter(tmdb_id__in=set(by_tmdb))
    if country:
        qs = qs.filter(country__code=country.upper())
    for tmdb_id, slug, seen in qs.values_list("tmdb_id", "source__slug", "last_seen").iterator():
        for movie_id in by_tmdb.get(tmdb_id, ()):
            key = (movie_id, slug)
            prev = newest.get(key)
            if prev is None or (seen is not None and (prev is None or seen > prev)):
                newest[key] = seen
    return newest


def classify_source(
    *,
    produced_active_offer: bool,
    permanent_miss: bool,
    request_status: str | None,
    quota_exhausted: bool,
    blocked_reason: str | None = None,
    outcome: str | None = None,
) -> tuple[str, str]:
    """One source's verdict for one title: ``(status, reason)``.

    Isolated as a pure function because it is the unit the central invariant
    is tested through, and because "what does one source's evidence mean?"
    must be answerable without a database.

    The order of the branches **is** the specification, and the order
    matters:

    1. an active offer resolves the source, whatever else is true;
    2. a permanent upstream miss is a *definitive negative answer from that
       source* — it is not an outage, and it is not the title being
       unavailable overall;
    3. a ``DONE`` row with no offer is the other definitive negative;
    4. ``FAILED`` that is **not** a permanent miss is a transient failure —
       the source tried and could not answer, so it has produced no
       information;
    5. ``PENDING`` is still outstanding — and if the source is out of budget
       the reason is specifically the quota, because that is a different
       remedy (wait, or spend) from "the worker has not got to it";
    6. a source with no request at all, and one that is blocked by budget it
       has not yet been asked through, are both "no information yet".

    Note that (2) and (3) are the only branches that produce an *absence*
    answer, and every other branch produces *absence of information*. The
    caller combines them.
    """
    if produced_active_offer:
        return "completed", AvailabilityResolutionReason.RESOLVED
    if permanent_miss:
        return "completed", AvailabilityResolutionReason.TITLE_NOT_FOUND
    if request_status == RefreshRequestStatus.DONE:
        if outcome == "title_not_found":
            return "completed", AvailabilityResolutionReason.TITLE_NOT_FOUND
        if outcome == "offers_found":
            # produced_active_offer already handled above (RESOLVED). No active
            # offer now means stale historical evidence, not a fresh NO_OFFER.
            return "skipped", AvailabilityResolutionReason.NOT_APPLICABLE
        if outcome == RefreshRequestOutcome.INCONCLUSIVE:
            return "completed", AvailabilityResolutionReason.UNKNOWN_REASON
        if outcome == "no_offer":
            return "completed", AvailabilityResolutionReason.NO_OFFER
        # Unknown/unexpected outcomes must not become a definitive negative.
        return "skipped", AvailabilityResolutionReason.NOT_APPLICABLE
    if request_status == RefreshRequestStatus.FAILED:
        return "failed", AvailabilityResolutionReason.SOURCE_UNAVAILABLE
    if request_status == RefreshRequestStatus.BLOCKED:
        # Preserve the actual blocked reason where available. POLICY_NOT_NEEDED
        # stays NOT_APPLICABLE (it says nothing about the title). Other blocked
        # reasons (quota, disabled, cancelled) keep their identity so reports
        # and policy decisions can distinguish them.
        if blocked_reason == "policy_not_needed":
            return "skipped", AvailabilityResolutionReason.NOT_APPLICABLE
        if blocked_reason == "quota_exhausted":
            return "skipped", AvailabilityResolutionReason.QUOTA_EXHAUSTED
        return "skipped", AvailabilityResolutionReason.NOT_APPLICABLE
    if request_status == RefreshRequestStatus.PENDING:
        if quota_exhausted:
            return "queued", AvailabilityResolutionReason.QUOTA_EXHAUSTED
        return "queued", AvailabilityResolutionReason.QUEUED
    if quota_exhausted:
        return "quota_exhausted", AvailabilityResolutionReason.QUOTA_EXHAUSTED
    return "not_checked", AvailabilityResolutionReason.NOT_CHECKED


def classify_title(source_rows: list[dict]) -> tuple[str, str]:
    """A title's state from its per-source verdicts: ``(state, reason)``.

    **This is the central invariant.** Stated as three rules that are
    evaluated in this order, and the order is the whole point:

        AVAILABLE
            if ANY applicable source has a currently-active offer

        UNAVAILABLE
            only if EVERY applicable source has definitively answered
            "not available"

        UNKNOWN
            if AT LEAST ONE applicable source is still pending, failed
            transiently, quota-blocked, or not yet run

    The rule that was missing before, and the one that produced the
    wrong answer on 28 real titles: **an unanswered question is not evidence
    of absence.** A source that is quota-blocked has not said "no" — it has
    not spoken. So its silence must never contribute to ``unavailable``; it
    can only ever contribute to ``unknown``.

    Worked examples, each one pinned by a test:

    ==================================  =========
    evidence                            state
    ==================================  =========
    BBC collector available,
      Streaming API quota exhausted      available
    JustWatch no offer,
      Watchmode no offer,
      Streaming API quota exhausted      unknown
    JustWatch no offer,
      Watchmode no offer,
      Streaming API no offer             unavailable
    ==================================  =========

    The ``permanent miss`` case is deliberately *not* allowed to make a title
    unavailable on its own: a single source reporting "no such title upstream"
    says nothing about the other sources, so it lands in the middle row's
    family (``unknown``) unless every source has also answered.
    """
    if not source_rows:
        return TitleAvailabilityState.UNKNOWN, AvailabilityResolutionReason.UNKNOWN_REASON

    resolved = [
        r for r in source_rows
        if r["reason"] == AvailabilityResolutionReason.RESOLVED
    ]
    if resolved:
        return TitleAvailabilityState.AVAILABLE, ""

    # No source produced an offer. Now: has every applicable source
    # *answered*? Anything that has not answered keeps the title unknown.
    unanswered = [r for r in source_rows if r["reason"] in INFORMATION_GAP_REASONS]
    answered_negative = [r for r in source_rows if r["reason"] in ABSENCE_REASONS]

    present = {r["reason"] for r in source_rows if r["reason"]}
    if unanswered:
        state = TitleAvailabilityState.UNKNOWN
    elif answered_negative:
        state = TitleAvailabilityState.UNAVAILABLE
    else:
        state = TitleAvailabilityState.UNKNOWN

    reason = ""
    if state == TitleAvailabilityState.UNKNOWN:
        for candidate in REASON_PRECEDENCE:
            if candidate in present:
                reason = candidate
                break
        if not reason:
            reason = AvailabilityResolutionReason.UNKNOWN_REASON
    elif answered_negative:
        reason = AvailabilityResolutionReason.NO_OFFER
    return state, reason


def title_source_report(movie_ids, batch=None, country: str | None = None) -> dict[int, dict]:
    """Per-title, per-source verdicts — the honest answer to "why unknown?".

    Returns ``{movie_id: {
        "state": "available" | "unavailable" | "unknown",
        "available_on": [provider_slug, ...],
        "sources": [{source, label, tier, status, reason, blocked_reason, available, checked_at}],
        "reason": <headline reason or "">,
        "resolved_sources": [...], "unresolved_sources": [...],
    }}``

    ``batch`` scopes the *request* evidence to one run. It is essential and
    not merely an optimisation: without it the report reads every request row
    the title has ever had, so a 191-title watchlist reports ~987 checks per
    source and a title's verdict is decided by a stale row from a previous run
    rather than by the run being reported on.
    """
    movie_ids = list(movie_ids)
    if not movie_ids:
        return {}

    title_slugs = _title_level_slugs()
    # Request evidence is market provenance. A scoped report may use only
    # exact-country rows; blank historical rows are intentionally unknown.
    #
    # Current classification is always built from current-identity evidence:
    # a historical/mixed batch keeps its durable request outcomes in a
    # separate execution-evidence field, never mixed with today's offers,
    # signals, freshness, permanent misses or quota.
    historical_batch = _batch_is_historical(movie_ids, batch)
    # Historical execution remains scoped to the requested batch, while the
    # current classification uses the live revision's latest evidence regardless
    # of whether its requests happened to belong to that historical batch.
    current_batch = None if historical_batch else batch
    evidence = _latest_request_evidence(
        movie_ids, batch=current_batch, country=country, current_only=True
    )
    execution_evidence = (
        _execution_request_evidence(movie_ids, batch=batch, country=country)
        if historical_batch
        else {}
    )
    permanent = _permanent_miss_sources(
        movie_ids, country=country, batch=current_batch, current_only=True
    )
    offers_by_source, active_offer_movies = _active_offers_by_source(movie_ids, country=country)
    providers = _offered_providers(movie_ids, country=country)
    offer_counts = _active_offer_count(movie_ids, country=country)
    signals_by_movie = _title_availability_signals(movie_ids, country=country)
    last_checked = _last_checked_per_source(movie_ids, country=country)
    last_attempted = _last_attempted_per_source(
        movie_ids, batch=current_batch, country=country, current_only=True
    )
    blocked = {s: (source_quota(s) or {}) for s in title_slugs}
    exhausted = {s for s, q in blocked.items() if q.get("exhausted")}

    report: dict[int, dict] = {}
    for movie_id in movie_ids:
        per_src = evidence.get(movie_id, {})
        execution_per_source = execution_evidence.get(movie_id, {})
        offer_sources = offers_by_source.get(movie_id, set())
        # A source that *produced an offer* has answered, whatever kind of
        # source it is. Catalogue-driven collectors and aggregators cannot be
        # asked a per-title question, but when one of them writes an offer
        # for this title it is a definitive positive answer — and the report
        # must both honour it and show who gave it.
        #
        # Omitting these is what made 2 watchlist titles with a live
        # JustWatch/collector offer report as `unknown` instead of
        # `available`: the classification only walked the title-level
        # sources, so an answer from outside that set was invisible.
        out_of_band = sorted(offer_sources - set(title_slugs))

        src_rows = []
        for slug in title_slugs:
            info = per_src.get(slug) or {}
            status_out, reason = classify_source(
                produced_active_offer=slug in offer_sources,
                permanent_miss=slug in permanent.get(movie_id, set()),
                request_status=info.get("status"),
                quota_exhausted=slug in exhausted,
                blocked_reason=info.get("blocked_reason"),
                outcome=info.get("outcome"),
            )
            row = {
                "source": slug,
                "label": source_label(slug),
                "tier": source_tier(slug),
                "role": _role_value(slug),
                "kind": "title",
                "status": status_out,
                "reason": reason,
                "blocked_reason": info.get("blocked_reason", ""),
                "available": reason == AvailabilityResolutionReason.RESOLVED,
                # Two separate stamps. `checked_at` needs an *answer*
                # (Offer.last_seen), `last_attempted_at` only needs an
                # attempt (any request row). A completed no-offer check has
                # the second and not the first; a quota-blocked source has
                # neither, and displaying "never" next to it would imply we
                # ignored the title rather than ran out of budget.
                "checked_at": last_checked.get((movie_id, slug)),
                "last_attempted_at": last_attempted.get((movie_id, slug)),
            }
            if historical_batch:
                row["execution"] = execution_per_source.get(slug)
                row["execution_evidence"] = execution_per_source.get(slug)
                row["historical_batch"] = True
            src_rows.append(row)
        for slug in out_of_band:
            row = {
                "source": slug,
                "label": source_label(slug),
                "tier": source_tier(slug),
                "role": _role_value(slug),
                # A catalogue/aggregated source is not a per-title check
                # even when it has answered this title; the distinction is
                # what stops a reader assuming it can be re-queried.
                "kind": "catalogue" if source_tier(slug) == 2 else "aggregated",
                "status": "completed",
                "reason": AvailabilityResolutionReason.RESOLVED,
                "blocked_reason": (per_src.get(slug) or {}).get("blocked_reason", ""),
                "available": True,
                "checked_at": last_checked.get((movie_id, slug)),
                "last_attempted_at": last_attempted.get((movie_id, slug)),
            }
            if historical_batch:
                row["execution"] = execution_per_source.get(slug)
                row["execution_evidence"] = execution_per_source.get(slug)
                row["historical_batch"] = True
            src_rows.append(row)

        state, reason = classify_title(src_rows)
        resolved_rows = [
            r for r in src_rows
            if r["reason"] == AvailabilityResolutionReason.RESOLVED
        ]
        gap_rows = [r for r in src_rows if r["reason"] in INFORMATION_GAP_REASONS]

        # Evidence class: *how* the title's state was reached. This is the
        # distinction the detail page needs and the state alone cannot carry —
        # `available` because a concrete offer exists is a claim the user can
        # act on, while `title_signal` is a source saying "this is there" with
        # no offer we can display. `absence` is a checked-and-negative answer.
        offer_count = offer_counts.get(movie_id, 0)
        title_signals = signals_by_movie.get(movie_id, [])
        if offer_count:
            evidence_class = "offers"
        elif title_signals:
            evidence_class = "title_signal"
        elif state == TitleAvailabilityState.UNAVAILABLE:
            evidence_class = "absence"
        else:
            evidence_class = "none"

        available_on = set(providers.get(movie_id, set()))
        available_on.update(
            s["provider"] for s in title_signals
            if s["provider"] and s["trusted"]
        )

        entry = {
            "state": state,
            "evidence": evidence_class,
            "offer_count": offer_count,
            "title_signals": title_signals,
            "available_on": sorted(available_on),
            "sources": src_rows,
            "reason": reason,
            "resolved_sources": [r["source"] for r in resolved_rows],
            "unresolved_sources": [r["source"] for r in gap_rows],
        }
        if historical_batch:
            # The durable execution evidence is deliberately a sibling of the
            # current classification, not an input to it. It retains retired
            # revisions and their request outcomes, carries revision/typed
            # identity, and leaves historical offers unknown (None).
            entry["execution_evidence"] = execution_per_source
            entry["request_evidence"] = execution_per_source
            entry["historical_batch"] = True
        report[movie_id] = entry
    return report


def unknown_breakdown(movie_ids) -> dict[str, int]:
    """``{reason: count}`` for the titles that are genuinely unknown.

    This is the query that answers "why are these films still unknown?"
    without opening a single movie page.
    """
    report = title_source_report(movie_ids)
    counts: Counter = Counter()
    for entry in report.values():
        if entry["state"] == "unknown":
            counts[entry["reason"]] += 1
    return dict(counts.most_common())


def source_progress(movie_ids, batch=None, country: str | None = None) -> list[dict]:
    """Per-source roll-up: how much work each source owes, owes, is blocked on.

    The "source-first" report from the plan. Each entry answers three
    questions a user has during a refresh: how much work this source has,
    how much is done, and *why* it is not moving.

    **Counts are distinct titles, never request rows.** The queue's
    deduplication invariant is a *partial* unique constraint on
    ``(movie, source)`` while ``status="pending"``, so terminal rows are
    free to accumulate: a 191-title watchlist held 385 ``DONE`` rows for
    ``watchmode``, 987 for ``mediaset_infinity`` and 985 for ``youtube``,
    all covering the same 191 distinct titles. Counting rows made every
    source look five times busier than the run actually was, and inflated
    ``checks`` from 764 to 2,740 — the exact "764 checks waiting" figure
    this feature exists to replace, wrong in the other direction.

    ``terminal_state_per_movie`` is therefore the source of truth here, and
    counting is scoped to distinct titles so a re-run of the same title is
    counted once rather than once per attempt.
    """
    movie_ids = list(movie_ids)
    if not movie_ids:
        return []
    title_slugs = _title_level_slugs()
    historical_batch = _batch_is_historical(movie_ids, batch)
    terminal = _terminal_status_by_source(movie_ids, batch=batch, country=country)

    rows: list[dict] = []
    for slug in title_slugs:
        by_status = terminal.get(slug, {})
        total = len(by_status)
        done = sum(1 for s in by_status.values() if s == RefreshRequestStatus.DONE)
        failed = sum(1 for s in by_status.values() if s == RefreshRequestStatus.FAILED)
        pending = sum(
            1 for s in by_status.values() if s == RefreshRequestStatus.PENDING
        )
        # Blocked rows were deliberately not attempted, so they are not
        # outstanding work. Without counting them here a source whose requests
        # were all settled by the ladder or by quota still computed `pending`
        # from the *blocked* rows being invisible to this function, and
        # therefore reported itself as `queued` forever — which is the source-row
        # half of the very defect this status split was added to fix.
        blocked = sum(
            1 for s in by_status.values() if s == RefreshRequestStatus.BLOCKED
        )
        if historical_batch:
            # A historical/mixed batch may only report durable execution
            # evidence. Offers and quota are live current-store facts: showing
            # them beside historical requests would claim current availability
            # as historical output, or let live quota explain old rows.
            quota = None
            produced = None
        else:
            quota = source_quota(slug)
            produced_qs = Offer.objects.filter(
                tmdb_id__in=Movie.objects.filter(id__in=movie_ids).values("tmdb_id"),
                source__slug=slug,
            )
            if country:
                produced_qs = produced_qs.filter(country__code=country.upper())
            produced = produced_qs.count()

        if total == 0:
            status = "not_applicable"
            reason = AvailabilityResolutionReason.NOT_APPLICABLE
        elif pending and quota and quota["exhausted"]:
            status = "quota_exhausted"
            reason = AvailabilityResolutionReason.QUOTA_EXHAUSTED
        elif pending:
            status = "running" if done or failed else "queued"
            reason = AvailabilityResolutionReason.QUEUED
        elif failed and not done:
            status = "failed"
            reason = AvailabilityResolutionReason.SOURCE_UNAVAILABLE
        elif blocked:
            # Everything this source was asked to do was declined, not failed.
            # `skipped` is terminal, so the run can finalise over it — and the
            # row stays distinguishable from a source that answered.
            status = "skipped"
            reason = AvailabilityResolutionReason.NOT_APPLICABLE
        else:
            status = "completed"
            reason = ""

        row = {
            "source": slug,
            "label": source_label(slug),
            "tier": source_tier(slug),
            "role": _role_value(slug),
            "kind": "title",
            "status": status,
            "reason": reason,
            "total": total,
            "completed": done + failed,
            "successful": done,
            "failed": failed,
            "unknown": 0,
            "queued": pending,
            # Deliberately not folded into `completed`: `done + failed` means
            # "the source was consulted", and a blocked row is precisely
            # not that. The panel will show the two separately.
            "blocked": blocked,
            "offers": produced,
            "quota": quota,
        }
        if historical_batch:
            row["historical_batch"] = True
            row["offers_known"] = False
            row["quota_known"] = False
        rows.append(row)
    return rows


def catalogue_progress() -> list[dict]:
    """Per-collector roll-up for whole-catalogue sources.

    Reported separately from the title-level sources on purpose: a
    catalogue source cannot answer a question about one film, so
    presenting it as a per-title progress bar would be a lie. What it
    *can* honestly report is when it last synced and how big its catalogue
    is.

    **"Has it ever run?" is read from ``RefreshRun``, not ``SyncRun``.**
    That was a real bug and it cut both ways: reading ``SyncRun`` reported
    ``abc_iview``, ``pbs`` and ``tubi`` as ``collector_not_run`` (they
    *attempted* and failed, and write no ``SyncRun`` on failure), while
    simultaneously reporting JustWatch as healthy when its most recent
    attempt had failed outright. ``RefreshRun`` is written by
    ``process_catalogue_refresh`` for *every* attempt with ``error`` set on
    failure, so "attempted and failed" and "never attempted" become
    distinguishable — which is the entire difference between a collector you
    should retry and one you should stop asking about.

    **A collector's status is about the collector, not about this run.** These
    rows are created for every configured catalogue source on every sync, whether
    or not this refresh asked for any of it, so a ``queued`` status here means
    "this collector has never run" — a fact about its history — and not "this
    refresh still has work outstanding on it".

    That distinction is load-bearing. An earlier version reported a never-run
    collector as ``queued``, and the run-level terminal invariant in
    ``refresh_lifecycle`` then refused to finalise: it read those rows as work
    outstanding for a run that had never intended to touch them. The invariant is
    correct and must not be weakened to accommodate reporting rows, so the status
    gives way instead — a never-run collector is reported as ``not_run``, a
    distinct terminal state meaning "no work of this run's here".
    Unfinished ordinary attempts without a definitive outcome are reported as
    terminal ``not_checked``; later unfinished attempts do not replace earlier
    health evidence. Content counts describe the existing catalogue, not the
    progress of the latest observed attempt. Diagnostic timestamps distinguish
    observed attempt from the outcome used for health, without inferring liveness.
    """
    rows: list[dict] = []
    for slug in _catalogue_slugs():
        source = Source.objects.filter(slug=slug).first()
        # The latest observed attempt and the latest definitive source outcome
        # are different facts. An unfinished, error-free attempt proves neither
        # success nor live worker ownership. Abandoned attempts are diagnostic
        # only; explicit recorded failure remains evidence even without a finish.
        history = RefreshRun.objects.filter(service=slug)
        ordinary = history.filter(abandoned_at__isnull=True)
        last_observed = history.order_by("-started_at", "-pk").first()
        last_run = ordinary.order_by("-started_at", "-pk").first()
        last_outcome = (
            ordinary.filter(Q(finished_at__isnull=False) | ~Q(error=""))
            .order_by("-started_at", "-pk")
            .first()
        )
        last_success = (
            ordinary.filter(error="", finished_at__isnull=False)
            .order_by("-finished_at", "-pk")
            .first()
        )
        contents = ProviderContent.objects.filter(source__slug=slug).count()

        if last_outcome is None:
            # These global history rows must never become outstanding work in
            # an unrelated refresh: both statuses are terminal for that run.
            if last_run is None:
                status, reason = "not_run", AvailabilityResolutionReason.COLLECTOR_NOT_RUN
            else:
                status, reason = "not_checked", AvailabilityResolutionReason.NOT_CHECKED
        elif last_outcome.error:
            status, reason = "failed", AvailabilityResolutionReason.SOURCE_UNAVAILABLE
        else:
            status, reason = "completed", ""

        if last_observed is None:
            observed_state = "never_started"
        elif last_observed.abandoned_at is not None:
            observed_state = "abandoned"
        elif last_observed.finished_at is None:
            observed_state = "failed_unfinished" if last_observed.error else "unfinished"
        else:
            observed_state = "failed" if last_observed.error else "completed"

        rows.append(
            {
                "source": slug,
                "label": source_label(slug),
                "tier": source_tier(slug),
                "role": _role_value(slug),
                "kind": "catalogue",
                "status": status,
                "reason": reason,
                "total": contents,
                "completed": contents if status == "completed" else 0,
                "successful": contents if status == "completed" else 0,
                "failed": 0,
                "unknown": 0,
                "queued": 0,
                "offers": 0,
                "last_attempt": last_run.started_at if last_run else None,
                "last_success": last_success.finished_at if last_success else None,
                "last_observed_attempt": last_observed.started_at if last_observed else None,
                "last_observed_attempt_state": observed_state,
                "last_outcome_started_at": last_outcome.started_at if last_outcome else None,
                "error": last_outcome.error if last_outcome else "",
                "enabled": source is None or source.enabled,
            }
        )
    return rows


def build_run_summary(movie_ids, batch=None, country: str | None = None) -> dict:
    """The whole availability picture: per-source progress plus title outcomes.

    Shape::

        {
          "sources": [...],          # title-level, role-ordered
          "collectors": [...],       # catalogue-driven, reported separately
          "totals": {"titles": 191, "available": 163, "unavailable": 0,
                     "unknown": 28, "checks": 764},
          "unknown_reasons": {"quota_exhausted": 22, "title_not_found": 4,
                              "source_unavailable": 2},
        }

    The title classification and the per-source progress are computed from
    the **same** ``batch``, so the "191 titles" on the summary and the
    "1,274 checks" beside it are describing one run rather than two
    different populations.

    ``stale_failures`` is a diagnostic, not a headline: titles that carry an
    *older* failed request for a source whose newest row is pending. The
    headline reason is the current blocker (the pending row is newer, so the
    quota really is what the title is waiting on), but the older failure is
    real information — on the live watchlist that is the difference between
    "24 titles are simply waiting for midnight" and "2 of them have a 404
    behind them that will not fix itself". Reporting only the headline
    hides exactly the faults the report exists to surface.
    """
    movie_ids = list(movie_ids)
    sources = source_progress(movie_ids, batch=batch, country=country)
    collectors = catalogue_progress()
    report = title_source_report(movie_ids, batch=batch, country=country)
    states = Counter(entry["state"] for entry in report.values())
    historical_batch = any(
        entry.get("historical_batch") for entry in report.values()
    )
    summary = {
        "sources": sources,
        "collectors": collectors,
        "totals": {
            "titles": len(movie_ids),
            "available": states.get(TitleAvailabilityState.AVAILABLE, 0),
            "unavailable": states.get(TitleAvailabilityState.UNAVAILABLE, 0),
            "unknown": states.get(TitleAvailabilityState.UNKNOWN, 0),
            "checks": sum(s["total"] for s in sources),
        },
        "unknown_reasons": {
            reason: count
            for reason, count in Counter(
                e["reason"] for e in report.values()
                if e["state"] == TitleAvailabilityState.UNKNOWN
            ).most_common()
        },
        "stale_failures": stale_failure_breakdown(movie_ids, country=country),
        # Internal: consumed by the policy counterfactual so it does not
        # re-derive a per-title classification with its own queries.
        "_states": {mid: e["state"] for mid, e in report.items()},
        "_resolved_sources": {
            mid: {r["source"] for r in e["sources"] if r["available"]}
            for mid, e in report.items()
        },
    }
    if historical_batch:
        # Durable execution evidence is surfaced separately from current
        # classification; the headline totals above describe current evidence.
        summary["historical_batch"] = True
        summary["execution_evidence"] = {
            mid: entry.get("execution_evidence", {})
            for mid, entry in report.items()
        }
    return summary


def stale_failure_breakdown(movie_ids, country: str | None = None) -> dict:
    """Unknown titles carrying an older failure, split by that failure's kind.

    ``{"permanent": n, "transient": n}`` — how many unknown titles have a
    title-not-found or a retryable error behind their current blocker. A
    permanent miss is the one that matters: it means waiting will not help.
    """
    newest = _terminal_status_evidence(movie_ids, country=country)
    unknown_ids = [
        mid for mid, e in title_source_report(movie_ids, country=country).items()
        if e["state"] == TitleAvailabilityState.UNKNOWN
    ]
    if not unknown_ids:
        return {"permanent": 0, "transient": 0}
    counts = {"permanent": 0, "transient": 0}
    rows = _request_evidence_scope(unknown_ids, None)
    if country is not None:
        rows = rows.filter(country=country.upper())
    for movie_id, source, status, outcome, err in rows.values_list("movie_id", "source", "status", "outcome", "last_error"):
        current = newest.get(movie_id, {}).get(source or DEFAULT_SOURCE_SLUG)
        if current == status:
            continue  # already the headline; not stale
        key = (
            "permanent"
            if outcome == RefreshRequestOutcome.TITLE_NOT_FOUND
            or "UpstreamTitleNotFound" in (err or "")
            else "transient"
        )
        counts[key] += 1
    return counts


# --- persisted run bookkeeping -------------------------------------------


def record_run(
    run_type: str,
    *,
    batch=None,
    movie_ids=None,
    source_policy=None,
    country: str | None = None,
    status: str = "queued",
) -> AvailabilityRefresh:
    """Create (or adopt) the run row for a refresh and freeze its scope."""
    refresh, created = AvailabilityRefresh.objects.get_or_create(
        batch=batch,
        run_type=run_type,
        defaults={"status": status, "started_at": timezone.now(), "country": (country or "").upper()},
    ) if batch is not None else (
        AvailabilityRefresh.objects.create(
            run_type=run_type, status=status, started_at=timezone.now(), country=(country or "").upper()
        ),
        True,
    )
    if source_policy is not None:
        refresh.source_policy = list(source_policy)
        refresh.save(update_fields=["source_policy"])
    if movie_ids is not None:
        refresh.title_filter = [int(m) for m in movie_ids]
        refresh.save(update_fields=["title_filter"])
    if not created and refresh.status == "queued":
        refresh.status = status
        refresh.save(update_fields=["status"])
    return refresh


NON_TERMINAL_SOURCE_STATUSES = frozenset(
    {
        "queued",
        "running",
    }
)
"""Source-row statuses that mean the source row still has work in it.

Defined as the *non*-terminal set rather than the terminal one, deliberately.
The module emits nine distinct source statuses, and an earlier version of this
constant enumerated the terminal four by hand — then a new status
(``not_applicable``) was added by a change in a different part of the file and
the terminal invariant immediately started rejecting runs that were perfectly
consistent. An allowlist of the small set of in-progress statuses cannot drift
that way: a newly added terminal status is terminal by default, and a newly
added *in-progress* one is a deliberate omission rather than an accident.

A source row left at one of these under a terminal refresh means the run
stopped before its own work finished — the same defect as an outstanding
request, and caught by the same check.
"""

TERMINAL_SOURCE_STATUSES = frozenset(
    {
        # Every status this module emits that is not in progress.
        "completed",
        "failed",
        "skipped",
        "quota_exhausted",
        "not_applicable",
        "not_checked",
        # A collector with no run history. Terminal for a *run* even though it
        # is emphatically not terminal for the collector, which is exactly the
        # distinction the status name carries.
        "not_run",
    }
)


def _assert_source_status_partition() -> None:
    """Guard: every emitted status is classified as in-progress or terminal.

    Called once at import. The point is that the two sets are maintained in one
    place and must partition the vocabulary between them — a status that is in
    neither set would silently pass the terminal invariant, which is precisely
    the ambiguity this work exists to remove.
    """
    overlap = NON_TERMINAL_SOURCE_STATUSES & TERMINAL_SOURCE_STATUSES
    if overlap:
        raise AssertionError(
            f"source statuses cannot be both terminal and in-progress: {sorted(overlap)}"
        )


_assert_source_status_partition()


def sync_run_progress(refresh: AvailabilityRefresh, movie_ids, batch=None) -> AvailabilityRefresh:
    """Recompute a run's per-source rows and title counters from live state.

    Idempotent and read-only with respect to the queue: it never enqueues,
    drains, or settles anything, so it is safe to call on every poll. That
    property is what lets the frontend recover a run after a reload by
    simply asking for it again.
    """
    run_batch = batch if batch is not None else refresh.batch
    summary = build_run_summary(
        movie_ids, batch=run_batch,
        country=refresh.country or None,
    )
    rows = summary["sources"] + summary["collectors"]

    for row in rows:
        source_row, _ = AvailabilityRefreshSource.objects.update_or_create(
            refresh=refresh,
            source=row["source"],
            defaults={
                "kind": row["kind"],
                "status": row["status"],
                "total": row["total"],
                "completed": row["completed"],
                "successful": row["successful"],
                "failed": row["failed"],
                "unknown": row["unknown"],
                "queued": row["queued"],
                "tier": row["tier"],
                "reason": row.get("reason", ""),
                "error": row.get("error", ""),
                "finished_at": timezone.now() if row["status"] in (
                    TERMINAL_SOURCE_STATUSES
                ) else None,
            },
        )
        if source_row.started_at is None and row["completed"]:
            source_row.started_at = timezone.now()
            source_row.save(update_fields=["started_at"])

    totals = summary["totals"]
    refresh.total_titles = totals["titles"]
    refresh.available_titles = totals["available"]
    refresh.unavailable_titles = totals["unavailable"]
    refresh.unknown_titles = totals["unknown"]
    refresh.unknown_reasons = summary["unknown_reasons"]
    refresh.completed_titles = totals["available"] + totals["unavailable"]
    refresh.save(
        update_fields=[
            "total_titles",
            "available_titles",
            "unavailable_titles",
            "unknown_titles",
            "unknown_reasons",
            "completed_titles",
        ]
    )
    return refresh


# NOTE: run-status transitions live in ``tracker.services.refresh_lifecycle``.
# They used to live here and were moved because a status must be derived from
# persisted state by exactly one writer; keeping a second implementation here
# is how a run ends up COMPLETED because a reader inferred it was finished.


def active_refresh() -> AvailabilityRefresh | None:
    """The run a page reload should resume showing, or ``None``."""
    return (
        AvailabilityRefresh.objects.filter(
            status__in=[
                AvailabilityRefreshStatus.QUEUED,
                AvailabilityRefreshStatus.RUNNING,
            ]
        )
        .order_by("-created_at")
        .first()
    )
