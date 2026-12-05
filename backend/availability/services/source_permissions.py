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
from datetime import datetime, timedelta
from math import isfinite
from typing import Mapping

from django.conf import settings
from django.utils import timezone

from availability.models import Source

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
NOTTE_FUNCTION_ID = "09303f5b-32b0-4fc3-8ae9-332838cbc53b"
NOTTE_FUNCTION_VERSION = "v20261201_085723"

PERMISSION_MODE = os.environ.get("AVAILABILITY_PERMISSION_MODE", "strict")
_OPEN_FROM = timezone.now()
_OPEN_UNTIL = _OPEN_FROM + timedelta(hours=12)
_DEV_COUNTRIES = frozenset({"NL"})
_DEV_OPERATIONS = frozenset({"search", "seasons"})
_DEV_MAX_REQUESTS = 40
_DEV_MIN_INTERVAL_SECONDS = 5.0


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


# Evidence-derived bases are observations, never independent authorization.
# A probe run cannot grant or renew the permission it merely observed.
_EVIDENCE_DERIVED_BASES = frozenset({
    "observed_notte_function_run", "probe_evidence", "self_issued",
    "observed_transport_evidence", "notte_function_run",
})


def _valid_authorization(auth, now, *, receipt=None, country=None, operations=None):
    """Independently reviewed, bounded authorization with a consistent scope.

    Evidence-derived bases are rejected: observations cannot authorize. The
    nested scope must agree with the outer receipt (source, route and markets)
    and with the actual request (country and operations).
    """
    if not isinstance(auth, dict) or auth.get("declared") is not True:
        return None
    required = ("basis", "posture", "kill_switch_holder", "granted_by",
                "valid_from", "valid_until")
    if not all(_text(auth.get(key)) for key in required):
        return None
    if auth.get("basis") in _EVIDENCE_DERIVED_BASES:
        return None
    scope = auth.get("scope")
    if (not isinstance(scope, dict) or not scope
            or not isinstance(auth.get("stop_conditions"), list)
            or not auth["stop_conditions"]):
        return None
    if not all(_text(cond) for cond in auth["stop_conditions"]):
        return None
    if receipt is not None:
        # Nested scope must agree with the outer receipt and the actual request.
        if scope.get("source") not in (None, "justwatch"):
            return None
        if scope.get("intermediary") not in (None, receipt.get("intermediary")):
            return None
        nested_countries = scope.get("countries")
        if nested_countries is not None:
            if not isinstance(nested_countries, list):
                return None
            outer = set(receipt.get("countries") or [])
            if not set(nested_countries).issubset(outer):
                return None
            if country is not None and country not in nested_countries:
                return None
        elif country is not None and country not in (receipt.get("countries") or []):
            return None
        nested_ops = scope.get("operations")
        if nested_ops is not None:
            if not isinstance(nested_ops, list):
                return None
            if operations and not set(operations).issubset(set(nested_ops)):
                return None
    try:
        start = datetime.fromisoformat(auth["valid_from"])
        stop = datetime.fromisoformat(auth["valid_until"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if timezone.is_naive(start) or timezone.is_naive(stop) or not start <= (now or timezone.now()) < stop:
        return None
    return (start, stop)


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
    if not isinstance(delta, dict) or not all(type(delta.get(k)) is int for k in ("before", "after", "delta")):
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
        if credit_request_id is not None and run_id == str(credit_request_id):
            return None
    return runs


def _intermediary_slugs(route, intermediary):
    allowed = {intermediary}
    for slug, endpoint in ENDPOINTS.items():
        if endpoint == route["destination"]:
            allowed.add(slug)
    return allowed


def _open_receipt(source, country, operations):
    """Short-lived, bounded JustWatch-only receipt for local DEBUG sessions.

    The 12-hour window is anchored to the durable ledger row's first reservation
    (`last_reserved_at`), not a module-level timestamp, so a process restart
    cannot extend the diagnostic window. The stable evidence reference also
    keeps shared budget consumption across transports and restarts.
    """
    if (
        not settings.DEBUG
        or not source or not source.enabled or source.slug != "justwatch"
        or country not in _DEV_COUNTRIES
        or not operations
        or not all(isinstance(op, str) and op in _DEV_OPERATIONS for op in operations)
    ):
        return None
    evidence_ref = "local-dev:justwatch-nl"
    try:
        from availability.models import JustWatchRequestBudget
        row = JustWatchRequestBudget.objects.filter(evidence_reference=evidence_ref).first()
    except Exception:
        row = None
    now = timezone.now()
    anchor = getattr(row, "last_reserved_at", None) if row else None
    if anchor is None:
        anchor = now
    start = anchor
    stop = anchor + timedelta(hours=12)
    if not start <= now < stop:
        return None
    return {
        "status": "authorized",
        "endpoint": ENDPOINTS["justwatch"],
        "evidence_reference": evidence_ref,
        "reviewed_by": "local-debug-only; not reviewed source authorization",
        "countries": sorted(_DEV_COUNTRIES),
        "operations": sorted(_DEV_OPERATIONS),
        "valid_from": start.isoformat(),
        "valid_until": stop.isoformat(),
        "maximum_requests": _DEV_MAX_REQUESTS,
        "minimum_interval_seconds": _DEV_MIN_INTERVAL_SECONDS,
    }


def _brokered_receipt(receipt, route, intermediary, country, operations, now, credit_request_id):
    """Validate a route-bound brokered receipt (shared by preferred and legacy paths)."""
    if not isinstance(receipt, dict):
        return None
    if not (
        receipt.get("intermediary") == intermediary
        and receipt.get("endpoint") == route["destination"]
        and receipt.get("transport_endpoint") == route["transport_endpoint"]
        and receipt.get("manifest_digest") == _current_manifest_digest()
        and "authorization" in receipt and "evidence" in receipt
    ):
        return None
    window = _valid_authorization(
        receipt["authorization"], now,
        receipt=receipt, country=country, operations=operations,
    )
    evidence = _valid_evidence(receipt["evidence"], credit_request_id)
    if window is None or evidence is None:
        return None
    if not (
        receipt.get("status") == "authorized"
        and isinstance(receipt.get("evidence_reference"), str)
        and 0 < len(receipt["evidence_reference"].strip()) <= 255
        and isinstance(receipt.get("countries"), list) and country in receipt["countries"]
        and isinstance(receipt.get("operations"), list)
        and set(operations).issubset(set(receipt["operations"]))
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


def reviewed_permission(source, country, operations, *, now=None, intermediary=None, credit_request_id=None):
    """Return the receipt only for a current, explicitly approved, route-bound scope."""
    if intermediary is not None:
        if intermediary not in INTERMEDIARIES:
            return None
        if source is None:
            source = Source.objects.filter(slug=intermediary).first()
    if not source or not source.enabled or not country:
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
        if isinstance(route_receipt, dict):
            return _brokered_receipt(
                route_receipt, route, intermediary, country, operations,
                now, credit_request_id,
            )
        # Legacy compatibility: some historical fixtures kept the brokered
        # receipt on a separate transport Source row. Accepted, but not required.
        broker = Source.objects.filter(slug=intermediary).first()
        if broker is None or not broker.enabled:
            return None
        source = broker

    # Open-mode development diagnostics are direct JustWatch only, DEBUG-only.
    if route is None and PERMISSION_MODE == "open" and settings.DEBUG and source.slug == "justwatch":
        return _open_receipt(source, country, operations)

    config = source.configuration
    receipt = config.get(PERMISSION_KEY) if isinstance(config, Mapping) else None
    if not isinstance(receipt, dict):
        return None

    window = None
    if route is not None:
        return _brokered_receipt(
            receipt, route, intermediary, country, operations, now, credit_request_id,
        )
    else:
        # Direct path: a brokered receipt can NEVER be replayed here.
        if receipt.get("intermediary") is not None:
            return None
        if not (source.slug in ENDPOINTS and receipt.get("endpoint") == ENDPOINTS[source.slug]):
            return None

    if not (
        receipt.get("status") == "authorized"
        and all(
            isinstance(receipt.get(key), str) and 0 < len(receipt[key].strip()) <= 255
            for key in (("evidence_reference",) if route is not None else ("evidence_reference", "reviewed_by"))
        )
        and isinstance(receipt.get("countries"), list) and country in receipt["countries"]
        and isinstance(receipt.get("operations"), list)
        and set(operations).issubset(set(receipt["operations"]))
    ):
        return None

    if window is None:
        try:
            start = datetime.fromisoformat(receipt["valid_from"])
            stop = datetime.fromisoformat(receipt["valid_until"])
            if timezone.is_naive(start) or timezone.is_naive(stop) or not start <= (now or timezone.now()) < stop:
                return None
        except (KeyError, TypeError, ValueError, OverflowError):
            return None

    if source.slug == "justwatch" or receipt.get("intermediary") is not None:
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
