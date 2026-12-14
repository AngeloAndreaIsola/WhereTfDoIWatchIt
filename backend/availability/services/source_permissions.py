"""Operator-reviewed outbound permissions for application availability checks.

Four distinct concepts stay separate:
  1. reviewed authorization (declared, bounded, with stop conditions),
  2. observed transport evidence (a probe run is never a grant),
  3. durable request accounting (the JustWatchRequestBudget ledger),
  4. operational execution authority (the signed Stage D run).

A brokered Notte receipt is bound to the transport route, destination, manifest,
operation and market scope. A direct JustWatch receipt never authorizes Notte,
and Notte evidence never creates or renews authorization.
"""

import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import isfinite
from typing import Mapping

from django.conf import settings
from django.db import DatabaseError
from django.utils import timezone

from availability.models import JustWatchRequestBudget, Source

PERMISSION_KEY = "outbound_availability_permission"
ENDPOINTS = {
    "justwatch": "https://apis.justwatch.com/graphql",
    "watchmode": "https://api.watchmode.com/v1",
    "streaming_availability": "https://streaming-availability.p.rapidapi.com",
}

# Notte is a transport, not provenance: an offer observed through Notte is
# still a JustWatch offer. The route is pinned to the reviewed destination.
INTERMEDIARIES = {
    "notte": {
        "transport_endpoint": "https://api.notte.cc/scrape",
        "destination": "https://apis.justwatch.com/graphql",
    },
}

# The pinned Stage D manifest digest (authoritative copy lives in the policy
# module; this fallback avoids import cycles and tests assert they match).
CURRENT_MANIFEST_DIGEST = "d7308681ae99376352eeedf9d271e63fa2a6e02e63a6e801d7e9b6d749fb8727"

# The pinned Notte GraphQL passthrough function used by #246 (NOT the older
# "country offers" probe function, which would bypass the document pin).
NOTTE_FUNCTION_ID = "0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963"
NOTTE_FUNCTION_VERSION = "v20261213_135620"
NOTTE_COHORT_PERMISSION_KEY = f"{PERMISSION_KEY}:notte:issue97-cohort"
NOTTE_COHORT_REFERENCE_PREFIX = "issue97-notte-cohort:"
NOTTE_FUNCTIONS_ORIGIN = "https://api.notte.cc"
NOTTE_FUNCTIONS_PATH = f"/functions/{NOTTE_FUNCTION_ID}"
NOTTE_SDK_VERSION = "1.10.20"
NOTTE_FUNCTIONS_CALLS = (
    ("GET", NOTTE_FUNCTIONS_PATH),
    ("POST", f"{NOTTE_FUNCTIONS_PATH}/runs/create"),
    ("POST", f"{NOTTE_FUNCTIONS_PATH}/runs/{{run_id}}"),
)

PERMISSION_MODE = os.environ.get("AVAILABILITY_PERMISSION_MODE", "strict")
DIAGNOSTIC_REFERENCE = "local-dev:justwatch-nl"
_DEV_COUNTRIES = frozenset({"NL"})
_DEV_OPERATIONS = frozenset({"search", "seasons"})
_DEV_MAX_REQUESTS = 40
_DEV_MIN_INTERVAL_SECONDS = 5.0

# Zero-external-cost slice policy (#97 Phase B). Only the trusted self-hosted
# direct JustWatch route is free; metered third-party APIs and unknown slugs are
# denied at admission before any reservation or egress. A "free" class never
# relaxes quota, pacing, or reviewed permission — those gates run regardless.
COST_FREE = "free"
COST_METERED = "metered"
COST_UNKNOWN = "unknown"
_ZERO_COST_SOURCES = frozenset({"justwatch"})
_METERED_SOURCES = frozenset({"watchmode", "streaming_availability"})


@dataclass(frozen=True)
class CostPolicy:
    source_slug: str
    cost_class: str
    allowed: bool
    reason: str


def resolve_cost_policy(source_slug):
    """Classify a source's outbound cost, failing closed for anything not free."""
    slug = source_slug.strip().lower() if isinstance(source_slug, str) else ""
    if slug in _ZERO_COST_SOURCES:
        return CostPolicy(
            slug, COST_FREE, True,
            "trusted self-hosted route; no metered provider",
        )
    if slug in _METERED_SOURCES:
        return CostPolicy(
            slug, COST_METERED, False,
            "metered third-party API is outside the zero-cost slice",
        )
    return CostPolicy(
        slug, COST_UNKNOWN, False,
        "unknown cost class is denied by default",
    )


def require_zero_cost(source_slug):
    """Admission gate: return the policy or raise before any reservation/egress."""
    policy = resolve_cost_policy(source_slug)
    if not policy.allowed:
        from availability.sources.base import SourceFetchStopped

        raise SourceFetchStopped(f"Source cost policy denied: {policy.reason}")
    return policy


_ZERO_COST_TRUTHY = frozenset({"on", "1", "true", "yes"})
_ZERO_COST_FALSY = frozenset({"off", "0", "false", "no"})
ZERO_COST_MODE = os.environ.get("AVAILABILITY_ZERO_COST_MODE", "off").strip().lower()
ZERO_COST_MODE_WAS_SET = "AVAILABILITY_ZERO_COST_MODE" in os.environ


def _zero_cost_state():
    """Parse the mode spelling (module attribute; env re-read when unset).

    Only explicit truthy/falsy spellings are accepted. Unset preserves the
    legacy default-off; a set-but-unrecognized or blank value is invalid and
    fails closed. Tests may patch the module-level ``ZERO_COST_MODE`` /
    ``ZERO_COST_MODE_WAS_SET`` attributes (the established convention here).
    """
    raw = ZERO_COST_MODE
    if not isinstance(raw, str):
        return "invalid"
    value = raw.strip().lower()
    if value in _ZERO_COST_TRUTHY:
        return "on"
    if value in _ZERO_COST_FALSY:
        return "off"
    if value == "" and not ZERO_COST_MODE_WAS_SET:
        if os.environ.get("AVAILABILITY_ZERO_COST_MODE") is None:
            return "off"
        value = os.environ["AVAILABILITY_ZERO_COST_MODE"].strip().lower()
        if value in _ZERO_COST_TRUTHY:
            return "on"
        if value in _ZERO_COST_FALSY:
            return "off"
    return "invalid"


def zero_cost_enforced():
    """True only when zero-cost admission is explicitly enabled."""
    return _zero_cost_state() == "on"


def zero_cost_mode_invalid():
    """True when a set mode value is not an accepted truthy/falsy spelling."""
    return _zero_cost_state() == "invalid"


_TRUSTED_ZERO_COST_ROUTES = frozenset({"direct", "selfhosted"})


def enforce_cost_policy(source_slug, transport_name=None, *, cohort_slot=None,
                        factory_route=False):
    """Mode-aware admission gate for the JustWatch transport boundary.

    Legacy behaviour (mode unset or an explicit falsy spelling): no-op
    *unless* the factory/selfhosted profile is selected, which requires an
    explicit zero-cost mode — under the factory profile an unset or invalid
    mode fails closed before any reservation or egress (the one intentional
    default change over the legacy flows).

    Zero-cost mode on: only trusted direct/selfhosted routes carrying a free
    cost-class source may pass; the Notte intermediary route, unknown/absent
    routes, and metered/unknown sources are denied before any reservation or
    egress. Diagnostic (``PERMISSION_MODE=open``) mode never exempts this
    gate, and a cohort slot never opts out either.
    """
    from availability.sources.base import SourceFetchStopped

    state = _zero_cost_state()
    if state == "invalid":
        raise SourceFetchStopped(
            "Source cost policy denied: AVAILABILITY_ZERO_COST_MODE is not an accepted value"
        )
    if state == "off":
        if factory_route:
            raise SourceFetchStopped(
                "Source cost policy denied: factory/selfhosted profile requires an explicit zero-cost mode"
            )
        return None
    route = transport_name.strip().lower() if isinstance(transport_name, str) else None
    if route not in _TRUSTED_ZERO_COST_ROUTES:
        raise SourceFetchStopped("Source cost policy denied: route is outside the zero-cost trusted routes")
    return require_zero_cost(source_slug)


def _current_manifest_digest():
    try:
        from availability.services.issue97_stage_d_policy import MANIFEST_SHA256 as policy_digest
    except (ImportError, AttributeError):
        return CURRENT_MANIFEST_DIGEST
    return policy_digest or CURRENT_MANIFEST_DIGEST


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _is_uuid(value):
    try:
        uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return False
    return True


def _scope_values(values):
    return isinstance(values, (list, tuple)) and bool(values) and all(_text(v) for v in values)


def _covers(requested, allowed):
    return isinstance(allowed, list) and _scope_values(allowed) and set(requested).issubset(allowed)


def _valid_window(receipt, now):
    try:
        start = datetime.fromisoformat(receipt["valid_from"])
        stop = datetime.fromisoformat(receipt["valid_until"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if timezone.is_aware(start) and timezone.is_aware(stop) and start <= now < stop:
        return start, stop
    return None


def _valid_authorization(auth, receipt, countries, operations, now):
    """Require independent approval covering the scope of the whole request."""
    if not isinstance(auth, dict) or auth.get("declared") is not True:
        return False
    if (auth.get("basis") != "operator_reviewed_source_authorization"
            or auth.get("posture") != "brokered_egress"
            or not all(_text(auth.get(key)) for key in ("kill_switch_holder", "granted_by"))):
        return False
    scope = auth.get("scope")
    stops = auth.get("stop_conditions")
    window = _valid_window(auth, now)
    return (
        isinstance(scope, dict)
        and scope.get("source") == "justwatch"
        and scope.get("intermediary") == receipt["intermediary"]
        and _covers(countries, scope.get("countries"))
        and _covers(operations, scope.get("operations"))
        and _covers(scope["countries"], receipt.get("countries"))
        and _covers(scope["operations"], receipt.get("operations"))
        and isinstance(stops, list) and _scope_values(stops)
        and window is not None and window == _valid_window(receipt, now)
    )


def _valid_evidence(evidence, credit_request_id):
    """Observed transport evidence is validated, but it NEVER grants scope.

    The credit_request_id (a probe run) is explicitly excluded from accepted
    run ids, so a probe cannot authorize itself.
    """
    if not isinstance(evidence, dict):
        return None
    if evidence.get("function_version") != NOTTE_FUNCTION_VERSION:
        return None
    delta = evidence.get("request_count_delta")
    if not isinstance(delta, dict) or not all(
        type(delta.get(key)) is int and delta[key] >= 0 for key in ("before", "after", "delta")
    ):
        return None
    if delta["after"] - delta["before"] != delta["delta"]:
        return None
    runs = evidence.get("probe_runs")
    if not isinstance(runs, list) or not runs:
        return None
    for run in runs:
        if not isinstance(run, dict):
            return None
        run_id = run.get("run_id")
        if not isinstance(run_id, str) or not _is_uuid(run_id):
            return None
        if run.get("function_id") != NOTTE_FUNCTION_ID or run.get("function_version") != NOTTE_FUNCTION_VERSION:
            return None
        if _is_uuid(credit_request_id) and uuid.UUID(run_id) == uuid.UUID(str(credit_request_id)):
            return None
    return runs


def _intermediary_slugs(route, intermediary):
    allowed = {intermediary}
    for slug, endpoint in ENDPOINTS.items():
        if endpoint == route["destination"]:
            allowed.add(slug)
    return allowed


def _open_receipt(source, country, operations, *, now=None):
    """Short-lived, bounded JustWatch-only receipt for local DEBUG sessions.

    The first committed reservation starts the window. Later activity and
    process restarts leave the stored anchor intact.
    """
    countries = (country,) if isinstance(country, str) else country
    if (
        not settings.DEBUG
        or not source or not source.enabled or source.slug != "justwatch"
        or not _scope_values(countries) or not set(countries).issubset(_DEV_COUNTRIES)
        or not _scope_values(operations) or not set(operations).issubset(_DEV_OPERATIONS)
    ):
        return None
    try:
        row = JustWatchRequestBudget.objects.filter(evidence_reference=DIAGNOSTIC_REFERENCE).first()
    except DatabaseError:
        return None
    now = now or timezone.now()
    if row and row.diagnostic_started_at is None and (row.attempts or row.last_reserved_at):
        return None
    start = (row.diagnostic_started_at if row else None) or now
    stop = start + timedelta(hours=12)
    if not start <= now < stop:
        return None
    return {
        "status": "authorized",
        "endpoint": ENDPOINTS["justwatch"],
        "evidence_reference": DIAGNOSTIC_REFERENCE,
        "reviewed_by": "local-debug-only; not reviewed source authorization",
        "countries": sorted(_DEV_COUNTRIES),
        "operations": sorted(_DEV_OPERATIONS),
        "valid_from": start.isoformat(),
        "valid_until": stop.isoformat(),
        "maximum_requests": _DEV_MAX_REQUESTS,
        "minimum_interval_seconds": _DEV_MIN_INTERVAL_SECONDS,
    }


def _brokered_receipt(receipt, route, intermediary, countries, operations, now, credit_request_id,
                      *, manifest_digest=None, cohort=False):
    """Validate a route-bound brokered receipt (shared by preferred and legacy paths)."""
    if not isinstance(receipt, dict):
        return None
    if not (
        receipt.get("intermediary") == intermediary
        and receipt.get("endpoint") == route["destination"]
        and receipt.get("transport_endpoint") == route["transport_endpoint"]
        and receipt.get("manifest_digest") == (manifest_digest or _current_manifest_digest())
        and "authorization" in receipt and "evidence" in receipt
    ):
        return None
    if not _valid_authorization(receipt["authorization"], receipt, countries, operations, now):
        return None
    if _valid_evidence(receipt["evidence"], credit_request_id) is None:
        return None
    if not (
        receipt.get("status") == "authorized"
        and isinstance(receipt.get("evidence_reference"), str)
        and 0 < len(receipt["evidence_reference"].strip()) <= 255
        and receipt["evidence_reference"].strip() != DIAGNOSTIC_REFERENCE
        and receipt["evidence_reference"].strip().startswith(NOTTE_COHORT_REFERENCE_PREFIX) == cohort
    ):
        return None
    limit = receipt.get("maximum_requests")
    interval = receipt.get("minimum_interval_seconds")
    if (
        type(limit) is not int or not 0 < limit <= 2_147_483_647
        or type(interval) not in (int, float) or not 0 < interval <= 86_400
        or not isfinite(interval)
    ):
        return None
    return receipt


def reviewed_notte_cohort_permission(source, manifest_sha256, route, *, now):
    """Validate the independent Functions grant on the enabled canonical source."""
    if source is None or not source.enabled or source.slug != "justwatch":
        return None
    config = source.configuration if isinstance(source.configuration, Mapping) else {}
    receipt = config.get(NOTTE_COHORT_PERMISSION_KEY)
    if not isinstance(receipt, dict) or receipt.get("route") != route:
        return None
    validated = _brokered_receipt(
        receipt, {"destination": ENDPOINTS["justwatch"],
                  "transport_endpoint": NOTTE_FUNCTIONS_ORIGIN + NOTTE_FUNCTIONS_PATH},
        "notte", ["NL"], ["search"], now, None, manifest_digest=manifest_sha256, cohort=True,
    )
    if validated is None:
        return None
    scope = receipt["authorization"]["scope"]
    if (receipt.get("countries") != ["NL"] or receipt.get("operations") != ["search"]
            or scope.get("route") != route or scope.get("manifest_digest") != manifest_sha256
            or not _text(receipt.get("reviewed_by"))):
        return None
    return receipt


def reviewed_permission(source, country, operations, *, now=None, intermediary=None,
                        credit_request_id=None, allow_diagnostics=True):
    """Return a current receipt covering every requested market and operation."""
    countries = (country,) if isinstance(country, str) else country
    if not _scope_values(countries) or not _scope_values(operations):
        return None
    now = now or timezone.now()
    if intermediary is not None:
        if not isinstance(intermediary, str) or intermediary not in INTERMEDIARIES:
            return None
        if source is None:
            source = Source.objects.filter(slug=intermediary).first()
    if not source or not source.enabled:
        return None

    route = INTERMEDIARIES.get(intermediary) if intermediary is not None else None
    if route is not None and source.slug not in _intermediary_slugs(route, intermediary):
        return None
    if route is not None and source.slug != intermediary:
        # Preferred architecture: JustWatch is the availability source; Notte is
        # only the transport. The route-specific receipt lives under the existing
        # source row (no need to register Notte as an availability collector).
        route_key = f"{PERMISSION_KEY}:{intermediary}"
        config = source.configuration if isinstance(source.configuration, Mapping) else {}
        route_receipt = config.get(route_key)
        if route_key in config:
            return _brokered_receipt(
                route_receipt, route, intermediary, countries, operations,
                now, credit_request_id,
            )
        # Legacy compatibility: some historical fixtures kept the brokered
        # receipt on a separate transport Source row. Accepted, but not required.
        broker = Source.objects.filter(slug=intermediary).first()
        if broker is None or not broker.enabled:
            return None
        source = broker

    # Open-mode development diagnostics are direct JustWatch only, DEBUG-only.
    if (allow_diagnostics and route is None and PERMISSION_MODE == "open"
            and settings.DEBUG and source.slug == "justwatch"):
        return _open_receipt(source, countries, operations, now=now)

    config = source.configuration
    receipt = config.get(PERMISSION_KEY) if isinstance(config, Mapping) else None
    if not isinstance(receipt, dict):
        return None

    if route is not None:
        return _brokered_receipt(
            receipt, route, intermediary, countries, operations, now, credit_request_id,
        )
    if receipt.get("intermediary") is not None:
        return None
    if not (source.slug in ENDPOINTS and receipt.get("endpoint") == ENDPOINTS[source.slug]):
        return None

    if not (
        receipt.get("status") == "authorized"
        and all(
            isinstance(receipt.get(key), str) and 0 < len(receipt[key].strip()) <= 255
            for key in ("evidence_reference", "reviewed_by")
        )
        and receipt["evidence_reference"].strip() != DIAGNOSTIC_REFERENCE
        and not receipt["evidence_reference"].strip().startswith(NOTTE_COHORT_REFERENCE_PREFIX)
        and _covers(countries, receipt.get("countries"))
        and _covers(operations, receipt.get("operations"))
        and _valid_window(receipt, now) is not None
    ):
        return None

    if source.slug == "justwatch":
        limit = receipt.get("maximum_requests")
        interval = receipt.get("minimum_interval_seconds")
        if (
            type(limit) is not int or not 0 < limit <= 2_147_483_647
            or type(interval) not in (int, float) or not 0 < interval <= 86_400
            or not isfinite(interval)
        ):
            return None
    return receipt


def title_source_is_authorized(slug, country, content_type, *, source=None, intermediary=None):
    if source is None:
        source = Source.objects.filter(slug=slug).first()
    if slug == "watchmode":
        operations = ("search", "title_sources")
    elif slug == "justwatch" or slug in INTERMEDIARIES:
        operations = ("search", "seasons") if content_type == "series" else ("search",)
    else:
        operations = ("show_availability",)
    forwarded = intermediary or (slug if slug in INTERMEDIARIES else None)
    return bool(reviewed_permission(source, country, operations, intermediary=forwarded))
