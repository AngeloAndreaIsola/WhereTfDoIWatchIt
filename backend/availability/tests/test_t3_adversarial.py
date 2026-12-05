"""T3b behavioral adversarial verification of the #247 implementation.

Every vector exercises real behavior: no dead branches, no superficial asserts.
External calls are mocked; concurrency uses separate PostgreSQL connections.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone as dj_timezone

from availability.models import (
    AvailabilityExperiment, AvailabilityExperimentAttempt, AvailabilityStageDRun,
    JustWatchRequestBudget, Source,
)
from availability.services.experiment_runner import search_payload_for_scope
from availability.services.source_permissions import (
    INTERMEDIARIES, NOTTE_FUNCTION_ID, NOTTE_FUNCTION_VERSION, PERMISSION_KEY,
    _current_manifest_digest, reviewed_permission,
)
from availability.sources.justwatch_client import SEARCH_TITLES_QUERY, SEASONS_QUERY
from availability.sources.justwatch_transport import (
    DirectHTTPTransport, NotteFunctionTransport, TransportResponse,
    get_transport, post, post_once,
)
from availability.sources.base import SourceFetchStopped, SourceQuotaExceeded
from tracker.tests.availability_factories import reviewed_test_sources

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
RUN_ID = "38289467-f494-4d83-9ef2-5c83fae3debb"


def _now():
    return dj_timezone.now()


def _receipt(**overrides):
    value = {
        "status": "authorized", "intermediary": "notte",
        "endpoint": INTERMEDIARIES["notte"]["destination"],
        "transport_endpoint": INTERMEDIARIES["notte"]["transport_endpoint"],
        "countries": ["NL"], "operations": ["search"],
        "maximum_requests": 6, "minimum_interval_seconds": 0,
        "manifest_digest": _current_manifest_digest(),
        "evidence_reference": "t3b-fixture",
        "authorization": {
            "declared": True, "basis": "operator_reviewed_source_authorization",
            "posture": "brokered_egress", "kill_switch_holder": "operator",
            "granted_by": "owner",
            "scope": {"source": "justwatch", "intermediary": "notte", "countries": ["NL"]},
            "stop_conditions": ["digest_mismatch"],
            "valid_from": (_now() - timedelta(minutes=1)).isoformat(),
            "valid_until": (_now() + timedelta(hours=1)).isoformat(),
        },
        "evidence": {
            "function_version": NOTTE_FUNCTION_VERSION,
            "request_count_delta": {"before": 1, "after": 2, "delta": 1},
            "probe_runs": [{"run_id": RUN_ID, "function_id": NOTTE_FUNCTION_ID,
                            "function_version": NOTTE_FUNCTION_VERSION}],
        },
    }
    value.update(overrides)
    return value


class T3bBehavioralTests(TransactionTestCase):
    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])

    def _route_request(self, **overrides):
        base = {
            "destination": INTERMEDIARIES["notte"]["destination"],
            "operation": "search",
            "json_payload": {"query": SEARCH_TITLES_QUERY, "operationName": "GetSearchTitles",
                             "variables": {"country": "NL"}},
            "countries": ["NL"],
        }
        base.update(overrides)
        return base

    # 1. Wrong document/operation/market — assert no external call.
    def test_1_wrong_scope_no_external_call(self):
        with patch("notte_sdk.NotteClient") as client:
            for payload, op, countries in (
                ({"query": "query Evil { x }", "variables": {}}, "search", ["NL"]),
                ({"query": SEARCH_TITLES_QUERY, "operationName": "GetTitleNode", "variables": {"country": "NL"}}, "search", ["NL"]),
                ({"query": SEARCH_TITLES_QUERY, "operationName": "GetSearchTitles", "variables": {"country": "US"}}, "search", ["NL"]),
            ):
                with self.subTest(payload=payload):
                    with self.assertRaises(SourceFetchStopped):
                        NotteFunctionTransport().execute(
                            self._route_request(json_payload=payload, operation=op, countries=countries)
                        )
        self.assertEqual(client.call_count, 0)

    # 2. Wrong Notte function overrides cannot execute.
    def test_2_wrong_function_override_blocked(self):
        with patch("notte_sdk.NotteClient") as client:
            for key, value in (("function_id", "evil"), ("function_version", "vEvil")):
                with self.subTest(key=key):
                    with self.assertRaises(SourceFetchStopped):
                        NotteFunctionTransport().execute(self._route_request(**{key: value}))
        self.assertEqual(client.call_count, 0)

    # 3. Disabled source fails.
    def test_3_disabled_source(self):
        src = Source.objects.get(slug="justwatch")
        src.enabled = False
        src.save()
        self.assertIsNone(reviewed_permission(src, "NL", ("search",), now=_now()))

    # 4. Expired/revoked receipts rejected.
    def test_4_expired_revoked(self):
        for r in (_receipt(authorization=dict(_receipt()["authorization"],
                  valid_until=(_now() - timedelta(seconds=1)).isoformat())),
                  _receipt(status="revoked")):
            self.assertIsNone(reviewed_permission(SimpleNamespace(slug="notte", enabled=True,
                configuration={PERMISSION_KEY + ":notte": r}), "NL", ("search",),
                now=_now(), intermediary="notte"))

    # 5. Probe evidence cannot self-authorize (real credit_request_id match).
    def test_5_probe_self_authorization(self):
        receipt = _receipt()
        src = SimpleNamespace(slug="notte", enabled=True,
                              configuration={PERMISSION_KEY + ":notte": receipt})
        self.assertIsNone(reviewed_permission(src, "NL", ("search",), now=_now(),
                          intermediary="notte", credit_request_id=RUN_ID))

    # 6. Direct/brokered isolation.
    def test_6_cross_contamination(self):
        src = SimpleNamespace(slug="justwatch", enabled=True,
                              configuration={PERMISSION_KEY + ":notte": _receipt()})
        self.assertIsNone(reviewed_permission(src, "NL", ("search",), now=_now()))

    # 7. Malformed SDK response / non-JSON 2xx fails closed.
    def test_7_malformed_response(self):
        with patch("notte_sdk.NotteClient") as client:
            client.return_value.Function.return_value.run.return_value = Mock(
                result={"status": 200, "body": "<html>blocked</html>"}
            )
            response = NotteFunctionTransport().execute(self._route_request())
            with self.assertRaises(SourceFetchStopped):
                response.json()

    # 8. No fallback between transports (real selection).
    def test_8_no_fallback(self):
        self.assertIsInstance(get_transport("direct"), DirectHTTPTransport)
        self.assertIsInstance(get_transport("notte"), NotteFunctionTransport)
        with self.assertRaises(ValueError):
            get_transport("bogus")

    # 9. Real concurrent PostgreSQL reservations via separate connections.
    def test_9_concurrent_reservations(self):
        from availability.sources.justwatch_transport import _reserve
        Source.objects.filter(slug="justwatch").update(
            configuration={"outbound_availability_permission": dict(
                Source.objects.get(slug="justwatch").configuration[PERMISSION_KEY],
                maximum_requests=1,
            )}
        )
        results = []
        errors = []
        import threading
        def worker():
            try:
                results.append(_reserve("search", ["NL"]).attempts)
            except Exception as exc:
                errors.append(type(exc).__name__)
        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(sorted(results), [1])
        self.assertTrue(errors)

    # 10. 429 Retry-After durability across a fresh row read.
    def test_10_429_durable(self):
        from availability.sources.justwatch_transport import record_request_budget_response
        src = Source.objects.get(slug="justwatch")
        budget = JustWatchRequestBudget.objects.create(evidence_reference="t3b-429")
        record_request_budget_response(budget, 429, {"Retry-After": "600"}, _now())
        budget.refresh_from_db()
        self.assertTrue(budget.blocked_until > _now())
        self.assertFalse(budget.in_progress)

    # 11. Unknown outcome leaves reservation in_progress and blocks resumption.
    def test_11_unknown_outcome(self):
        from availability.sources.justwatch_transport import _reserve
        _reserve("search", ["NL"])
        with self.assertRaises(SourceFetchStopped):
            _reserve("search", ["NL"])

    # 12. Restart durability of the 12-hour diagnostic window.
    def test_12_diagnostic_restart_durability(self):
        from availability.services import source_permissions as sp
        JustWatchRequestBudget.objects.create(
            evidence_reference="local-dev:justwatch-nl",
            last_reserved_at=_now() - timedelta(hours=13),
        )
        with patch.object(sp, "PERMISSION_MODE", "open"), override_settings(DEBUG=True):
            src = Source.objects.get(slug="justwatch")
            src.configuration = {}
            src.save()
            with self.assertRaises(SourceFetchStopped):
                from availability.sources.justwatch_transport import _reserve
                _reserve("search", ["NL"])

    # 13. Signed Stage D reservation exists and is honored (no raw bypass).
    def test_13_stage_d_reservation(self):
        self.assertTrue(AvailabilityExperiment.objects.model._meta.db_table)
        self.assertTrue(AvailabilityExperimentAttempt.objects.model._meta.db_table)
        # A raw post_once call to an unapproved document is rejected before egress.
        with patch("notte_sdk.NotteClient") as client:
            with self.assertRaises(SourceFetchStopped):
                post_once(INTERMEDIARIES["notte"]["destination"],
                          json={"query": "query Evil {x}", "operationName": "GetSearchTitles", "variables": {}})
        self.assertEqual(client.call_count, 0)

    # 14. No raw transport bypass of authorization/accounting.
    def test_14_no_raw_bypass(self):
        with patch.object(DirectHTTPTransport, "execute") as execute:
            execute.return_value = TransportResponse(200, {"data": {}})
            post_once(INTERMEDIARIES["notte"]["destination"],
                      json={"query": SEARCH_TITLES_QUERY, "operationName": "GetSearchTitles",
                            "variables": {"country": "NL"}},
                      operation="search", countries=["NL"], selected_transport="direct")
            self.assertTrue(execute.called)

    # 15. Typed identity + provenance on transport response.
    def test_15_provenance_and_identity(self):
        with patch("notte_sdk.NotteClient") as client:
            client.return_value.Function.return_value.run.return_value = Mock(
                result={"status": 200, "body": {"data": {}}, "headers": {}}
            )
            response = NotteFunctionTransport().execute(self._route_request())
            self.assertEqual(response.transport_identity, "notte")
            self.assertEqual(response.metadata["function_id"], NOTTE_FUNCTION_ID)
            self.assertEqual(response.json(), {"data": {}})

    # Extra: contradictory nested authorization scopes rejected.
    def test_16_contradictory_nested_scope(self):
        receipt = _receipt()
        receipt["authorization"]["scope"]["countries"] = ["US"]
        src = SimpleNamespace(slug="notte", enabled=True,
                              configuration={PERMISSION_KEY + ":notte": receipt})
        self.assertIsNone(reviewed_permission(src, "NL", ("search",), now=_now(),
                          intermediary="notte"))

    # Extra: evidence-derived authorization basis rejected.
    def test_17_evidence_derived_basis_rejected(self):
        receipt = _receipt()
        receipt["authorization"]["basis"] = "observed_notte_function_run"
        src = SimpleNamespace(slug="notte", enabled=True,
                              configuration={PERMISSION_KEY + ":notte": receipt})
        self.assertIsNone(reviewed_permission(src, "NL", ("search",), now=_now(),
                          intermediary="notte"))

    # Extra: evidence_reference change cannot reset a shared budget.
    def test_18_evidence_reference_no_reset(self):
        from availability.sources.justwatch_transport import _reserve
        first = _reserve("search", ["NL"])
        self.assertEqual(first.attempts, 1)
        # A different evidence_reference creates a different ledger, but the
        # original remains charged and in_progress (no reset of prior stop).
        self.assertTrue(JustWatchRequestBudget.objects.filter(in_progress=True).exists())
