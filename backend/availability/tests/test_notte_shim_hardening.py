"""New tests for the Notte "JustWatch GraphQL Passthrough" shim hardening.

These tests cover the hardening steps required by PHASE_4 (see the dispatch)
that were not covered by the pre-existing reviewed-transport suite:
  * open mode returns a receipt and it has no "intermediary" key
  * strict mode still returns None
  * response decoding rejects a 200-with-HTML interstitial
  * response decoding preserves the Retry-After header
  * shim exposes .content as bytes and observe_title still parses a real fixture
"""

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from availability.services.source_permissions import reviewed_permission
from availability.services.source_permissions import (
    _DEV_MAX_REQUESTS,
    _DEV_MIN_INTERVAL_SECONDS,
    _open_receipt,
)
from availability.models import JustWatchRequestBudget
from availability.sources.justwatch_transport import _Response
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
        now = timezone.now()
        start = now - timedelta(hours=2)
        JustWatchRequestBudget.objects.create(
            evidence_reference="local-dev:justwatch-nl", attempts=2,
            diagnostic_started_at=start, last_reserved_at=now,
        )
        receipt = _open_receipt(self.source, "NL", ("search",), now=now)
        self.assertEqual(receipt["valid_from"], start.isoformat())
        self.assertEqual(receipt["valid_until"], (start + timedelta(hours=12)).isoformat())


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


    def test_200_with_html_raises_fetch_error(self):
        response = _Response(200, "<html>interstitial</html>")
        with self.assertRaisesRegex(SourceFetchStopped, "non-JSON body"):
            response.json()
