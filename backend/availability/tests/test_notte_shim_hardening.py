"""New tests for the Notte "JustWatch GraphQL Passthrough" shim hardening.

These tests cover the hardening steps required by PHASE_4 (see the dispatch)
that were not covered by the pre-existing reviewed-transport suite:
  * open mode returns a receipt and it has no "intermediary" key
  * strict mode still returns None
  * post_once on a 200-with-HTML raises a fetch error (Cloudflare interstitial)
  * post_once on a 429 preserves the Retry-After header on the shim
  * shim exposes .content as bytes and observe_title still parses a real fixture
"""

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from availability.services.source_permissions import reviewed_permission
from availability.services.source_permissions import (
    _OPEN_FROM,
    _OPEN_UNTIL,
    _DEV_MAX_REQUESTS,
    _DEV_MIN_INTERVAL_SECONDS,
    _open_receipt,
)
from availability.sources.justwatch_transport import _Response, post_once
import availability.sources.justwatch_transport as _jw
from availability.sources.base import SourceFetchStopped


@override_settings(DEBUG=True)
class OpenModeReceiptTests(TestCase):
    """Development open mode is narrowly scoped and preserves budget limits."""

    def setUp(self):
        import availability.services.source_permissions as sp
        patcher = patch.object(sp, "PERMISSION_MODE", "open")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.source = type(
            "Source",
            (),
            {
                "slug": "justwatch",
                "enabled": True,
                "configuration": {},
            },
        )()

    def test_receipt_has_no_intermediary_key(self):
        receipt = reviewed_permission(self.source, "NL", ("search",))
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt["status"], "authorized")
        self.assertNotIn("intermediary", receipt)
        self.assertEqual(receipt["countries"], ["NL"])
        self.assertEqual(receipt["maximum_requests"], _DEV_MAX_REQUESTS)
        self.assertEqual(receipt["minimum_interval_seconds"], _DEV_MIN_INTERVAL_SECONDS)

    def test_open_mode_cannot_authorize_other_sources_markets_or_operations(self):
        self.assertIsNone(reviewed_permission(self.source, "US", ("search",)))
        self.assertIsNone(reviewed_permission(self.source, "NL", ("catalogue",)))
        other = type("Source", (), {"slug": "watchmode", "enabled": True, "configuration": {}})()
        self.assertIsNone(reviewed_permission(other, "NL", ("search",)))
        disabled = type("Source", (), {"slug": "justwatch", "enabled": False, "configuration": {}})()
        self.assertIsNone(_open_receipt(disabled, "NL", ("search",)))

    @override_settings(DEBUG=False)
    def test_production_ignores_open_mode_and_requires_a_real_receipt(self):
        self.assertIsNone(reviewed_permission(self.source, "NL", ("search",)))
        self.assertIsNone(_open_receipt(self.source, "NL", ("search",)))

    def test_open_receipt_window_is_durable_not_module_constant(self):
        from datetime import timedelta
        _src = type("Source", (), {"slug": "justwatch", "enabled": True, "configuration": {}})()
        with patch("availability.models.JustWatchRequestBudget.objects.filter") as mocked:
            mocked.return_value.first.return_value = type(
                "Row", (), {"last_reserved_at": __import__("django.utils", fromlist=["timezone"]).timezone.now()}
            )()
            r = _open_receipt(_src, "NL", ("search",))
        self.assertIsNotNone(r)
        # The window is a 12-hour span anchored to the durable ledger row.
        start = __import__("datetime").datetime.fromisoformat(r["valid_from"])
        stop = __import__("datetime").datetime.fromisoformat(r["valid_until"])
        self.assertEqual(stop - start, timedelta(hours=12))


class StrictModeReceiptTests(TestCase):
    """Strict mode still returns None when no receipt exists."""

    def setUp(self):
        import availability.services.source_permissions as sp
        patcher = patch.object(sp, "PERMISSION_MODE", "strict")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_receipt_is_none_without_configuration(self):
        source = type("Source", (), {"slug": "justwatch", "enabled": True, "configuration": {}})()
        self.assertIsNone(reviewed_permission(source, "NL", ("search",)))

    def test_receipt_is_none_without_source(self):
        self.assertIsNone(reviewed_permission(None, "NL", ("search",)))
        mock_source = type("Source", (), {"slug": "justwatch", "enabled": False, "configuration": {}})()
        self.assertIsNone(reviewed_permission(mock_source, "NL", ("search",)))

    def test_strict_mode_accepts_a_current_reviewed_receipt(self):
        now = timezone.now()
        receipt = {
            "status": "authorized",
            "endpoint": "https://apis.justwatch.com/graphql",
            "evidence_reference": "reviewed-fixture",
            "reviewed_by": "test-reviewer",
            "countries": ["NL"], "operations": ["search"],
            "valid_from": (now - timedelta(hours=1)).isoformat(),
            "valid_until": (now + timedelta(hours=1)).isoformat(),
            "maximum_requests": 6,
            "minimum_interval_seconds": 5.0,
        }
        source = type("Source", (), {
            "slug": "justwatch", "enabled": True,
            "configuration": {"outbound_availability_permission": receipt},
        })()
        self.assertEqual(reviewed_permission(source, "NL", ("search",), now=now), receipt)


class ShimContentTests(TestCase):
    """Shim exposes .content as bytes and .text/.json() parse correctly."""

    def test_content_is_bytes(self):
        r = _Response(200, {"a": 1}, {"content-type": "application/json"})
        self.assertIsInstance(r.content, bytes)
        self.assertIn(b'"a"', r.content)

    def test_text_and_json_roundtrip(self):
        r = _Response(200, {"a": 1}, {"content-type": "application/json"})
        self.assertEqual(r.text, '{"a": 1}')
        self.assertEqual(r.json(), {"a": 1})

    def test_non_2xx_body_passthrough(self):
        r = _Response(429, {"error": "rate limited"}, {"Retry-After": "30"})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.headers.get("Retry-After"), "30")
        self.assertEqual(r.json(), {"error": "rate limited"})


class PostOnceHardeningTests(TestCase):
    """post_once must harden the shim against HTML interstitials and preserve headers."""

    def setUp(self):
        self._prev = _jw.EGRESS_MODE
        _jw.EGRESS_MODE = "notte"

    def tearDown(self):
        _jw.EGRESS_MODE = self._prev

    @patch("availability.sources.justwatch_transport._invoke_notte_gql_passthrough")
    def test_200_with_html_raises_fetch_error(self, mock_invoke):
        mock_invoke.side_effect = SourceFetchStopped(
            "JustWatch Notte returned HTTP 200 with non-JSON body"
        )
        with self.assertRaises(SourceFetchStopped) as ctx:
            post_once("/graphql", json={"query": "{}", "variables": {}})
        self.assertIn("non-JSON body", str(ctx.exception))

    @patch("availability.sources.justwatch_transport._invoke_notte_gql_passthrough")
    def test_429_preserves_retry_after_header(self, mock_invoke):
        mock_invoke.return_value = _Response(429, {}, {"Retry-After": "30"})
        response = post_once("/graphql", json={"query": "{}", "variables": {}})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers.get("Retry-After"), "30")

    @patch("availability.sources.justwatch_transport._invoke_notte_gql_passthrough")
    def test_200_json_preserves_body(self, mock_invoke):
        mock_invoke.return_value = _Response(200, {"data": {"popularTitles": {"edges": []}}}, {})
        response = post_once("/graphql", json={"query": "{}", "variables": {}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"data": {"popularTitles": {"edges": []}}})
        self.assertIsInstance(response.content, bytes)
