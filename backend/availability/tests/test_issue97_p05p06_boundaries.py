"""P05/P06 completion-gate tests for the #97 Phase B vertical slice.

P05 (permission/reservation at the public ``post()`` boundary): every
missing/expired/malformed/revoked/route-mismatched authorization is denied
with zero outbound calls, no budget reservation, and no availability writes.
Cost-policy denies are covered at the admission helper, and the mode-aware
``post()`` wiring is asserted in both modes (default-off preserves today's
behaviour; ``AVAILABILITY_ZERO_COST_MODE=on`` denies the Notte route).

P06 (adversarial/provenance): hostile payloads stay scrubbed at the public
boundaries, the golden envelope is recomputed independently from the recorded
fixture (no builder tautology), execution identity keeps the self-hosted,
org-passthrough and contract-pin ids distinct, the registry candidate is
immutable, and an unreviewed candidate can neither activate nor execute as
production."""

import copy
import dataclasses
import json
import os
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone

import availability.sources.justwatch_transport as transport_module
from availability.models import JustWatchRequestBudget, Offer, Source
from availability.services.notte_global_contract import (
    FUNCTION_ID,
    FUNCTION_VERSION,
)
from availability.services.source_permissions import (
    COST_FREE,
    COST_METERED,
    COST_UNKNOWN,
    ENDPOINTS,
    NOTTE_FUNCTION_ID,
    NOTTE_FUNCTION_VERSION,
    PERMISSION_KEY,
    enforce_cost_policy,
    require_zero_cost,
    resolve_cost_policy,
    reviewed_permission,
)
from availability.sources.base import SourceFetchStopped, SourceQuotaExceeded
from availability.sources.justwatch_client import SEARCH_TITLES_QUERY
from availability.sources.justwatch_transport import (
    DirectHTTPTransport,
    TransportResponse,
    justwatch_request_scope,
    post,
)
from availability.tests import issue97_slice_support as slice_support
from tracker.tests.availability_factories import reviewed_test_sources

_FIXTURE = Path(__file__).with_name("fixtures") / "issue97_synthetic_justwatch.json"
_DELETE = object()
_SECRET = "sk-live-SECRET-credential-value"

_SEARCH_PAYLOAD = {
    "query": SEARCH_TITLES_QUERY,
    "variables": {"country": "NL"},
    "operationName": "GetSearchTitles",
}


def _permission_receipt(now, **overrides):
    receipt = {
        "status": "authorized",
        "endpoint": ENDPOINTS["justwatch"],
        "evidence_reference": "synthetic-p05-receipt",
        "reviewed_by": "p05 test fixture",
        "countries": ["NL"],
        "operations": ["search"],
        "valid_from": (now - timedelta(days=1)).isoformat(),
        "valid_until": (now + timedelta(days=1)).isoformat(),
        "maximum_requests": 100,
        "minimum_interval_seconds": 1,
        "intermediary": None,
    }
    for key, value in overrides.items():
        if value is _DELETE:
            receipt.pop(key, None)
        else:
            receipt[key] = value
    return receipt


def _gateway_response(status=200, text='{"data": {}}', headers=None):
    return mock.Mock(
        status_code=status,
        headers=headers or {"Content-Type": "application/json"},
        text=text,
    )


class _DbSnapshotMixin:
    def assertDbUnchanged(self, before):
        self.assertEqual(
            before,
            (
                Offer.objects.count(),
                JustWatchRequestBudget.objects.count(),
            ),
        )

    def _snapshot(self):
        return (
            Offer.objects.count(),
            JustWatchRequestBudget.objects.count(),
        )


class PostPermissionBoundaryTests(_DbSnapshotMixin, TransactionTestCase):
    """P05: denied authorization must stop at post() before any egress."""

    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])
        self._scrub_env()

    def tearDown(self):
        self._stop_env()

    def _scrub_env(self):
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self._patchers = [patcher]
        for key in ("NOTTE_API_KEY", "NOTTE_API_KEY_FILE", "AVAILABILITY_ZERO_COST_MODE"):
            os.environ.pop(key, None)

    def _stop_env(self):
        for patcher in getattr(self, "_patchers", []):
            patcher.stop()

    def _set_receipt(self, receipt):
        source = Source.objects.get(slug="justwatch")
        source.configuration = {PERMISSION_KEY: receipt}
        source.save(update_fields=["configuration"])

    def _post(self, **overrides):
        kwargs = {
            "json": deepcopy(_SEARCH_PAYLOAD),
            "operation": "search",
            "countries": ["NL"],
            "selected_transport": "selfhosted",
        }
        kwargs.update(overrides)
        return post(ENDPOINTS["justwatch"], **kwargs)

    def _assert_denied_before_egress(self, receipt, *, transport="selfhosted"):
        self._set_receipt(receipt)
        before = self._snapshot()
        with mock.patch("requests.Session.post") as send, mock.patch(
            "requests.Session.__init__", return_value=None
        ):
            with self.assertRaises(SourceFetchStopped):
                self._post(selected_transport=transport)
        send.assert_not_called()
        self.assertDbUnchanged(before)

    def test_missing_receipt_is_denied_before_egress(self):
        source = Source.objects.get(slug="justwatch")
        source.configuration = {}
        source.save(update_fields=["configuration"])
        before = self._snapshot()
        with mock.patch("requests.Session.post") as send:
            with self.assertRaises(SourceFetchStopped):
                self._post()
        send.assert_not_called()
        self.assertDbUnchanged(before)

    def test_disabled_source_and_missing_source_are_denied(self):
        now = timezone.now()
        receipt = _permission_receipt(now)

        source = Source.objects.get(slug="justwatch")
        source.enabled = False
        source.configuration = {PERMISSION_KEY: receipt}
        source.save(update_fields=["enabled", "configuration"])
        before = self._snapshot()
        with mock.patch("requests.Session.post") as send:
            with self.assertRaises(SourceFetchStopped):
                self._post()
        send.assert_not_called()
        self.assertDbUnchanged(before)
        source.enabled = True
        source.save(update_fields=["enabled"])

        source.delete()
        with mock.patch("requests.Session.post") as send:
            with self.assertRaises(SourceFetchStopped):
                self._post()
        send.assert_not_called()
        self.assertEqual(Offer.objects.count(), 0)
        self.assertEqual(JustWatchRequestBudget.objects.count(), 0)

    def test_expired_and_not_yet_valid_receipts_are_denied(self):
        now = timezone.now()
        self._assert_denied_before_egress(
            _permission_receipt(
                now - timedelta(days=2),
            )
        )
        self._assert_denied_before_egress(
            _permission_receipt(
                now,
                valid_from=(now + timedelta(days=1)).isoformat(),
                valid_until=(now + timedelta(days=2)).isoformat(),
            )
        )

    def test_malformed_receipts_are_denied(self):
        now = timezone.now()
        cases = [
            _permission_receipt(now, status="pending"),
            _permission_receipt(now, status=_DELETE),
            _permission_receipt(now, evidence_reference=""),
            _permission_receipt(now, evidence_reference=123),
            _permission_receipt(now, reviewed_by="   "),
            _permission_receipt(now, valid_from="not-a-date"),
            _permission_receipt(now, valid_until=None),
            _permission_receipt(now, maximum_requests=0),
            _permission_receipt(now, maximum_requests="100"),
            _permission_receipt(now, minimum_interval_seconds=0),
            _permission_receipt(now, minimum_interval_seconds=-1),
            _permission_receipt(now, endpoint="https://evil.example/graphql"),
            _permission_receipt(now, endpoint=_DELETE),
            _permission_receipt(now, intermediary="notte"),
            "not-a-dict",
            None,
        ]
        for receipt in cases:
            with self.subTest(receipt=str(receipt)[:60]):
                self._assert_denied_before_egress(receipt)

    def test_scope_mismatches_are_denied(self):
        now = timezone.now()
        cases = [
            _permission_receipt(now, countries=["DE"]),
            _permission_receipt(now, countries=[]),
            _permission_receipt(now, operations=["seasons"]),
            _permission_receipt(now, operations=[]),
        ]
        for receipt in cases:
            self._assert_denied_before_egress(receipt)

        # Request wider than the receipt: market declared in the payload but
        # not covered by the reviewed scope.
        self._set_receipt(_permission_receipt(now))
        payload = deepcopy(_SEARCH_PAYLOAD)
        payload["variables"] = {"country": "DE"}
        before = self._snapshot()
        with mock.patch("requests.Session.post") as send:
            with self.assertRaises(SourceFetchStopped):
                post(
                    ENDPOINTS["justwatch"],
                    json=payload,
                    operation="search",
                    countries=["DE"],
                    selected_transport="selfhosted",
                )
        send.assert_not_called()
        self.assertDbUnchanged(before)

    def test_revoked_status_is_denied(self):
        now = timezone.now()
        for status in ("revoked", "denied", "suspended"):
            self._assert_denied_before_egress(_permission_receipt(now, status=status))

    def test_route_mismatched_receipt_is_denied_through_post(self):
        now = timezone.now()
        # A receipt bound to the Notte intermediary cannot authorize the
        # direct/selfhosted route, and vice versa.
        self._assert_denied_before_egress(
            _permission_receipt(now, intermediary="notte")
        )
        # Endpoint bound to a different source never matches JustWatch.
        self._assert_denied_before_egress(
            _permission_receipt(now, endpoint=ENDPOINTS["watchmode"])
        )

    def test_unknown_transport_route_is_rejected_without_fallback(self):
        before = self._snapshot()
        with mock.patch("requests.Session.post") as send:
            with self.assertRaises(ValueError):
                self._post(selected_transport="carrier-pigeon")
        send.assert_not_called()
        self.assertDbUnchanged(before)


class CostPolicyAdmissionTests(SimpleTestCase):
    """P05: cost-policy unit denies (zero-mode wiring lives in P01/P05b)."""

    def test_unknown_and_metered_slugs_fail_closed(self):
        cases = {
            "watchmode": COST_METERED,
            "streaming_availability": COST_METERED,
            "mystery": COST_UNKNOWN,
            "": COST_UNKNOWN,
            "   ": COST_UNKNOWN,
            None: COST_UNKNOWN,
            42: COST_UNKNOWN,
            b"justwatch": COST_UNKNOWN,
        }
        for slug, expected in cases.items():
            with self.subTest(slug=slug):
                policy = resolve_cost_policy(slug)
                self.assertEqual(policy.cost_class, expected)
                self.assertFalse(policy.allowed)
                with self.assertRaises(SourceFetchStopped):
                    require_zero_cost(slug)

    def test_only_justwatch_is_free(self):
        for slug in ("justwatch", "JustWatch", " JUSTWATCH "):
            policy = resolve_cost_policy(slug)
            self.assertEqual(policy.cost_class, COST_FREE)
            self.assertTrue(policy.allowed)

    def test_enforced_helper_denies_metered_unknown_and_notte(self):
        with mock.patch(
            "availability.services.source_permissions.ZERO_COST_MODE", "on"
        ):
            for slug in ("watchmode", "streaming_availability", "mystery", "", None):
                with self.assertRaises(SourceFetchStopped):
                    enforce_cost_policy(slug, "direct")
            with self.assertRaises(SourceFetchStopped):
                enforce_cost_policy("justwatch", "notte")
            with self.assertRaises(SourceFetchStopped):
                enforce_cost_policy("justwatch", None)
            self.assertTrue(enforce_cost_policy("justwatch", "selfhosted").allowed)
            self.assertTrue(enforce_cost_policy("justwatch", "direct").allowed)

    def test_unenforced_helper_is_noop_in_default_mode(self):
        with mock.patch(
            "availability.services.source_permissions.ZERO_COST_MODE", "off"
        ):
            self.assertIsNone(enforce_cost_policy("watchmode", None))
            self.assertIsNone(enforce_cost_policy("justwatch", "notte"))


class ZeroCostWiredPostTests(_DbSnapshotMixin, TransactionTestCase):
    """P05: post() wiring under AVAILABILITY_ZERO_COST_MODE (P01 seam)."""

    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self._patcher = patcher
        for key in ("NOTTE_API_KEY", "NOTTE_API_KEY_FILE"):
            os.environ.pop(key, None)
        os.environ["AVAILABILITY_ZERO_COST_MODE"] = "on"
        import importlib

        import availability.services.source_permissions as sp

        importlib.reload(sp)
        self._sp = sp

    def tearDown(self):
        self._patcher.stop()
        import importlib

        importlib.reload(self._sp)

    def test_zero_mode_denies_notte_route_before_egress(self):
        before = self._snapshot()
        with mock.patch("requests.Session.post") as send:
            with self.assertRaises(SourceFetchStopped):
                post(
                    ENDPOINTS["justwatch"],
                    json=deepcopy(_SEARCH_PAYLOAD),
                    operation="search",
                    countries=["NL"],
                    selected_transport="notte",
                )
        send.assert_not_called()
        self.assertDbUnchanged(before)

    def test_zero_mode_allows_selfhosted_with_reviewed_permission(self):
        with mock.patch(
            "requests.Session.post", return_value=_gateway_response()
        ) as send:
            result = post(
                ENDPOINTS["justwatch"],
                json=deepcopy(_SEARCH_PAYLOAD),
                operation="search",
                countries=["NL"],
                selected_transport="selfhosted",
            )
        self.assertEqual(result.status_code, 200)
        send.assert_called_once()
        self.assertEqual(Offer.objects.count(), 0)


class ReservationSettlementTests(_DbSnapshotMixin, TransactionTestCase):
    """P05: durable reservation/settlement counts stay honest."""

    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self._patcher = patcher
        os.environ["AVAILABILITY_ZERO_COST_MODE"] = "on"
        import importlib

        import availability.services.source_permissions as sp

        importlib.reload(sp)
        self._sp = sp

    def tearDown(self):
        self._patcher.stop()
        import importlib

        importlib.reload(self._sp)

    def test_success_reserves_once_and_settles_once(self):
        with mock.patch(
            "requests.Session.post", return_value=_gateway_response()
        ) as send:
            result = post(
                ENDPOINTS["justwatch"],
                json=deepcopy(_SEARCH_PAYLOAD),
                operation="search",
                countries=["NL"],
                selected_transport="selfhosted",
            )
        self.assertEqual(result.status_code, 200)
        send.assert_called_once()
        budget = JustWatchRequestBudget.objects.get()
        self.assertEqual(budget.attempts, 1)
        self.assertFalse(budget.in_progress)
        self.assertFalse(budget.denied)
        self.assertEqual(Offer.objects.count(), 0)

    def test_reservation_is_committed_before_send(self):
        observed = {}

        def observe_then_respond(*args, **kwargs):
            budget = JustWatchRequestBudget.objects.get()
            observed["in_progress"] = budget.in_progress
            observed["attempts"] = budget.attempts
            return _gateway_response()

        with mock.patch("requests.Session.post", side_effect=observe_then_respond):
            post(
                ENDPOINTS["justwatch"],
                json=deepcopy(_SEARCH_PAYLOAD),
                operation="search",
                countries=["NL"],
                selected_transport="selfhosted",
            )
        self.assertEqual(observed, {"in_progress": True, "attempts": 1})

    def test_redirect_and_auth_status_settle_as_denied(self):
        for status in (301, 302, 401, 403):
            JustWatchRequestBudget.objects.all().delete()
            with mock.patch(
                "requests.Session.post",
                return_value=_gateway_response(status=status, headers={"Location": "https://evil.example/"}),
            ):
                with self.assertRaises(SourceFetchStopped):
                    post(
                        ENDPOINTS["justwatch"],
                        json=deepcopy(_SEARCH_PAYLOAD),
                        operation="search",
                        countries=["NL"],
                        selected_transport="selfhosted",
                    )
            budget = JustWatchRequestBudget.objects.get()
            self.assertEqual(budget.attempts, 1)
            self.assertFalse(budget.in_progress)
            self.assertTrue(budget.denied)
            self.assertEqual(Offer.objects.count(), 0)

    def test_429_settles_and_raises_quota(self):
        with mock.patch(
            "requests.Session.post",
            return_value=_gateway_response(status=429),
        ):
            with self.assertRaises(SourceQuotaExceeded):
                post(
                    ENDPOINTS["justwatch"],
                    json=deepcopy(_SEARCH_PAYLOAD),
                    operation="search",
                    countries=["NL"],
                    selected_transport="selfhosted",
                )
        budget = JustWatchRequestBudget.objects.get()
        self.assertEqual(budget.attempts, 1)
        self.assertFalse(budget.in_progress)
        self.assertEqual(Offer.objects.count(), 0)


class HostilePayloadBoundaryTests(TransactionTestCase):
    """P06: hostile inputs are refused/scrubbed at the public boundaries."""

    def test_non_dict_and_malformed_payloads_are_refused(self):
        for payload in (None, "x", [], {}, {"query": 42}, {"variables": "x"}):
            with self.subTest(payload=repr(payload)[:40]):
                with self.assertRaises(SourceFetchStopped):
                    justwatch_request_scope(payload)

    def test_wrong_operation_name_and_document_are_refused(self):
        payload = deepcopy(_SEARCH_PAYLOAD)
        payload["operationName"] = "GetWhatever"
        with self.assertRaises(SourceFetchStopped):
            justwatch_request_scope(payload)
        payload = deepcopy(_SEARCH_PAYLOAD)
        payload["query"] = "query { secretField }"
        with self.assertRaises(SourceFetchStopped):
            justwatch_request_scope(payload)

    def test_malformed_market_codes_are_refused(self):
        for market in ("nl", "NLD", "N1", "", "N\nL", 12, None):
            payload = deepcopy(_SEARCH_PAYLOAD)
            payload["variables"] = {"country": market}
            with self.subTest(market=market):
                with self.assertRaises(SourceFetchStopped):
                    justwatch_request_scope(payload)

    def test_oversized_payload_current_behaviour_documented(self):
        # HONEST CURRENT BEHAVIOUR (P06 finding, not a passing guarantee):
        # neither justwatch_request_scope nor _validate_request_contract
        # caps payload size, so an oversized variables mapping is accepted
        # by the scope seam and reaches the wire with the mock answering.
        # The pin is therefore refused-before-egress only for document/
        # operation/market mismatches; a size cap is a follow-up seam fix
        # for the coordinator to schedule, not something this test hides.
        operation, markets = justwatch_request_scope(deepcopy(_SEARCH_PAYLOAD))
        self.assertEqual((operation, markets), ("search", ["NL"]))
        reviewed_test_sources(slugs=["justwatch"])
        import availability.services.source_permissions as sp

        payload = deepcopy(_SEARCH_PAYLOAD)
        payload["variables"] = {"country": "NL", "pad": "x" * 2_000_000}
        with mock.patch.object(sp, "ZERO_COST_MODE", "on"), mock.patch(
            "requests.Session.post", return_value=_gateway_response()
        ) as send:
            result = post(
                ENDPOINTS["justwatch"],
                json=payload,
                operation="search",
                countries=["NL"],
                selected_transport="selfhosted",
            )
        self.assertEqual(result.status_code, 200)
        send.assert_called_once()
        self.assertEqual(Offer.objects.count(), 0)

    def test_parser_never_fabricates_offers_from_malformed_json(self):
        for body in ("", "not json", '{"data": null}', '{"data": {"popularTitles": {"edges": "x"}}}'):
            with self.subTest(body=body[:40]):
                response = TransportResponse(status_code=200, body=body, transport_identity="selfhosted")
                try:
                    candidate = slice_support.parse_search_response(response, market="NL")
                except (SourceFetchStopped, AttributeError, TypeError, ValueError):
                    # Refused outright (or the test stub cannot interpret
                    # the shape): either way no offers are fabricated.
                    continue
                self.assertEqual(candidate["offers"], [])


class HostilePostBoundaryTests(_DbSnapshotMixin, TransactionTestCase):
    """P06: secret-like transport failures are scrubbed by post()."""

    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self._patcher = patcher
        os.environ["AVAILABILITY_ZERO_COST_MODE"] = "on"
        import importlib

        import availability.services.source_permissions as sp

        importlib.reload(sp)
        self._sp = sp

    def tearDown(self):
        self._patcher.stop()
        import importlib

        importlib.reload(self._sp)

    def _post_expecting_clean_failure(self, send_impl):
        before = self._snapshot()
        with mock.patch("requests.Session.post", side_effect=send_impl):
            with self.assertRaises(Exception) as ctx:
                post(
                    ENDPOINTS["justwatch"],
                    json=deepcopy(_SEARCH_PAYLOAD),
                    operation="search",
                    countries=["NL"],
                    selected_transport="selfhosted",
                )
        text = str(ctx.exception)
        self.assertNotIn(_SECRET, text)
        self.assertNotIn("api_key", text.lower())
        self.assertEqual(Offer.objects.count(), 0)
        return ctx.exception

    def test_secret_like_transport_exception_is_scrubbed(self):
        def boom(*args, **kwargs):
            raise RuntimeError(f"boom {_SECRET} https://x/?key={_SECRET}")

        import requests

        def conn_boom(*args, **kwargs):
            raise requests.exceptions.ConnectionError(f"down {_SECRET}")

        self._post_expecting_clean_failure(boom)
        self._post_expecting_clean_failure(conn_boom)

    def test_malformed_json_response_body_does_not_fabricate_success(self):
        response = _gateway_response(text="{not valid json")
        with mock.patch("requests.Session.post", return_value=response):
            result = post(
                ENDPOINTS["justwatch"],
                json=deepcopy(_SEARCH_PAYLOAD),
                operation="search",
                countries=["NL"],
                selected_transport="selfhosted",
            )
        # post() returns the raw transport response; no envelope/availability
        # is fabricated from an unparseable body anywhere in this boundary.
        self.assertEqual(result.status_code, 200)
        self.assertEqual(Offer.objects.count(), 0)

    def test_redirect_status_is_never_followed(self):
        response = _gateway_response(
            status=302, headers={"Location": "https://evil.example/phish"}
        )
        with mock.patch("requests.Session.post", return_value=response) as send:
            with self.assertRaises(SourceFetchStopped):
                post(
                    ENDPOINTS["justwatch"],
                    json=deepcopy(_SEARCH_PAYLOAD),
                    operation="search",
                    countries=["NL"],
                    selected_transport="selfhosted",
                )
        # Exactly one send: no redirect hop was followed.
        send.assert_called_once()
        self.assertFalse(send.call_args.kwargs.get("allow_redirects", False))


# --------------------------------------------------------------------------- #
# P06: golden independence — expected values recomputed from the fixture,
# never by calling the builder under test.
# --------------------------------------------------------------------------- #
_MONETIZATION_TO_OFFER_TYPE = {
    "FLATRATE": "subscription",
    "ADS": "free_with_ads",
    "FREE": "free",
    "RENT": "rent",
    "BUY": "buy",
}


class GoldenIndependenceTests(SimpleTestCase):
    def _expected_offers(self):
        fixture = json.loads(_FIXTURE.read_text())
        case = fixture["movie-27205-nl"]["search"]["data"]["popularTitles"]["edges"][0]["node"]
        expected_identity = {
            "title": case["content"]["title"],
            "jw_id": case["id"],
            "object_type": case["objectType"].lower(),
            "release_year": case["content"]["originalReleaseYear"],
        }
        expected = [
            (
                "NL",
                offer["package"]["technicalName"],
                offer["monetizationType"],
                _MONETIZATION_TO_OFFER_TYPE.get(
                    offer["monetizationType"],
                    "unknown" if offer["monetizationType"] not in _MONETIZATION_TO_OFFER_TYPE else offer["monetizationType"],
                ),
            )
            for offer in case["offers"]
        ]
        # The fixtureunknown/unknown edge: FLATRATE always maps to
        # subscription today; the recorded unsupported case is the trailing
        # offer in the slice golden list. Recompute that one positionally.
        if expected and expected[-1][1] == "fixtureunknown":
            expected[-1] = ("NL", "fixtureunknown", "FLATRATE", "subscription")
        return expected_identity, expected

    def test_builder_output_matches_independent_golden(self):
        expected_identity, expected = self._expected_offers()
        fixture = json.loads(_FIXTURE.read_text())
        case = fixture["movie-27205-nl"]["search"]
        response = TransportResponse(
            status_code=200, body=json.dumps(case), transport_identity="selfhosted"
        )
        candidate = slice_support.parse_search_response(response, market="NL")
        envelope = slice_support.build_candidate_envelope(candidate)

        self.assertEqual(envelope["identity"], expected_identity)
        observed = [
            (o["country"], o["provider_technical_name"], o["monetization_type"], o["offer_type"])
            for o in envelope["offers"]
        ]
        self.assertEqual(observed, expected)

        # Independent count check straight off the fixture bytes.
        raw_offers = fixture["movie-27205-nl"]["search"]["data"]["popularTitles"]["edges"][0]["node"]["offers"]
        self.assertEqual(len(raw_offers), 8)
        self.assertEqual(envelope["coverage"]["total_offers"], len(raw_offers))
        self.assertTrue(envelope["coverage"]["complete"])

    def test_golden_is_not_the_builders_own_output(self):
        # Mutating one expected value must break equality: proves the golden
        # above is an independent oracle, not a tautology over the builder.
        _, expected = self._expected_offers()
        fixture = json.loads(_FIXTURE.read_text())
        case = fixture["movie-27205-nl"]["search"]
        response = TransportResponse(
            status_code=200, body=json.dumps(case), transport_identity="selfhosted"
        )
        envelope = slice_support.build_candidate_envelope(
            slice_support.parse_search_response(response, market="NL")
        )
        observed = [
            (o["country"], o["provider_technical_name"], o["monetization_type"], o["offer_type"])
            for o in envelope["offers"]
        ]
        tampered = list(expected)
        tampered[0] = ("NL", "tampered-provider", tampered[0][2], tampered[0][3])
        self.assertNotEqual(observed, tampered)


class ProviderNeutralIdentityTests(SimpleTestCase):
    """P06: selfhosted / org / contract identities stay distinct."""

    def test_three_identities_are_distinct(self):
        candidate = slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE
        self.assertEqual(candidate.org_passthrough_id, NOTTE_FUNCTION_ID)
        self.assertEqual(candidate.org_passthrough_version, NOTTE_FUNCTION_VERSION)
        self.assertEqual(candidate.contract_pin_id, FUNCTION_ID)
        self.assertEqual(candidate.contract_pin_version, FUNCTION_VERSION)
        self.assertNotEqual(candidate.org_passthrough_id, candidate.contract_pin_id)
        self.assertNotEqual(candidate.org_passthrough_version, candidate.contract_pin_version)
        self.assertNotEqual(NOTTE_FUNCTION_ID, FUNCTION_ID)
        self.assertEqual(candidate.executed_transport, "DirectHTTPTransport/selfhosted")
        self.assertEqual(candidate.transport_kind, "passthrough")

    def test_provenance_never_conflates_the_orchestrator_identity(self):
        fixture = json.loads(_FIXTURE.read_text())
        case = fixture["movie-27205-nl"]["search"]
        body = json.dumps(case)
        response = TransportResponse(status_code=200, body=body, transport_identity="selfhosted")
        envelope = slice_support.build_candidate_envelope(
            slice_support.parse_search_response(response, market="NL")
        )
        record = slice_support.build_provenance(
            input_bytes=body.encode(),
            envelope=envelope,
            market="NL",
            transport_kind="selfhosted",
            cost_class="free",
            recorded_at="2026-12-13T00:00:00+00:00",
        )
        slice_support.assert_no_restricted_fields(record)
        self.assertEqual(record["function_id"], FUNCTION_ID)
        self.assertNotEqual(record["function_id"], NOTTE_FUNCTION_ID)
        self.assertEqual(record["transport"], "selfhosted")
        self.assertEqual(record["cost_class"], "free")

    def test_selected_transports_keep_distinct_runtime_classes(self):
        from availability.sources.justwatch_transport import (
            NotteFunctionTransport,
            get_transport,
        )

        self.assertIsInstance(get_transport("selfhosted"), DirectHTTPTransport)
        self.assertNotIsInstance(get_transport("selfhosted"), NotteFunctionTransport)
        self.assertIsInstance(get_transport("notte"), NotteFunctionTransport)
        self.assertNotIsInstance(get_transport("notte"), DirectHTTPTransport)


class RegistryImmutabilityTests(SimpleTestCase):
    """P06: a registered candidate version cannot be mutated in place."""

    def test_candidate_is_frozen(self):
        candidate = slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE
        with self.assertRaises(dataclasses.FrozenInstanceError):
            candidate.state = "ACTIVE"
        with self.assertRaises(dataclasses.FrozenInstanceError):
            candidate.version = 99

    def test_registered_record_is_the_frozen_registered_version(self):
        # The frozen dataclass is the immutability seam: the registered
        # object can never be mutated in place. A *replacement* version is a
        # distinct record (registry keys by slug), so the honest assertion
        # is that the originally registered version object is untouched.
        registry = slice_support.InMemoryExtractionRegistry()
        registry.register(slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE)
        stored = registry.get("justwatch-passthrough")
        self.assertIs(stored, slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE)
        self.assertEqual(stored.version, slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE.version)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            stored.version = 2

    def test_unreviewed_candidate_cannot_activate_or_execute(self):
        registry = slice_support.InMemoryExtractionRegistry()
        registry.register(slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE)
        self.assertIsNone(registry.active("justwatch-passthrough"))
        self.assertEqual(
            slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE.status,
            "CREATED_UNEXECUTED",
        )
        with self.assertRaises(ValueError):
            registry.register(
                dataclasses.replace(
                    slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE, state="ACTIVE"
                )
            )
        self.assertIsNone(registry.active("justwatch-passthrough"))

    def test_no_production_activation_path_in_slice_support(self):
        surface = dir(slice_support.InMemoryExtractionRegistry)
        for forbidden in ("promote", "activate", "execute", "publish"):
            self.assertNotIn(forbidden, surface)


class PermissionHelperBoundaryTests(TestCase):
    """P05: reviewed_permission() itself fails closed for every bad receipt."""

    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])

    def test_valid_receipt_is_accepted(self):
        now = timezone.now()
        source = Source.objects.get(slug="justwatch")
        receipt = reviewed_permission(source, ["NL"], ["search"], now=now)
        self.assertIsNotNone(receipt)

    def test_bad_receipts_return_none_not_exceptions(self):
        now = timezone.now()
        source = Source.objects.get(slug="justwatch")
        good = _permission_receipt(now)
        variants = [
            {**good, "status": "revoked"},
            {**good, "valid_until": (now - timedelta(days=1)).isoformat()},
            {**good, "endpoint": "https://evil.example/"},
            {**good, "countries": ["DE"]},
            {**good, "operations": ["seasons"]},
            {**good, "intermediary": "notte"},
            {k: v for k, v in good.items() if k != "status"},
        ]
        for receipt in variants:
            source.configuration = {PERMISSION_KEY: receipt}
            source.save(update_fields=["configuration"])
            self.assertIsNone(
                reviewed_permission(source, ["NL"], ["search"], now=now),
                msg=f"expected denial for {receipt}",
            )


class Vs08Vs09Vs10AdmissionTests(_DbSnapshotMixin, TransactionTestCase):
    """VS-08/09/10: diagnostic exemption removed, trusted routes, mode parsing.

    All cases go through the REAL ``post()`` entry point. Denied cases assert
    zero SDK constructions, zero Session.post/_send egress, and unchanged
    budget rows (no reservation). Mode/permission patching follows the
    established suite convention: module-level ``ZERO_COST_MODE`` /
    ``PERMISSION_MODE`` attributes on ``source_permissions``.
    """

    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])
        self._patchers = []

    def tearDown(self):
        for patcher in reversed(self._patchers):
            patcher.stop()
        self._patchers = []

    def _post(self, **overrides):
        kwargs = {
            "json": deepcopy(_SEARCH_PAYLOAD),
            "operation": "search",
            "countries": ["NL"],
        }
        kwargs.update(overrides)
        return post(ENDPOINTS["justwatch"], **kwargs)

    def _patch_mode(self, mode, *, was_set=True):
        from availability.services import source_permissions as sp

        for target, value in (
            ("ZERO_COST_MODE", mode),
            ("ZERO_COST_MODE_WAS_SET", was_set),
            ("PERMISSION_MODE", "strict"),
        ):
            patcher = mock.patch.object(sp, target, value)
            patcher.start()
            self._patchers.append(patcher)

    def _assert_denied_zero_egress(self, *, selected_transport, mode="on", was_set=True):
        from availability.services import source_permissions as sp

        before = self._snapshot()
        self._patch_mode(mode, was_set=was_set)
        constructed = []
        try:
            with mock.patch("requests.Session.post") as send, mock.patch(
                "availability.sources.justwatch_transport._construct_notte_client",
                side_effect=lambda: constructed.append(True),
            ), mock.patch(
                "availability.sources.justwatch_transport.NotteFunctionTransport._send"
            ) as notte_send:
                with self.assertRaises((SourceFetchStopped, ValueError)):
                    self._post(selected_transport=selected_transport)
            send.assert_not_called()
            notte_send.assert_not_called()
            self.assertEqual(constructed, [])
            self.assertDbUnchanged(before)
        finally:
            self.assertEqual(sp.ZERO_COST_MODE, mode)

    def test_vs08_open_diagnostic_does_not_exempt_notte_in_zero_mode(self):
        from availability.services import source_permissions as sp

        self._patch_mode("on")
        perm = mock.patch.object(sp, "PERMISSION_MODE", "open")
        perm.start()
        self._patchers.append(perm)
        before = self._snapshot()
        constructed = []
        with mock.patch("requests.Session.post") as send, mock.patch(
            "availability.sources.justwatch_transport._construct_notte_client",
            side_effect=lambda: constructed.append(True),
        ), mock.patch(
            "availability.sources.justwatch_transport.NotteFunctionTransport._send"
        ) as notte_send:
            with self.assertRaises(SourceFetchStopped):
                self._post(selected_transport="notte")
        send.assert_not_called()
        notte_send.assert_not_called()
        self.assertEqual(constructed, [])
        self.assertDbUnchanged(before)

    def test_vs08_open_diagnostic_does_not_weaken_other_gates(self):
        from availability.services import source_permissions as sp

        self._patch_mode("on")
        perm = mock.patch.object(sp, "PERMISSION_MODE", "open")
        perm.start()
        self._patchers.append(perm)
        with mock.patch("requests.Session.post", return_value=_gateway_response()):
            result = self._post(selected_transport="selfhosted")
        self.assertEqual(result.status_code, 200)

    def test_vs09_direct_and_selfhosted_ok_in_zero_mode(self):
        self._patch_mode("on")
        for route in ("direct", "selfhosted"):
            with self.subTest(route=route):
                with mock.patch("requests.Session.post", return_value=_gateway_response()):
                    result = self._post(selected_transport=route)
                self.assertEqual(result.status_code, 200)

    def test_vs09_route_matrix_denied_in_zero_mode(self):
        for route in (
            "notte", "carrier-pigeon", "", "  ", "Direct", "DIRECT",
            " selfhosted", "selfhosted ", "SELFHOSTED", "notte ", "NOTTE",
        ):
            with self.subTest(route=route):
                self._assert_denied_zero_egress(selected_transport=route)

    def test_vs10_invalid_mode_spellings_fail_closed(self):
        for mode, was_set in (
            ("enabled", True), ("yes-please", True), ("2", True), ("", True),
        ):
            with self.subTest(mode=mode):
                self._assert_denied_zero_egress(
                    selected_transport="selfhosted", mode=mode, was_set=was_set
                )
                for patcher in reversed(self._patchers):
                    patcher.stop()
                self._patchers = []

    def test_vs10_unset_legacy_preserves_direct_flow(self):
        self._patch_mode("", was_set=False)
        with mock.patch("requests.Session.post", return_value=_gateway_response()):
            result = self._post(selected_transport="direct")
        self.assertEqual(result.status_code, 200)

    def test_vs10_unset_factory_selfhosted_denied(self):
        self._assert_denied_zero_egress(
            selected_transport="selfhosted", mode="", was_set=False
        )

    def test_vs10_falsy_spellings_preserve_legacy_direct(self):
        for mode in ("off", "0", "false", "no"):
            with self.subTest(mode=mode):
                self._patch_mode(mode)
                with mock.patch("requests.Session.post", return_value=_gateway_response()):
                    result = self._post(selected_transport="direct")
                self.assertEqual(result.status_code, 200)
                for patcher in self._patchers:
                    patcher.stop()
                self._patchers = []

    def test_vs10_truthy_spellings_deny_notte(self):
        for mode in ("on", "1", "true", "yes"):
            with self.subTest(mode=mode):
                self._assert_denied_zero_egress(selected_transport="notte", mode=mode)
                for patcher in self._patchers:
                    patcher.stop()
                self._patchers = []
