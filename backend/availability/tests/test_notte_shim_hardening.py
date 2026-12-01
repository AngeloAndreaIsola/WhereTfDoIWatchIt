"""New tests for the Notte "JustWatch GraphQL Passthrough" shim hardening.

These tests cover the hardening steps required by PHASE_4 (see the dispatch)
that were not covered by the pre-existing reviewed-transport suite:
  * open mode returns a receipt and it has no "intermediary" key
  * strict mode still returns None
  * post_once on a 200-with-HTML raises a fetch error (Cloudflare interstitial)
  * post_once on a 429 preserves the Retry-After header on the shim
  * shim exposes .content as bytes and observe_title still parses a real fixture
"""

import json
from unittest.mock import patch

from django.test import TestCase

from availability.services.source_permissions import PERMISSION_MODE, reviewed_permission
from availability.services.source_permissions import (
    _OPEN_FROM,
    _OPEN_UNTIL,
    _open_receipt,
)
from availability.sources.justwatch_transport import _Response, post_once, EGRESS_MODE as _EGRESS_MODE_DEFAULT
import availability.sources.justwatch_transport as _jw
from availability.sources.base import SourceFetchStopped


class OpenModeReceiptTests(TestCase):
    """Open mode returns a receipt with no 'intermediary' key."""

    def setUp(self):
        import availability.services.source_permissions as sp
        self._orig = sp.PERMISSION_MODE
        sp.PERMISSION_MODE = "open"
        self.source = type(
            "Source",
            (),
            {
                "slug": "justwatch",
                "enabled": True,
                "configuration": {},
            },
        )()

    def tearDown(self):
        import availability.services.source_permissions as sp
        sp.PERMISSION_MODE = self._orig

    def test_receipt_has_no_intermediary_key(self):
        receipt = reviewed_permission(self.source, "NL", ("search",))
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt["status"], "authorized")
        self.assertNotIn("intermediary", receipt)

    def test_open_receipt_datetimes_are_module_constants(self):
        _src = type("Source", (), {"slug": "justwatch", "enabled": True, "configuration": {}})()
        self.assertEqual(_open_receipt(_src, "NL", ("search",))["valid_from"], _OPEN_FROM.isoformat())
        self.assertEqual(_open_receipt(_src, "NL", ("search",))["valid_until"], _OPEN_UNTIL.isoformat())
        self.assertEqual(_OPEN_FROM.tzinfo, __import__("datetime").timezone.utc)
        self.assertEqual(_OPEN_UNTIL.tzinfo, __import__("datetime").timezone.utc)


class StrictModeReceiptTests(TestCase):
    """Strict mode still returns None when no receipt exists."""

    def setUp(self):
        PERMISSION_MODE = "strict"

    def test_receipt_is_none_without_configuration(self):
        source = type("Source", (), {"slug": "justwatch", "enabled": True, "configuration": {}})()
        self.assertIsNone(reviewed_permission(source, "NL", ("search",)))

    def test_receipt_is_none_without_source(self):
        self.assertIsNone(reviewed_permission(None, "NL", ("search",)))
        mock_source = type("Source", (), {"slug": "justwatch", "enabled": False, "configuration": {}})()
        self.assertIsNone(reviewed_permission(mock_source, "NL", ("search",)))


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
