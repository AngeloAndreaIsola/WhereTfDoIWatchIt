"""B2/B3/B5/T1 regressions for the Notte transport integration branch.

All secrets are runtime-generated random-looking strings (never SENTINEL_).
"""

from __future__ import annotations

import os
import secrets
import stat
import tempfile
import traceback
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import requests
from django.test import SimpleTestCase

from availability.sources.base import SourceFetchStopped, SourceQuotaExceeded
from availability.sources.justwatch_client import (
    JustWatchGraphQLError,
    JustWatchTransportError,
    ScrubbedTransportFailure,
    _scrub_transport_exception,
)
from availability.sources.justwatch_transport import (
    _MAX_RETRY_AFTER_SECONDS,
    _coerce_retry_after_seconds,
    _notte_api_key,
    _retry_after_headers,
    _retry_until,
)


def _rand():
    return "s3cr3t-" + secrets.token_hex(24)


def _assert_secret_absent(test, exc, secret):
    rendered = []
    rendered.append(str(exc))
    rendered.append(repr(exc))
    rendered.append(repr(exc.args))
    rendered.append(repr(getattr(exc, "__dict__", {})))
    rendered.append(repr(getattr(exc, "__notes__", [])))
    rendered.append(repr(getattr(exc, "__cause__", None)))
    rendered.append(repr(getattr(exc, "__context__", None)))
    rendered.append("".join(traceback.format_exception_only(type(exc), exc)))
    test.assertNotIn(secret, "\n".join(rendered))


class RetryAfterTests(SimpleTestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)

    def test_valid_short_delay_honored(self):
        self.assertEqual(_retry_until(120, self.now) - self.now, timedelta(seconds=600))
        self.assertEqual(_retry_until("120", self.now) - self.now, timedelta(seconds=600))

    def test_boundary_3600_honored(self):
        until = _retry_until(3600, self.now)
        self.assertGreaterEqual(until - self.now, timedelta(seconds=3600))

    def test_3601_not_shortened(self):
        until = _retry_until(3601, self.now)
        self.assertGreaterEqual(until - self.now, timedelta(seconds=3601))

    def test_7200_not_shortened(self):
        until = _retry_until("7200", self.now)
        self.assertGreaterEqual(until - self.now, timedelta(seconds=7200))

    def test_fractional_truncated_not_shortened_below(self):
        # 3600.9 truncates to 3600 (whole-second parse); still >= fallback.
        self.assertEqual(_coerce_retry_after_seconds("3600.9"), 3600)
        self.assertEqual(_coerce_retry_after_seconds(3600.9), 3600)

    def test_http_date_equivalent_honored(self):
        future = self.now + timedelta(seconds=9000)
        text = future.strftime("%a, %d %b %Y %H:%M:%S GMT")
        until = _retry_until(text, self.now)
        self.assertGreaterEqual(until, future - timedelta(seconds=1))

    def test_http_date_past_falls_back_to_minimum(self):
        past = (self.now - timedelta(seconds=100)).strftime("%a, %d %b %Y %H:%M:%S GMT")
        until = _retry_until(past, self.now)
        self.assertEqual(until - self.now, timedelta(seconds=600))

    def test_invalid_malformed_fallback(self):
        for bad in (None, "", "abc", "-5", "1e3", "NaN", "inf", True, [], {}):
            self.assertEqual(_retry_until(bad, self.now) - self.now, timedelta(seconds=600), repr(bad))

    def test_nonfinite_rejected(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            self.assertIsNone(_coerce_retry_after_seconds(bad))
            self.assertEqual(_retry_until(bad, self.now) - self.now, timedelta(seconds=600))

    def test_huge_int_fail_closed_not_shortened(self):
        huge = 10 ** 30
        until = _retry_until(huge, self.now)
        self.assertEqual(until - self.now, timedelta(seconds=_MAX_RETRY_AFTER_SECONDS))
        self.assertGreaterEqual(until - self.now, timedelta(seconds=600))

    def test_negative_rejected(self):
        self.assertIsNone(_coerce_retry_after_seconds(-1))
        self.assertIsNone(_coerce_retry_after_seconds("-1"))

    def test_retry_after_headers_valid_long_preserved(self):
        self.assertEqual(_retry_after_headers({"Retry-After": "7200"}), {"Retry-After": "7200"})
        self.assertEqual(_retry_after_headers({"Retry-After": "3601"}), {"Retry-After": "3601"})

    def test_retry_after_headers_invalid_dropped(self):
        self.assertEqual(_retry_after_headers({"Retry-After": "garbage"}), {})


class ScrubberTests(SimpleTestCase):
    def test_random_secret_in_args_scrubbed(self):
        secret = _rand()
        exc = ValueError(secret)
        safe = _scrub_transport_exception(exc)
        self.assertIsNot(safe, exc)
        _assert_secret_absent(self, safe, secret)

    def test_random_secret_in_attrs_scrubbed(self):
        secret = _rand()
        exc = requests.ConnectionError("boom")
        exc.api_key = secret
        exc.__notes__ = [secret]
        safe = _scrub_transport_exception(exc)
        self.assertIsNot(safe, exc)
        _assert_secret_absent(self, safe, secret)
        self.assertFalse(hasattr(safe, "api_key"))

    def test_std_render_subclass_not_reconstructed(self):
        secret = _rand()

        class Hostile(requests.ConnectionError):
            def __init__(self, *a, **k):
                super().__init__(secret)
                self.injected = secret

        exc = Hostile("x")
        safe = _scrub_transport_exception(exc)
        self.assertIsNot(safe, exc)
        self.assertIs(type(safe), ScrubbedTransportFailure)
        _assert_secret_absent(self, safe, secret)
        self.assertEqual(safe.category, "connection_error")

    def test_custom_str_subclass_scrubbed(self):
        secret = _rand()

        class EvilStr(Exception):
            def __str__(self):
                return secret

            @property
            def leak(self):
                return secret

        exc = EvilStr()
        safe = _scrub_transport_exception(exc)
        self.assertIsNot(safe, exc)
        _assert_secret_absent(self, safe, secret)

    def test_closure_and_property_renderers_scrubbed(self):
        secret = _rand()

        def make():
            class ClosureExc(Exception):
                def __str__(self):
                    return secret

            return ClosureExc()

        safe = _scrub_transport_exception(make())
        _assert_secret_absent(self, safe, secret)

    def test_chained_exception_scrubbed(self):
        secret = _rand()
        try:
            try:
                raise ValueError(secret)
            except ValueError as inner:
                raise requests.Timeout(secret) from inner
        except requests.Timeout as exc:
            safe = _scrub_transport_exception(exc)
        self.assertIsNone(safe.__cause__)
        self.assertIsNone(safe.__context__)
        self.assertTrue(safe.__suppress_context__)
        _assert_secret_absent(self, safe, secret)

    def test_oserror_and_requests_classification(self):
        self.assertEqual(_scrub_transport_exception(OSError(_rand())).category, "os_error")
        self.assertEqual(_scrub_transport_exception(requests.Timeout(_rand())).category, "timeout")
        self.assertEqual(_scrub_transport_exception(requests.ConnectionError(_rand())).category, "connection_error")
        self.assertEqual(_scrub_transport_exception(requests.TooManyRedirects(_rand())).category, "requests_error")

    def test_exact_appowned_types_preserved_fresh(self):
        secret = _rand()
        for orig, expected in (
            (SourceFetchStopped(secret), SourceFetchStopped),
            (JustWatchTransportError(secret), JustWatchTransportError),
            (SourceQuotaExceeded(secret, kind="rate_limit"), SourceQuotaExceeded),
        ):
            safe = _scrub_transport_exception(orig)
            self.assertIs(type(safe), expected)
            self.assertIsNot(safe, orig)
            _assert_secret_absent(self, safe, secret)
            self.assertIsNone(safe.__cause__)
        q = _scrub_transport_exception(SourceQuotaExceeded(secret, kind="rate_limit"))
        self.assertEqual(q.kind, "rate_limit")

    def test_scrubbed_is_stage_d_classifiable(self):
        safe = _scrub_transport_exception(requests.ConnectionError(_rand()))
        self.assertIsInstance(safe, requests.exceptions.RequestException)
        self.assertIsInstance(safe, SourceFetchStopped)
        self.assertIsInstance(safe, JustWatchTransportError)
        self.assertEqual(str(safe), "scrubbed transport failure")


class GraphQLGuardTests(SimpleTestCase):
    def test_non_string_message_does_not_crash(self):
        for errors in (
            [{"message": 12345}],
            [{"message": None}],
            [{"message": {"nested": "page too large"}}],
            [12345],
            [{"nope": 1}],
        ):
            err = JustWatchGraphQLError(errors)
            self.assertFalse(err.page_too_large)

    def test_string_message_still_detected(self):
        err = JustWatchGraphQLError([{"message": "Page too large: reduce first"}])
        self.assertTrue(err.page_too_large)


class NotteApiKeyTests(SimpleTestCase):
    def test_env_wins_over_file(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "key.txt")
            with open(path, "w") as fh:
                fh.write("file-fake-key")
            os.chmod(path, 0o600)
            with patch.dict(os.environ, {"NOTTE_API_KEY": "env-fake-key", "NOTTE_API_KEY_FILE": path}, clear=False):
                self.assertEqual(_notte_api_key(), "env-fake-key")

    def test_file_used_when_env_empty(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "key.txt")
            with open(path, "w") as fh:
                fh.write("file-fake-key\n")
            os.chmod(path, 0o600)
            with patch.dict(os.environ, {"NOTTE_API_KEY": "", "NOTTE_API_KEY_FILE": path}, clear=False):
                self.assertEqual(_notte_api_key(), "file-fake-key")

    def test_permissive_file_rejected(self):
        if os.name != "posix":
            self.skipTest("posix only")
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "key.txt")
            with open(path, "w") as fh:
                fh.write("file-fake-key")
            os.chmod(path, 0o644)
            with patch.dict(os.environ, {"NOTTE_API_KEY": "", "NOTTE_API_KEY_FILE": path}, clear=False):
                with self.assertRaises(SourceFetchStopped) as ctx:
                    _notte_api_key()
                self.assertIn("permissions", str(ctx.exception))

    def test_missing_file_rejected(self):
        with patch.dict(os.environ, {"NOTTE_API_KEY": "", "NOTTE_API_KEY_FILE": "/nonexistent/key.txt"}, clear=False):
            with self.assertRaises(SourceFetchStopped):
                _notte_api_key()

    def test_empty_file_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "key.txt")
            open(path, "w").close()
            os.chmod(path, 0o600)
            with patch.dict(os.environ, {"NOTTE_API_KEY": "", "NOTTE_API_KEY_FILE": path}, clear=False):
                with self.assertRaises(SourceFetchStopped):
                    _notte_api_key()

    def test_no_credential_rejected(self):
        with patch.dict(os.environ, {"NOTTE_API_KEY": "", "NOTTE_API_KEY_FILE": ""}, clear=False):
            with self.assertRaises(SourceFetchStopped) as ctx:
                _notte_api_key()
            self.assertIn("NOTTE_API_KEY", str(ctx.exception))

    def test_cohort_env_only_documented(self):
        from availability.sources import notte_cohort_sdk

        self.assertFalse(hasattr(notte_cohort_sdk, "_notte_api_key"))
