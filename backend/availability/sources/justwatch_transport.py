"""Default JustWatch POST transport. The #97 experiment injects its own transport."""

import os  # noqa: F401  (needed for the Notte function id/version environment plumbing)

# Pinned "JustWatch GraphQL Passthrough" Notte function.
#
# NOTTE_GQL_PASSTHROUGH_FUNCTION_ID / _VERSION are the deployed Notte function
# that accepts the pinned SEARCH_TITLES_QUERY document + variables, executes the
# query against https://apis.justwatch.com/graphql inside the Notte browser
# session, and returns {{status, body}} with body = the raw GraphQL JSON
# untouched. This is a SECOND, separate function from the older
# fe1b97b6-4d60-4371-ab9c-5a52f4f2d973 "JustWatch Country Offers" function
# (title/markets/object_type input, normalized OfferRecord output) which would
# bypass observe_title() and the load_policy() document-SHA-256 pin. The id and
# version are pinned at deploy time; if the deployed function differs, the
# post_once() transport fails closed instead of silently using a stale or
# unpinned function.
NOTTE_GQL_PASSTHROUGH_FUNCTION_ID = "09303f5b-32b0-4fc3-8ae9-332838cbc53b"  # pinned by deploy
NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION = "v20261201_085723"  # pinned by deploy


from datetime import timedelta
from email.utils import parsedate_to_datetime
import time

import json as _json
import requests
from django.db import connection, transaction
from django.utils import timezone

from availability.models import AvailabilityStageDRun, JustWatchRequestBudget, Source
from availability.services.source_permissions import ENDPOINTS, PERMISSION_MODE, reviewed_permission

from .base import SourceFetchStopped, SourceQuotaExceeded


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


def _invoke_notte_gql_passthrough(search_titles_query, variables, headers=None, timeout=None):
    """Invoke the pinned Notte "JustWatch GraphQL Passthrough" function.

    Executes the exact SEARCH_TITLES_QUERY document + variables against
    https://apis.justwatch.com/graphql inside the Notte browser session, and
    returns {status, body} with body = the raw GraphQL JSON untouched. Fails
    closed if the deployed function id/version don't match the pinned constants.
    """
    if NOTTE_GQL_PASSTHROUGH_FUNCTION_ID == "..." or NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION.startswith("v20261124_..."):
        raise SourceFetchStopped(
            "JustWatch Notte GraphQL Passthrough function not pinned; "
            "deploy with a concrete id/version and retry"
        )
    try:
        from notte import NotteClient
    except ImportError as exc:
        raise SourceFetchStopped(
            "notte client unavailable; Notte transport is mandatory for egress"
        ) from exc
    client = NotteClient(api_key=os.environ.get("NOTTE_API_KEY"))
    try:
        run = client.Function(NOTTE_GQL_PASSTHROUGH_FUNCTION_ID).run(
            query=search_titles_query,
            variables=variables,
            version=NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION,
            raise_on_failure=True,
            stream=False,
        )
        result = run.result
    except Exception as exc:
        raise SourceFetchStopped(
            f"JustWatch Notte GraphQL Passthrough failed: {exc}"
        ) from exc
    status = result.get("status")
    body = result.get("body", {})
    if 200 <= status < 300:
        # A 2xx must always carry parseable JSON; a Cloudflare interstitial is a
        # fetch error, not an empty result. Body may arrive as a str (JSON text)
        # or dict (already parsed); only a str needs explicit validation here, a
        # dict is already JSON.
        if isinstance(body, str):
            try:
                _json.loads(body)
            except (TypeError, ValueError) as exc:
                raise SourceFetchStopped(
                    f"JustWatch Notte returned HTTP {status} with non-JSON body"
                ) from exc
    response_headers = dict(result.get("headers") or {})
    return _Response(status, body, response_headers)


def post_once(url, *, json):
    # Notte "JustWatch GraphQL Passthrough" egress: execute the pinned
    # SEARCH_TITLES_QUERY document + variables against apis.justwatch.com/graphql
    # in the Notte browser session, then synthesize a requests.Response-compatible
    # object (status_code, headers, content bytes, text, json()). A Cloudflare
    # interstitial (2xx with non-JSON body) surfaces as a fetch error, and a
    # non-2xx body is mapped through unchanged so that
    # record_request_budget_response() still sees the true status.
    if "query" not in json:
        raise SourceFetchStopped("JustWatch Notte poller payload lacks a query document")
    search_titles_query = json.get("query")
    variables = json.get("variables", {})
    result = _invoke_notte_gql_passthrough(search_titles_query, variables)
    status = result.get("status")
    body = result.get("body", {})
    if 200 <= status < 300:
        # A 2xx must always carry parseable JSON; a Cloudflare interstitial is a
        # fetch error, not an empty result. Body may arrive as a str (JSON text)
        # or dict (already parsed); only a str needs explicit validation here, a
        # dict is already JSON.
        if isinstance(body, str):
            try:
                _json.loads(body)
            except (TypeError, ValueError) as exc:
                raise SourceFetchStopped(
                    f"JustWatch Notte returned HTTP {status} with non-JSON body"
                ) from exc
    response_headers = dict(result.get("headers") or {})
    return _Response(status, body, response_headers)


class _Response:
    """Tiny requests.Response-compatible shim for the Notte egress path."""

    def __init__(self, status, body, headers):
        self.status_code = status
        self._body = body
        self.headers = headers
        self.url = ""
        self.encoding = "utf-8"
        if isinstance(body, bytes):
            self._content = body
            self._body_str = body.decode("utf-8")
        elif isinstance(body, str):
            self._content = body.encode("utf-8")
            self._body_str = body
        else:
            self._content = _json.dumps(body).encode("utf-8")
            self._body_str = _json.dumps(body)

    def json(self):
        # A 2xx with non-JSON body must surface as a fetch error, not an empty
        # result (Cloudflare interstitial or similar).
        try:
            return _json.loads(self._body_str)
        except (TypeError, ValueError) as exc:
            if 200 <= self.status_code < 300:
                raise SourceFetchStopped(
                    f"JustWatch Notte returned HTTP {self.status_code} with non-JSON body"
                ) from exc
            raise

    @property
    def content(self):
        return self._content

    @property
    def text(self):
        return self._body_str


def _reserve(operation, countries):
    if connection.in_atomic_block:
        raise SourceFetchStopped("JustWatch requires a durable pre-send reservation")
    while True:
        with transaction.atomic():
            now = timezone.now()
            source = Source.objects.select_for_update().filter(slug="justwatch").first()
            permission = reviewed_permission(source, countries[0], [operation], now=now)
            if permission is None or (
                PERMISSION_MODE != "open"
                and not set(countries).issubset(permission["countries"])
            ):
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


def post(url, *, operation, countries, json, headers, timeout):
    if url != ENDPOINTS["justwatch"]:
        raise SourceFetchStopped("JustWatch endpoint is outside the reviewed scope")
    budget = _reserve(operation, countries)
    try:
        response = post_once(url, json=json)
    except requests.RequestException as exc:
        # The remote outcome is unknown. The committed reservation remains in
        # progress until an operator reconciles it, including after restarts.
        raise SourceFetchStopped("JustWatch request interrupted; reconciliation required") from exc

    status = response.status_code
    record_request_budget_response(budget, status, response.headers, timezone.now())
    if budget.denied:
        raise SourceFetchStopped(f"JustWatch refused the request with HTTP {status}")
    if status == 429:
        raise SourceQuotaExceeded("JustWatch returned HTTP 429", kind="rate_limit", status_code=429)
    return response
