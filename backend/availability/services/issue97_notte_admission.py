"""Verify independent approval of the first frozen Notte cohort batch."""

import base64
import hashlib
import hmac
import json
import os
import re
from datetime import timedelta
from math import isfinite
from uuid import NAMESPACE_URL, uuid5

from availability.services.experiment_runner import ExperimentBlocked, manifest_digest
from availability.services.issue97_milestone import (
    FEASIBILITY,
    FULL,
    normalize_milestone,
    paid_spend_checks,
)
from availability.services.issue97_notte_cohort import proposal
from availability.services.issue97_stage_d_policy import _timestamp, sha256
from availability.services.source_permissions import (
    NOTTE_FUNCTIONS_CALLS,
    NOTTE_FUNCTIONS_ORIGIN,
    reviewed_notte_cohort_permission,
)

PROPOSAL_SHA256 = "e6db5f5999eeeaa77e57a6e5b65d1612b133ce36a034d66658deb1ee29f14e72"
FEASIBILITY_PROPOSAL_SHA256 = (
    "b895354f47c8b191b3ae5c9bcd58febf30c27596b7f23be25ac69f411053a768"
)
KEY_ENV = "AVAILABILITY_NOTTE_COHORT_AUTH_KEY"
DISPOSABLE_ENV = "AVAILABILITY_NOTTE_COHORT_DISPOSABLE"
REVISION_ENV = "AVAILABILITY_NOTTE_COHORT_REVISION"
SCOPE_IDS = ("movie-27205-nl", "movie-438631-nl")
MAX_ATTEMPTS = len(SCOPE_IDS)
CALLS_PER_ATTEMPT = len(NOTTE_FUNCTIONS_CALLS)
MAX_BROKER_CALLS = MAX_ATTEMPTS * CALLS_PER_ATTEMPT
COUNTERS = ("broker_api_requests", "function_runs", "upstream_requests", "credits")
FRESHNESS = timedelta(hours=1)


def _hex(value, length):
    return (
        isinstance(value, str)
        and re.fullmatch(rf"[0-9a-f]{{{length}}}", value) is not None
    )


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def proposal_sha256(milestone="FULL", mode=None):
    chosen = normalize_milestone(milestone, mode)
    policy = proposal(chosen)
    digest = manifest_digest(policy)
    expected = FEASIBILITY_PROPOSAL_SHA256 if chosen == FEASIBILITY else PROPOSAL_SHA256
    if digest != expected:
        raise ExperimentBlocked("Frozen cohort proposal digest differs")
    return digest


def batch_policy(milestone="FULL", mode=None):
    chosen = normalize_milestone(milestone, mode)
    policy = proposal(chosen)
    proposal_sha256(chosen)
    scopes = policy["batches"][0]
    if chosen == FEASIBILITY:
        scopes = scopes[: len(SCOPE_IDS)]
    if tuple(scope["scope_id"] for scope in scopes) != SCOPE_IDS:
        raise ExperimentBlocked("Frozen cohort title ordering differs")
    return scopes, {
        "origin": NOTTE_FUNCTIONS_ORIGIN,
        "calls": policy["broker_requests_per_slot_to_review"],
        "sdk_version": policy["sdk_version"],
        "function_id": policy["function_id"],
        "function_version": policy["function_version"],
        "upstream": {
            "method": "POST",
            "destination": policy["endpoint"],
            "maximum_per_run": 1,
        },
        "ordered_requests": [
            {"scope_id": scope["scope_id"], "request_sha256": scope["request_sha256"]}
            for scope in scopes
        ],
    }


def experiment_id(database):
    return uuid5(NAMESPACE_URL, f"issue97-notte-cohort-batch-1:{database}")


def _validate_terms(
    terms, review, database, custody_sha256, now, milestone="FULL", mode=None
):
    checked = _timestamp(terms["checked_at"])
    expiry = min(_timestamp(terms["valid_until"]), checked + FRESHNESS)
    if not checked <= now < expiry:
        raise ExperimentBlocked("Cohort operating evidence is stale or future-dated")
    if (
        terms["database_identity"] != database
        or terms["custody_sha256"] != custody_sha256
        or not _hex(terms["revision"], 40)
        or terms["revision"] != os.environ.get(REVISION_ENV)
        or not _hex(terms["function_review_sha256"], 64)
        or terms["function_review_sha256"] != review["function_review_sha256"]
        or terms["exclusive_target_and_grant"] is not True
        or not all(
            _text(terms[key]) for key in ("evidence_reference", "operator", "custodian")
        )
    ):
        raise ExperimentBlocked(
            "Cohort operating terms do not cover the target, revision, review or custody"
        )
    for key in ("source_interval_seconds", "broker_interval_seconds"):
        interval = terms[key]
        if (
            type(interval) not in (int, float)
            or not isfinite(interval)
            or not 0 <= interval < 60
        ):
            raise ExperimentBlocked("Invalid reviewed pacing interval")
    spend_blockers = paid_spend_checks(terms, milestone, mode)
    if spend_blockers:
        raise ExperimentBlocked("; ".join(spend_blockers))
    counters = terms["counters"]
    if set(counters) != set(COUNTERS):
        raise ExperimentBlocked(
            "Cohort requires separate verified request, execution and credit counters"
        )
    for name in COUNTERS:
        record = counters[name]
        if not all(
            _text(record[key]) for key in ("unit", "window", "evidence_reference")
        ) or not all(
            type(record[key]) is int and record[key] >= 0
            for key in ("before", "remaining", "maximum_per_title")
        ):
            raise ExperimentBlocked("Invalid verified operating counter")
        # A reviewed cost per title also permits a zero-cost credit route.
        if record["remaining"] < record["maximum_per_title"] * MAX_ATTEMPTS:
            raise ExperimentBlocked(f"Cohort {name} budget is exhausted")
    if counters["broker_api_requests"]["maximum_per_title"] != CALLS_PER_ATTEMPT or any(
        counters[name]["maximum_per_title"] != 1
        for name in ("function_runs", "upstream_requests")
    ):
        raise ExperimentBlocked(
            "Reviewed request and execution allowances do not cover the Functions route"
        )
    return expiry


def review(source, terms, database, custody_sha256, now, milestone="FULL", mode=None):
    chosen = normalize_milestone(milestone, mode)
    scopes, route = batch_policy(chosen)
    policy_sha256 = proposal_sha256(chosen)
    receipt = reviewed_notte_cohort_permission(source, policy_sha256, route, now=now)
    if receipt is None:
        raise ExperimentBlocked(
            "Enabled canonical JustWatch requires a current reviewed cohort Functions receipt"
        )
    try:
        expiry = _validate_terms(
            terms, receipt["authorization"], database, custody_sha256, now, chosen
        )
        expiry = min(expiry, _timestamp(receipt["valid_until"]))
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ExperimentBlocked(
            "Missing or malformed cohort operating evidence"
        ) from exc
    expected = {
        "purpose": "issue97-notte-cohort-admission-v1",
        "experiment_id": str(experiment_id(database)),
        "database_identity": database,
        "proposal_sha256": policy_sha256,
        "route": route,
        "receipt_sha256": manifest_digest(receipt),
        "terms_sha256": manifest_digest(terms),
        "maximum_application_attempts": MAX_ATTEMPTS,
        "maximum_broker_api_calls": MAX_BROKER_CALLS,
        "maximum_retries": 0,
    }
    return scopes, receipt, expiry, expected


def verify(token, expected, expiry, now):
    """Verify a scoped HMAC approval without providing a signer in the runner."""
    key = os.environ.get(KEY_ENV, "").encode()
    if len(key) < 32:
        raise ExperimentBlocked(
            "Independent cohort authorization key is missing or too short"
        )
    try:
        encoded, signature = token.strip().split(".")
        digest = hmac.new(key, encoded.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(digest, signature):
            raise ValueError("signature mismatch")
        payload = json.loads(
            base64.b64decode(
                encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True
            )
        )
        signed_expiry = _timestamp(payload.pop("expires_at"))
        if not now < signed_expiry <= expiry:
            raise ExperimentBlocked(
                "Cohort authorization expired or outlives reviewed evidence"
            )
        if manifest_digest(payload) != manifest_digest(expected):
            raise ExperimentBlocked(
                "Cohort signature does not match the ordered batch or reviewed evidence"
            )
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ExperimentBlocked("Invalid cohort authorization signature") from exc
    return sha256(token.strip().encode())
