"""Operator-reviewed outbound permissions for application availability checks."""

import os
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

PERMISSION_MODE = os.environ.get("AVAILABILITY_PERMISSION_MODE", "strict")
_OPEN_FROM = timezone.now()
_OPEN_UNTIL = _OPEN_FROM + timedelta(hours=12)
_DEV_COUNTRIES = frozenset({"NL"})
_DEV_OPERATIONS = frozenset({"search", "seasons"})
_DEV_MAX_REQUESTS = 40
_DEV_MIN_INTERVAL_SECONDS = 5.0


def _open_receipt(source, country, operations):
    """Short-lived, bounded JustWatch-only receipt for local DEBUG sessions.

    Never synthesize permission for a production process or another source.
    The stable evidence reference keeps the local attempt ledger across restarts.
    """
    if (
        not settings.DEBUG
        or not source or not source.enabled or source.slug != "justwatch"
        or country not in _DEV_COUNTRIES
        or not operations
        or not all(isinstance(op, str) and op in _DEV_OPERATIONS for op in operations)
        or timezone.now() >= _OPEN_UNTIL
    ):
        return None
    return {
        "status": "authorized",
        "endpoint": ENDPOINTS["justwatch"],
        "evidence_reference": "local-dev:justwatch-nl",
        "reviewed_by": "local-debug-only; not reviewed source authorization",
        "countries": sorted(_DEV_COUNTRIES),
        "operations": sorted(_DEV_OPERATIONS),
        "valid_from": _OPEN_FROM.isoformat(),
        "valid_until": _OPEN_UNTIL.isoformat(),
        "maximum_requests": _DEV_MAX_REQUESTS,
        "minimum_interval_seconds": _DEV_MIN_INTERVAL_SECONDS,
    }


def reviewed_permission(source, country, operations, *, now=None):
    """Return the receipt only for a current and explicitly approved scope."""
    if not source or not source.enabled or not country:
        return None
    if PERMISSION_MODE == "open" and settings.DEBUG and source.slug == "justwatch":
        return _open_receipt(source, country, operations)
    config = source.configuration
    receipt = config.get(PERMISSION_KEY) if isinstance(config, Mapping) else None
    if not isinstance(receipt, dict):
        return None
    if not (
        receipt.get("status") == "authorized" and source.slug in ENDPOINTS
        and receipt.get("endpoint") == ENDPOINTS[source.slug]
        and all(
            isinstance(receipt.get(key), str) and 0 < len(receipt[key].strip()) <= 255
            for key in ("evidence_reference", "reviewed_by")
        )
        and isinstance(receipt.get("countries"), list) and country in receipt["countries"]
        and isinstance(receipt.get("operations"), list)
        and all(op in receipt["operations"] for op in operations)
    ):
        return None
    try:
        start = datetime.fromisoformat(receipt["valid_from"])
        stop = datetime.fromisoformat(receipt["valid_until"])
        if timezone.is_naive(start) or timezone.is_naive(stop) or not start <= (now or timezone.now()) < stop:
            return None
    except (KeyError, TypeError, ValueError, OverflowError):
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


def title_source_is_authorized(slug, country, content_type, *, source=None):
    if source is None:
        source = Source.objects.filter(slug=slug).first()
    if slug == "justwatch":
        operations = ("search", "seasons") if content_type == "series" else ("search",)
    elif slug == "watchmode":
        operations = ("search", "title_sources")
    else:
        operations = ("show_availability",)
    return bool(reviewed_permission(source, country, operations))
