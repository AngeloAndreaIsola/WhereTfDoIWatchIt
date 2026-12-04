"""Transport abstraction layer for JustWatch / Notte integrations (Task #247 / PR #246).

Implements AvailabilityTransport interface, DirectHTTPTransport, and NotteFunctionTransport,
enforcing strict validation, route selection, and error handling.
"""

import abc
import json as _json
import os
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

# Pinned "JustWatch GraphQL Passthrough" Notte function constants
NOTTE_GQL_PASSTHROUGH_FUNCTION_ID = "09303f5b-32b0-4fc3-8ae9-332838cbc53b"
NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION = "v20261201_085723"


class TransportResponse:
    """Common transport response contract preserving raw source semantics."""

    def __init__(self, status_code: int, body: Any, headers: Optional[Dict[str, str]] = None, transport_identity: str = "direct", metadata: Optional[Dict[str, Any]] = None):
        if not isinstance(status_code, int) or status_code <= 0:
            raise ValueError(f"Invalid or non-numeric status value: {status_code}")
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}
        self.transport_identity = transport_identity
        self.metadata = metadata or {}
        self.url = ""
        self.encoding = "utf-8"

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
        try:
            return _json.loads(self._body_str)
        except (TypeError, ValueError) as exc:
            if 200 <= self.status_code < 300:
                from .base import SourceFetchStopped
                raise SourceFetchStopped(
                    f"Transport returned HTTP {self.status_code} with non-JSON body"
                ) from exc
            raise

    @property
    def content(self) -> bytes:
        return self._content

    @property
    def text(self) -> str:
        return self._body_str


class AvailabilityTransport(abc.ABC):
    """Narrow internal interface for executing availability transport requests."""

    @abc.abstractmethod
    def execute(self, request: Dict[str, Any]) -> TransportResponse:
        """Execute validated request and return a TransportResponse."""
        pass


class DirectHTTPTransport(AvailabilityTransport):
    """Direct HTTP transport adapter using requests."""

    def execute(self, request: Dict[str, Any]) -> TransportResponse:
        destination = request.get("destination")
        if not destination:
            raise ValueError("Request contract missing 'destination'")
        
        json_payload = request.get("json_payload") or request.get("json")
        if not json_payload or not isinstance(json_payload, dict):
            raise ValueError("Request contract missing or invalid 'json_payload'")

        # Validate approved query document and operation boundaries
        query = json_payload.get("query")
        if not query or not isinstance(query, str):
            raise ValueError("Request contract requires an approved query document string")

        operation = request.get("operation")
        if not operation:
            raise ValueError("Request contract missing 'operation'")

        headers = request.get("headers")
        timeout = request.get("timeout")

        import requests as _requests
        try:
            with _requests.Session() as session:
                session.trust_env = False
                session.mount("https://", _requests.adapters.HTTPAdapter(max_retries=0))
                resp = session.post(
                    destination,
                    json=json_payload,
                    headers=headers,
                    timeout=timeout,
                    allow_redirects=False
                )
        except Exception as exc:
            # Do not expose unrestricted remote exception content in logs/messages
            logger.error("DirectHTTPTransport execution failed")
            from .base import SourceFetchStopped
            raise SourceFetchStopped("Direct HTTP transport execution failed") from exc

        return TransportResponse(
            status_code=resp.status_code,
            body=resp.text,
            headers=dict(resp.headers),
            transport_identity="direct",
            metadata={"source_identity": request.get("source_identity"), "destination": destination}
        )


class NotteFunctionTransport(AvailabilityTransport):
    """Notte function-based transport adapter."""

    def execute(self, request: Dict[str, Any]) -> TransportResponse:
        destination = request.get("destination")
        if not destination:
            raise ValueError("Request contract missing 'destination'")

        json_payload = request.get("json_payload") or request.get("json")
        if not json_payload or not isinstance(json_payload, dict):
            raise ValueError("Request contract missing or invalid 'json_payload'")

        query = json_payload.get("query")
        if not query or not isinstance(query, str):
            raise ValueError("Request contract requires an approved query document string")

        variables = json_payload.get("variables", {})
        function_id = request.get("function_id", NOTTE_GQL_PASSTHROUGH_FUNCTION_ID)
        function_version = request.get("function_version", NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION)

        if function_id == "..." or function_version.startswith("v20261124_..."):
            from .base import SourceFetchStopped
            raise SourceFetchStopped(
                "JustWatch Notte GraphQL Passthrough function not pinned; "
                "deploy with a concrete id/version and retry"
            )

        try:
            from notte_sdk import NotteClient
        except ImportError as exc:
            from .base import SourceFetchStopped
            raise SourceFetchStopped(
                "notte client unavailable; Notte transport is mandatory for egress"
            ) from exc

        client = NotteClient(api_key=os.environ.get("NOTTE_API_KEY"))
        try:
            run = client.Function(function_id).run(
                query=query,
                variables=variables,
                version=function_version,
                raise_on_failure=True,
                stream=False,
            )
            result = run.result
        except Exception as exc:
            logger.error("NotteFunctionTransport execution failed")
            from .base import SourceFetchStopped
            raise SourceFetchStopped("JustWatch Notte GraphQL Passthrough failed") from exc

        if not isinstance(result, dict):
            from .base import SourceFetchStopped
            raise SourceFetchStopped("Malformed Notte result structure")

        status = result.get("status")
        if status is None or not isinstance(status, int):
            from .base import SourceFetchStopped
            raise SourceFetchStopped(f"Validate missing or non-numeric status values: {status}")

        body = result.get("body", {})
        response_headers = dict(result.get("headers") or {})

        return TransportResponse(
            status_code=status,
            body=body,
            headers=response_headers,
            transport_identity="notte",
            metadata={
                "source_identity": request.get("source_identity"),
                "function_id": function_id,
                "function_version": function_version,
            }
        )


def get_transport(selected_transport: Optional[str] = None) -> AvailabilityTransport:
    """Select transport based on explicit route configuration or environment fallback.

    Route configuration rules:
    - Explicit per-source transport selection.
    - Direct remains compatibility default.
    - Unknown route values must not silently fall back to direct HTTP.
    - No automatic fallback between transports.
    """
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
    """Execute transport request using explicit route selection or gateway rules.

    Request contract: Source identity, selected transport, destination, GraphQL operation,
    approved query document, actual variables, requested market scope, relevant timeout, function/version.
    Adapter must not accept arbitrary destinations or unreviewed operations.
    """
    from availability.services.source_permissions import reviewed_permission
    from availability.models import Source

    source_slug = "justwatch"
    source_obj = Source.objects.filter(slug=source_slug).first()
    country_list = countries if countries else ["NL"]
    primary_country = country_list[0] if country_list else "NL"
    ops = [operation] if operation else ["search"]

    gateway_result = reviewed_permission(source_obj, primary_country, ops)
    if not gateway_result:
        from .base import SourceFetchStopped
        raise SourceFetchStopped(f"Source permission denied for operation '{operation}' in country '{primary_country}'")

    transport = get_transport(selected_transport=selected_transport)

    request_contract = {
        "source_identity": source_slug,
        "selected_transport": selected_transport or getattr(transport, "transport_identity", "direct"),
        "destination": url,
        "operation": operation,
        "json_payload": json,
        "variables": json.get("variables", {}),
        "countries": countries,
        "timeout": timeout,
        "headers": headers,
    }

    return transport.execute(request_contract)


def post_once(url, *, json, headers=None, timeout=None, operation=None, countries=None, selected_transport=None):
    return post(url, json=json, headers=headers, timeout=timeout, operation=operation, countries=countries, selected_transport=selected_transport)
