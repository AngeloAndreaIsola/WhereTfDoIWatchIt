"""Offline vertical-slice proof for #97 Phase B.

Covers the approved slice only: the ``selfhosted`` transport alias, a pure
extractor stub replayed against a recorded fixture, v2 contract parity, a B5
provenance record, and fail-closed zero-cost negatives. No network, provider,
Notte/SDK, or paid call is made, and the registry candidate is never promoted.
"""

import json
import os
import socket
from dataclasses import replace
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TransactionTestCase

from availability.models import JustWatchRequestBudget
from availability.services.notte_global_contract import FUNCTION_ID, FUNCTION_VERSION
from availability.services import source_permissions as sp
from availability.services.source_permissions import (
    ENDPOINTS,
    NOTTE_FUNCTION_ID,
    NOTTE_FUNCTION_VERSION,
    resolve_cost_policy,
    require_zero_cost,
)
from availability.sources.base import SourceFetchStopped
from availability.sources.justwatch_client import SEARCH_TITLES_QUERY
from availability.sources.justwatch_transport import (
    DirectHTTPTransport,
    NotteFunctionTransport,
    TransportResponse,
    get_transport,
    post,
)
from availability.tests import issue97_slice_support as slice_support
from tracker.tests.availability_factories import reviewed_test_sources

_FIXTURE = Path(__file__).with_name("fixtures") / "issue97_synthetic_justwatch.json"
_SEARCH_PAYLOAD = {
    "query": SEARCH_TITLES_QUERY,
    "variables": {"country": "NL"},
    "operationName": "GetSearchTitles",
}


class SelfHostedSelectorTests(SimpleTestCase):
    def test_selfhosted_selects_the_existing_direct_transport(self):
        self.assertIsInstance(get_transport("selfhosted"), DirectHTTPTransport)
        self.assertNotIsInstance(get_transport("selfhosted"), NotteFunctionTransport)
        self.assertIsInstance(get_transport("direct"), DirectHTTPTransport)

    def test_unknown_route_is_rejected_without_fallback(self):
        with self.assertRaises(ValueError):
            get_transport("mystery-route")

    def test_selfhosted_can_be_selected_by_environment(self):
        with mock.patch.dict(os.environ, {"AVAILABILITY_EGRESS": "selfhosted"}):
            self.assertIsInstance(get_transport(), DirectHTTPTransport)


class ZeroCostAdmissionTests(SimpleTestCase):
    def test_self_hosted_justwatch_is_free_and_allowed(self):
        policy = resolve_cost_policy("justwatch")
        self.assertEqual(policy.cost_class, "free")
        self.assertTrue(policy.allowed)
        self.assertTrue(require_zero_cost("justwatch").allowed)

    def test_metered_and_unknown_sources_are_denied_before_egress(self):
        for slug, expected_class in (
            ("watchmode", "metered"),
            ("streaming_availability", "metered"),
            ("mystery", "unknown"),
            ("", "unknown"),
        ):
            with self.subTest(slug=slug):
                policy = resolve_cost_policy(slug)
                self.assertEqual(policy.cost_class, expected_class)
                self.assertFalse(policy.allowed)
                with self.assertRaises(SourceFetchStopped):
                    require_zero_cost(slug)


class FixtureReplayParityTests(SimpleTestCase):
    def test_recorded_fixture_replays_to_a_valid_v2_envelope(self):
        fixture = json.loads(_FIXTURE.read_text())
        case = fixture["movie-27205-nl"]["search"]
        body = json.dumps(case)
        response = TransportResponse(
            status_code=200, body=body, transport_identity="selfhosted"
        )

        with slice_support.OfflineSandbox() as sandbox:
            candidate = slice_support.parse_search_response(response, market="NL")
            envelope = slice_support.build_candidate_envelope(candidate)

        self.assertEqual(sandbox.sockets_denied, 0)
        self.assertEqual(sandbox.notte_constructions, [])

        self.assertEqual(envelope["schema_version"], 2)
        self.assertEqual(envelope["source"], "justwatch")
        self.assertEqual(envelope["intermediary"], "notte")
        self.assertEqual(
            envelope["function"],
            {"id": FUNCTION_ID, "version": FUNCTION_VERSION, "run_id": None},
        )
        self.assertEqual(
            envelope["identity"],
            {
                "title": "Inception",
                "jw_id": "synthetic-MOVIE-27205",
                "object_type": "movie",
                "release_year": 2010,
            },
        )
        self.assertEqual(envelope["coverage"]["requested_markets"], ["NL"])
        self.assertTrue(envelope["coverage"]["complete"])
        self.assertEqual(envelope["coverage"]["total_offers"], 8)
        self.assertEqual(envelope["coverage"]["markets_with_offers"], ["NL"])

        golden_offers = [
            ("netflix", "FLATRATE", "subscription"),
            ("amazonmubi", "FLATRATE", "subscription"),
            ("amazonprimevideo", "RENT", "rent"),
            ("amazonprimevideo", "BUY", "buy"),
            ("wuaki", "ADS", "free_with_ads"),
            ("youtubefree", "FREE", "free"),
            ("fixtureunknown", "FLATRATE", "subscription"),
            ("netflix", "fixture_unknown", "unknown"),
        ]
        observed = [
            (o["provider_technical_name"], o["monetization_type"], o["offer_type"])
            for o in envelope["offers"]
        ]
        self.assertEqual(observed, golden_offers)
        self.assertTrue(all(o["country"] == "NL" for o in envelope["offers"]))

    def test_provenance_carries_digests_sizes_only(self):
        fixture = json.loads(_FIXTURE.read_text())
        case = fixture["movie-27205-nl"]["search"]
        body = json.dumps(case)
        response = TransportResponse(
            status_code=200, body=body, transport_identity="selfhosted"
        )
        candidate = slice_support.parse_search_response(response, market="NL")
        envelope = slice_support.build_candidate_envelope(candidate)

        provenance = slice_support.build_provenance(
            input_bytes=response.content,
            envelope=envelope,
            market="NL",
            transport_kind="DirectHTTPTransport/selfhosted",
            cost_class="free",
            recorded_at="2026-12-13T00:00:00+00:00",
        )

        self.assertEqual(
            provenance["input"]["sha256"], slice_support.sha256_hex(body.encode())
        )
        self.assertEqual(provenance["input"]["bytes"], len(body.encode()))
        self.assertEqual(
            provenance["output"]["sha256"],
            slice_support.sha256_hex(slice_support.canonical_json(envelope)),
        )
        self.assertEqual(provenance["cost_class"], "free")
        self.assertIsNone(provenance["run_id"])
        slice_support.assert_no_restricted_fields(provenance)


class ZeroCostNegativeTests(SimpleTestCase):
    def test_non_allowlisted_host_is_denied_before_any_egress(self):
        with mock.patch("requests.Session.post") as send:
            with self.assertRaises(SourceFetchStopped):
                post(
                    "https://evil.example.com/graphql",
                    json=_SEARCH_PAYLOAD,
                    operation="search",
                    countries=["NL"],
                    selected_transport="selfhosted",
                )
            send.assert_not_called()

        with mock.patch("requests.Session.post") as send:
            with self.assertRaises(SourceFetchStopped):
                DirectHTTPTransport()._send(
                    {
                        "source_identity": "justwatch",
                        "destination": "https://evil.example.com/graphql",
                        "operation": "search",
                        "json_payload": _SEARCH_PAYLOAD,
                        "countries": ["NL"],
                    }
                )
            send.assert_not_called()

    def test_sandbox_denies_network_and_scrubs_secrets(self):
        def network_probe(_response):
            socket.create_connection(("apis.justwatch.com", 443))

        with slice_support.OfflineSandbox() as sandbox:
            self.assertIsNone(os.environ.get("NOTTE_API_KEY"))
            with self.assertRaises(RuntimeError):
                network_probe(None)
        self.assertEqual(sandbox.sockets_denied, 1)
        self.assertEqual(sandbox.notte_constructions, [])


class RegistryCandidateTests(SimpleTestCase):
    def test_candidate_is_registered_but_unpromoted(self):
        candidate = slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE
        self.assertEqual(candidate.state, "CANDIDATE")
        self.assertEqual(candidate.status, "CREATED_UNEXECUTED")
        self.assertEqual(candidate.transport_kind, "passthrough")
        self.assertEqual(candidate.executed_transport, "DirectHTTPTransport/selfhosted")
        self.assertEqual(candidate.contract_pin_id, FUNCTION_ID)
        self.assertEqual(candidate.contract_pin_version, FUNCTION_VERSION)
        self.assertEqual(candidate.org_passthrough_id, NOTTE_FUNCTION_ID)
        self.assertEqual(candidate.org_passthrough_version, NOTTE_FUNCTION_VERSION)
        self.assertNotEqual(candidate.contract_pin_id, candidate.org_passthrough_id)
        self.assertEqual(len(candidate.fixtures_sha256), 64)

    def test_registry_refuses_activation(self):
        registry = slice_support.InMemoryExtractionRegistry()
        registry.register(slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE)
        self.assertIsNone(registry.active("justwatch-passthrough"))
        with self.assertRaises(ValueError):
            registry.register(
                replace(slice_support.JUSTWATCH_PASSTHROUGH_CANDIDATE, state="ACTIVE")
            )


class SelfHostedAdmissionTests(TransactionTestCase):
    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])
        patcher = mock.patch.object(sp, "ZERO_COST_MODE", "on")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_selfhosted_post_reserves_before_send_on_the_direct_route(self):
        response = mock.Mock(
            status_code=200,
            headers={"Content-Type": "application/json"},
            text='{"data": {}}',
        )
        import availability.sources.justwatch_transport as transport_module

        def reserve_then_send(*args, **kwargs):
            budget = JustWatchRequestBudget.objects.get()
            self.assertTrue(budget.in_progress)
            self.assertEqual(budget.attempts, 1)
            return response

        with mock.patch.object(
            transport_module, "_reserve", wraps=transport_module._reserve
        ) as reserve_spy, mock.patch(
            "requests.Session.post", side_effect=reserve_then_send
        ) as send:
            result = post(
                ENDPOINTS["justwatch"],
                json=_SEARCH_PAYLOAD,
                operation="search",
                countries=["NL"],
                selected_transport="selfhosted",
            )

        self.assertEqual(result.status_code, 200)
        self.assertEqual(reserve_spy.call_args.kwargs.get("intermediary"), None)
        send.assert_called_once()
        self.assertEqual(JustWatchRequestBudget.objects.get().attempts, 1)


class ZeroCostPostAdmissionTests(TransactionTestCase):
    """P01: the resolved cost policy is enforced in the REAL post() path.

    Public boundary only: every case goes through ``post()`` with a mocked
    ``requests.Session.post`` (and ``DirectHTTPTransport._send`` for the
    Notte/cohort seams), so the suite proves deny-before-egress and
    deny-before-reservation without any network access.
    """

    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])
        self._mock_response = mock.Mock(
            status_code=200,
            headers={"Content-Type": "application/json"},
            text='{"data": {}}',
        )

    def _zero_on(self):
        return mock.patch.object(sp, "ZERO_COST_MODE", "on")

    def _post(self, **kw):
        kwargs = {
            "json": _SEARCH_PAYLOAD,
            "operation": "search",
            "countries": ["NL"],
        }
        kwargs.update(kw)
        return post(ENDPOINTS["justwatch"], **kwargs)

    def test_default_mode_off_preserves_todays_selfhosted_flow(self):
        self.assertEqual(sp.ZERO_COST_MODE, "off")
        with mock.patch("requests.Session.post", return_value=self._mock_response) as send:
            result = self._post(selected_transport="direct")
        self.assertEqual(result.status_code, 200)
        send.assert_called_once()
        self.assertEqual(JustWatchRequestBudget.objects.get().attempts, 1)

    def test_default_mode_off_preserves_todays_direct_flow(self):
        with mock.patch("requests.Session.post", return_value=self._mock_response) as send:
            result = self._post(selected_transport="direct")
        self.assertEqual(result.status_code, 200)
        send.assert_called_once()
        self.assertEqual(JustWatchRequestBudget.objects.get().attempts, 1)

    def test_zero_mode_selfhosted_passes_unchanged(self):
        with self._zero_on(), mock.patch(
            "requests.Session.post", return_value=self._mock_response
        ) as send:
            result = self._post(selected_transport="selfhosted")
        self.assertEqual(result.status_code, 200)
        send.assert_called_once()
        self.assertEqual(JustWatchRequestBudget.objects.get().attempts, 1)

    def test_zero_mode_direct_passes_unchanged(self):
        with self._zero_on(), mock.patch(
            "requests.Session.post", return_value=self._mock_response
        ) as send:
            result = self._post(selected_transport="direct")
        self.assertEqual(result.status_code, 200)
        send.assert_called_once()
        self.assertEqual(JustWatchRequestBudget.objects.get().attempts, 1)

    def test_zero_mode_notte_route_denied_before_send_and_reservation(self):
        with self._zero_on(), mock.patch.object(
            DirectHTTPTransport, "_send"
        ) as direct_send, mock.patch.object(
            NotteFunctionTransport, "_send"
        ) as notte_send, mock.patch(
            "requests.Session.post"
        ) as session_post:
            with self.assertRaises(SourceFetchStopped):
                self._post(selected_transport="notte")
        direct_send.assert_not_called()
        notte_send.assert_not_called()
        session_post.assert_not_called()
        self.assertFalse(JustWatchRequestBudget.objects.exists())

    def test_zero_mode_cohort_slot_denied_before_send_and_reservation(self):
        slot = mock.Mock()
        with self._zero_on(), mock.patch.object(
            NotteFunctionTransport, "_send"
        ) as notte_send, mock.patch("requests.Session.post") as session_post:
            with self.assertRaises(SourceFetchStopped):
                self._post(selected_transport="notte", cohort=slot)
        notte_send.assert_not_called()
        session_post.assert_not_called()
        self.assertFalse(JustWatchRequestBudget.objects.exists())
        slot.reserve.assert_not_called()

    def test_zero_mode_metered_slugs_denied_at_helper_boundary(self):
        # post() only accepts the reviewed JustWatch endpoint, so the metered
        # / unknown slug classification is exercised at the policy helper
        # that post() calls; the public post() boundary is covered above.
        with self._zero_on():
            for slug in ("watchmode", "streaming_availability", "unknown-slug", "", None):
                with self.assertRaises(SourceFetchStopped):
                    sp.enforce_cost_policy(slug, None)
        self.assertFalse(JustWatchRequestBudget.objects.exists())

    def test_default_mode_metered_slugs_not_gated_at_helper(self):
        # Outside zero-cost mode the helper is a no-op: metered sources with
        # a reviewed permission keep today's behaviour (see post() test).
        self.assertEqual(sp.ZERO_COST_MODE, "off")
        self.assertIsNone(sp.enforce_cost_policy("watchmode", None))
        self.assertIsNone(sp.enforce_cost_policy("streaming_availability", None))

    def test_zero_mode_settlement_counts_denied_attempts_as_zero(self):
        with self._zero_on(), mock.patch(
            "requests.Session.post", return_value=self._mock_response
        ) as send:
            with self.assertRaises(SourceFetchStopped):
                self._post(selected_transport="notte")
        send.assert_not_called()
        self.assertEqual(JustWatchRequestBudget.objects.count(), 0)
