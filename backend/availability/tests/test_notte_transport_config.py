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
from django.test import SimpleTestCase, TestCase

from availability.models import JustWatchRequestBudget
from availability.sources.base import SourceFetchStopped, SourceQuotaExceeded
from availability.sources.justwatch_client import (
    JustWatchClient,
    JustWatchError,
    JustWatchGraphQLError,
    JustWatchResponseError,
    JustWatchTransportError,
    ScrubbedQuotaFailure,
    ScrubbedStopFailure,
    ScrubbedTransportFailure,
    _scrub_transport_exception,
)
from availability.sources.justwatch_transport import (
    _FALLBACK_SECONDS,
    _MAX_RETRY_AFTER_SECONDS,
    _UNREPRESENTABLE,
    _coerce_retry_after_seconds,
    _notte_api_key,
    _retry_after_headers,
    _retry_until,
    _valid_retry_after_seconds,
    record_request_budget_response,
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

    def test_fractional_ceil_not_truncated_down(self):
        # B8: fractional delays round UP (ceil), never down.
        self.assertEqual(_coerce_retry_after_seconds("3600.9"), 3601)
        self.assertEqual(_coerce_retry_after_seconds(3600.9), 3601)
        self.assertEqual(_coerce_retry_after_seconds("3600.1"), 3601)
        self.assertEqual(_coerce_retry_after_seconds("3600.0"), 3600)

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

    def test_huge_valid_unrepresentable_is_durable_stop_not_600(self):
        # B8: valid-but-unrepresentable -> durable denied stop, never 600,
        # never a far-future sentinel. Pure parse/cooldown probe here; the
        # row-level denied outcome is in RetryAfterDurableStopTests (DB).
        huge = 10 ** 30
        self.assertIs(_valid_retry_after_seconds(huge), _UNREPRESENTABLE)
        with self.assertRaises(OverflowError):
            _retry_until(huge, self.now)

    def test_730_days_valid_representable_honored_in_full(self):
        # B8: 730d is representable -> honored in full (not 365d sentinel).
        seconds = 730 * 86400
        self.assertEqual(_retry_until(seconds, self.now) - self.now,
                         timedelta(seconds=max(_FALLBACK_SECONDS, seconds)))
        self.assertEqual(_retry_until(str(seconds), self.now) - self.now,
                         timedelta(seconds=seconds))

    def test_huge_digit_string_never_600(self):
        huge = "1" + "0" * 400
        self.assertIs(_valid_retry_after_seconds(huge), _UNREPRESENTABLE)
        with self.assertRaises(OverflowError):
            _retry_until(huge, self.now)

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
            (SourceFetchStopped(secret), ScrubbedStopFailure),
            (JustWatchTransportError(secret), JustWatchTransportError),
            (SourceQuotaExceeded(secret, kind="rate_limit"), ScrubbedQuotaFailure),
        ):
            safe = _scrub_transport_exception(orig)
            self.assertIs(type(safe), expected)
            self.assertIsNot(safe, orig)
            _assert_secret_absent(self, safe, secret)
            self.assertIsNone(safe.__cause__)
        q = _scrub_transport_exception(SourceQuotaExceeded(secret, kind="rate_limit"))
        self.assertEqual(q.kind, "rate_limit")

    def test_scrubbed_categories_are_disjoint(self):
        # B9: connection/timeout -> transport only; never quota/stop.
        for orig in (requests.Timeout(_rand()), requests.ConnectionError(_rand()),
                     requests.RequestException(_rand())):
            safe = _scrub_transport_exception(orig)
            self.assertIsInstance(safe, ScrubbedTransportFailure)
            self.assertIsInstance(safe, JustWatchTransportError)
            self.assertNotIsInstance(safe, SourceFetchStopped)
            self.assertNotIsInstance(safe, SourceQuotaExceeded)
            self.assertNotIsInstance(safe, requests.exceptions.RequestException)
            self.assertEqual(str(safe), "scrubbed transport failure")
        stopped = _scrub_transport_exception(SourceFetchStopped(_rand()))
        self.assertIsInstance(stopped, ScrubbedStopFailure)
        self.assertIsInstance(stopped, SourceFetchStopped)
        self.assertNotIsInstance(stopped, SourceQuotaExceeded)
        self.assertNotIsInstance(stopped, JustWatchError)
        quota = _scrub_transport_exception(SourceQuotaExceeded(_rand(), kind="rate_limit"))
        self.assertIsInstance(quota, ScrubbedQuotaFailure)
        self.assertIsInstance(quota, SourceQuotaExceeded)
        self.assertNotIsInstance(quota, SourceFetchStopped)
        self.assertNotIsInstance(quota, JustWatchError)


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


class RetryAfterDurableStopTests(TestCase):
    now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)

    def test_unrepresentable_sets_denied_no_expiry(self):
        budget = JustWatchRequestBudget.objects.create(evidence_reference="test-b8-denied")
        record_request_budget_response(budget, 429, {"Retry-After": str(10 ** 30)}, self.now)
        budget.refresh_from_db()
        self.assertTrue(budget.denied)
        self.assertIsNone(budget.blocked_until)

    def test_invalid_only_uses_600_fallback(self):
        budget = JustWatchRequestBudget.objects.create(evidence_reference="test-b8-invalid")
        record_request_budget_response(budget, 429, {"Retry-After": "garbage"}, self.now)
        budget.refresh_from_db()
        self.assertFalse(budget.denied)
        self.assertEqual(budget.blocked_until - self.now, timedelta(seconds=600))


class BoundarySafetyTests(SimpleTestCase):
    def _assert_clean_boundary(self, exc, secret):
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)
        self.assertTrue(exc.__suppress_context__)
        self.assertEqual(getattr(exc, "__notes__", []), [])
        _assert_secret_absent(self, exc, secret)
        rendered = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        self.assertNotIn(secret, rendered)

    def test_execute_boundary_clean_for_transport_failure(self):
        secret = _rand()
        calls = {"n": 0}

        def boom(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            raise requests.ConnectionError(secret)

        client = JustWatchClient(http_post=boom, retries=1, sleeper=lambda _: None)
        with self.assertRaises(ScrubbedTransportFailure) as ctx:
            client._execute({"query": "x"}, "test")
        self._assert_clean_boundary(ctx.exception, secret)
        self.assertEqual(calls["n"], 1)

    def test_execute_nonretryable_request_error_clean_no_retry(self):
        secret = _rand()
        calls = {"n": 0}

        def boom(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            raise requests.exceptions.InvalidURL(secret)

        client = JustWatchClient(http_post=boom, retries=3, sleeper=lambda _: None)
        with self.assertRaises(ScrubbedTransportFailure) as ctx:
            client._execute({"query": "x"}, "test")
        self._assert_clean_boundary(ctx.exception, secret)
        self.assertEqual(calls["n"], 1)

    def test_graphql_boundary_never_retains_message(self):
        secret = _rand()
        resp = Mock()
        resp.headers = {"content-type": "application/json"}
        resp.status_code = 200
        resp.json = lambda: {"errors": [{"message": secret}]}
        with self.assertRaises(JustWatchGraphQLError) as ctx:
            JustWatchClient._parse_envelope(resp, "test")
        self._assert_clean_boundary(ctx.exception, secret)
        self.assertEqual(ctx.exception.errors, [])
        self.assertFalse(ctx.exception.page_too_large)

    def test_graphql_page_too_large_marker_classifies_without_retention(self):
        resp = Mock()
        resp.headers = {"content-type": "application/json"}
        resp.status_code = 200
        resp.json = lambda: {"errors": [{"message": "Page too large: " + _rand()}]}
        with self.assertRaises(JustWatchGraphQLError) as ctx:
            JustWatchClient._parse_envelope(resp, "test")
        self.assertTrue(ctx.exception.page_too_large)

    def test_retry_audit_ordinary_path_bounded(self):
        # B11 audit: _execute retries ordinary transport faults up to
        # self.retries (default 3, master behavior). One logical call =
        # at most `retries` invocations; zero SDK-level retries separately.
        # Cohort path is untouched (not via _execute).
        calls = {"n": 0}

        def boom(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            raise requests.ConnectionError(_rand())

        client = JustWatchClient(http_post=boom, retries=3, sleeper=lambda _: None)
        with self.assertRaises(ScrubbedTransportFailure):
            client._execute({"query": "x"}, "test")
        self.assertEqual(calls["n"], 3)

    def test_collector_consumes_transport_as_fetch_error(self):
        # E2E-ish: collector except JustWatchError -> SourceFetchError.
        from availability.sources.base import SourceFetchError
        from availability.sources.justwatch import JustWatchSource

        def boom(url, json=None, headers=None, timeout=None):
            raise requests.ConnectionError(_rand())

        client = JustWatchClient(http_post=boom, retries=1, sleeper=lambda _: None)
        source = JustWatchSource(client=client)
        with self.assertRaises(SourceFetchError):
            source.offers_for_countries("node-1", ["NL"])

    def test_b11b_plain_valueerror_scrubbed_at_execute_boundary(self):
        secret = _rand()
        calls = {"n": 0}

        def boom(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            raise ValueError(secret)

        client = JustWatchClient(http_post=boom, retries=3, sleeper=lambda _: None)
        with self.assertRaises(ScrubbedTransportFailure) as ctx:
            client._execute({"query": "x"}, "test")
        self._assert_clean_boundary(ctx.exception, secret)
        self.assertEqual(calls["n"], 1)

    def test_b11b_valueerror_subclass_scrubbed_at_execute_boundary(self):
        secret = _rand()

        class HostileValueError(ValueError):
            pass

        def boom(url, json=None, headers=None, timeout=None):
            err = HostileValueError(secret)
            err.api_key = secret
            raise err

        client = JustWatchClient(http_post=boom, retries=2, sleeper=lambda _: None)
        with self.assertRaises(ScrubbedTransportFailure) as ctx:
            client._execute({"query": "x"}, "test")
        self._assert_clean_boundary(ctx.exception, secret)
        self.assertFalse(hasattr(ctx.exception, "api_key"))

    def test_b11b_valueerror_caught_by_collector_boundary(self):
        secret = _rand()
        from availability.sources.base import SourceFetchError
        from availability.sources.justwatch import JustWatchSource

        def boom(url, json=None, headers=None, timeout=None):
            raise ValueError(secret)

        client = JustWatchClient(http_post=boom, retries=1, sleeper=lambda _: None)
        source = JustWatchSource(client=client)
        with self.assertRaises(SourceFetchError) as ctx:
            source.offers_for_countries("node-1", ["NL"])
        _assert_secret_absent(self, ctx.exception, secret)

    def test_b11b_valueerror_scrubbed_at_send_boundary(self):
        secret = _rand()
        from availability.sources.justwatch_client import SEARCH_TITLES_QUERY
        from availability.sources.justwatch_transport import DirectHTTPTransport

        def boom(*args, **kwargs):
            raise ValueError(secret)

        transport = DirectHTTPTransport()
        request = {
            "source_identity": "justwatch",
            "destination": "https://apis.justwatch.com/graphql",
            "json_payload": {
                "query": SEARCH_TITLES_QUERY,
                "operationName": "GetSearchTitles",
                "variables": {"country": "NL"},
            },
            "operation": "search",
            "countries": ["NL"],
        }
        with patch("requests.Session.post", side_effect=boom):
            try:
                transport._send(request)
            except Exception as exc:
                self.assertNotIsInstance(exc, ValueError)
                self._assert_clean_boundary(exc, secret)
            else:
                self.fail("expected scrubbed failure")


def _fake_response(status_code, identity="direct", envelope=None, headers=None):
    resp = Mock()
    resp.status_code = status_code
    resp.transport_identity = identity
    resp.headers = headers or {"content-type": "application/json"}
    resp.json = Mock(return_value=envelope if envelope is not None else {"data": {}})
    return resp


class B12Tests(SimpleTestCase):
    def _client(self, post, retries=3):
        return JustWatchClient(http_post=post, retries=retries, sleeper=lambda _: None)

    def test_b12_ordinary_notte_single_attempt_on_503(self):
        secret = _rand()
        calls = {"n": 0}

        def post(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            return _fake_response(503, "notte", headers={"content-type": "application/json", "x-secret": secret})

        client = self._client(post)
        with self.assertRaises(JustWatchTransportError) as ctx:
            client._execute({}, "search")
        self.assertEqual(calls["n"], 1)
        self.assertIs(type(ctx.exception), JustWatchTransportError)
        self.assertEqual(str(ctx.exception), "scrubbed transport failure")
        _assert_secret_absent(self, ctx.exception, secret)
        self.assertIsNone(ctx.exception.__context__)
        self.assertIsNone(ctx.exception.__cause__)

    def test_b12_ordinary_notte_single_attempt_on_connection_error(self):
        import os
        secret = _rand()
        calls = {"n": 0}

        def post(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            raise requests.ConnectionError(secret)

        client = self._client(post)
        with patch.dict("os.environ", {"AVAILABILITY_EGRESS": "notte"}):
            with self.assertRaises(Exception) as ctx:
                client._execute({}, "search")
        self.assertEqual(calls["n"], 1)
        _assert_secret_absent(self, ctx.exception, secret)
        self.assertIsNone(ctx.exception.__context__)
        self.assertIsNone(ctx.exception.__cause__)

    def test_b12_direct_retries_transient_within_budget_then_succeeds(self):
        calls = {"n": 0}

        def post(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            if calls["n"] < 3:
                return _fake_response(503, "direct")
            return _fake_response(200, "direct", {"data": {"ok": True}})

        client = self._client(post)
        self.assertEqual(client._execute({}, "search"), {"ok": True})
        self.assertEqual(calls["n"], 3)


class B14Tests(SimpleTestCase):
    def _assert_b14_boundary(self, exc, secret):
        self.assertIsInstance(exc, JustWatchResponseError)
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)
        self.assertTrue(exc.__suppress_context__)
        self.assertEqual(getattr(exc, "__notes__", []), [])
        _assert_secret_absent(self, exc, secret)

    def test_b14_decoder_context_none_with_secret_in_bad_json(self):
        secret = _rand()

        class BadJson:
            headers = {"content-type": "application/json"}
            status_code = 200

            def json(self):
                raise ValueError(f"bad json near {secret}")

        with self.assertRaises(JustWatchResponseError) as ctx:
            JustWatchClient._parse_envelope(BadJson(), "search")
        self._assert_b14_boundary(ctx.exception, secret)
        self.assertEqual(str(ctx.exception), "JustWatch returned undecodable JSON")

    def test_b14_decoder_context_none_inside_active_except(self):
        secret = _rand()

        class BadJson:
            headers = {"content-type": "application/json"}
            status_code = 200

            def json(self):
                raise ValueError(f"bad json near {secret}")

        caught = None
        try:
            try:
                raise RuntimeError(f"caller {secret}")
            except RuntimeError:
                JustWatchClient._parse_envelope(BadJson(), "search")
        except JustWatchResponseError as exc:
            caught = exc
        self.assertIsNotNone(caught)
        self._assert_b14_boundary(caught, secret)

    def test_b14_valid_envelope_still_decodes(self):
        good = _fake_response(200, "direct", {"data": {"ok": True}})
        self.assertEqual(JustWatchClient._parse_envelope(good, "search"), {"ok": True})


class B13PostBoundaryTests(TestCase):
    def setUp(self):
        from tracker.tests.availability_factories import reviewed_test_sources
        reviewed_test_sources(slugs=["justwatch"])
        from availability.sources.justwatch_client import SEARCH_TITLES_QUERY
        self.payload = {
            "query": SEARCH_TITLES_QUERY,
            "operationName": "GetSearchTitles",
            "variables": {"country": "NL"},
        }
        self.url = "https://apis.justwatch.com/graphql"

    def _budget(self):
        budget, _ = JustWatchRequestBudget.objects.get_or_create(
            evidence_reference="synthetic-test-justwatch")
        return budget

    def _call_post(self, effective, budget):
        from availability.sources import justwatch_transport as jt

        with patch.object(jt, "get_transport", return_value=effective), \
             patch.object(jt, "_reserve", return_value=budget) as reserve, \
             patch.object(jt, "record_request_budget_response") as recorder:
            try:
                jt.post(self.url, json=self.payload, headers={}, timeout=5,
                        operation="search", countries=["NL"])
            except Exception as exc:
                return exc, reserve, recorder
            self.fail("expected post() to raise")

    def _assert_b13_boundary(self, exc, secret):
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)
        self.assertTrue(exc.__suppress_context__)
        self.assertEqual(getattr(exc, "__notes__", []), [])
        _assert_secret_absent(self, exc, secret)
        rendered = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        self.assertNotIn(secret, rendered)

    def test_b13_post_scrubs_secret_bearing_stop(self):
        secret = _rand()
        budget = self._budget()
        from availability.sources.justwatch_transport import AvailabilityTransport

        class BadTransport(AvailabilityTransport):
            def _send(self, request):
                raise SourceFetchStopped(secret)

        exc, reserve, recorder = self._call_post(BadTransport(), budget)
        self.assertIsInstance(exc, SourceFetchStopped)
        self.assertIs(type(exc), ScrubbedStopFailure)
        self._assert_b13_boundary(exc, secret)
        reserve.assert_called_once()
        recorder.assert_not_called()

    def test_b13_post_scrubs_secret_bearing_quota(self):
        secret = _rand()
        budget = self._budget()
        from availability.sources.justwatch_transport import AvailabilityTransport

        class BadTransport(AvailabilityTransport):
            def _send(self, request):
                raise SourceQuotaExceeded(secret, kind="rate_limit")

        exc, reserve, recorder = self._call_post(BadTransport(), budget)
        self.assertIs(type(exc), ScrubbedQuotaFailure)
        self.assertEqual(exc.kind, "rate_limit")
        self._assert_b13_boundary(exc, secret)
        reserve.assert_called_once()
        recorder.assert_not_called()

    def test_b13_post_scrubs_plain_and_subclass_valueerror(self):
        from availability.sources.justwatch_transport import AvailabilityTransport

        class HostileValueError(ValueError):
            pass

        for factory in (lambda s: ValueError(s), lambda s: HostileValueError(s)):
            secret = _rand()
            budget = self._budget()

            class BadTransport(AvailabilityTransport):
                def _send(self, request):
                    raise factory(secret)

            exc, reserve, recorder = self._call_post(BadTransport(), budget)
            self.assertNotIsInstance(exc, ValueError)
            self.assertIs(type(exc), ScrubbedTransportFailure)
            self._assert_b13_boundary(exc, secret)
            reserve.assert_called_once()
            recorder.assert_not_called()

    def test_b13_post_context_none_inside_active_except(self):
        secret = _rand()
        budget = self._budget()
        from availability.sources.justwatch_transport import AvailabilityTransport

        class BadTransport(AvailabilityTransport):
            def _send(self, request):
                raise SourceFetchStopped(secret)

        from availability.sources import justwatch_transport as jt

        caught = None
        try:
            try:
                raise RuntimeError(f"caller {secret}")
            except RuntimeError:
                with patch.object(jt, "get_transport", return_value=BadTransport()), \
                     patch.object(jt, "_reserve", return_value=budget):
                    jt.post(self.url, json=self.payload, headers={}, timeout=5,
                            operation="search", countries=["NL"])
        except SourceFetchStopped as exc:
            caught = exc
        self.assertIsNotNone(caught)
        self.assertIsNone(caught.__context__)
        _assert_secret_absent(self, caught, secret)
        _assert_secret_absent(self, caught, secret)


class B12SeamSeedTests(SimpleTestCase):
    def _client(self, post, retries=3):
        return JustWatchClient(http_post=post, retries=retries, sleeper=lambda _: None)

    def test_b12b_identity_only_injected_notte_conn_error_single_attempt(self):
        secret = _rand()
        calls = {"n": 0}

        def post(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            raise requests.ConnectionError(secret)

        post.transport_identity = "notte"
        client = self._client(post)
        with patch.dict("os.environ", {}, clear=False):
            if "AVAILABILITY_EGRESS" in os.environ:
                del os.environ["AVAILABILITY_EGRESS"]
            with self.assertRaises(Exception) as ctx:
                client._execute({}, "search")
        self.assertEqual(calls["n"], 1)
        _assert_secret_absent(self, ctx.exception, secret)
        self.assertIsNone(ctx.exception.__context__)
        self.assertIsNone(ctx.exception.__cause__)

    def test_b12b_identity_only_injected_notte_503_single_attempt(self):
        calls = {"n": 0}

        def post(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            return _fake_response(503, "notte")

        post.transport_identity = "notte"
        client = self._client(post)
        with patch.dict("os.environ", {}, clear=False):
            if "AVAILABILITY_EGRESS" in os.environ:
                del os.environ["AVAILABILITY_EGRESS"]
            with self.assertRaises(JustWatchTransportError):
                client._execute({}, "search")
        self.assertEqual(calls["n"], 1)

    def test_b12b_bound_method_notte_seam_single_attempt_on_conn_error(self):
        secret = _rand()
        calls = {"n": 0}

        class NotteSeam:
            transport_identity = "notte"

            def __call__(self, url, json=None, headers=None, timeout=None):
                calls["n"] += 1
                raise requests.ConnectionError(secret)

        client = self._client(NotteSeam())
        with patch.dict("os.environ", {}, clear=False):
            if "AVAILABILITY_EGRESS" in os.environ:
                del os.environ["AVAILABILITY_EGRESS"]
            with self.assertRaises(Exception) as ctx:
                client._execute({}, "search")
        self.assertEqual(calls["n"], 1)
        _assert_secret_absent(self, ctx.exception, secret)

    def test_b12b_raised_error_identity_single_attempt_on_timeout(self):
        secret = _rand()
        calls = {"n": 0}

        def post(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            err = requests.Timeout(secret)
            err.transport_identity = "notte"
            raise err

        client = self._client(post)
        with patch.dict("os.environ", {"AVAILABILITY_EGRESS": "direct"}):
            with self.assertRaises(Exception) as ctx:
                client._execute({}, "search")
        self.assertEqual(calls["n"], 1)
        _assert_secret_absent(self, ctx.exception, secret)

    def test_b12b_env_direct_plus_injected_notte_single_attempt(self):
        secret = _rand()
        calls = {"n": 0}

        def post(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            raise requests.ConnectionError(secret)

        post.transport_identity = "notte"
        client = self._client(post)
        with patch.dict("os.environ", {"AVAILABILITY_EGRESS": "direct"}):
            with self.assertRaises(Exception) as ctx:
                client._execute({}, "search")
        self.assertEqual(calls["n"], 1)
        _assert_secret_absent(self, ctx.exception, secret)

    def test_b12b_env_notte_plus_injected_direct_still_single_attempt(self):
        calls = {"n": 0}

        def post(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            return _fake_response(503, "direct")

        post.transport_identity = "direct"
        client = self._client(post)
        with patch.dict("os.environ", {"AVAILABILITY_EGRESS": "notte"}):
            with self.assertRaises(JustWatchTransportError):
                client._execute({}, "search")
        self.assertEqual(calls["n"], 1)

    def test_b12b_direct_controls_unchanged_retries(self):
        calls = {"n": 0}

        def post(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            if calls["n"] < 3:
                return _fake_response(503, "direct")
            return _fake_response(200, "direct", {"data": {"ok": True}})

        post.transport_identity = "direct"
        client = self._client(post)
        with patch.dict("os.environ", {"AVAILABILITY_EGRESS": "direct"}):
            self.assertEqual(client._execute({}, "search"), {"ok": True})
        self.assertEqual(calls["n"], 3)

    def test_b12b_misspelled_egress_stays_direct(self):
        calls = {"n": 0}

        def post(url, json=None, headers=None, timeout=None):
            calls["n"] += 1
            if calls["n"] < 2:
                return _fake_response(503, "direct")
            return _fake_response(200, "direct", {"data": {"ok": True}})

        client = self._client(post)
        with patch.dict("os.environ", {"AVAILABILITY_EGRESS": "nottte"}):
            self.assertEqual(client._execute({}, "search"), {"ok": True})
        self.assertEqual(calls["n"], 2)


class B13RecorderRaiseTests(TestCase):
    def setUp(self):
        from tracker.tests.availability_factories import reviewed_test_sources
        reviewed_test_sources(slugs=["justwatch"])
        from availability.sources.justwatch_client import SEARCH_TITLES_QUERY
        self.payload = {
            "query": SEARCH_TITLES_QUERY,
            "operationName": "GetSearchTitles",
            "variables": {"country": "NL"},
        }
        self.url = "https://apis.justwatch.com/graphql"
        budget, _ = JustWatchRequestBudget.objects.get_or_create(
            evidence_reference="synthetic-test-justwatch")
        self.budget = budget

    def _assert_clean(self, exc, secret):
        self.assertIs(type(exc), ScrubbedStopFailure)
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)
        self.assertTrue(exc.__suppress_context__)
        self.assertEqual(getattr(exc, "__notes__", []), [])
        _assert_secret_absent(self, exc, secret)
        rendered = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        self.assertNotIn(secret, rendered)

    def _ok_transport(self, status):
        from availability.sources.justwatch_transport import AvailabilityTransport, TransportResponse

        class OkTransport(AvailabilityTransport):
            def _send(self, request):
                body = '{"data": {}}' if status == 200 else '{"error": "fixture"}'
                return TransportResponse(status_code=status, body=body,
                                         headers={"content-type": "application/json"},
                                         transport_identity="direct")

        return OkTransport()

    def test_b13_recorder_raise_on_200_scrubbed_stop_no_success(self):
        secret = _rand()
        from availability.sources import justwatch_transport as jt

        with patch.object(jt, "get_transport", return_value=self._ok_transport(200)), \
             patch.object(jt, "_reserve", return_value=self.budget) as reserve, \
             patch.object(jt, "record_request_budget_response",
                          side_effect=RuntimeError(secret)) as recorder:
            with self.assertRaises(SourceFetchStopped) as ctx:
                jt.post(self.url, json=self.payload, headers={}, timeout=5,
                        operation="search", countries=["NL"])
        self._assert_clean(ctx.exception, secret)
        reserve.assert_called_once()
        self.assertEqual(recorder.call_count, 1)

    def test_b13_recorder_raise_on_429_scrubbed_stop_not_quota(self):
        secret = _rand()
        from availability.sources import justwatch_transport as jt

        with patch.object(jt, "get_transport", return_value=self._ok_transport(429)), \
             patch.object(jt, "_reserve", return_value=self.budget) as reserve, \
             patch.object(jt, "record_request_budget_response",
                          side_effect=RuntimeError(secret)) as recorder:
            with self.assertRaises(SourceFetchStopped) as ctx:
                jt.post(self.url, json=self.payload, headers={}, timeout=5,
                        operation="search", countries=["NL"])
        self._assert_clean(ctx.exception, secret)
        self.assertNotIsInstance(ctx.exception, SourceQuotaExceeded)
        reserve.assert_called_once()
        self.assertEqual(recorder.call_count, 1)


class B14GraphQLContextTests(SimpleTestCase):
    def test_b14_graphql_raise_context_none_inside_active_except(self):
        secret = _rand()
        bad = _fake_response(200, "direct", {"errors": [{"message": f"boom {secret}"}]})
        caught = None
        try:
            try:
                raise RuntimeError(f"outer {secret}")
            except RuntimeError:
                JustWatchClient._parse_envelope(bad, "search")
        except JustWatchGraphQLError as exc:
            caught = exc
        self.assertIsNotNone(caught)
        self.assertIsNone(caught.__cause__)
        self.assertIsNone(caught.__context__)
        self.assertTrue(caught.__suppress_context__)
        _assert_secret_absent(self, caught, secret)


class OrgPassthroughRepinTests(SimpleTestCase):
    """F-1 regression: org recreation identity pinned; country-offers contract unchanged."""

    def test_source_permissions_pinned_to_org_passthrough(self):
        from availability.services import source_permissions
        from availability.services import notte_global_contract
        from availability.sources import justwatch_transport

        self.assertEqual(source_permissions.NOTTE_FUNCTION_ID, "0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963")
        self.assertEqual(source_permissions.NOTTE_FUNCTION_VERSION, "v20261213_135620")
        self.assertEqual(source_permissions.NOTTE_FUNCTIONS_PATH, "/functions/0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963")
        self.assertEqual(justwatch_transport.NOTTE_GQL_PASSTHROUGH_FUNCTION_ID, "0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963")
        self.assertEqual(justwatch_transport.NOTTE_GQL_PASSTHROUGH_FUNCTION_VERSION, "v20261213_135620")
        self.assertNotEqual(source_permissions.NOTTE_FUNCTION_ID, notte_global_contract.FUNCTION_ID)
        self.assertEqual(notte_global_contract.FUNCTION_ID, "fe1b97b6-4d60-4371-ab9c-5a52f4f2d973")
        self.assertEqual(notte_global_contract.FUNCTION_VERSION, "v20261124_150434")
