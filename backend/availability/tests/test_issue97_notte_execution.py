import base64
import hashlib
import hmac
import json
import os
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import skipUnless
from unittest.mock import patch
from uuid import UUID

import httpx
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from django.utils import timezone
from notte_core import telemetry

from availability.models import (
    AvailabilityExperimentAttempt,
    AvailabilityNotteBrokerCall,
    AvailabilityNotteCohortCapture,
    AvailabilityNotteCohortReconciliation,
    JustWatchRequestBudget,
    Source,
    Country,
)
from availability.services.experiment_runner import (
    ExperimentBlocked,
    database_identity,
    manifest_digest,
    search_payload_for_scope,
)
from availability.services.issue97_milestone import FEASIBILITY, FULL
from availability.services.issue97_notte_admission import (
    DISPOSABLE_ENV,
    FEASIBILITY_PROPOSAL_SHA256,
    KEY_ENV,
    PROPOSAL_SHA256,
    REVISION_ENV,
    batch_policy,
    review,
)
from availability.services.issue97_notte_cohort import inspect_target, proposal
from availability.services.issue97_notte_custody import open_custody
from availability.services.issue97_notte_runner import CohortSlot, execute, reconcile
from availability.services.source_permissions import (
    NOTTE_COHORT_PERMISSION_KEY,
    NOTTE_FUNCTION_ID,
    NOTTE_FUNCTION_VERSION,
    NOTTE_FUNCTIONS_ORIGIN,
    NOTTE_FUNCTIONS_PATH,
    PERMISSION_KEY,
)
from availability.sources.base import SourceFetchStopped
from availability.sources.justwatch_transport import post
from availability.tests.test_issue97_notte_cohort import FIXTURES
from tracker.models import Movie

KEY = "synthetic cohort test key " * 2
REVISION = "a" * 40
ENDPOINT = "https://apis.justwatch.com/graphql"
REVIEW_SHA256 = "b" * 64


@skipUnless(connection.vendor == "postgresql", "Cohort admissions require PostgreSQL")
class NotteExecutionTests(TransactionTestCase):
    def setUp(self):
        self.started = timezone.now()
        self.now = self.started
        self.enterContext(
            patch("django.utils.timezone.now", side_effect=lambda: self.now)
        )
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    KEY_ENV: KEY,
                    DISPOSABLE_ENV: "1",
                    REVISION_ENV: REVISION,
                    "NOTTE_API_KEY": "synthetic-secret",
                    "NOTTE_API_URL": NOTTE_FUNCTIONS_ORIGIN,
                    "NOTTE_DB_PREVIEW_BRANCH": "",
                    "NOTTE_AUTH_CAPABILITY": "",
                    "HTTPS_PROXY": "http://unreviewed.invalid:7101",
                },
            )
        )
        self.enterContext(
            patch("notte_sdk.endpoints.base._version_check_performed", False)
        )
        self.enterContext(patch("notte_core.telemetry.DISABLE_TELEMETRY", False))
        self.pypi = self.enterContext(
            patch(
                "notte_sdk.endpoints.base._ClientCore._get_latest_pypi_version",
                side_effect=AssertionError("unexpected SDK version check"),
            )
        )
        self.scopes, self.route = batch_policy()
        self.database = database_identity()
        self.directory = self.enterContext(TemporaryDirectory())
        self.custody = self.enterContext(open_custody(self.directory))
        for scope in self.scopes:
            Movie.objects.create(
                tmdb_id=scope["tmdb_id"],
                content_type=scope["media_type"],
                title=scope["title"],
                year=scope["year"],
            )
        Country.objects.update_or_create(
            code="NL", defaults={"name": "Netherlands", "enabled": True}
        )
        self.receipt = self.make_receipt()
        self.source, _ = Source.objects.update_or_create(
            slug="justwatch",
            defaults={
                "name": "JustWatch",
                "enabled": True,
                "configuration": {NOTTE_COHORT_PERMISSION_KEY: self.receipt},
            },
        )
        self.terms = {
            "checked_at": self.now.isoformat(),
            "valid_until": (self.now + timedelta(minutes=45)).isoformat(),
            "database_identity": self.database,
            "custody_sha256": self.custody.identity,
            "revision": REVISION,
            "function_review_sha256": REVIEW_SHA256,
            "exclusive_target_and_grant": True,
            "maximum_incremental_paid_spend": 0,
            "evidence_reference": "synthetic terms",
            "operator": "synthetic operator",
            "custodian": "synthetic custody",
            "source_interval_seconds": 5,
            "broker_interval_seconds": 0,
            "counters": {
                name: {
                    "unit": name,
                    "window": "synthetic window",
                    "evidence_reference": "synthetic counter",
                    "before": 100,
                    "remaining": limit * 2,
                    "maximum_per_title": limit,
                }
                for name, limit in (
                    ("broker_api_requests", 3),
                    ("function_runs", 1),
                    ("upstream_requests", 1),
                    ("credits", 7),
                )
            },
        }
        _, _, _, self.expected = review(
            self.source, self.terms, self.database, self.custody.identity, self.now
        )
        self.token = self.sign(self.expected)
        self.wire = []
        self.originals = []
        self.failure = None
        self.http = self.enterContext(
            patch.object(
                httpx.HTTPTransport,
                "handle_request",
                autospec=True,
                side_effect=self.handle_request,
            )
        )

    def make_receipt(self):
        window = {
            "valid_from": (self.now - timedelta(minutes=1)).isoformat(),
            "valid_until": (self.now + timedelta(minutes=50)).isoformat(),
        }
        pins = {
            "function_id": NOTTE_FUNCTION_ID,
            "function_version": NOTTE_FUNCTION_VERSION,
        }
        return {
            **window,
            "status": "authorized",
            "intermediary": "notte",
            "endpoint": ENDPOINT,
            "transport_endpoint": NOTTE_FUNCTIONS_ORIGIN + NOTTE_FUNCTIONS_PATH,
            "manifest_digest": PROPOSAL_SHA256,
            "route": self.route,
            "reviewed_by": "independent synthetic reviewer",
            "countries": ["NL"],
            "operations": ["search"],
            "evidence_reference": "issue97-notte-cohort:test",
            "maximum_requests": 2,
            "minimum_interval_seconds": 5,
            "authorization": {
                **window,
                "declared": True,
                "basis": "operator_reviewed_source_authorization",
                "posture": "brokered_egress",
                "kill_switch_holder": "owner",
                "granted_by": "owner",
                "scope": {
                    "source": "justwatch",
                    "intermediary": "notte",
                    "countries": ["NL"],
                    "operations": ["search"],
                    "route": self.route,
                    "manifest_digest": PROPOSAL_SHA256,
                },
                "stop_conditions": ["denied", "throttled", "unknown"],
                "function_review_sha256": REVIEW_SHA256,
            },
            "evidence": {
                "function_version": NOTTE_FUNCTION_VERSION,
                "request_count_delta": {"before": 5, "after": 6, "delta": 1},
                "probe_runs": [{**pins, "run_id": str(UUID(int=900))}],
            },
        }

    def sign(self, payload, *, expiry=None):
        expiry = expiry or self.started + timedelta(minutes=40)
        encoded = (
            base64.urlsafe_b64encode(
                json.dumps({**payload, "expires_at": expiry.isoformat()}).encode(),
            )
            .decode()
            .rstrip("=")
        )
        return f"{encoded}.{hmac.new(KEY.encode(), encoded.encode(), hashlib.sha256).hexdigest()}"

    def handle_request(self, transport, request):
        scope_index, step = divmod(len(self.wire), 3)
        run_id = str(UUID(int=scope_index + 1))
        paths = (
            NOTTE_FUNCTIONS_PATH,
            f"{NOTTE_FUNCTIONS_PATH}/runs/create",
            f"{NOTTE_FUNCTIONS_PATH}/runs/{run_id}",
        )
        scope = self.scopes[scope_index]
        payload = search_payload_for_scope(scope)
        self.assertEqual(str(request.url), NOTTE_FUNCTIONS_ORIGIN + paths[step])
        self.assertEqual(request.method, "GET" if step == 0 else "POST")
        self.assertEqual(request.headers["Authorization"], "Bearer synthetic-secret")
        self.assertEqual(request.headers["Accept-Encoding"], "identity")
        self.assertEqual(transport._pool._retries, 0)
        self.wire.append((request.method, request.url.path))
        if self.failure:
            failure = self.failure(step, request)
            if failure is not None:
                return failure
        if step == 0:
            self.assertEqual(request.content, b"")
            value = {
                "function_id": NOTTE_FUNCTION_ID,
                "created_at": self.started.isoformat(),
                "updated_at": self.started.isoformat(),
                "latest_version": NOTTE_FUNCTION_VERSION,
                "versions": [NOTTE_FUNCTION_VERSION],
                "status": "active",
                "url": "https://unused.invalid",
            }
        elif step == 1:
            self.assertEqual(
                json.loads(request.content), {"version": NOTTE_FUNCTION_VERSION}
            )
            value = {
                "function_id": NOTTE_FUNCTION_ID,
                "function_run_id": run_id,
                "created_at": self.started.isoformat(),
                "status": "created",
            }
        else:
            self.assertEqual(
                json.loads(request.content),
                {
                    "workflow_id": NOTTE_FUNCTION_ID,
                    "workflow_run_id": run_id,
                    "stream": False,
                    "variables": {
                        "query": payload["query"],
                        "variables": payload["variables"],
                    },
                },
            )
            body = deepcopy(FIXTURES["movie-27205-nl"]["search"])
            node = body["data"]["popularTitles"]["edges"][0]["node"]
            node["id"] = f"synthetic-MOVIE-{scope['tmdb_id']}"
            node["content"].update(
                title=scope["title"],
                originalReleaseYear=scope["year"],
                externalIds={"tmdbId": str(scope["tmdb_id"])},
            )
            node["content"].pop("fullPath", None)
            value = {
                "function_id": NOTTE_FUNCTION_ID,
                "function_run_id": run_id,
                "session_id": None,
                "status": "closed",
                "result": {
                    "status": 200,
                    "body": body,
                    "headers": {"Content-Type": "application/json"},
                },
            }
        original = ("\n" + json.dumps(value, indent=4) + "\n").encode()
        self.originals.append(original)
        return httpx.Response(200, content=original)

    def execute(self, slot=1, token=None):
        return execute(
            slot, token or self.token, self.terms, self.database, self.custody
        )

    def reconcile(self, slot, *, evidence=None):
        capture = AvailabilityNotteCohortCapture.objects.get(attempt__ordinal=slot)
        prior = AvailabilityNotteCohortReconciliation.objects.filter(
            capture__attempt__ordinal=slot - 1
        ).first()
        evidence = (
            evidence
            if evidence is not None
            else {
                "evidence_reference": "synthetic external counter review",
                "counters_after": {
                    "broker_api_requests": 100 + 3 * slot,
                    "function_runs": 100 + slot,
                    "upstream_requests": 100 + slot,
                    "credits": 100 + 2 * slot,
                },
            }
        )
        expected = {
            "purpose": "issue97-notte-cohort-reconciliation-v1",
            "admission_sha256": hashlib.sha256(self.token.encode()).hexdigest(),
            "database_identity": self.database,
            "attempt_id": capture.attempt_id,
            "slot": slot,
            "capture_sha256": manifest_digest(capture.observation),
            "prior_reconciliation_sha256": prior.signature_sha256 if prior else None,
            "evidence_sha256": manifest_digest(evidence),
        }
        return reconcile(
            slot,
            self.token,
            self.terms,
            self.database,
            self.custody,
            evidence,
            self.sign(expected),
        )

    def assert_no_egress(self):
        self.http.assert_not_called()
        self.assertFalse(AvailabilityExperimentAttempt.objects.exists())
        self.assertFalse(JustWatchRequestBudget.objects.exists())

    def test_complete_restarted_batch_with_real_sdk_and_original_bodies(self):
        report = self.execute()
        self.assertEqual(report["broker_api_calls"], 3)
        self.assertEqual(report["upstream_requests_reconciled"], 0)
        capture = AvailabilityNotteCohortCapture.objects.get()
        self.assertEqual(report["observation"]["attempt_id"], capture.attempt_id)
        self.assertEqual(report["observation"]["transport"], "notte")
        self.assertEqual(report["observation"]["observed_at"], self.started.isoformat())
        self.assertEqual(
            report["observation"]["broker_body_sha256"],
            hashlib.sha256(self.originals[2]).hexdigest(),
        )
        self.assertNotIn("response_sha256", report["observation"])
        with self.assertRaisesRegex(ExperimentBlocked, "independent reconciliation"):
            self.execute(2)
        self.assertEqual(len(self.wire), 3)
        self.now += timedelta(seconds=2)
        discrepancy = {
            "evidence_reference": "wrong counter",
            "counters_after": {
                "broker_api_requests": 103,
                "function_runs": 101,
                "upstream_requests": 102,
                "credits": 102,
            },
        }
        with self.assertRaisesRegex(ExperimentBlocked, "reconciliation failed"):
            self.reconcile(1, evidence=discrepancy)
        self.reconcile(1)
        with self.assertRaisesRegex(ExperimentBlocked, "pacing"):
            self.execute(2)
        self.now += timedelta(seconds=3)
        self.assertEqual(self.execute(2)["upstream_requests_reconciled"], 1)
        self.assertEqual(self.reconcile(2)["counters_after"]["credits"], 104)
        self.assertEqual(len(self.wire), 6)
        self.assertEqual(AvailabilityNotteBrokerCall.objects.count(), 6)
        self.assertEqual(JustWatchRequestBudget.objects.get().attempts, 2)
        self.assertEqual(
            AvailabilityNotteCohortCapture.objects.get(pk=capture.pk).observed_at,
            self.started,
        )
        self.pypi.assert_not_called()
        self.assertTrue(telemetry.DISABLE_TELEMETRY)
        with self.assertRaisesRegex(ExperimentBlocked, "duplicate admission"):
            self.execute(2)
        self.assertEqual(len(self.wire), 6)

    def test_wrong_order_and_tampered_signature_or_request_never_dispatch(self):
        with self.assertRaisesRegex(ExperimentBlocked, "frozen order"):
            self.execute(2)
        signed = deepcopy(self.expected)
        signed["route"]["ordered_requests"].reverse()
        with self.assertRaisesRegex(ExperimentBlocked, "ordered batch"):
            self.execute(token=self.sign(signed))
        with self.assertRaisesRegex(ExperimentBlocked, "Invalid cohort"):
            self.execute(token=self.token + "x")
        payload = search_payload_for_scope(self.scopes[1])
        with patch(
            "availability.services.issue97_notte_runner.search_payload_for_scope",
            return_value=payload,
        ):
            with self.assertRaisesRegex(ExperimentBlocked, "exact ordered request"):
                self.execute()
        self.assert_no_egress()

    def test_gateway_rejects_reservation_outside_exclusive_operator_session(self):
        slot = CohortSlot(1, self.token, self.terms, self.database, self.custody)
        for forged in (object(), slot):
            with self.assertRaises(SourceFetchStopped):
                post(
                    ENDPOINT,
                    json=search_payload_for_scope(self.scopes[0]),
                    operation="search",
                    countries=["NL"],
                    selected_transport="notte",
                    cohort=forged,
                )
        self.assert_no_egress()

    def test_expired_review_and_exhausted_counters_never_dispatch(self):
        with self.assertRaisesRegex(ExperimentBlocked, "expired"):
            self.execute(
                token=self.sign(self.expected, expiry=self.now - timedelta(seconds=1))
            )
        self.terms["counters"]["credits"]["remaining"] = 1
        with self.assertRaisesRegex(ExperimentBlocked, "credits budget"):
            self.execute()
        self.terms["counters"]["credits"]["remaining"] = 14
        self.receipt["maximum_requests"] = 1
        self.source.save(update_fields=["configuration"])
        _, _, _, expected = review(
            self.source, self.terms, self.database, self.custody.identity, self.now
        )
        with self.assertRaisesRegex(ExperimentBlocked, "application request budget"):
            self.execute(token=self.sign(expected))
        self.assert_no_egress()

    def test_disabled_missing_and_ordinary_source_cannot_consume_cohort_grant(self):
        for enabled in (True, False):
            self.source.enabled = enabled
            self.source.save(update_fields=["enabled"])
            with self.assertRaises(SourceFetchStopped):
                post(
                    ENDPOINT,
                    json=search_payload_for_scope(self.scopes[0]),
                    operation="search",
                    countries=["NL"],
                    selected_transport="notte",
                )
        with self.assertRaisesRegex(ExperimentBlocked, "canonical JustWatch"):
            self.execute()
        self.source.delete()
        legacy = self.make_receipt()
        legacy.update(
            transport_endpoint=NOTTE_FUNCTIONS_ORIGIN + "/scrape",
            evidence_reference="legacy grant",
            manifest_digest="d7308681ae99376352eeedf9d271e63fa2a6e02e63a6e801d7e9b6d749fb8727",
        )
        Source.objects.create(
            slug="notte",
            name="Notte",
            enabled=True,
            configuration={PERMISSION_KEY: legacy},
        )
        self.assertIsNone(inspect_target(proposal())["runtime_notte_receipt"])
        with self.assertRaisesRegex(ExperimentBlocked, "canonical JustWatch"):
            self.execute()
        self.assert_no_egress()

    def test_inspect_target_matches_receipt_manifest_to_milestone(self):
        receipt = self.make_receipt()
        original_digest = receipt["manifest_digest"]

        def check(milestone, digest):
            scoped = deepcopy(receipt)
            scoped["manifest_digest"] = digest
            scoped["authorization"]["scope"]["manifest_digest"] = digest
            scoped["route"] = batch_policy(milestone)[1]
            scoped["authorization"]["scope"]["route"] = scoped["route"]
            self.source.configuration = {NOTTE_COHORT_PERMISSION_KEY: scoped}
            self.source.save(update_fields=["configuration"])
            chosen_policy = proposal(FEASIBILITY if milestone == FEASIBILITY else FULL)
            result = inspect_target(chosen_policy, milestone=milestone)
            return result.get("cohort_functions_receipt")

        self.assertIsNotNone(check(FULL, PROPOSAL_SHA256))
        self.assertIsNone(check(FULL, FEASIBILITY_PROPOSAL_SHA256))
        self.assertIsNotNone(check(FEASIBILITY, FEASIBILITY_PROPOSAL_SHA256))
        self.assertIsNone(check(FEASIBILITY, original_digest))
        self.assertNotEqual(original_digest, FEASIBILITY_PROPOSAL_SHA256)

    def test_rejects_unreviewed_sdk_origin_and_version(self):
        with patch.dict(os.environ, {"NOTTE_API_URL": "https://elsewhere.invalid"}):
            with self.assertRaisesRegex(SourceFetchStopped, "environment"):
                self.execute()
        with patch(
            "availability.sources.notte_cohort_sdk.version", return_value="2.0.0"
        ):
            with self.assertRaisesRegex(SourceFetchStopped, "pinned Notte SDK"):
                self.execute()
        self.assert_no_egress()

    def test_expiry_between_broker_calls_stops_before_run_creation(self):
        def expire(step, request):
            self.now = self.started + timedelta(minutes=41)

        self.failure = expire
        with self.assertRaises(SourceFetchStopped):
            self.execute()
        self.assertEqual(self.wire, [("GET", NOTTE_FUNCTIONS_PATH)])
        self.assertTrue(JustWatchRequestBudget.objects.get().in_progress)

    def test_wrong_broker_payload_is_rejected_before_upstream_handoff(self):
        from notte_sdk.endpoints.functions import FunctionsClient

        run_start = FunctionsClient.run_start

        def altered(client, function_run_id, **kwargs):
            kwargs["variables"]["variables"]["country"] = "DE"
            return run_start(client, function_run_id, **kwargs)

        with patch.object(FunctionsClient, "run_start", altered):
            with self.assertRaisesRegex(
                SourceFetchStopped, "differs from the reviewed broker exchange"
            ):
                self.execute()
        self.assertEqual(
            self.wire,
            [
                ("GET", NOTTE_FUNCTIONS_PATH),
                ("POST", f"{NOTTE_FUNCTIONS_PATH}/runs/create"),
            ],
        )
        self.assertEqual(AvailabilityNotteBrokerCall.objects.count(), 2)

    def test_original_byte_change_blocks_reconciliation_even_with_same_json(self):
        self.execute()
        artifact = next(Path(self.directory).glob("*-1-3.json"))
        artifact.write_bytes(json.dumps(json.loads(artifact.read_bytes())).encode())
        with self.assertRaisesRegex(
            ExperimentBlocked, "sealed broker original|Sealed broker original"
        ):
            self.reconcile(1)
        with self.assertRaisesRegex(ExperimentBlocked, "independent reconciliation"):
            self.execute(2)
        self.assertEqual(len(self.wire), 3)

    def assert_broker_stop(self, status):
        self.failure = lambda step, req: (
            httpx.Response(
                status,
                headers={"Location": "https://unexpected.invalid", "Retry-After": "11"},
            )
            if step == 1
            else None
        )
        with self.assertRaisesRegex(SourceFetchStopped, f"HTTP {status}"):
            self.execute()
        grant = JustWatchRequestBudget.objects.get()
        self.assertEqual(len(self.wire), 2)
        self.assertEqual(grant.attempts, 1)
        self.assertEqual(grant.denied, status != 429)
        self.assertEqual(bool(grant.blocked_until), status == 429)
        with self.assertRaisesRegex(ExperimentBlocked, "reconciliation"):
            self.execute(2)
        self.assertEqual(len(self.wire), 2)

    def test_broker_denial_stops_without_another_call(self):
        self.assert_broker_stop(403)

    def test_broker_throttle_stops_without_another_call(self):
        self.assert_broker_stop(429)

    def test_broker_redirect_stops_without_following_location(self):
        self.assert_broker_stop(307)

    def test_unknown_run_start_outcome_is_charged_and_never_resent(self):
        def disconnected(step, request):
            if step == 2:
                raise httpx.ReadTimeout("synthetic lost response")

        self.failure = disconnected
        with self.assertRaises(SourceFetchStopped):
            self.execute()
        uncertain = AvailabilityNotteBrokerCall.objects.get(ordinal=3)
        self.assertIsNone(uncertain.http_status)
        self.assertEqual(uncertain.broker_run_id, UUID(int=1))
        self.assertTrue(JustWatchRequestBudget.objects.get().in_progress)
        with self.assertRaisesRegex(ExperimentBlocked, "duplicate admission"):
            self.execute()
        with self.assertRaisesRegex(ExperimentBlocked, "reconciliation"):
            self.execute(2)
        self.assertEqual(len(self.wire), 3)

    def test_interruption_preserves_application_and_broker_reservations(self):
        def interrupted(step, request):
            if step == 0:
                raise KeyboardInterrupt

        self.failure = interrupted
        with self.assertRaises(KeyboardInterrupt):
            self.execute()
        self.assertEqual(AvailabilityNotteBrokerCall.objects.count(), 1)
        self.assertTrue(JustWatchRequestBudget.objects.get().in_progress)
        with self.assertRaisesRegex(ExperimentBlocked, "duplicate admission"):
            self.execute()
        self.assertEqual(len(self.wire), 1)

    def test_source_denial_at_completed_broker_run_is_distinct_from_broker_stop(self):
        def upstream_denied(step, request):
            if step == 2:
                return httpx.Response(
                    200,
                    json={
                        "function_id": NOTTE_FUNCTION_ID,
                        "function_run_id": str(UUID(int=1)),
                        "session_id": None,
                        "status": "closed",
                        "result": {"status": 403, "body": "denied"},
                    },
                )

        self.failure = upstream_denied
        with self.assertRaisesRegex(
            ExperimentBlocked, "JustWatch upstream returned HTTP 403"
        ):
            self.execute()
        self.assertEqual(
            AvailabilityNotteBrokerCall.objects.filter(http_status=200).count(), 3
        )
        self.assertTrue(JustWatchRequestBudget.objects.get().denied)
        self.assertFalse(AvailabilityNotteCohortCapture.objects.exists())

    def test_concurrent_worker_and_ordinary_refresh_cannot_send(self):
        entered, release = Event(), Event()
        worker_errors = []

        def pause(step, request):
            if step == 0:
                entered.set()
                if not release.wait(5):
                    raise AssertionError(
                        "concurrent test did not release first wire call"
                    )

        self.failure = pause

        def parallel():
            try:
                self.execute()
            except BaseException as exc:
                worker_errors.append(exc)
            finally:
                close_old_connections()

        thread = Thread(target=parallel)
        thread.start()
        try:
            self.assertTrue(entered.wait(5), worker_errors)
            with self.assertRaisesRegex(ExperimentBlocked, "title-drain lock"):
                self.execute()
            with self.assertRaises(SourceFetchStopped):
                post(
                    ENDPOINT,
                    json=search_payload_for_scope(self.scopes[0]),
                    operation="search",
                    countries=["NL"],
                    selected_transport="notte",
                )
            self.assertEqual(len(self.wire), 1)
        finally:
            release.set()
            thread.join(5)
        self.assertEqual(worker_errors, [])
        self.assertEqual(len(self.wire), 3)

    def test_command_requires_independent_admission_before_any_egress(self):
        terms = Path(self.directory) / "terms.json"
        terms.write_text(json.dumps(self.terms))
        with self.assertRaisesRegex(CommandError, "independently signed admission"):
            call_command(
                "issue97_notte_cohort",
                "--execute-slot",
                "1",
                "--database",
                self.database,
                "--custody-directory",
                self.directory,
                "--terms-file",
                str(terms),
            )
        self.assert_no_egress()
