"""Operator-reviewed outbound permissions for application availability checks.

Canonical brokered call shape: callers pass ``slug="justwatch"`` together with
``intermediary="notte"``. The JustWatch slug owns offer provenance; Notte is
only the observed transport. ``slug="notte"`` is also accepted as a shortcut
that resolves the same receipt from the transport Source row.
"""

import uuid
from datetime import datetime
from math import isfinite
from typing import Mapping

from django.utils import timezone

from availability.models import Source

PERMISSION_KEY = "outbound_availability_permission"
ENDPOINTS = {
    "justwatch": "https://apis.justwatch.com/graphql",
    "watchmode": "https://api.watchmode.com/v1",
    "streaming_availability": "https://streaming-availability.p.rapidapi.com",
}

# Transport intermediaries carry traffic to a reviewed destination. They are
# not provenance: an offer observed through Notte is still a JustWatch offer.
INTERMEDIARIES = {
    "notte": {
        "transport_endpoint": "https://api.notte.cc/scrape",
        "destination": "https://apis.justwatch.com/graphql",
    },
}

# Pinned Stage D title manifest. The policy module owns the authoritative pin;
# this module-level copy is a fallback for import orders where policy is not
# yet loaded. Tests assert the two stay identical.
MANIFEST_SHA256 = "d7308681ae99376352eeedf9d271e63fa2a6e02e63a6e801d7e9b6d749fb8727"
CURRENT_MANIFEST_DIGEST = MANIFEST_SHA256

PROBE_FUNCTION_ID = "fe1b97b6-4d60-4371-ab9c-5a52f4f2d973"
PROBE_FUNCTION_VERSION = "v20261124_150434"

_SEARCH_GRAPHQL_OPERATIONS = {"GetSearchTitles"}


def _current_manifest_digest():
    """Read the pinned digest without creating an import cycle."""
    try:
        from availability.services.issue97_stage_d_policy import (
            MANIFEST_SHA256 as policy_digest,
        )
    except (ImportError, AttributeError):
        return CURRENT_MANIFEST_DIGEST
    return policy_digest or CURRENT_MANIFEST_DIGEST


def _content_operations(content_type):
    """Translate a title kind or GraphQL operation name into receipt scopes."""
    if content_type == "series":
        return ("search", "seasons")
    if content_type in _SEARCH_GRAPHQL_OPERATIONS:
        return ("search",)
    return ("search",)


def _is_uuid(value):
    try:
        uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return False
    return True


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _valid_authorization(auth, now):
    if not isinstance(auth, dict):
        return None
    required = (
        "basis", "posture", "kill_switch_holder", "granted_by",
        "valid_from", "valid_until",
    )
    if auth.get("declared") is not True:
        return None
    if not all(_text(auth.get(key)) for key in required):
        return None
    if (
        not isinstance(auth.get("scope"), dict)
        or not auth["scope"]
        or not isinstance(auth.get("stop_conditions"), list)
        or not auth["stop_conditions"]
    ):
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
    if not isinstance(evidence, dict):
        return None
    if evidence.get("function_version") != PROBE_FUNCTION_VERSION:
        return None
    delta = evidence.get("request_count_delta")
    if not isinstance(delta, dict):
        return None
    if not all(type(delta.get(key)) is int for key in ("before", "after", "delta")):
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
        if run.get("function_id") != PROBE_FUNCTION_ID:
            return None
        if run.get("function_version") != PROBE_FUNCTION_VERSION:
            return None
        if credit_request_id is not None and run_id == str(credit_request_id):
            return None
    return runs


def _intermediary_slugs(route, intermediary):
    """Sources allowed to carry one intermediary receipt.

    The transport slug and every direct source whose endpoint is the
    intermediary destination are valid. For Notte that means both ``notte``
    (transport row) and ``justwatch`` (canonical provenance row).
    """
    allowed = {intermediary}
    for slug, endpoint in ENDPOINTS.items():
        if endpoint == route["destination"]:
            allowed.add(slug)
    return allowed


def reviewed_permission(
    source, country, operations, *, now=None, intermediary=None, credit_request_id=None
):
    """Return the receipt only for a current and explicitly approved scope."""
    if intermediary is not None:
        if intermediary not in INTERMEDIARIES:
            return None
        # The caller may supply the Source explicitly (transport calls) or let
        # the guard resolve it from the intermediary slug (policy checks).
        if source is None:
            source = Source.objects.filter(slug=intermediary).first()
    if not source or not source.enabled or not country:
        return None
    route = INTERMEDIARIES.get(intermediary) if intermediary is not None else None
    if route is not None and source.slug not in _intermediary_slugs(route, intermediary):
        return None
    if route is not None and source.slug != intermediary:
        # Canonical callers pass the provenance slug (justwatch) together with
        # the broker. The receipt lives on the transport Source row, so resolve
        # it from the intermediary slug before reading configuration.
        broker = Source.objects.filter(slug=intermediary).first()
        if broker is None or not broker.enabled:
            return None
        source = broker

    config = source.configuration
    receipt = config.get(PERMISSION_KEY) if isinstance(config, Mapping) else None
    if not isinstance(receipt, dict):
        return None

    if route is not None:
        if not (
            receipt.get("intermediary") == intermediary
            and receipt.get("endpoint") == route["destination"]
            and receipt.get("transport_endpoint") == route["transport_endpoint"]
            and receipt.get("manifest_digest") == _current_manifest_digest()
        ):
            return None
        if "authorization" not in receipt or "evidence" not in receipt:
            return None
        window = _valid_authorization(receipt["authorization"], now)
        evidence = _valid_evidence(receipt["evidence"], credit_request_id)
        if window is None or evidence is None:
            return None
    else:
        window = None
        # A brokered receipt cannot be replayed through the direct path.
        if receipt.get("intermediary") is not None:
            return None
        # Direct source path is unchanged: only registered endpoints pass.
        if not (
            source.slug in ENDPOINTS
            and receipt.get("endpoint") == ENDPOINTS[source.slug]
        ):
            return None

    if not (
        receipt.get("status") == "authorized"
        and all(
            isinstance(receipt.get(key), str) and 0 < len(receipt[key].strip()) <= 255
            for key in (("evidence_reference",) if route is not None else ("evidence_reference", "reviewed_by"))
        )
        and isinstance(receipt.get("countries"), list) and country in receipt["countries"]
        and isinstance(receipt.get("operations"), list)
    ):
        return None
    if not set(operations).issubset(set(receipt["operations"])):
        return None

    if window is None:
        try:
            start = datetime.fromisoformat(receipt["valid_from"])
            stop = datetime.fromisoformat(receipt["valid_until"])
            if timezone.is_naive(start) or timezone.is_naive(stop) or not start <= (now or timezone.now()) < stop:
                return None
        except (KeyError, TypeError, ValueError, OverflowError):
            return None

    # JustWatch direct receipts and every intermediary receipt must reserve a
    # bounded rate budget. Absent or nonsensical limits fail closed. The types
    # and ranges are the ones the original direct-path guard enforced.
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
        operations = _content_operations(content_type)
    else:
        operations = ("show_availability",)
    forwarded = intermediary or (slug if slug in INTERMEDIARIES else None)
    return bool(reviewed_permission(source, country, operations, intermediary=forwarded))
