"""Spend one signed cohort slot through the reviewed JustWatch gateway."""

import json
import os
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
from time import sleep
from urllib.parse import urlsplit

from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from availability.models import (
    AvailabilityExperiment,
    AvailabilityExperimentAttempt,
    AvailabilityExperimentAttemptOutcome,
    AvailabilityExperimentScope,
    AvailabilityNotteBrokerCall,
    AvailabilityNotteCohortCapture,
    AvailabilityNotteCohortReconciliation,
    AvailabilityNotteCohortRun,
    AvailabilityStageDRun,
    JustWatchRequestBudget,
    Source,
)
from availability.services.experiment_runner import (
    ExperimentBlocked,
    manifest_digest,
    search_payload_for_scope,
)
from availability.services.issue97_milestone import (
    FEASIBILITY,
    FULL,
    normalize_milestone,
)
from availability.services.issue97_notte_admission import (
    CALLS_PER_ATTEMPT,
    COUNTERS,
    DISPOSABLE_ENV,
    MAX_ATTEMPTS,
    MAX_BROKER_CALLS,
    experiment_id,
    proposal_sha256,
    review,
    verify,
)
from availability.services.issue97_notte_observation import project_capture
from availability.services.issue97_stage_d_policy import _timestamp
from availability.services.issue97_stage_d_runner import (
    _check_autocommit,
    _identity_blockers,
    _queue_blockers,
    _run_locks,
    _target,
)
from availability.services.source_permissions import (
    ENDPOINTS,
    NOTTE_FUNCTION_ID,
    NOTTE_FUNCTION_VERSION,
)
from availability.sources.base import SourceFetchStopped, SourceQuotaExceeded
from availability.sources.justwatch_client import DEFAULT_HEADERS, DEFAULT_TIMEOUT
from availability.sources.justwatch_transport import (
    TransportResponse,
    charge_request_budget,
    check_request_budget,
    post,
    record_request_budget_response,
)
from availability.sources.notte_cohort_sdk import _function_field, check_runtime

SOURCE = "justwatch"
ENDPOINT = ENDPOINTS[SOURCE]
_active_slot = ContextVar("issue97_notte_active_slot", default=None)


def _confirmed_database(confirmed):
    _check_autocommit()
    if not confirmed or os.environ.get(DISPOSABLE_ENV) != "1":
        raise ExperimentBlocked(
            "Cohort writes require a confirmed disposable PostgreSQL target"
        )
    database = _target(confirmed)
    migrations = MigrationExecutor(connection)
    if migrations.migration_plan(migrations.loader.graph.leaf_nodes()):
        raise ExperimentBlocked("Cohort target has unapplied migrations")
    return database


def _source(*, lock=False):
    sources = Source.objects.select_for_update() if lock else Source.objects
    return sources.filter(slug=SOURCE).first()


class CohortSlot:
    def __init__(
        self, slot, token, terms, database, custody, milestone=FULL, mode=None
    ):
        if type(slot) is not int or not 1 <= slot <= MAX_ATTEMPTS:
            raise ExperimentBlocked("Only the two ordered cohort slots are eligible")
        self.slot = slot
        self.token = token
        self.terms = terms
        self.database = database
        self.custody = custody
        self.milestone = normalize_milestone(milestone, mode)
        self.mode = mode
        self.proposal_sha256 = proposal_sha256(self.milestone)
        self.run_id = experiment_id(database)
        self.attempt = None
        self.stop_status = None
        self.stop_headers = {}

    def review(self, source, now):
        scopes, receipt, expiry, expected = review(
            source,
            self.terms,
            self.database,
            self.custody.identity,
            now,
            self.milestone,
            self.mode,
        )
        admission = verify(self.token, expected, expiry, now)
        return scopes, receipt, admission, expiry

    def _ownership(self, source, receipt, admission):
        run = (
            AvailabilityNotteCohortRun.objects.select_related("grant", "experiment")
            .filter(source=source)
            .first()
        )
        if (
            AvailabilityStageDRun.objects.exists()
            or AvailabilityExperimentAttempt.objects.filter(source_slug=SOURCE)
            .exclude(experiment_id=self.run_id)
            .exists()
        ):
            raise ExperimentBlocked(
                "Another JustWatch experiment owns or has spent on this target"
            )
        if run and (
            run.pk != self.run_id
            or run.admission_sha256 != admission
            or run.experiment.manifest_digest != self.proposal_sha256
            or run.experiment.database_identity != self.database
            or run.experiment.maximum_attempts != MAX_ATTEMPTS
            or run.grant.evidence_reference != receipt["evidence_reference"].strip()
        ):
            raise ExperimentBlocked(
                "Durable cohort ownership disagrees with this admission"
            )
        return run

    def reserve(self, request):
        if _active_slot.get() is not self:
            raise SourceFetchStopped(
                "Cohort reservation requires the exclusive operator session"
            )
        with transaction.atomic(durable=True):
            source = _source(lock=True)
            now = timezone.now()
            scopes, receipt, admission, _ = self.review(source, now)
            scope = scopes[self.slot - 1]
            if (
                request["source_identity"] != SOURCE
                or request["destination"] != ENDPOINT
                or request["operation"] != "search"
                or request["countries"] != ["NL"]
                or manifest_digest(request["json_payload"]) != scope["request_sha256"]
            ):
                raise ExperimentBlocked(
                    "Cohort reservation requires the exact ordered request digest"
                )
            run = self._ownership(source, receipt, admission)
            attempts = list(
                AvailabilityExperimentAttempt.objects.filter(
                    experiment_id=self.run_id
                ).order_by("ordinal")
            )
            if len(attempts) >= self.slot:
                raise ExperimentBlocked(
                    "Cohort slot is already spent; duplicate admission rejected"
                )
            if len(attempts) != self.slot - 1:
                raise ExperimentBlocked("Cohort slots must execute in frozen order")
            prior = (
                AvailabilityNotteCohortReconciliation.objects.filter(
                    capture__attempt__experiment_id=self.run_id,
                    capture__attempt__ordinal=self.slot - 1,
                )
                .select_related("capture")
                .first()
            )
            if attempts and not prior:
                raise ExperimentBlocked(
                    "Previous cohort slot needs independent reconciliation"
                )
            blocked = _queue_blockers() + _identity_blockers(scopes)
            if blocked:
                raise ExperimentBlocked(blocked[0])

            reference = receipt["evidence_reference"].strip()
            grant = (
                run.grant
                if run
                else JustWatchRequestBudget.objects.filter(
                    evidence_reference=reference
                ).first()
            )
            if (
                JustWatchRequestBudget.objects.exclude(evidence_reference=reference)
                .filter(attempts__gt=0)
                .exists()
            ):
                raise ExperimentBlocked(
                    "Other JustWatch spend conflicts with exclusive cohort accounting"
                )
            if (grant.attempts if grant else 0) != len(attempts):
                raise ExperimentBlocked(
                    "Cohort grant and application reservations disagree"
                )
            check_request_budget(grant or JustWatchRequestBudget(), receipt, now)
            if receipt["maximum_requests"] < MAX_ATTEMPTS:
                raise ExperimentBlocked(
                    "Reviewed application request budget cannot cover the ordered batch"
                )
            interval = max(
                5,
                receipt["minimum_interval_seconds"],
                self.terms["source_interval_seconds"],
            )
            if prior and (now - prior.capture.observed_at).total_seconds() < interval:
                raise ExperimentBlocked("Cohort source pacing interval is still active")
            if not run:
                grant = grant or JustWatchRequestBudget.objects.create(
                    evidence_reference=reference
                )
                experiment = AvailabilityExperiment.objects.create(
                    authorization_id=self.run_id,
                    manifest_digest=self.proposal_sha256,
                    database_identity=self.database,
                    maximum_attempts=MAX_ATTEMPTS,
                )
                AvailabilityNotteCohortRun.objects.create(
                    experiment=experiment,
                    source=source,
                    grant=grant,
                    admission_sha256=admission,
                )
            charge_request_budget(grant, now)
            self.attempt = AvailabilityExperimentAttempt.objects.create(
                experiment_id=self.run_id,
                ordinal=self.slot,
                scope_id=scope["scope_id"],
                source_slug=SOURCE,
                operation="GetSearchTitles",
                method="POST",
                destination_host=urlsplit(ENDPOINT).hostname,
                request_sha256=scope["request_sha256"],
            )

    def reserve_broker_call(self, ordinal, broker_run_id):
        calls = AvailabilityNotteBrokerCall.objects.filter(
            attempt__experiment_id=self.run_id
        )
        latest = calls.order_by("-reserved_at").first()
        if latest and latest.responded_at is not None:
            wait = (
                self.terms["broker_interval_seconds"]
                - (timezone.now() - latest.responded_at).total_seconds()
            )
            if wait > 0:
                sleep(wait)
        with transaction.atomic(durable=True):
            source = _source(lock=True)
            now = timezone.now()
            scopes, receipt, admission, _ = self.review(source, now)
            scope = scopes[self.slot - 1]
            if (
                latest
                and latest.responded_at
                and (now - latest.responded_at).total_seconds()
                < self.terms["broker_interval_seconds"]
            ):
                raise SourceFetchStopped(
                    "Cohort broker pacing interval is still active"
                )
            run = self._ownership(source, receipt, admission)
            if (
                run is None
                or not run.grant.in_progress
                or run.grant.denied
                or run.grant.attempts != self.slot
                or self.attempt.request_sha256 != scope["request_sha256"]
            ):
                raise ExperimentBlocked(
                    "Cohort no longer owns the application reservation"
                )
            expected_calls = (self.slot - 1) * CALLS_PER_ATTEMPT + ordinal - 1
            if (
                not 1 <= ordinal <= CALLS_PER_ATTEMPT
                or expected_calls >= MAX_BROKER_CALLS
                or calls.count() != expected_calls
                or calls.filter(http_status__isnull=True).exists()
                or calls.exclude(http_status=200).exists()
            ):
                raise ExperimentBlocked(
                    "Cohort broker call budget or ordering violated"
                )
            if ordinal == CALLS_PER_ATTEMPT and (
                not broker_run_id
                or not calls.filter(
                    attempt=self.attempt, ordinal=2, broker_run_id=broker_run_id
                ).exists()
            ):
                raise ExperimentBlocked(
                    "Cohort upstream handoff requires the recorded broker run"
                )
            return AvailabilityNotteBrokerCall.objects.create(
                attempt=self.attempt,
                ordinal=ordinal,
                broker_run_id=broker_run_id,
            )

    def record_broker_response(self, call, response, observed_at, *, run_id):
        digest = self.custody.seal(call, response.content)
        if (
            run_id
            and AvailabilityNotteBrokerCall.objects.filter(
                broker_run_id=run_id
            ).exists()
        ):
            raise ExperimentBlocked("Broker run ID already belongs to a cohort call")
        updated = AvailabilityNotteBrokerCall.objects.filter(
            pk=call.pk, http_status__isnull=True
        ).update(
            responded_at=observed_at,
            http_status=response.status_code,
            body_sha256=digest,
            broker_run_id=run_id or call.broker_run_id,
        )
        if updated != 1:
            raise ExperimentBlocked(
                "Broker response could not be recorded exactly once"
            )
        if response.status_code != 200:
            self.stop_status = response.status_code
            self.stop_headers = response.headers

    def settle(self, status, headers, *, capture=None):
        with transaction.atomic(durable=True):
            run = AvailabilityNotteCohortRun.objects.select_related("grant").get(
                pk=self.run_id
            )
            AvailabilityExperimentAttemptOutcome.objects.create(
                attempt=self.attempt,
                http_status=status,
                outcome="success" if capture else "failure",
            )
            record_request_budget_response(run.grant, status, headers, timezone.now())
            if capture:
                broker_run_id, digest, observed_at, observation = capture
                return AvailabilityNotteCohortCapture.objects.create(
                    attempt=self.attempt,
                    broker_run_id=broker_run_id,
                    broker_body_sha256=digest,
                    observed_at=observed_at,
                    observation=observation,
                )


def _number(value, name):
    if isinstance(value, bool) or value is None or isinstance(value, str):
        raise ValueError(f"{name} must be numeric, not bool or numeric string")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not number.is_finite() or number < 0:
        raise ValueError(f"{name} must be finite and non-negative")
    return number


def paid_spend_reconciliation(evidence, slot_number, prior, now):
    """Validate incremental FEASIBILITY spend without double-counting projections."""
    cap = Decimal("0.50")
    if not isinstance(evidence, dict):
        raise ValueError("Paid reconciliation evidence must be an object")
    if evidence.get("milestone") != FEASIBILITY:
        raise ValueError("Paid reconciliation requires milestone=FEASIBILITY")
    for key in (
        "paid_spend_verified",
        "no_additional_charges_verified",
        "no_auto_recharge_verified",
    ):
        if evidence.get(key) is not True:
            raise ValueError(f"Paid reconciliation requires {key}=true")
    numeric_fields = (
        "paid_spend_usd_before",
        "paid_spend_usd_after",
        "incremental_paid_spend_usd",
        "projected_paid_spend_usd",
        "paid_spend_usd_delta",
        "cost_ceiling_usd",
    )
    values = {key: _number(evidence.get(key), key) for key in numeric_fields}
    if values["cost_ceiling_usd"] != cap:
        raise ValueError("cost_ceiling_usd must equal 0.50")
    before = values["paid_spend_usd_before"]
    after = values["paid_spend_usd_after"]
    incremental = values["incremental_paid_spend_usd"]
    delta = values["paid_spend_usd_delta"]
    if before + delta != after:
        raise ValueError(
            "paid_spend_usd_before + paid_spend_usd_delta must equal paid_spend_usd_after"
        )
    if after - before != incremental or incremental != delta:
        raise ValueError(
            "incremental_paid_spend_usd must equal paid_spend_usd_after - paid_spend_usd_before and paid_spend_usd_delta"
        )
    if incremental > cap or values["projected_paid_spend_usd"] > cap:
        raise ValueError(
            "Per-slot projected or actual incremental paid spend exceeds cost ceiling"
        )
    prior_incremental = Decimal(0)
    if prior is not None:
        prior_evidence = prior.evidence if isinstance(prior.evidence, dict) else {}
        try:
            prior_incremental = _number(
                prior_evidence.get("incremental_paid_spend_usd", 0),
                "prior_incremental_paid_spend_usd",
            )
        except ValueError:
            if slot_number > 1:
                raise
    if incremental + prior_incremental > cap:
        raise ValueError("Batch actual incremental paid spend exceeds cost ceiling")
    for key in (
        "billing_evidence_reference",
        "billing_observed_at",
        "billing_expiry",
        "evidence_reference",
    ):
        if not isinstance(evidence.get(key), str) or not evidence[key].strip():
            raise ValueError(f"Paid reconciliation requires {key}")
    observed = _timestamp(evidence["billing_observed_at"])
    expiry = _timestamp(evidence["billing_expiry"])
    if not observed <= now < expiry:
        raise ValueError("Billing evidence is stale, expired or future-dated")
    return values


def _project(slot, scope, call):
    """Derive evidence from the exact retained broker response, including replay."""
    envelope = json.loads(slot.custody.read(call))
    result = envelope["result"]
    if (
        _function_field(envelope, "function_run_id") != str(call.broker_run_id)
        or _function_field(envelope, "function_id") != NOTTE_FUNCTION_ID
        or envelope["status"] != "closed"
        or envelope.get("session_id") is not None
        or call.http_status != 200
        or call.responded_at is None
        or call.attempt.request_sha256 != scope["request_sha256"]
    ):
        raise ExperimentBlocked(
            "Broker evidence disagrees with the immutable cohort call"
        )
    response = TransportResponse(
        result["status"],
        result["body"],
        result.get("headers"),
        transport_identity="notte",
    )
    projected = project_capture(
        scope, search_payload_for_scope(scope), response, observed_at=call.responded_at
    )
    return {
        **projected,
        "attempt_id": call.attempt_id,
        "experiment_id": str(call.attempt.experiment_id),
        "request_sha256": call.attempt.request_sha256,
        "broker_run_id": str(call.broker_run_id),
        "broker_body_sha256": call.body_sha256,
        "function_id": NOTTE_FUNCTION_ID,
        "function_version": NOTTE_FUNCTION_VERSION,
        "observation_clock": "broker_response_received_at",
        "application_reserved_at": call.attempt.reserved_at.isoformat(),
        "broker_run_start_reserved_at": call.reserved_at.isoformat(),
    }


def execute(
    slot_number, token, terms, confirmed_database, custody, milestone=FULL, mode=None
):
    database = _confirmed_database(confirmed_database)
    slot = CohortSlot(slot_number, token, terms, database, custody, milestone, mode)
    with _run_locks():
        scopes, _, _, _ = slot.review(_source(), timezone.now())
        scope = scopes[slot_number - 1]
        check_runtime()
        active = _active_slot.set(slot)
        try:
            response = post(
                ENDPOINT,
                json=search_payload_for_scope(scope),
                headers=DEFAULT_HEADERS,
                timeout=DEFAULT_TIMEOUT,
                operation="search",
                countries=["NL"],
                selected_transport="notte",
                cohort=slot,
            )
        except SourceFetchStopped as exc:
            status = slot.stop_status or getattr(exc, "status", None)
            if slot.attempt is not None and status is not None:
                slot.settle(
                    status, slot.stop_headers if slot.stop_status else exc.headers
                )
            raise
        finally:
            _active_slot.reset(active)
        if response.status_code != 200:
            slot.settle(response.status_code, response.headers)
            raise ExperimentBlocked(
                f"JustWatch upstream returned HTTP {response.status_code}"
            )
        if response.transport_identity != "notte":
            raise ExperimentBlocked(
                "Cohort result escaped the reviewed Notte transport"
            )
        final = slot.attempt.notte_broker_calls.get(ordinal=CALLS_PER_ATTEMPT)
        try:
            observation = _project(slot, scope, final)
        except ExperimentBlocked:
            slot.settle(200, response.headers)
            raise
        capture = slot.settle(
            200,
            response.headers,
            capture=(
                final.broker_run_id,
                final.body_sha256,
                final.responded_at,
                observation,
            ),
        )
        return {
            "status": "awaiting_independent_reconciliation",
            "slot": slot_number,
            "observation": capture.observation,
            "application_attempts": slot_number,
            "broker_api_calls": slot_number * CALLS_PER_ATTEMPT,
            "upstream_requests_reconciled": slot_number - 1,
        }


def reconcile(
    slot_number,
    token,
    terms,
    confirmed_database,
    custody,
    evidence,
    signature,
    milestone=FULL,
    mode=None,
):
    """Checkpoint a captured slot using independently verified external readings."""
    database = _confirmed_database(confirmed_database)
    slot = CohortSlot(slot_number, token, terms, database, custody, milestone, mode)
    with _run_locks(), transaction.atomic(durable=True):
        source = _source(lock=True)
        now = timezone.now()
        scopes, receipt, admission, expiry = slot.review(source, now)
        scope = scopes[slot_number - 1]
        if slot._ownership(source, receipt, admission) is None:
            raise ExperimentBlocked("Cohort execution has no durable admission")
        captures = AvailabilityNotteCohortCapture.objects.filter(
            attempt__experiment_id=slot.run_id
        )
        capture = captures.filter(attempt__ordinal=slot_number).first()
        if capture is None or hasattr(capture, "reconciliation"):
            raise ExperimentBlocked(
                "Slot has no reconcilable capture or is already checkpointed"
            )
        calls = list(capture.attempt.notte_broker_calls.order_by("ordinal"))
        if (
            len(calls) != CALLS_PER_ATTEMPT
            or any(call.http_status != 200 for call in calls)
            or capture.broker_body_sha256 != calls[-1].body_sha256
            or capture.observed_at != calls[-1].responded_at
            or capture.broker_run_id != calls[-1].broker_run_id
            or capture.observation != _project(slot, scope, calls[-1])
        ):
            raise ExperimentBlocked(
                "Original broker evidence and captured observation disagree"
            )
        for call in calls[:-1]:
            custody.read(call)
        prior = AvailabilityNotteCohortReconciliation.objects.filter(
            capture__attempt__experiment_id=slot.run_id,
            capture__attempt__ordinal=slot_number - 1,
        ).first()
        if slot_number > 1 and prior is None:
            raise ExperimentBlocked("Previous slot has no signed counter readings")
        if slot.milestone == FEASIBILITY:
            try:
                paid_spend_reconciliation(evidence, slot_number, prior, now)
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                raise ExperimentBlocked("Paid spend reconciliation failed") from exc
        try:
            after = evidence["counters_after"]
            if (
                set(after) != set(COUNTERS)
                or not evidence["evidence_reference"].strip()
            ):
                raise ValueError("Missing reconciliation evidence")
            for name in COUNTERS:
                approved = terms["counters"][name]
                before = (
                    prior.evidence["counters_after"][name]
                    if prior
                    else approved["before"]
                )
                delta = after[name] - before
                ceiling = approved["maximum_per_title"]
                if (
                    type(after[name]) is not int
                    or not 0 <= delta <= ceiling
                    or (name != "credits" and delta != ceiling)
                    or after[name] - approved["before"] > approved["remaining"]
                ):
                    raise ValueError("External counter differs from the reviewed bound")
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise ExperimentBlocked(
                "External broker, function, upstream or credit reconciliation failed"
            ) from exc
        expected = {
            "purpose": "issue97-notte-cohort-reconciliation-v1",
            "admission_sha256": admission,
            "database_identity": database,
            "attempt_id": capture.attempt_id,
            "slot": slot_number,
            "capture_sha256": manifest_digest(capture.observation),
            "prior_reconciliation_sha256": prior.signature_sha256 if prior else None,
            "evidence_sha256": manifest_digest(evidence),
        }
        if signature is None:
            return {
                "unsigned_reconciliation": expected,
                "latest_expiry": expiry.isoformat(),
            }
        signature_digest = verify(signature, expected, expiry, now)
        AvailabilityNotteCohortReconciliation.objects.create(
            capture=capture,
            evidence=evidence,
            signature_sha256=signature_digest,
        )
        AvailabilityExperimentScope.objects.create(
            experiment_id=slot.run_id, scope_id=scope["scope_id"]
        )
        return {"status": "checkpointed", "slot": slot_number, "counters_after": after}
