"""Constrain the pinned SDK at its HTTP boundary for the reviewed cohort."""

import json
import os
from contextlib import contextmanager
from copy import deepcopy
from importlib.metadata import PackageNotFoundError, version
from uuid import UUID

try:
    import httpx
except ImportError:  # Optional Notte-only dependency (requirements-notte.txt).
    httpx = None  # type: ignore[assignment]
from django.utils import timezone

from availability.services.source_permissions import (
    NOTTE_FUNCTION_ID, NOTTE_FUNCTION_VERSION, NOTTE_FUNCTIONS_CALLS, NOTTE_FUNCTIONS_ORIGIN, NOTTE_SDK_VERSION,
)
from availability.sources.base import SourceFetchStopped


def check_runtime():
    try:
        pinned = all(version(package) == NOTTE_SDK_VERSION for package in ("notte-sdk", "notte-core"))
    except PackageNotFoundError:
        pinned = False
    if not pinned or not os.environ.get("NOTTE_API_KEY", "").strip():
        raise SourceFetchStopped("Cohort requires the pinned Notte SDK and an injected credential")
    if (os.environ.get("NOTTE_API_URL", NOTTE_FUNCTIONS_ORIGIN) != NOTTE_FUNCTIONS_ORIGIN
            or os.environ.get("NOTTE_DB_PREVIEW_BRANCH") or os.environ.get("NOTTE_AUTH_CAPABILITY")):
        raise SourceFetchStopped("Notte SDK environment differs from the reviewed Functions route")


def _function_field(envelope, field):
    legacy = field.replace("function", "workflow", 1)
    if field in envelope and legacy in envelope and envelope[field] != envelope[legacy]:
        raise ValueError("conflicting Functions identifiers")
    return envelope.get(field, envelope.get(legacy))


class CohortHTTPClient(httpx.Client if httpx is not None else object):  # type: ignore[valid-type,misc]
    def __init__(self, ledger, payload):
        # Use the stock HTTPX transport with its default zero handshake retries.
        super().__init__(follow_redirects=False, trust_env=False, headers={"Accept-Encoding": "identity"})
        self.ledger = ledger
        self.payload = deepcopy(payload)
        self.position = 0
        self.run_id = None

    def _expected(self, index):
        method, path = NOTTE_FUNCTIONS_CALLS[index]
        if index == 0:
            return method, path, None
        if index == 1:
            return method, path, {"version": NOTTE_FUNCTION_VERSION}
        return method, path.format(run_id=self.run_id), {
            "workflow_id": NOTTE_FUNCTION_ID,
            "workflow_run_id": self.run_id,
            "stream": False,
            "variables": {"query": self.payload["query"], "variables": self.payload["variables"]},
        }

    def _check_response(self, response, index):
        try:
            envelope = response.json()
            if _function_field(envelope, "function_id") != NOTTE_FUNCTION_ID:
                raise ValueError("Unexpected function identity")
            if index == 0 and NOTTE_FUNCTION_VERSION not in envelope["versions"]:
                raise ValueError("Missing pinned function version")
            if index == 1:
                value = _function_field(envelope, "function_run_id")
                if str(UUID(value)) != value:
                    raise ValueError("Unexpected run ID")
                self.run_id = value
            if index == 2 and (_function_field(envelope, "function_run_id") != self.run_id
                               or envelope["status"] != "closed" or envelope.get("session_id") is not None):
                raise ValueError("Unexpected run outcome")
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise SourceFetchStopped("Notte returned an unexpected Functions identity or state") from exc

    def send(self, request, *, stream=False, auth=None, follow_redirects=False):
        if auth is None and httpx is not None:
            auth = httpx.USE_CLIENT_DEFAULT
        index = self.position
        if index >= len(NOTTE_FUNCTIONS_CALLS):
            raise SourceFetchStopped("Notte SDK attempted an additional broker call")
        method, path, body = self._expected(index)
        request_body = json.loads(request.content) if request.content else None
        if (request.method != method or str(request.url) != NOTTE_FUNCTIONS_ORIGIN + path
                or json.dumps(request_body, sort_keys=True) != json.dumps(body, sort_keys=True)
                or any(name in request.headers for name in ("x-db-preview", "x-notte-auth-capability", "cookie"))
                or request.headers.get("Accept-Encoding") != "identity"):
            raise SourceFetchStopped("Notte SDK request differs from the reviewed broker exchange")

        call = self.ledger.reserve_broker_call(index + 1, self.run_id)
        self.position += 1
        response = super().send(request, stream=True, auth=auth, follow_redirects=False)
        try:
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise SourceFetchStopped("Notte returned an unexpected broker content encoding")
            response.read()
            observed_at = timezone.now()
            try:
                if response.status_code == 200:
                    self._check_response(response, index)
            finally:
                self.ledger.record_broker_response(call, response, observed_at,
                                                   run_id=self.run_id if index == 1 else None)
            if response.status_code != 200:
                raise SourceFetchStopped(f"Notte broker returned HTTP {response.status_code}")
            self.cookies.clear()
            return response
        except BaseException:
            response.close()
            raise


@contextmanager
def reviewed_sdk_client(ledger, payload):
    check_runtime()
    if httpx is None:
        raise SourceFetchStopped("Notte adapter disabled: httpx (requirements-notte.txt) is not installed")
    try:
        from notte_core import telemetry
        from notte_sdk import NotteClient
        from notte_sdk._transport import SharedHttpClient
        from notte_sdk.endpoints import base
    except ImportError:
        raise SourceFetchStopped(
            "Notte adapter disabled: notte-sdk (requirements-notte.txt) is not installed"
        ) from None

    # This entry point runs in the dedicated operator process. SDK 1.10.20
    # has no constructor flags for either feature.
    telemetry.DISABLE_TELEMETRY = True
    with base._version_check_lock:
        base._version_check_performed = True

    with CohortHTTPClient(ledger, payload) as http:
        class ReviewedPool(SharedHttpClient):
            def get(self):
                return http

        with NotteClient(api_key=os.environ["NOTTE_API_KEY"], server_url=NOTTE_FUNCTIONS_ORIGIN,
                         max_retries=0) as client:
            client._http = ReviewedPool()
            if client.functions.server_url != NOTTE_FUNCTIONS_ORIGIN or client.functions.max_retries != 0:
                raise SourceFetchStopped("Notte SDK effective origin or retry policy differs")
            yield client
            if http.position != len(NOTTE_FUNCTIONS_CALLS):
                raise SourceFetchStopped("Incomplete Notte Functions API exchange")
