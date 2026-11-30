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
NOTTE_GQL_PASSTHROUGH_FUNCTION_ID = "..."  # pinned by deploy
NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION = "v20261124_..."  # pinned by deploy


from datetime import timedelta
from email.utils import parsedate_to_datetime
import time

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


def _invoke_notte_gql_passthrough(search_titles_query, variables, timeout):
    """Invoke the pinned Notte "JustWatch GraphQL Passthrough" function.

    Executes the exact SEARCH_TITLES_QUERY document + variables against
    https://apis.justwatch.com/graphql inside the Notte browser session, and
    returns {status, body} with body = the raw GraphQL JSON untouched. Fails
    closed if the deployed function id/version don't match the pinned constants.
    """
    if NOTTE_GQL_PASSTHROUGH_FUNCTION_ID == "..." or NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION == "v20261124_...":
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
            search_titles_query=search_titles_query,
            variables=variables,
            version=NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION,
            raise_on_failure=True,
            stream=False,
        )
        result = run.result(timeout=timeout)
    except Exception as exc:
        raise SourceFetchStopped(
            f"JustWatch Notte GraphQL Passthrough failed: {exc}"
        ) from exc
    return result


def post_once(url, *, json, headers, timeout):
    # The #97 experiment injects its own transport; here we use the pinned
    # Notte "JustWatch GraphQL Passthrough" function to execute the pinned
    # SEARCH_TITLES_QUERY document against https://apis.justwatch.com/graphql.
    # record_request_budget_response() still receives a status via the
    # synthesized requests.Response-compatible object.
    search_titles_query = json.get("query")
    variables = json.get("variables", {})
    result = _invoke_notte_gql_passthrough(search_titles_query, variables, timeout)
    status = result.get("status")
    body = result.get("body", {})
    class _Response:
        def __init__(self, status, body):
            self.status_code = status
            self._body = body
            self.headers = {}
            self.url = ""
            self.encoding = "utf-8"
        def json(self):
            return self._body
        @property
        def text(self):
            import json as _json
            return _json.dumps(self._body)
    return _Response(status, body)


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
        response = post_once(url, json=json, headers=headers, timeout=timeout)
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
