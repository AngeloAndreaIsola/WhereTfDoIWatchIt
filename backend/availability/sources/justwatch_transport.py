"""JustWatch transport for #247: narrow transport abstraction WITH strict safety.

The transport abstraction (AvailabilityTransport / DirectHTTPTransport /
NotteFunctionTransport) is preserved, but every safety property from the
previously green revision 4b12d8e is retained: durable pre-send reservation,
request-budget enforcement and settlement, Stage D exclusivity, full-market
subset validation, endpoint/operation/query validation and fail-closed
handling of missing scope. Notte is a transport only; JustWatch is the source.
"""

import abc
import json as _json
import os
import logging
import time
from datetime import timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Dict, Optional

from django.db import connection, transaction
from django.utils import timezone

from availability.models import AvailabilityStageDRun, JustWatchRequestBudget, Source
from availability.services.source_permissions import ENDPOINTS, reviewed_permission

from .base import SourceFetchStopped, SourceQuotaExceeded
from .justwatch_client import (
    SEARCH_TITLES_QUERY, SEASONS_QUERY, GRAPHQL_URL,
)

_APPROVED_DOCUMENTS = {
    SEARCH_TITLES_QUERY: ("GetSearchTitles", "search"),
    SEASONS_QUERY: ("GetTitleNode", "seasons"),
}

logger = logging.getLogger(__name__)

# Pinned "JustWatch GraphQL Passthrough" Notte function constants.
NOTTE_GQL_PASSTHROUGH_FUNCTION_ID = "09303f5b-32b0-4fc3-8ae9-332838cbc53b"
NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION = "v20261201_085723"

EGRESS_MODE = os.environ.get("AVAILABILITY_EGRESS", "direct")


def _retry_until(value, now):
    try:
        return now + timedelta(seconds=max(600, int(value)))
    except (TypeError, ValueError, OverflowError):
        pass
    try:
        return max(now + timedelta(minutes=10), parsedate_to_datetime(value))
    except (TypeError, ValueError, OverflowError):
        return now + timedelta(minutes=10)


def check_request_budget(budget, permission, now):
    # The caller holds the same Source row lock across receipt versions and paths.
    if JustWatchRequestBudget.objects.filter(in_progress=True).exists() or budget.denied:
        raise SourceFetchStopped("JustWatch is stopped pending permission or attempt review")
    if JustWatchRequestBudget.objects.filter(blocked_until__gt=now).exists():
        raise SourceQuotaExceeded("JustWatch rate window is still active", kind="rate_limit")
    if budget.attempts >= permission["maximum_requests"]:
        raise SourceQuotaExceeded("JustWatch permission request budget exhausted", kind="local_budget")


def charge_request_budget(budget, now):
    budget.attempts += 1
    budget.last_reserved_at = now
    budget.in_progress = True
    budget.save(update_fields=["attempts", "last_reserved_at", "in_progress"])


def record_request_budget_response(budget, status, headers, now):
    budget.in_progress = False
    budget.denied = status in (401, 403) or 300 <= status < 400
    if status == 429:
        budget.blocked_until = _retry_until(headers.get("Retry-After"), now)
    budget.save(update_fields=["in_progress", "denied", "blocked_until"])


def _reserve(operation, countries, *, intermediary=None):
    """Durable pre-send reservation with full, route-bound scope validation.

    Restored behaviour from the green revision 4b12d8e plus T2 route binding:
    a rejected in-transaction send, explicit market, reviewed permission covering
    EVERY requested country for the SELECTED TRANSPORT, Stage D exclusivity,
    budget/pacing checks and a durable in_progress charge before any egress.
    """
    if connection.in_atomic_block:
        raise SourceFetchStopped("JustWatch requires a durable pre-send reservation")
    if not countries:
        raise SourceFetchStopped("JustWatch requires an explicit market")
    while True:
        with transaction.atomic():
            now = timezone.now()
            source = Source.objects.select_for_update().filter(slug="justwatch").first()
            permission = reviewed_permission(
                source, countries[0], [operation], now=now, intermediary=intermediary,
            )
            if permission is None or not set(countries).issubset(permission["countries"]):
                raise SourceFetchStopped("JustWatch has no reviewed permission for this operation and market")
            if AvailabilityStageDRun.objects.exists():
                raise SourceFetchStopped("The disposable Stage D run owns JustWatch on this database")
            budget, _ = JustWatchRequestBudget.objects.get_or_create(
                evidence_reference=permission["evidence_reference"].strip(),
            )
            check_request_budget(budget, permission, now)
            latest = JustWatchRequestBudget.objects.order_by(
                "-last_reserved_at"
            ).filter(last_reserved_at__isnull=False).first()
            gap = permission["minimum_interval_seconds"]
            wait = gap - (now - latest.last_reserved_at).total_seconds() if latest else 0
            if wait <= 0:
                charge_request_budget(budget, now)
                return budget
            if wait >= 60:
                raise SourceQuotaExceeded("JustWatch permission pacing window is active", kind="rate_limit")
        time.sleep(wait)


class TransportResponse:
    """Common transport response contract preserving raw source semantics."""

    def __init__(self, status_code: int, body: Any = None, headers: Optional[Dict[str, str]] = None, transport_identity: str = "direct", metadata: Optional[Dict[str, Any]] = None, raw_response: Any = None):
        if not isinstance(status_code, int) or isinstance(status_code, bool) or not (100 <= status_code <= 599):
            raise ValueError(f"Invalid or out-of-range HTTP status value: {status_code}")
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}
        self.transport_identity = transport_identity
        self.metadata = metadata or {}
        self.url = ""
        self.encoding = "utf-8"
        self._raw_response = raw_response

        if raw_response is not None:
            self._content = None
            self._body_str = None
            return

        if body is None:
            # A missing body must never be interpreted as a successful empty
            # availability result.
            raise ValueError("Transport response body is missing")
        if isinstance(body, bytes):
            self._content = body
            self._body_str = body.decode("utf-8", errors="replace")
        elif isinstance(body, str):
            self._content = body.encode("utf-8")
            self._body_str = body
        else:
            try:
                serialized = _json.dumps(body)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Malformed response body structure: {exc}") from exc
            self._content = serialized.encode("utf-8")
            self._body_str = serialized

    def json(self) -> Any:
        if self._raw_response is not None:
            return self._raw_response.json()
        try:
            return _json.loads(self._body_str)
        except (TypeError, ValueError) as exc:
            if 200 <= self.status_code < 300:
                raise SourceFetchStopped(
                    f"Transport returned HTTP {self.status_code} with non-JSON body"
                ) from exc
            raise

    @property
    def content(self) -> bytes:
        if self._raw_response is not None:
            return self._raw_response.content
        return self._content

    @property
    def text(self) -> str:
        if self._raw_response is not None:
            return self._raw_response.text
        return self._body_str


# Backwards-compatible shim alias used by existing hardening tests/callers.
_Response = TransportResponse


class AvailabilityTransport(abc.ABC):
    """Narrow internal interface for executing availability transport requests."""

    @abc.abstractmethod
    def execute(self, request: Dict[str, Any]) -> TransportResponse:
        """Execute validated request and return a TransportResponse."""
        pass


def _validate_request_contract(request: Dict[str, Any]) -> None:
    # Low-level contract validation: malformed structured input is a ValueError.
    # Authorization/scope failures are raised as SourceFetchStopped in post().
    destination = request.get("destination")
    if not destination:
        raise ValueError("Request contract missing 'destination'")
    if destination != ENDPOINTS["justwatch"]:
        raise SourceFetchStopped("JustWatch endpoint is outside the reviewed scope")
    json_payload = request.get("json_payload") or request.get("json")
    if not json_payload or not isinstance(json_payload, dict):
        raise ValueError("Request contract missing or invalid 'json_payload'")
    query = json_payload.get("query")
    approved = _APPROVED_DOCUMENTS.get(query) if isinstance(query, str) else None
    if approved is None:
        raise SourceFetchStopped("GraphQL document is not an approved pinned query")
    expected_name, expected_operation = approved
    if json_payload.get("operationName") != expected_name:
        raise SourceFetchStopped("GraphQL operationName does not match the approved document")
    operation = request.get("operation")
    if operation != expected_operation:
        raise SourceFetchStopped("Declared operation does not match the approved document")
    variables = json_payload.get("variables")
    if not isinstance(variables, dict):
        raise ValueError("Request contract requires a variables mapping")
    countries = request.get("countries")
    if countries:
        requested = {str(c).upper() for c in countries}
        declared = str(variables.get("country", "")).upper()
        if declared and declared not in requested:
            raise SourceFetchStopped("Request market is outside the reviewed scope")


class DirectHTTPTransport(AvailabilityTransport):
    """Direct HTTP transport adapter using requests (no SDK credentials)."""

    def execute(self, request: Dict[str, Any]) -> TransportResponse:
        _validate_request_contract(request)
        json_payload = request.get("json_payload") or request.get("json")
        destination = request["destination"]
        import requests
        try:
            with requests.Session() as session:
                session.trust_env = False
                session.mount("https://", requests.adapters.HTTPAdapter(max_retries=0))
                resp = session.post(
                    destination, json=json_payload, headers=request.get("headers"),
                    timeout=request.get("timeout"), allow_redirects=False,
                )
        except requests.RequestException:
            # Let network-level failures propagate unchanged: Stage D classifies
            # requests.RequestException as an unconfirmed-but-spent send. The
            # committed/held reservation remains for reconciliation across restarts.
            logger.error("DirectHTTPTransport network failure")
            raise
        except Exception as exc:
            logger.error("DirectHTTPTransport execution failed")
            raise SourceFetchStopped("Direct HTTP transport execution failed") from exc
        text = getattr(resp, "text", None)
        if isinstance(text, str):
            return TransportResponse(
                status_code=resp.status_code, body=text,
                headers=dict(resp.headers), transport_identity="direct",
                metadata={"source_identity": request.get("source_identity"), "destination": destination},
            )
        # Callers (and tests) may provide a response object whose JSON is
        # authoritative but whose text/content are not materialised. Preserve it.
        return TransportResponse(
            status_code=resp.status_code, headers=dict(resp.headers),
            transport_identity="direct", raw_response=resp,
            metadata={"source_identity": request.get("source_identity"), "destination": destination},
        )


class NotteFunctionTransport(AvailabilityTransport):
    """Notte function-based transport adapter; egress only via pinned function."""

    def execute(self, request: Dict[str, Any]) -> TransportResponse:
        _validate_request_contract(request)
        json_payload = request.get("json_payload") or request.get("json")
        query = json_payload["query"]
        variables = json_payload.get("variables", {})
        # Exact pinning: caller-provided overrides are never accepted. Only the
        # approved pinned function identity/version may execute.
        function_id = NOTTE_GQL_PASSTHROUGH_FUNCTION_ID
        function_version = NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION
        if request.get("function_id") not in (None, function_id):
            raise SourceFetchStopped("Notte function identity override is not permitted")
        if request.get("function_version") not in (None, function_version):
            raise SourceFetchStopped("Notte function version override is not permitted")
        if function_id == "..." or function_version.startswith("v20261124_..."):
            raise SourceFetchStopped(
                "JustWatch Notte GraphQL Passthrough function not pinned; "
                "deploy with a concrete id/version and retry"
            )
        try:
            from notte_sdk import NotteClient
        except ImportError as exc:
            raise SourceFetchStopped(
                "notte client unavailable; Notte transport is mandatory for egress"
            ) from exc
        try:
            client = NotteClient(api_key=os.environ.get("NOTTE_API_KEY"))
        except ImportError as exc:
            raise SourceFetchStopped(
                "notte client unavailable; Notte transport is mandatory for egress"
            ) from exc
        except Exception as exc:
            logger.error("NotteFunctionTransport client construction failed")
            raise SourceFetchStopped("JustWatch Notte transport configuration failed") from exc
        try:
            run = client.Function(function_id).run(
                query=query, variables=variables, version=function_version,
                raise_on_failure=True, stream=False,
            )
            result = run.result
        except Exception as exc:
            logger.error("NotteFunctionTransport execution failed")
            raise SourceFetchStopped("JustWatch Notte GraphQL Passthrough failed") from exc
        if not isinstance(result, dict):
            raise SourceFetchStopped("Malformed Notte result structure")
        status = result.get("status")
        if status is None or not isinstance(status, int) or isinstance(status, bool):
            raise SourceFetchStopped(f"Validate missing or non-numeric status values: {status}")
        body = result.get("body", {})
        response_headers = dict(result.get("headers") or {})
        return TransportResponse(
            status_code=status, body=body, headers=response_headers,
            transport_identity="notte",
            metadata={"source_identity": request.get("source_identity"),
                      "function_id": function_id, "function_version": function_version},
        )


def _invoke_notte_gql_passthrough(search_titles_query, variables, headers=None, timeout=None):
    """Compatibility shim for Notte passthrough callers/tests.

    Delegates to the pinned NotteFunctionTransport and returns a
    requests.Response-compatible TransportResponse. The pin is enforced by the
    adapter (a stale/unpinned function id/version fails closed).
    """
    if NOTTE_GQL_PASSTHROUGH_FUNCTION_ID == "..." or NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION.startswith("v20261124_..."):
        raise SourceFetchStopped(
            "JustWatch Notte GraphQL Passthrough function not pinned; "
            "deploy with a concrete id/version and retry"
        )
    request_contract = {
        "destination": ENDPOINTS["justwatch"],
        "operation": "search",
        "json_payload": {"query": search_titles_query, "variables": variables},
        "source_identity": "justwatch",
    }
    return NotteFunctionTransport().execute(request_contract)


def get_transport(selected_transport: Optional[str] = None) -> AvailabilityTransport:
    """Select transport explicitly; no automatic fallback between transports."""
    transport_choice = selected_transport
    if not transport_choice:
        egress_mode = os.environ.get("AVAILABILITY_EGRESS", "direct").strip().lower()
        if egress_mode == "notte":
            transport_choice = "notte"
        elif egress_mode in ("direct", ""):
            transport_choice = "direct"
        else:
            raise ValueError(f"Unknown route / egress configuration value: {egress_mode}")
    transport_choice = transport_choice.strip().lower()
    if transport_choice == "direct":
        return DirectHTTPTransport()
    elif transport_choice == "notte":
        return NotteFunctionTransport()
    else:
        raise ValueError(f"Unknown transport selection: {transport_choice}")


def post(url, *, json, headers=None, timeout=None, operation=None, countries=None, selected_transport=None):
    """Budgeted, reviewed JustWatch request through an explicitly selected transport.

    All scope information is required; missing operation or market fails closed.
    A durable reservation is committed before any egress. The selected transport
    is the only adapter used (no fallback), and its provenance is preserved.
    """
    if url != ENDPOINTS["justwatch"]:
        raise SourceFetchStopped("JustWatch endpoint is outside the reviewed scope")
    if not operation or not isinstance(operation, str):
        raise SourceFetchStopped("JustWatch requires an explicit operation")
    if not countries or not isinstance(countries, (list, tuple)) or not all(
        isinstance(c, str) and c for c in countries
    ):
        raise SourceFetchStopped("JustWatch requires an explicit market scope")

    # Route binding: a Notte transport requires a brokered receipt; a direct
    # receipt can never authorize Notte. Resolve the effective transport first.
    effective = get_transport(selected_transport=selected_transport)
    is_notte = isinstance(effective, NotteFunctionTransport)
    budget = _reserve(operation, list(countries), intermediary="notte" if is_notte else None)
    try:
        # Execute the EXACT transport that was authorized — no re-resolution,
        # no legacy EGRESS_MODE shim, no fallback after reservation.
        response = effective.execute({
            "source_identity": "justwatch",
            "selected_transport": "notte" if is_notte else "direct",
            "destination": url,
            "operation": operation,
            "json_payload": json,
            "variables": (json or {}).get("variables", {}),
            "countries": list(countries),
            "timeout": timeout,
            "headers": headers,
        })
    except (SourceFetchStopped, SourceQuotaExceeded, ValueError):
        raise
    except Exception as exc:
        raise SourceFetchStopped("JustWatch request interrupted; reconciliation required") from exc

    status = getattr(response, "status_code", None)
    record_request_budget_response(budget, status, getattr(response, "headers", {}), timezone.now())
    if budget.denied:
        raise SourceFetchStopped(f"JustWatch refused the request with HTTP {status}")
    if status == 429:
        raise SourceQuotaExceeded("JustWatch returned HTTP 429", kind="rate_limit", status_code=429)
    return response


def post_once(url, *, json, headers=None, timeout=None, operation=None, countries=None, selected_transport=None):
    """Raw single-send egress primitive — NO budget reservation, NO permission check.

    The Stage D runner has its own signed, durable reservation path and calls
    this directly; adding a second budget charge here would double-count an
    already-reserved authorized attempt. Callers wanting budgeted egress use
    post(). The probe recorder patches this function.
    """
    # Legacy shim path: module-level EGRESS_MODE="notte" routes through the
    # pinned passthrough helper (kept for existing hardening tests/callers).
    if selected_transport is None and EGRESS_MODE == "notte":
        query = (json or {}).get("query")
        if not query:
            raise SourceFetchStopped("JustWatch Notte poller payload lacks a query document")
        return _invoke_notte_gql_passthrough(query, (json or {}).get("variables", {}), headers, timeout)

    transport = get_transport(selected_transport=selected_transport)
    # Map the GraphQL operationName to the internal reviewed operation scope.
    _name_to_operation = {"GetSearchTitles": "search", "GetTitleNode": "seasons"}
    op = operation or _name_to_operation.get((json or {}).get("operationName"), "search")
    request_contract = {
        "source_identity": "justwatch",
        "selected_transport": selected_transport or getattr(transport, "transport_identity", "direct"),
        "destination": url,
        "operation": op,
        "json_payload": json,
        "variables": (json or {}).get("variables", {}),
        "countries": list(countries) if countries else None,
        "timeout": timeout,
        "headers": headers,
    }
    return transport.execute(request_contract)
