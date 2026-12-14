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
import logging
import math
import os
import re
import stat
import time
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from datetime import timedelta
from email.utils import parsedate_to_datetime
from typing import Any, Dict, Optional

from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone

from availability.models import AvailabilityNotteCohortRun, AvailabilityStageDRun, JustWatchRequestBudget, Source
from availability.services.source_permissions import (
    DIAGNOSTIC_REFERENCE, ENDPOINTS, NOTTE_FUNCTION_ID, NOTTE_FUNCTION_VERSION, enforce_cost_policy,
    reviewed_permission, zero_cost_enforced, zero_cost_mode_invalid,
)

from .base import SourceFetchStopped, SourceQuotaExceeded
from .justwatch_client import (
    DETAILS_QUERY, EPISODES_QUERY, POPULAR_TITLES_QUERY, PROVIDERS_QUERY,
    SEARCH_TITLES_QUERY, SEASONS_QUERY, ScrubbedStopFailure,
    ScrubbedTransportFailure, _raise_clean, _scrub_transport_exception, offers_for_countries_query,
)

_APPROVED_DOCUMENTS = {
    SEARCH_TITLES_QUERY: ("GetSearchTitles", "search"),
    SEASONS_QUERY: ("GetTitleNode", "seasons"),
    POPULAR_TITLES_QUERY: ("GetPopularTitles", "catalogue"),
    PROVIDERS_QUERY: ("GetProviders", "providers"),
    DETAILS_QUERY: ("GetTitleNode", "details"),
    EPISODES_QUERY: ("GetTitleNode", "episodes"),
}
_NOTTE_OPERATIONS = {"search", "seasons"}
_MARKET = re.compile(r"[A-Z]{2}")
_OFFER_MARKETS = re.compile(r"(?m)^([A-Z]{2}): offers\(country: \1,")

logger = logging.getLogger(__name__)

NOTTE_GQL_PASSTHROUGH_FUNCTION_ID = NOTTE_FUNCTION_ID
NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION = NOTTE_FUNCTION_VERSION
_recorded_attempts = ContextVar("justwatch_recorded_attempts", default=None)


@contextmanager
def capture_transport_attempts():
    """Collect authorized client handoffs for the diagnostic command in this context."""
    attempts = []
    token = _recorded_attempts.set(attempts)
    try:
        yield attempts
    finally:
        _recorded_attempts.reset(token)


# B8 policy: three disjoint outcomes. (1) valid-representable delays are
# parsed exactly (Decimal/int, never lossy float), fractional part rounds
# UP, and are honored in full. (2) valid-but-unrepresentable delays (valid
# delay that cannot be stored as a datetime) use the durable denied stop:
# budget.denied=True stops all future reservations until manual review
# (check_request_budget:149-150), with no expiry and no timed cooldown.
# (3) invalid values (malformed/negative/NaN/Inf/empty/garbage/bool) get
# the 600s safe fallback. Invalid != valid: the fallback never applies
# to a valid delay. _MAX_RETRY_AFTER_SECONDS is kept only as a legacy
# constant for import compatibility; it is no longer a policy cap.
_MAX_RETRY_AFTER_SECONDS = 365 * 86400
_FALLBACK_SECONDS = 600
_UNREPRESENTABLE = object()


def _coerce_retry_after_seconds(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float):
        if not math.isfinite(value) or value < 0:
            return None
        return int(Decimal(str(value)).to_integral_value(rounding=ROUND_CEILING))
    if isinstance(value, str):
        text = value.strip()
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text):
            return None
        try:
            parsed = Decimal(text)
        except (InvalidOperation, ValueError):
            return None
        if parsed < 0 or not parsed.is_finite():
            return None
        return int(parsed.to_integral_value(rounding=ROUND_CEILING))
    return None


def _valid_retry_after_seconds(value):
    seconds = _coerce_retry_after_seconds(value)
    if seconds is not None:
        try:
            now_probe = timezone.now()
            now_probe + timedelta(seconds=seconds)
        except (OverflowError, ValueError):
            return _UNREPRESENTABLE
        return seconds
    if isinstance(value, str):
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError, IndexError):
            return None
        if parsed is not None and parsed.tzinfo is not None:
            return parsed
    return None


def _retry_until(value, now):
    valid = _valid_retry_after_seconds(value)
    if valid is _UNREPRESENTABLE:
        raise OverflowError("valid Retry-After delay is not representable; use durable denied stop")
    if isinstance(valid, int):
        try:
            return now + timedelta(seconds=max(_FALLBACK_SECONDS, valid))
        except (OverflowError, ValueError):
            return now + timedelta(seconds=_FALLBACK_SECONDS)
    if valid is not None:
        try:
            return max(now + timedelta(seconds=_FALLBACK_SECONDS), valid)
        except (OverflowError, ValueError, TypeError):
            return now + timedelta(seconds=_FALLBACK_SECONDS)
    return now + timedelta(seconds=_FALLBACK_SECONDS)


def _retry_after_headers(headers):
    """Sanitize Retry-After for _MalformedNotteResponse storage (never shorten valid)."""
    if not isinstance(headers, dict):
        return {}
    for key, value in headers.items():
        if not isinstance(key, str) or key.lower() != "retry-after":
            continue
        seconds = _coerce_retry_after_seconds(value)
        if seconds is not None:
            return {"Retry-After": str(seconds)}
        if _valid_retry_after_seconds(value) is _UNREPRESENTABLE and isinstance(value, int):
            try:
                return {"Retry-After": str(value)}
            except Exception:
                pass
        if isinstance(value, str):
            text = value.strip()
            if text:
                try:
                    parsed = parsedate_to_datetime(text)
                except (TypeError, ValueError, OverflowError, IndexError):
                    parsed = None
                if parsed is not None and parsed.tzinfo is not None:
                    return {"Retry-After": text}
        return {}
    return {}


def check_request_budget(budget, permission, now):
    # All rows account for this source and endpoint. Evidence identifies an
    # attempt's provenance and cannot create an independent reviewed allowance.
    ledger = JustWatchRequestBudget.objects.all()
    if ledger.filter(in_progress=True).exists() or ledger.filter(denied=True).exists():
        raise SourceFetchStopped("JustWatch is stopped pending permission or attempt review")
    if ledger.filter(blocked_until__gt=now).exists():
        raise SourceQuotaExceeded("JustWatch rate window is still active", kind="rate_limit")
    if budget.evidence_reference == DIAGNOSTIC_REFERENCE:
        spent = budget.attempts
    else:
        spent = ledger.exclude(evidence_reference=DIAGNOSTIC_REFERENCE).aggregate(total=Sum("attempts"))["total"] or 0
    if spent >= permission["maximum_requests"]:
        raise SourceQuotaExceeded("JustWatch permission request budget exhausted", kind="local_budget")


def charge_request_budget(budget, now):
    fields = ["attempts", "last_reserved_at", "in_progress"]
    if budget.evidence_reference == DIAGNOSTIC_REFERENCE and budget.diagnostic_started_at is None:
        budget.diagnostic_started_at = now
        fields.append("diagnostic_started_at")
    budget.attempts += 1
    budget.last_reserved_at = now
    budget.in_progress = True
    budget.save(update_fields=fields)


def record_request_budget_response(budget, status, headers, now):
    budget.in_progress = False
    budget.denied = budget.denied or status in (401, 403) or 300 <= status < 400
    if status == 429:
        retry_after = None
        if isinstance(headers, dict):
            retry_after = next((value for key, value in headers.items()
                                if isinstance(key, str) and key.lower() == "retry-after"), None)
        if _valid_retry_after_seconds(retry_after) is _UNREPRESENTABLE:
            budget.denied = True
            budget.blocked_until = None
        else:
            budget.blocked_until = _retry_until(retry_after, now)
    budget.save(update_fields=["in_progress", "denied", "blocked_until"])


def _reserve(operation, countries, *, intermediary=None):
    """Durable pre-send reservation with full, route-bound scope validation.

    Restored behaviour from the green revision 4b12d8e plus T2 route binding:
    a rejected in-transaction send, explicit market, reviewed permission covering
    EVERY requested country for the SELECTED TRANSPORT, Stage D exclusivity,
    budget/pacing checks and a durable in_progress charge before any egress.
    """
    if connection.in_atomic_block or not connection.get_autocommit():
        raise SourceFetchStopped("JustWatch requires a durable pre-send reservation")
    if not countries:
        raise SourceFetchStopped("JustWatch requires an explicit market")
    while True:
        with transaction.atomic():
            now = timezone.now()
            source = Source.objects.select_for_update().filter(
                slug="justwatch"
            ).first()
            if source is None or not source.enabled:
                raise SourceFetchStopped(
                    "JustWatch source is missing or disabled"
                )
            permission = reviewed_permission(
                source, countries, [operation], now=now, intermediary=intermediary,
            )
            if permission is None:
                raise SourceFetchStopped("JustWatch has no reviewed permission for this operation and market")
            if AvailabilityStageDRun.objects.exists():
                raise SourceFetchStopped("The disposable Stage D run owns JustWatch on this database")
            if AvailabilityNotteCohortRun.objects.exists():
                raise SourceFetchStopped("The disposable Notte cohort owns JustWatch on this database")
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
    def _send(self, request: Dict[str, Any]) -> TransportResponse:
        """Internal wire handoff for a caller that owns a committed reservation."""
        pass


def justwatch_request_scope(payload):
    """Resolve the approved operation and actual markets from the wire payload."""
    if not isinstance(payload, dict) or not payload:
        raise SourceFetchStopped("JustWatch GraphQL document is missing")
    query = payload.get("query")
    approved = _APPROVED_DOCUMENTS.get(query) if isinstance(query, str) else None
    variables = payload.get("variables")
    if not isinstance(variables, dict):
        raise SourceFetchStopped("JustWatch request must include a variables mapping")
    if approved is None and isinstance(query, str) and payload.get("operationName") == "GetTitleOffers":
        aliases = _OFFER_MARKETS.findall(query)
        if aliases and query == offers_for_countries_query(aliases) and "country" not in variables:
            return "title_offers", aliases
    if approved is None:
        raise SourceFetchStopped("GraphQL document is not an approved pinned query")
    expected_name, expected_operation = approved
    if payload.get("operationName") != expected_name:
        raise SourceFetchStopped("GraphQL operationName does not match the approved document")
    market = variables.get("country")
    if not isinstance(market, str) or not _MARKET.fullmatch(market):
        raise SourceFetchStopped("JustWatch GraphQL payload requires an explicit market")
    return expected_operation, [market]


def _validate_request_contract(request):
    if not request.get("destination"):
        raise ValueError("Request contract missing 'destination'")
    if request["destination"] != ENDPOINTS["justwatch"]:
        raise SourceFetchStopped("JustWatch endpoint is outside the reviewed scope")
    payload = request.get("json_payload")
    if not isinstance(payload, dict) or not payload:
        raise ValueError("Request contract missing or invalid 'json_payload'")
    operation, markets = justwatch_request_scope(payload)
    if operation != request.get("operation"):
        raise SourceFetchStopped("Declared operation does not match the approved document")
    countries = request.get("countries")
    if countries is not None and set(markets) != set(countries):
        raise SourceFetchStopped("Request market is outside the reviewed scope")


class DirectHTTPTransport(AvailabilityTransport):
    """Direct HTTP transport adapter using requests (no SDK credentials)."""

    def _send(self, request: Dict[str, Any]) -> TransportResponse:
        _validate_request_contract(request)
        json_payload = request.get("json_payload") or request.get("json")
        destination = request["destination"]
        import requests
        request_exception = None
        execution_failed = False
        try:
            with requests.Session() as session:
                session.trust_env = False
                session.mount("https://", requests.adapters.HTTPAdapter(max_retries=0))
                resp = session.post(
                    destination, json=json_payload, headers=request.get("headers"),
                    timeout=request.get("timeout"), allow_redirects=False,
                )
        except requests.RequestException as exc:
            # Master behavior: let network failures propagate unchanged so
            # Stage D classifies RequestException as unconfirmed-but-spent.
            # The ordinary post() boundary scrubs them instead.
            raise
        except Exception:
            execution_failed = True
            logger.error("DirectHTTPTransport execution failed")
        if execution_failed:
            stopped = ScrubbedStopFailure()
            raise stopped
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


def _valid_utf8(value: str) -> bool:
    try:
        value.encode("utf-8")
        return True
    except (UnicodeEncodeError, AttributeError):
        return False


def _notte_api_key() -> str:
    """Ordinary Notte transport only: env var first, else guarded secret file.

    Cohort path must NOT use this helper — it stays env-only via
    ``notte_cohort_sdk.check_runtime``/``reviewed_sdk_client`` so pinned
    SDK/origin/receipt/broker restrictions cannot be bypassed.
    """
    key = (os.environ.get("NOTTE_API_KEY") or "").strip()
    if key:
        if not _valid_utf8(key):
            raise SourceFetchStopped("NOTTE_API_KEY must contain valid UTF-8 text") from None
        return key
    key_file = (os.environ.get("NOTTE_API_KEY_FILE") or "").strip()
    if key_file:
        file_key = ""
        read_failed = False
        utf8_failed = False
        perm_denied = False
        try:
            with open(key_file, "r", encoding="utf-8") as fh:
                if os.name == "posix":
                    perm_denied = bool(stat.S_IMODE(os.fstat(fh.fileno()).st_mode) & 0o077)
                if not perm_denied:
                    file_key = fh.read().strip()
        except OSError:
            read_failed = True
        except UnicodeError:
            utf8_failed = True
        if perm_denied:
            raise SourceFetchStopped(
                "NOTTE_API_KEY_FILE permissions are too permissive; "
                "restrict to owner-only (0600) or set NOTTE_API_KEY"
            ) from None
        if utf8_failed:
            raise SourceFetchStopped("NOTTE_API_KEY_FILE must contain valid UTF-8 text") from None
        if read_failed:
            raise SourceFetchStopped(
                "NOTTE_API_KEY_FILE is unreadable; set NOTTE_API_KEY or a readable NOTTE_API_KEY_FILE"
            ) from None
        if file_key:
            if not _valid_utf8(file_key):
                raise SourceFetchStopped("NOTTE_API_KEY_FILE must contain valid UTF-8 text") from None
            return file_key
    raise SourceFetchStopped(
        "Notte transport requires NOTTE_API_KEY or NOTTE_API_KEY_FILE; "
        "set the credential externally. It is not read from the repository and is not committed."
    ) from None


def _construct_notte_client():
    api_key = _notte_api_key()
    try:
        from notte_sdk import NotteClient
    except ImportError:
        raise SourceFetchStopped(
            "Notte adapter disabled: notte-sdk (requirements-notte.txt) is not installed"
        ) from None
    construction_failed = False
    try:
        client = NotteClient(api_key=api_key, max_retries=0, verbose=False)
    except Exception:
        construction_failed = True
    if construction_failed:
        logger.error("NotteFunctionTransport client construction failed")
        raise SourceFetchStopped("JustWatch Notte transport configuration failed") from None
    return client


class NotteFunctionTransport(AvailabilityTransport):
    """Notte function-based transport adapter; egress only via pinned function."""

    def _send(self, request: Dict[str, Any]) -> TransportResponse:
        _validate_request_contract(request)
        if request["operation"] not in _NOTTE_OPERATIONS:
            raise SourceFetchStopped("GraphQL operation has no reviewed Notte transport")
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
        cohort = request.get("cohort")
        client = None
        if cohort is None:
            client = _construct_notte_client()
        unexpected_failed = False
        try:
            if cohort is None:
                result = self._run(client, function_id, function_version, query, variables)
            else:
                from .notte_cohort_sdk import reviewed_sdk_client
                with reviewed_sdk_client(cohort, json_payload) as cohort_client:
                    result = self._run(cohort_client, function_id, function_version, query, variables)
        except SourceFetchStopped:
            raise
        except Exception:
            logger.error("NotteFunctionTransport execution failed")
            unexpected_failed = True
        if unexpected_failed:
            raise SourceFetchStopped("JustWatch Notte GraphQL Passthrough failed") from None
        if not isinstance(result, dict):
            raise SourceFetchStopped("Malformed Notte result structure") from None
        status = result.get("status")
        if type(status) is not int or not 100 <= status <= 599:
            raise SourceFetchStopped("Validate missing or non-numeric status values") from None
        body = result.get("body")
        headers = result.get("headers")
        response_headers = headers if isinstance(headers, dict) else {}
        malformed_headers = _retry_after_headers(response_headers)
        if not isinstance(body, (dict, str, bytes)) or body in ("", b""):
            raise _MalformedNotteResponse(status, malformed_headers) from None
        response_creation_failed = False
        try:
            response = TransportResponse(
                status_code=status, body=body, headers=response_headers,
                transport_identity="notte",
                metadata={"source_identity": request.get("source_identity"),
                          "function_id": function_id, "function_version": function_version},
            )
        except ValueError:
            response_creation_failed = True
        if response_creation_failed:
            raise _MalformedNotteResponse(status, malformed_headers) from None
        return response

    @staticmethod
    def _run(client, function_id, function_version, query, variables):
        return client.Function(function_id).run(
            query=query, variables=variables, version=function_version,
            raise_on_failure=True, stream=False,
        ).result


class _MalformedNotteResponse(SourceFetchStopped):
    def __init__(self, status, headers):
        super().__init__("Notte transport response body is missing or malformed")
        self.status = status
        self.headers = headers
        self.sanitized_headers = headers


def configured_transport_name():
    return (os.environ.get("AVAILABILITY_EGRESS") or "direct").strip().lower() or "direct"


_TRUSTED_ROUTE_NAMES = frozenset({"direct", "selfhosted"})


def _resolve_trusted_route(selected_transport=None):
    """Canonical route name from the trusted runner selection only.

    ``selected_transport`` is runner-controlled configuration (the
    ``AVAILABILITY_EGRESS`` environment or a trusted management-command /
    cohort-runner argument); it is never populated from extraction output or
    request payloads. Only exact spellings (case-insensitive, no surrounding
    whitespace tolerance beyond a single canonical form) are admitted —
    anything else, including blank values, fails closed.
    """
    raw = selected_transport if selected_transport is not None else configured_transport_name()
    if not isinstance(raw, str):
        raise ValueError("Unknown transport selection") from None
    choice = raw.strip().lower()
    if choice == "notte":
        return "notte"
    if choice in _TRUSTED_ROUTE_NAMES and raw == choice:
        return choice
    raise ValueError("Unknown transport selection") from None


def get_transport(selected_transport: Optional[str] = None) -> AvailabilityTransport:
    """Select transport explicitly; no automatic fallback between transports.

    ``selfhosted`` is an operational alias for the trusted direct route. It
    selects the existing :class:`DirectHTTPTransport` (no second subclass) so
    operations/audit can distinguish the route from ``notte`` while admission
    still treats it exactly like ``direct`` (``intermediary is None``).

    Under zero-cost admission (mode on, or an invalid mode value) only the
    trusted direct/selfhosted routes may be selected: the Notte route is
    denied here, before any adapter is constructed, so no SDK object exists
    on the denied path. Invalid mode spellings fail closed the same way.
    """
    if zero_cost_enforced() or zero_cost_mode_invalid():
        route = _resolve_trusted_route(selected_transport)
        if route == "notte":
            raise SourceFetchStopped(
                "Source cost policy denied: notte route is outside the zero-cost trusted routes"
            )
        route_name = route
    else:
        raw = selected_transport if selected_transport is not None else configured_transport_name()
        if not isinstance(raw, str):
            raise ValueError("Unknown transport selection") from None
        route_name = raw.strip().lower()
    if route_name in ("direct", "selfhosted"):
        return DirectHTTPTransport()
    elif route_name == "notte":
        return NotteFunctionTransport()
    else:
        raise ValueError("Unknown transport selection") from None
    if transport_choice in ("direct", "selfhosted"):
        return DirectHTTPTransport()
    elif transport_choice == "notte":
        return NotteFunctionTransport()
    else:
        raise ValueError("Unknown transport selection") from None


def post(url, *, json, headers=None, timeout=None, operation=None, countries=None, selected_transport=None,
         cohort=None):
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

    actual_operation, actual_markets = justwatch_request_scope(json)
    if actual_operation != operation:
        raise SourceFetchStopped("Declared operation does not match the approved document")
    if set(countries) != set(actual_markets):
        raise SourceFetchStopped("Request market is outside the reviewed scope")

    effective = get_transport(selected_transport=selected_transport)
    is_notte = isinstance(effective, NotteFunctionTransport)
    _selected_route = (
        (selected_transport if selected_transport is not None else configured_transport_name())
        if isinstance(selected_transport, str) or selected_transport is None
        else None
    )
    _selected_route = _selected_route.strip().lower() if isinstance(_selected_route, str) else None
    _factory_route = _selected_route == "selfhosted"
    if is_notte and operation not in _NOTTE_OPERATIONS:
        raise SourceFetchStopped("GraphQL operation has no reviewed Notte transport")
    enforce_cost_policy(
        "justwatch",
        "notte" if is_notte else _selected_route,
        cohort_slot=cohort,
        factory_route=_factory_route,
    )
    request = {
        "source_identity": "justwatch",
        "destination": url,
        "operation": operation,
        "json_payload": json,
        "countries": list(countries),
        "timeout": timeout,
        "headers": headers,
    }
    if cohort is not None:
        from availability.services.issue97_notte_runner import CohortSlot

        if not is_notte or operation != "search":
            raise SourceFetchStopped("Cohort reservation requires the reviewed Notte search route")
        if type(cohort) is not CohortSlot:
            raise SourceFetchStopped("JustWatch requires a signed cohort reservation")
        cohort.reserve(request)
        return effective._send({**request, "cohort": cohort})

    budget = _reserve(operation, list(countries), intermediary="notte" if is_notte else None)
    recorded = _recorded_attempts.get()
    attempt = {"request": request, "route": "notte" if is_notte else "direct"}
    if recorded is not None:
        recorded.append(attempt)
    _malformed = None
    _send_exc = None
    _record_failed = False
    try:
        response = effective._send(request)
    except _MalformedNotteResponse as exc:
        _malformed = exc
    except (SourceFetchStopped, SourceQuotaExceeded, ValueError) as exc:
        _send_exc = exc
    except Exception as exc:
        _send_exc = _scrub_transport_exception(exc)
        if type(_send_exc) is ScrubbedTransportFailure:
            _send_exc = ScrubbedStopFailure()
    if _malformed is not None:
        attempt["status"] = _malformed.status
        if _malformed.status in (401, 403, 429) or 300 <= _malformed.status < 400:
            try:
                record_request_budget_response(budget, _malformed.status,
                    _malformed.sanitized_headers if hasattr(_malformed, "sanitized_headers") else _malformed.headers,
                    timezone.now())
            except Exception:
                _record_failed = True
            if _record_failed:
                _raise_clean(ScrubbedStopFailure())
            if _malformed.status == 429:
                _raise_clean(SourceQuotaExceeded("JustWatch returned HTTP 429", kind="rate_limit", status_code=429))
        _raise_clean(SourceFetchStopped("Notte transport response body is missing or malformed"))
    if _send_exc is not None:
        _raise_clean(_scrub_transport_exception(_send_exc))

    attempt["response"] = response
    status = response.status_code
    try:
        record_request_budget_response(budget, status, getattr(response, "headers", {}), timezone.now())
    except Exception:
        _record_failed = True
    if _record_failed:
        _raise_clean(ScrubbedStopFailure())
    if budget.denied:
        _raise_clean(SourceFetchStopped(f"JustWatch refused the request with HTTP {status}"))
    if status == 429:
        _raise_clean(SourceQuotaExceeded("JustWatch returned HTTP 429", kind="rate_limit", status_code=429))
    return response
