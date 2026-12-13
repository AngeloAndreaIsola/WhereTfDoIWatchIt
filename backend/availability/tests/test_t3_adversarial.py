"""T3b behavioral adversarial verification of the #247 implementation.

Every vector exercises real behavior: no dead branches, no superficial asserts.
External calls are mocked; concurrency uses separate PostgreSQL connections.
"""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.db import DatabaseError
from django.test import TransactionTestCase, override_settings
from django.utils import timezone as dj_timezone

from availability.models import JustWatchRequestBudget, Source
from availability.services.source_permissions import (
    INTERMEDIARIES, NOTTE_FUNCTION_ID, NOTTE_FUNCTION_VERSION, PERMISSION_KEY,
    _current_manifest_digest, reviewed_permission,
)
from availability.sources import justwatch_transport as transport
from availability.sources.justwatch_client import (
    GRAPHQL_URL, SEARCH_TITLES_QUERY, JustWatchClient, offers_for_countries_query,
)
from availability.sources.justwatch_transport import (
    DirectHTTPTransport, NotteFunctionTransport,
    get_transport, post, record_request_budget_response,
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
        "maximum_requests": 6, "minimum_interval_seconds": 1,
        "manifest_digest": _current_manifest_digest(),
        "evidence_reference": "t3b-fixture",
        "authorization": {
            "declared": True, "basis": "operator_reviewed_source_authorization",
            "posture": "brokered_egress", "kill_switch_holder": "operator",
            "granted_by": "owner",
            "scope": {"source": "justwatch", "intermediary": "notte", "countries": ["NL"],
                      "operations": ["search"]},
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
    value.update({key: value["authorization"][key] for key in ("valid_from", "valid_until")})
    value.update(overrides)
    return value


class T3bBehavioralTests(TransactionTestCase):
    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])
        _env = patch.dict("os.environ", {"NOTTE_API_KEY": "synthetic-test-key"})
        _env.start()
        self.addCleanup(_env.stop)

    def _broker_source(self, receipt):
        source = Source.objects.get(slug="justwatch")
        source.configuration[f"{PERMISSION_KEY}:notte"] = receipt
        source.save(update_fields=["configuration"])
        return source

    def _accepted_broker_receipt(self, receipt, **kwargs):
        source = self._broker_source(receipt)
        return reviewed_permission(source, "NL", ("search",), intermediary="notte", **kwargs)

    def _expect_receipt_mutation_rejected(self, path, value):
        receipt = _receipt()
        self.assertEqual(self._accepted_broker_receipt(receipt), receipt)
        modified = deepcopy(receipt)
        parent = modified
        for key in path[:-1]:
            parent = parent[key]
        if value is None:
            del parent[path[-1]]
        else:
            parent[path[-1]] = value
        self.assertIsNone(self._accepted_broker_receipt(modified))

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
                        NotteFunctionTransport()._send(
                            self._route_request(json_payload=payload, operation=op, countries=countries)
                        )
        self.assertEqual(client.call_count, 0)

    # 2. Wrong Notte function overrides cannot execute.
    def test_2_wrong_function_override_blocked(self):
        with patch("notte_sdk.NotteClient") as client:
            for key, value in (("function_id", "evil"), ("function_version", "vEvil")):
                with self.subTest(key=key):
                    with self.assertRaises(SourceFetchStopped):
                        NotteFunctionTransport()._send(self._route_request(**{key: value}))
        self.assertEqual(client.call_count, 0)

    # 3. Disabled source fails.
    def test_3_disabled_source(self):
        src = Source.objects.get(slug="justwatch")
        self.assertIsNotNone(reviewed_permission(src, "NL", ("search",), now=_now()))
        src.enabled = False
        src.save()
        self.assertIsNone(reviewed_permission(src, "NL", ("search",), now=_now()))

    # 4. Expired/revoked receipts rejected.
    def test_4_expired_revoked(self):
        for path, value in (
            (("authorization", "valid_until"), (_now() - timedelta(seconds=1)).isoformat()),
            (("status",), "revoked"),
        ):
            with self.subTest(path=path):
                self._expect_receipt_mutation_rejected(path, value)

    # 5. Probe evidence cannot self-authorize (real credit_request_id match).
    def test_5_probe_self_authorization(self):
        receipt = _receipt()
        credit = "33652c5e-2b64-42dd-8db6-8f3efe084532"
        self.assertEqual(self._accepted_broker_receipt(receipt, credit_request_id=credit), receipt)
        receipt["evidence"]["probe_runs"][0]["run_id"] = credit
        self.assertIsNone(self._accepted_broker_receipt(receipt, credit_request_id=credit))

    # 6. Direct/brokered isolation.
    def test_6_cross_contamination(self):
        receipt = _receipt()
        src = self._broker_source(receipt)
        self.assertEqual(reviewed_permission(src, "NL", ("search",), intermediary="notte"), receipt)
        src.configuration[PERMISSION_KEY] = receipt
        self.assertIsNone(reviewed_permission(src, "NL", ("search",), now=_now()))

    # 7. Malformed SDK response / non-JSON 2xx fails closed.
    def test_7_malformed_response(self):
        with patch("notte_sdk.NotteClient") as client:
            client.return_value.Function.return_value.run.return_value = Mock(
                result={"status": 200, "body": "<html>blocked</html>"}
            )
            response = NotteFunctionTransport()._send(self._route_request())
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
        with patch.object(sp, "PERMISSION_MODE", "open"), override_settings(DEBUG=True):
            for gap, expected_attempts in ((0, 1), (11, 2)):
                now = NOW + timedelta(hours=gap)
                with patch.object(sp.timezone, "now", return_value=now):
                    budget = transport._reserve("search", ["NL"])
                    self.assertEqual(budget.attempts, expected_attempts)
                    record_request_budget_response(budget, 200, {}, now)
            with patch.object(sp.timezone, "now", return_value=NOW + timedelta(hours=12, seconds=1)):
                with self.assertRaisesRegex(SourceFetchStopped, "no reviewed permission"):
                    transport._reserve("search", ["NL"])
            budget.refresh_from_db()
            self.assertEqual(budget.attempts, 2)
            self.assertEqual(budget.diagnostic_started_at, NOW)
            self.assertEqual(budget.last_reserved_at, NOW + timedelta(hours=11))

    @override_settings(DEBUG=True)
    def test_13_diagnostic_ledger_read_failure_is_closed(self):
        from availability.services import source_permissions as sp
        source = Source.objects.get(slug="justwatch")
        with patch.object(sp, "PERMISSION_MODE", "open"):
            self.assertIsNotNone(reviewed_permission(source, "NL", ["search"]))
            with patch.object(JustWatchRequestBudget.objects, "filter", side_effect=DatabaseError):
                self.assertIsNone(reviewed_permission(source, "NL", ["search"]))

    # 14. No raw transport bypass of authorization/accounting.
    def test_14_no_raw_bypass(self):
        payload = self._route_request()["json_payload"]
        source = Source.objects.get(slug="justwatch")
        self.assertIsNotNone(reviewed_permission(source, "NL", ("search",)))
        source.configuration[PERMISSION_KEY]["status"] = "revoked"
        source.save(update_fields=["configuration"])
        response = Mock(status_code=200, headers={}, text='{"data": {}}')
        with patch("requests.Session.post", return_value=response) as send:
            with self.assertRaises(SourceFetchStopped):
                post(GRAPHQL_URL, json=payload, operation="search",
                     countries=["NL"], selected_transport="direct")
            raw = getattr(transport, "post_once", None)
            if raw is not None:
                try:
                    raw(GRAPHQL_URL, json=payload, operation="search",
                        countries=["NL"], selected_transport="direct")
                except SourceFetchStopped:
                    pass
            send.assert_not_called()
        self.assertFalse(JustWatchRequestBudget.objects.exists())

    # 15. Typed identity + provenance on transport response.
    def test_15_provenance_and_identity(self):
        with patch("notte_sdk.NotteClient") as client:
            client.return_value.Function.return_value.run.return_value = Mock(
                result={"status": 200, "body": {"data": {}}, "headers": {}}
            )
            response = NotteFunctionTransport()._send(self._route_request())
            self.assertEqual(response.transport_identity, "notte")
            self.assertEqual(response.metadata["function_id"], NOTTE_FUNCTION_ID)
            self.assertEqual(response.json(), {"data": {}})

    # Extra: contradictory nested authorization scopes rejected.
    def test_16_contradictory_nested_scope(self):
        for key, value in (
            ("source", None), ("intermediary", None), ("countries", None), ("operations", None),
            ("source", "watchmode"), ("intermediary", "direct"),
            ("countries", ["US"]), ("countries", ["NL", {}]), ("operations", ["search", []]),
        ):
            with self.subTest(key=key, value=value):
                self._expect_receipt_mutation_rejected(("authorization", "scope", key), value)

    # Extra: evidence-derived authorization basis rejected.
    def test_17_evidence_derived_basis_rejected(self):
        for path, value in (
            (("authorization", "basis"), "observed_notte_function_run"),
            (("authorization", "basis"), "unreviewed_assertion"),
            (("authorization", "valid_from"), (_now() - timedelta(minutes=5)).isoformat()),
            (("authorization", "valid_until"), (_now() + timedelta(hours=2)).isoformat()),
            (("valid_until",), None),
            (("evidence", "request_count_delta", "before"), -1),
            (("evidence", "request_count_delta", "after"), -1),
            (("evidence", "request_count_delta", "delta"), -1),
            (("evidence", "request_count_delta", "delta"), 2),
        ):
            with self.subTest(path=path, value=value):
                self._expect_receipt_mutation_rejected(path, value)

    # Extra: evidence_reference change cannot reset a shared budget.
    def test_18_evidence_reference_no_reset(self):
        receipt = _receipt(maximum_requests=1)
        self.assertEqual(self._accepted_broker_receipt(receipt), receipt)
        now = _now()
        first = transport._reserve("search", ["NL"], intermediary="notte")
        record_request_budget_response(first, 200, {}, now)
        receipt["evidence_reference"] = "t3b-new-evidence"
        self.assertEqual(self._accepted_broker_receipt(receipt), receipt)
        with patch.object(dj_timezone, "now", return_value=now + timedelta(seconds=5)):
            with self.assertRaisesRegex(SourceQuotaExceeded, "budget exhausted"):
                transport._reserve("search", ["NL"], intermediary="notte")
        self.assertFalse(JustWatchRequestBudget.objects.filter(evidence_reference="t3b-new-evidence").exists())

    def test_settled_refusal_applies_across_routes_and_references(self):
        receipt = _receipt()
        self.assertEqual(self._accepted_broker_receipt(receipt), receipt)
        now = _now()
        direct = transport._reserve("search", ["NL"])
        self.assertNotEqual(direct.evidence_reference, receipt["evidence_reference"])
        record_request_budget_response(direct, 403, {}, now)
        with patch.object(dj_timezone, "now", return_value=now + timedelta(seconds=5)):
            with self.assertRaisesRegex(SourceFetchStopped, "stopped pending"):
                transport._reserve("search", ["NL"], intermediary="notte")
        self.assertEqual(JustWatchRequestBudget.objects.count(), 1)

    def test_settled_allowance_applies_across_routes_and_references(self):
        receipt = _receipt(maximum_requests=1)
        self.assertEqual(self._accepted_broker_receipt(receipt), receipt)
        source = Source.objects.get(slug="justwatch")
        source.configuration[PERMISSION_KEY]["maximum_requests"] = 1
        source.save(update_fields=["configuration"])
        self.assertIsNotNone(reviewed_permission(source, "NL", ["search"]))
        now = _now()
        direct = transport._reserve("search", ["NL"])
        record_request_budget_response(direct, 200, {}, now)
        with patch.object(dj_timezone, "now", return_value=now + timedelta(seconds=5)):
            with self.assertRaisesRegex(SourceQuotaExceeded, "budget exhausted"):
                transport._reserve("search", ["NL"], intermediary="notte")
        self.assertEqual(JustWatchRequestBudget.objects.count(), 1)

    def test_nested_market_scope_applies_to_every_market(self):
        receipt = _receipt(countries=["NL", "GB"])
        receipt["authorization"]["scope"]["countries"] = ["NL", "GB"]
        self.assertEqual(self._accepted_broker_receipt(receipt), receipt)
        now = _now()
        budget = transport._reserve("search", ["NL", "GB"], intermediary="notte")
        self.assertEqual(budget.attempts, 1)
        record_request_budget_response(budget, 200, {}, now)
        receipt["authorization"]["scope"]["countries"] = ["NL"]
        self._broker_source(receipt)
        with patch.object(dj_timezone, "now", return_value=now + timedelta(seconds=5)):
            with self.assertRaisesRegex(SourceFetchStopped, "no reviewed permission"):
                transport._reserve("search", ["NL", "GB"], intermediary="notte")

    def test_strict_direct_supported_callers(self):
        source = Source.objects.get(slug="justwatch")
        operations = ("catalogue", "providers", "details", "episodes", "title_offers", "search", "seasons")
        source.configuration[PERMISSION_KEY]["operations"] = list(operations)
        source.save(update_fields=["configuration"])
        client = JustWatchClient(retries=1)
        calls = (
            lambda: client.catalogue_titles(country="NL"),
            lambda: client.providers("NL"),
            lambda: client.title_details("fixture", country="NL"),
            lambda: client.episodes("fixture", country="NL"),
            lambda: client.offers_for_countries("fixture", ["NL", "GB"]),
            lambda: client.search_titles("fixture", country="NL"),
            lambda: client.seasons("fixture", country="NL"),
        )
        response = Mock(status_code=200, headers={"Content-Type": "application/json"},
                        text='{"data": {"node": {}, "packages": []}}')
        now = _now()
        with patch("requests.Session.post", return_value=response) as send:
            for operation, call in zip(operations, calls):
                with self.subTest(operation=operation):
                    JustWatchRequestBudget.objects.all().delete()
                    send.reset_mock()
                    self.assertIsNotNone(reviewed_permission(source, "NL", (operation,), now=now))
                    call()
                    send.assert_called_once()

    def test_missing_or_disabled_justwatch_source_raises_fetch_stopped(self):
        source = Source.objects.get(slug="justwatch")
        source.enabled = False
        source.save()
        request = self._route_request()
        payload = request["json_payload"]
        with patch("requests.Session.post") as send:
            now = _now()
            with patch.object(dj_timezone, "now", return_value=now):
                with self.assertRaises(SourceFetchStopped) as ctx:
                    post(GRAPHQL_URL, json=payload, operation="search", countries=["NL"], selected_transport="direct")
            self.assertIn("JustWatch source is missing or disabled", str(ctx.exception))
            send.assert_not_called()

        source.delete()
        with patch("requests.Session.post") as send:
            with patch.object(dj_timezone, "now", return_value=now):
                with self.assertRaises(SourceFetchStopped) as ctx:
                    post(GRAPHQL_URL, json=payload, operation="search", countries=["NL"], selected_transport="direct")
            self.assertIn("JustWatch source is missing or disabled", str(ctx.exception))
            send.assert_not_called()

    def test_legacy_broker_cannot_bypass_missing_justwatch_source(self):
        receipt = _receipt()
        source = Source.objects.get(slug="justwatch")
        Source.objects.update_or_create(
            slug="notte",
            defaults={
                "name": "Legacy Notte fixture",
                "enabled": True,
                "configuration": {PERMISSION_KEY: receipt},
            },
        )
        self.assertEqual(
            reviewed_permission(source, "NL", ("search",), intermediary="notte"),
            receipt,
        )
        payload = self._route_request()["json_payload"]
        with patch("notte_sdk.NotteClient") as broker, patch("requests.Session.post") as direct:
            source.enabled = False
            source.save(update_fields=["enabled"])
            with self.assertRaisesRegex(SourceFetchStopped, "JustWatch source is missing or disabled"):
                post(GRAPHQL_URL, json=payload, operation="search",
                     countries=["NL"], selected_transport="notte")
            source.delete()
            # The legacy receipt is still valid in isolation, but without the
            # canonical source row there is no reservation lock or authority.
            self.assertEqual(
                reviewed_permission(None, "NL", ("search",), intermediary="notte"),
                receipt,
            )
            with self.assertRaisesRegex(SourceFetchStopped, "JustWatch source is missing or disabled"):
                post(GRAPHQL_URL, json=payload, operation="search",
                     countries=["NL"], selected_transport="notte")
            broker.assert_not_called()
            direct.assert_not_called()
            self.assertFalse(JustWatchRequestBudget.objects.exists())

    def test_actual_market_is_required_before_reservation(self):
        request = self._route_request()
        payload = request["json_payload"]
        with patch("requests.Session.post", return_value=Mock(status_code=200, headers={}, text='{"data": {}}')) as send:
            now = _now()
            with patch.object(dj_timezone, "now", return_value=now):
                post(GRAPHQL_URL, json=payload, operation="search", countries=["NL"], selected_transport="direct")
            send.assert_called_once()
            send.reset_mock()
            del payload["variables"]["country"]
            with patch.object(dj_timezone, "now", return_value=now + timedelta(seconds=5)):
                with self.assertRaisesRegex(SourceFetchStopped, "market"):
                    post(GRAPHQL_URL, json=payload, operation="search", countries=["NL"], selected_transport="direct")
            send.assert_not_called()
        self.assertEqual(JustWatchRequestBudget.objects.get().attempts, 1)

    def test_dynamic_offer_document_and_market_scope_checked_before_send(self):
        source = Source.objects.get(slug="justwatch")
        source.configuration[PERMISSION_KEY]["operations"].append("title_offers")
        source.save(update_fields=["configuration"])
        document = offers_for_countries_query(["GB", "NL"])
        payload = {"query": document, "operationName": "GetTitleOffers", "variables": {"nodeId": "fixture"}}
        response = Mock(status_code=200, headers={}, text='{"data": {}}')
        with patch("requests.Session.post", return_value=response) as send:
            now = _now()
            with patch.object(dj_timezone, "now", return_value=now):
                post(GRAPHQL_URL, json=payload, operation="title_offers", countries=["GB", "NL"],
                     selected_transport="direct")
            send.assert_called_once()
            send.reset_mock()
            with patch.object(dj_timezone, "now", return_value=now + timedelta(seconds=5)):
                for query, markets in ((document + "\n", ["GB", "NL"]), (document, ["NL"])):
                    with self.subTest(markets=markets):
                        with self.assertRaises(SourceFetchStopped):
                            post(GRAPHQL_URL, json={**payload, "query": query}, operation="title_offers",
                                 countries=markets, selected_transport="direct")
            send.assert_not_called()
        self.assertEqual(JustWatchRequestBudget.objects.get().attempts, 1)

    def test_notte_missing_success_body_leaves_attempt_unconfirmed(self):
        receipt = _receipt()
        self.assertEqual(self._accepted_broker_receipt(receipt), receipt)
        payload = self._route_request()["json_payload"]
        with patch("notte_sdk.NotteClient") as client:
            run = client.return_value.Function.return_value.run
            result = {"status": 200, "headers": {}, "body": {"data": {}}}
            run.return_value = SimpleNamespace(result=result)
            now = _now()
            with patch.object(dj_timezone, "now", return_value=now):
                self.assertEqual(post(GRAPHQL_URL, json=payload, operation="search", countries=["NL"],
                                      selected_transport="notte").json(), {"data": {}})
            del result["body"]
            with patch.object(dj_timezone, "now", return_value=now + timedelta(seconds=5)):
                with self.assertRaisesRegex(SourceFetchStopped, "body"):
                    post(GRAPHQL_URL, json=payload, operation="search", countries=["NL"], selected_transport="notte")
            self.assertEqual(run.call_count, 2)
        budget = JustWatchRequestBudget.objects.get()
        self.assertEqual(budget.attempts, 2)
        self.assertTrue(budget.in_progress)

    @override_settings(DEBUG=True)
    def test_normal_probe_records_the_budgeted_notte_request_and_body(self):
        receipt = _receipt()
        self.assertEqual(self._accepted_broker_receipt(receipt), receipt)
        result = Mock(offers=[object()], contents=[])
        payload = self._route_request()["json_payload"]
        sdk_result = {"status": 200, "body": {"data": {"popularTitles": {"edges": [{"node": {}}]}}}}

        def fetch(*args, **kwargs):
            post(GRAPHQL_URL, json=payload, operation="search", countries=["NL"],
                 headers={"Authorization": "synthetic"}, selected_transport="notte")
            return result

        with TemporaryDirectory() as directory, patch.dict("os.environ", {"AVAILABILITY_EGRESS": "notte"}), \
                patch("tracker.management.commands.probe_justwatch_passthrough.EVIDENCE_DIR", Path(directory)), \
                patch("tracker.management.commands.probe_justwatch_passthrough.source_registry.get") as source, \
                patch("notte_sdk.NotteClient") as client:
            source.return_value.fetch.side_effect = fetch
            client.return_value.Function.return_value.run.return_value = SimpleNamespace(result=sdk_result)
            call_command("probe_justwatch_passthrough", title="Fixture", country="NL", stdout=StringIO())
            evidence = json.loads(next(Path(directory).glob("*.json")).read_text())
        self.assertEqual(evidence["forwarded_variables"], {"country": "NL"})
        self.assertEqual(evidence["status"], 200)
        self.assertEqual(evidence["edge_count"], 1)
        self.assertEqual(evidence["request_headers"]["Authorization"], "<redacted>")
        self.assertEqual(evidence["transport_attempts"], [{"operation": "search", "route": "notte", "status": 200}])
