"""Offline tests for Notte credential injection and fail-closed configuration."""

import json
import logging
import os
import sys
import tempfile
import traceback
import unittest
from datetime import timedelta
from unittest import mock

import requests
from django.test import SimpleTestCase

from availability.sources.base import SourceFetchStopped
from availability.sources.justwatch_client import (
    SEARCH_TITLES_QUERY,
    JustWatchClient,
    JustWatchGraphQLError,
    JustWatchResponseError,
    JustWatchTransportError,
    _country,
    _scrub_transport_exception,
)
from availability.sources.justwatch_transport import (
    DirectHTTPTransport,
    NotteFunctionTransport,
    TransportResponse,
    _notte_api_key,
    _retry_after_headers,
    get_transport,
    post,
)


def _clear_notte_env():
    os.environ.pop("NOTTE_API_KEY", None)
    os.environ.pop("NOTTE_API_KEY_FILE", None)


class NotteTransportConfigTests(SimpleTestCase):
    def setUp(self):
        self._saved = {
            key: os.environ.get(key)
            for key in ("NOTTE_API_KEY", "NOTTE_API_KEY_FILE")
        }

    def tearDown(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_missing_fails_closed(self):
        _clear_notte_env()
        with self.assertRaises(SourceFetchStopped) as ctx:
            _notte_api_key()
        self.assertIn("NOTTE_API_KEY", str(ctx.exception))

    def test_empty_fails_closed(self):
        _clear_notte_env()
        os.environ["NOTTE_API_KEY"] = "   "
        with self.assertRaises(SourceFetchStopped) as ctx:
            _notte_api_key()
        self.assertIn("NOTTE_API_KEY", str(ctx.exception))

    def test_env_is_returned(self):
        _clear_notte_env()
        os.environ["NOTTE_API_KEY"] = "test-key"
        self.assertEqual(_notte_api_key(), "test-key")

    def test_file_is_used_when_env_absent(self):
        _clear_notte_env()
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as fh:
            fh.write("test-file-key\n")
            path = fh.name
        try:
            os.environ["NOTTE_API_KEY_FILE"] = path
            self.assertEqual(_notte_api_key(), "test-file-key")
        finally:
            os.unlink(path)

    def test_env_takes_precedence(self):
        _clear_notte_env()
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as fh:
            fh.write("file-key\n")
            path = fh.name
        try:
            os.environ["NOTTE_API_KEY"] = "env-key"
            os.environ["NOTTE_API_KEY_FILE"] = path
            self.assertEqual(_notte_api_key(), "env-key")
        finally:
            os.unlink(path)

    def test_unreadable_file_fails_closed(self):
        _clear_notte_env()
        os.environ["NOTTE_API_KEY_FILE"] = "/definitely/not/a/real/notte-key"
        with self.assertRaises(SourceFetchStopped) as ctx:
            _notte_api_key()
        self.assertIn("NOTTE_API_KEY_FILE", str(ctx.exception))

    def test_blank_env_uses_file(self):
        _clear_notte_env()
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as fh:
            fh.write("test-file-key\n")
            path = fh.name
        try:
            os.environ["NOTTE_API_KEY"] = "   "
            os.environ["NOTTE_API_KEY_FILE"] = path
            self.assertEqual(_notte_api_key(), "test-file-key")
        finally:
            os.unlink(path)

    def test_empty_file_fails_closed(self):
        _clear_notte_env()
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as fh:
            fh.write(" \n\t\n")
            path = fh.name
        try:
            os.environ["NOTTE_API_KEY_FILE"] = path
            with self.assertRaises(SourceFetchStopped):
                _notte_api_key()
        finally:
            os.unlink(path)

    def test_invalid_utf8_env_fails_closed(self):
        _clear_notte_env()
        os.environ["NOTTE_API_KEY"] = "\udcff"
        with self.assertRaises(SourceFetchStopped) as ctx:
            _notte_api_key()
        rendered = "".join(traceback.format_exception(ctx.exception))
        self.assertIn("UTF-8", str(ctx.exception))
        self.assertNotIn("\udcff", rendered)
        self.assertIsNone(ctx.exception.__cause__)
        self.assertIsNone(ctx.exception.__context__)

    def test_invalid_utf8_file_fails_closed(self):
        _clear_notte_env()
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(b"\xff")
            path = fh.name
        try:
            os.environ["NOTTE_API_KEY_FILE"] = path
            with self.assertRaises(SourceFetchStopped) as ctx:
                _notte_api_key()
            self.assertIn("UTF-8", str(ctx.exception))
            self.assertIsNone(ctx.exception.__cause__)
            self.assertIsNone(ctx.exception.__context__)
        finally:
            os.unlink(path)

    @unittest.skipUnless(os.name == "posix", "POSIX permission checks")
    def test_group_or_other_permissions_fail_closed(self):
        _clear_notte_env()
        for mode in (0o644, 0o640, 0o604, 0o660, 0o606, 0o666):
            with self.subTest(mode=oct(mode)):
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as fh:
                    fh.write("secret-value-that-must-not-appear\n")
                    path = fh.name
                try:
                    os.chmod(path, mode)
                    os.environ["NOTTE_API_KEY_FILE"] = path
                    with self.assertRaises(SourceFetchStopped) as ctx:
                        _notte_api_key()
                    message = str(ctx.exception)
                    self.assertIn("permissions", message)
                    self.assertNotIn("secret-value-that-must-not-appear", message)
                finally:
                    os.unlink(path)

    @unittest.skipUnless(os.name == "posix", "POSIX permission checks")
    def test_owner_only_file_permissions_are_accepted(self):
        _clear_notte_env()
        for mode in (0o400, 0o600):
            with self.subTest(mode=oct(mode)):
                with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as fh:
                    fh.write("test-file-key\n")
                    path = fh.name
                try:
                    os.chmod(path, mode)
                    os.environ["NOTTE_API_KEY_FILE"] = path
                    self.assertEqual(_notte_api_key(), "test-file-key")
                finally:
                    os.unlink(path)


class NotteSingleExecutionTests(SimpleTestCase):
    secret = "synthetic-key"

    def test_run_is_single_non_streaming_and_retry_disabled_without_paid_fallback(self):
        request = {
            "destination": "https://apis.justwatch.com/graphql",
            "json_payload": {
                "query": SEARCH_TITLES_QUERY,
                "operationName": "GetSearchTitles",
                "variables": {"country": "NL"},
            },
            "operation": "search",
        }
        notte_sdk = mock.Mock()
        function = notte_sdk.NotteClient.return_value.Function.return_value
        function.run.return_value.result = {"status": 200, "body": {}, "headers": {}}
        env = {"NOTTE_API_KEY": self.secret, "NOTTE_API_KEY_FILE": ""}
        with mock.patch.dict(os.environ, env):
            with mock.patch.dict(sys.modules, {"notte_sdk": notte_sdk}):
                response = NotteFunctionTransport()._send(request)

        self.assertEqual(response.status_code, 200)
        notte_sdk.NotteClient.assert_called_once_with(
            api_key=self.secret,
            max_retries=0,
            verbose=False,
        )
        function.run.assert_called_once_with(
            query=SEARCH_TITLES_QUERY,
            variables={"country": "NL"},
            version="v20261201_085723",
            raise_on_failure=True,
            stream=False,
        )
        function.set_schedule.assert_not_called()
        function.add_schedule.assert_not_called()
        function.metadata_update.assert_not_called()
        notte_sdk.NotteClient.return_value.functions.metadata_update.assert_not_called()
        called_kwargs = function.run.call_args.kwargs
        self.assertNotIn("runtime", called_kwargs)
        self.assertNotIn("fallback", called_kwargs)
        self.assertNotIn("paid_fallback", called_kwargs)
        self.assertNotIn("retry", called_kwargs)


class NotteSensitiveDiagnosticTests(SimpleTestCase):
    secret = "synthetic-secret-value-that-must-not-appear"

    def _request(self):
        return {
            "destination": "https://apis.justwatch.com/graphql",
            "json_payload": {
                "query": SEARCH_TITLES_QUERY,
                "operationName": "GetSearchTitles",
                "variables": {"country": "NL"},
            },
            "operation": "search",
        }

    def _assert_secret_free_failure(self, exc):
        rendered = "".join(traceback.format_exception(exc))
        self.assertNotIn(self.secret, rendered)
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)
        self.assertTrue(exc.__suppress_context__)

    def test_client_construction_failure_does_not_expose_or_chain_provider_secrets(self):
        env = {"NOTTE_API_KEY": self.secret, "NOTTE_API_KEY_FILE": ""}
        notte_sdk = mock.Mock()
        notte_sdk.NotteClient.side_effect = RuntimeError(self.secret)
        with mock.patch.dict(os.environ, env):
            with mock.patch.dict(sys.modules, {"notte_sdk": notte_sdk}):
                with self.assertLogs("availability.sources.justwatch_transport", level="ERROR") as logs:
                    with self.assertRaises(SourceFetchStopped) as ctx:
                        NotteFunctionTransport()._send(self._request())
        self._assert_secret_free_failure(ctx.exception)
        self.assertNotIn(self.secret, "\n".join(logs.output))

    def test_provider_run_failure_does_not_expose_or_chain_provider_secrets(self):
        env = {"NOTTE_API_KEY": self.secret, "NOTTE_API_KEY_FILE": ""}
        notte_sdk = mock.Mock()
        notte_sdk.NotteClient.return_value.Function.return_value.run.side_effect = RuntimeError(self.secret)
        with mock.patch.dict(os.environ, env):
            with mock.patch.dict(sys.modules, {"notte_sdk": notte_sdk}):
                with self.assertLogs("availability.sources.justwatch_transport", level="ERROR") as logs:
                    with self.assertRaises(SourceFetchStopped) as ctx:
                        NotteFunctionTransport()._send(self._request())
        self._assert_secret_free_failure(ctx.exception)
        self.assertNotIn(self.secret, "\n".join(logs.output))


class NottePreReservationTests(SimpleTestCase):
    def _post(self):
        return post(
            "https://apis.justwatch.com/graphql",
            json={
                "query": SEARCH_TITLES_QUERY,
                "operationName": "GetSearchTitles",
                "variables": {"country": "NL"},
            },
            operation="search",
            countries=["NL"],
            selected_transport="notte",
        )

    def test_missing_credential_does_not_reserve_attempt(self):
        env = {"NOTTE_API_KEY": "", "NOTTE_API_KEY_FILE": ""}
        with mock.patch.dict(os.environ, env):
            with mock.patch("availability.sources.justwatch_transport._reserve") as reserve:
                with self.assertRaises(SourceFetchStopped):
                    self._post()
        reserve.assert_not_called()

    def test_sdk_construction_failure_does_not_reserve_attempt(self):
        env = {"NOTTE_API_KEY": "test-key", "NOTTE_API_KEY_FILE": ""}
        notte_sdk = mock.Mock()
        notte_sdk.NotteClient.side_effect = RuntimeError("construction failed")
        with mock.patch.dict(os.environ, env):
            with mock.patch.dict(sys.modules, {"notte_sdk": notte_sdk}):
                with mock.patch("availability.sources.justwatch_transport._reserve") as reserve:
                    with self.assertRaises(SourceFetchStopped):
                        self._post()
        reserve.assert_not_called()
        notte_sdk.NotteClient.assert_called_once()

    def test_provider_run_failure_is_not_released_or_retried(self):
        client = mock.Mock()
        run = client.Function.return_value.run
        run.side_effect = RuntimeError("provider result unknown")
        with mock.patch(
            "availability.sources.justwatch_transport._construct_notte_client",
            return_value=client,
        ) as construct:
            with mock.patch(
                "availability.sources.justwatch_transport._reserve",
                return_value=mock.Mock(),
            ) as reserve:
                with mock.patch(
                    "availability.sources.justwatch_transport.record_request_budget_response",
                ) as record_response:
                    with self.assertRaises(SourceFetchStopped):
                        self._post()
        construct.assert_called_once()
        reserve.assert_called_once()
        run.assert_called_once()
        record_response.assert_not_called()


class NotteMalformedDiagnosticTests(SimpleTestCase):
    def test_response_serialization_failure_does_not_retain_secret_bearing_context(self):
        secret = "synthetic-response-secret"
        client = mock.Mock()
        client.Function.return_value.run.return_value.result = {
            "status": 200,
            "body": {"nested": {secret}},
            "headers": {},
        }
        request = {
            "destination": "https://apis.justwatch.com/graphql",
            "json_payload": {
                "query": SEARCH_TITLES_QUERY,
                "operationName": "GetSearchTitles",
                "variables": {"country": "NL"},
            },
            "operation": "search",
        }
        with mock.patch(
            "availability.sources.justwatch_transport._construct_notte_client",
            return_value=client,
        ):
            with self.assertRaises(SourceFetchStopped) as ctx:
                NotteFunctionTransport()._send(request)

        rendered = "".join(traceback.format_exception(ctx.exception))
        self.assertNotIn(secret, rendered)
        self.assertIsNone(ctx.exception.__cause__)
        self.assertIsNone(ctx.exception.__context__)

    def test_non_integer_status_is_not_echoed(self):
        secret = "synthetic-status-secret"
        client = mock.Mock()
        client.Function.return_value.run.return_value.result = {
            "status": secret,
            "body": {},
            "headers": {},
        }
        request = {
            "destination": "https://apis.justwatch.com/graphql",
            "json_payload": {
                "query": SEARCH_TITLES_QUERY,
                "operationName": "GetSearchTitles",
                "variables": {"country": "NL"},
            },
            "operation": "search",
        }
        with mock.patch(
            "availability.sources.justwatch_transport._construct_notte_client",
            return_value=client,
        ):
            with self.assertRaises(SourceFetchStopped) as ctx:
                NotteFunctionTransport()._send(request)

        rendered = "".join(traceback.format_exception(ctx.exception))
        self.assertNotIn(secret, rendered)
        self.assertIsNone(ctx.exception.__cause__)
        self.assertIsNone(ctx.exception.__context__)


class RenderedDiagnosticScrubbingTests(SimpleTestCase):
    secret = "synthetic-provider-diagnostic-secret"

    def _assert_safe_rendered_failure(self, exc):
        rendered = "".join(traceback.format_exception(exc))
        self.assertNotIn(self.secret, rendered)
        self.assertNotIn(self.secret, str(exc))
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)

    def test_transport_response_invalid_status_is_not_echoed(self):
        with self.assertRaises(ValueError) as ctx:
            TransportResponse(self.secret, body={})
        self._assert_safe_rendered_failure(ctx.exception)

    def test_transport_response_serialization_failure_clears_context(self):
        with self.assertRaises(ValueError) as ctx:
            TransportResponse(200, body={"nested": {self.secret}})
        self._assert_safe_rendered_failure(ctx.exception)

    def test_transport_response_invalid_utf8_does_not_retain_context(self):
        with self.assertRaises(ValueError) as ctx:
            TransportResponse(200, body="\udcff")
        self._assert_safe_rendered_failure(ctx.exception)

    def test_graphql_error_rendering_is_static_but_raw_evidence_remains_internal(self):
        errors = [{"message": self.secret, "extensions": {"detail": self.secret}}]
        with self.assertRaises(JustWatchGraphQLError) as ctx:
            raise JustWatchGraphQLError(errors)
        rendered = "".join(traceback.format_exception(ctx.exception))
        self.assertNotIn(self.secret, rendered)
        self.assertNotIn(self.secret, str(ctx.exception))
        self.assertEqual(ctx.exception.errors, errors)

    def test_non_json_response_does_not_render_content_type_or_body(self):
        response = type(
            "Response",
            (),
            {"headers": {"content-type": self.secret}, "text": self.secret},
        )()
        with self.assertRaises(JustWatchResponseError) as ctx:
            JustWatchClient._parse_envelope(response, "offline")
        self._assert_safe_rendered_failure(ctx.exception)

    def test_undecodable_json_does_not_render_provider_or_decoder_secrets(self):
        def bad_json():
            raise ValueError(self.secret)

        response = type(
            "Response",
            (),
            {"headers": {"content-type": "application/json"}, "json": bad_json},
        )()
        with self.assertRaises(JustWatchResponseError) as ctx:
            JustWatchClient._parse_envelope(response, "offline")
        self._assert_safe_rendered_failure(ctx.exception)

    def test_http_error_does_not_render_provider_body_or_content_type(self):
        response = type(
            "Response",
            (),
            {"status_code": 400, "headers": {"content-type": self.secret}, "text": self.secret},
        )()
        client = JustWatchClient(http_post=lambda *args, **kwargs: response, retries=1)
        with mock.patch.dict(os.environ, {"AVAILABILITY_EGRESS": "direct"}):
            with self.assertRaises(JustWatchTransportError) as ctx:
                client._execute({"query": "offline"}, "offline")
        rendered = "".join(traceback.format_exception(ctx.exception))
        self.assertNotIn(self.secret, rendered)
        self.assertNotIn(self.secret, str(ctx.exception))
        self.assertIsNone(ctx.exception.__context__)

    def test_exception_notes_do_not_render_raw_provider_data(self):
        error = requests.exceptions.ConnectionError(self.secret)
        error.add_note(self.secret)

        def fail(*args, **kwargs):
            raise error

        client = JustWatchClient(http_post=fail, retries=1, sleeper=lambda _delay: None)
        with mock.patch.dict(os.environ, {"AVAILABILITY_EGRESS": "direct"}):
            with self.assertRaises(JustWatchTransportError) as ctx:
                client._execute({"query": "offline"}, "offline")
        rendered = "".join(traceback.format_exception(ctx.exception))
        self.assertNotIn(self.secret, rendered)
        self.assertNotIn(self.secret, str(ctx.exception))
        cause = ctx.exception.__cause__
        self.assertIsNotNone(cause)
        self.assertNotIn(self.secret, str(cause))
        self.assertNotIn(self.secret, repr(cause))
        self.assertEqual(getattr(cause, "__notes__", []), [])

    def test_retryable_transport_error_does_not_render_or_chain_raw_provider_data(self):
        def fail(*args, **kwargs):
            raise requests.exceptions.ConnectionError(self.secret)

        client = JustWatchClient(http_post=fail, retries=1, sleeper=lambda _delay: None)
        with mock.patch.dict(os.environ, {"AVAILABILITY_EGRESS": "direct"}):
            with self.assertRaises(JustWatchTransportError) as ctx:
                client._execute({"query": "offline"}, "offline")
        rendered = "".join(traceback.format_exception(ctx.exception))
        self.assertNotIn(self.secret, rendered)
        self.assertNotIn(self.secret, str(ctx.exception))
        cause = ctx.exception.__cause__
        self.assertIsNone(ctx.exception.__context__)
        self.assertNotIn(self.secret, "" if cause is None else str(cause))
        self.assertNotIn(self.secret, "" if cause is None else repr(cause))

    def _direct_request(self):
        return {
            "destination": "https://apis.justwatch.com/graphql",
            "json_payload": {
                "query": SEARCH_TITLES_QUERY,
                "operationName": "GetSearchTitles",
                "variables": {"country": "NL"},
            },
            "operation": "search",
        }

    def test_direct_http_provider_value_error_is_not_rendered_or_chained(self):
        with mock.patch("requests.Session.post", side_effect=ValueError(self.secret)):
            with self.assertRaises(SourceFetchStopped) as ctx:
                DirectHTTPTransport()._send(self._direct_request())
        exc = ctx.exception
        rendered = "".join(traceback.format_exception(exc))
        for rendered_text in (rendered, str(exc), repr(exc), repr(exc.args)):
            self.assertNotIn(self.secret, rendered_text)
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)
        self.assertEqual(getattr(exc, "__notes__", None) or [], [])

    def test_direct_http_request_exception_type_is_kept_but_content_is_scrubbed(self):
        error = requests.RequestException(self.secret)
        error.add_note(self.secret)
        for attribute in (
            "request", "response", "url", "reason", "filename", "filename2", "strerror", "errno",
            "doc", "msg", "pos", "lineno", "colno", "value", "name", "path", "code", "server",
            "body", "detail", "hint", "message", "headers",
        ):
            try:
                setattr(error, attribute, self.secret)
            except Exception:
                pass
        with mock.patch("requests.Session.post", side_effect=error):
            with self.assertRaises(Exception) as ctx:
                DirectHTTPTransport()._send(self._direct_request())
        exc = ctx.exception
        self.assertIsNot(exc, error)
        self.assertIsInstance(exc, Exception)
        rendered = "".join(traceback.format_exception(exc))
        self.assertNotIn(self.secret, rendered)
        self.assertNotIn(self.secret, str(exc))
        self.assertNotIn(self.secret, repr(exc))
        self.assertEqual(exc.args, ("scrubbed transport failure",))
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)
        self.assertEqual(getattr(exc, "__notes__", None) or [], [])
        for attribute in ("request", "response", "url", "reason", "body", "detail", "hint", "message", "headers"):
            value = getattr(exc, attribute, None)
            self.assertNotIn(self.secret, "" if value is None else repr(value))

    def test_post_provider_value_error_is_safe_when_rendered_and_no_raw_attributes_remain(self):
        effective = DirectHTTPTransport()
        provider_error = ValueError(self.secret)
        provider_error.add_note(self.secret)
        effective._send = mock.Mock(side_effect=provider_error)  # type: ignore[method-assign]
        payload = {
            "query": SEARCH_TITLES_QUERY,
            "operationName": "GetSearchTitles",
            "variables": {"country": "NL"},
        }
        with mock.patch("availability.sources.justwatch_transport.get_transport", return_value=effective):
            with mock.patch("availability.sources.justwatch_transport._reserve", return_value=mock.Mock()):
                with self.assertRaises(ValueError) as ctx:
                    post(
                        "https://apis.justwatch.com/graphql",
                        json=payload,
                        operation="search",
                        countries=["NL"],
                        selected_transport="direct",
                    )
        exc = ctx.exception
        rendered = "".join(traceback.format_exception(exc))
        self.assertNotIn(self.secret, rendered)
        self.assertNotIn(self.secret, str(exc))
        self.assertNotIn(self.secret, repr(exc))
        self.assertEqual(exc.args, ("scrubbed transport failure",))
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)
        self.assertEqual(getattr(exc, "__notes__", None) or [], [])
        self.assertTrue(getattr(exc, "__suppress_context__", False))

    def test_transport_response_json_decode_failures_do_not_retain_raw_decode_fields(self):
        secret = self.secret
        response = TransportResponse(400, body=secret)
        with self.assertRaises(ValueError) as ctx:
            response.json()
        exc = ctx.exception
        rendered = "".join(traceback.format_exception(exc))
        self.assertNotIn(secret, rendered)
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)

    def test_transport_response_raw_json_decode_failure_is_safe(self):
        secret = self.secret

        def bad_json():
            raise json.JSONDecodeError(secret, secret, 0)

        raw = type("RawResponse", (), {"json": bad_json})()
        response = TransportResponse(200, raw_response=raw)
        with self.assertRaises(SourceFetchStopped) as ctx:
            response.json()
        exc = ctx.exception
        rendered = "".join(traceback.format_exception(exc))
        self.assertNotIn(secret, rendered)
        self.assertNotIn(secret, str(exc))
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)
        self.assertEqual(getattr(exc, "__notes__", None) or [], [])

    def test_json_decode_error_scrub_clears_doc_msg_value_name_path_code_server(self):
        secret = self.secret
        error = json.JSONDecodeError(secret, secret, 0)
        error.add_note(secret)
        scrubbed = _scrub_transport_exception(error)
        rendered = "".join(traceback.format_exception(scrubbed))
        self.assertNotIn(secret, rendered)
        for attribute in ("doc", "msg", "value", "name", "path", "code", "server", "body", "detail", "hint", "message"):
            value = getattr(scrubbed, attribute, None)
            self.assertNotIn(secret, "" if value is None else repr(value))
        self.assertTrue(scrubbed.args and "scrubbed transport failure" in scrubbed.args[0])
        self.assertEqual(getattr(scrubbed, "__notes__", None) or [], [])

    def test_malformed_headers_retain_only_valid_retry_after(self):
        secret = self.secret
        headers = {
            "Authorization": secret,
            "X-Secret": secret,
            "Retry-After": "30",
        }
        self.assertEqual(_retry_after_headers(headers), {"Retry-After": "30"})
        self.assertEqual(_retry_after_headers({"Retry-After": secret}), {})
        self.assertEqual(_retry_after_headers({"Retry-After": "30", "X-Secret": secret}), {"Retry-After": "30"})

    def test_unknown_transport_selection_does_not_echo_input(self):
        with self.assertRaises(ValueError) as ctx:
            get_transport(self.secret)
        rendered = "".join(traceback.format_exception(ctx.exception))
        self.assertNotIn(self.secret, rendered)
        self.assertNotIn(self.secret, str(ctx.exception))

    def test_unsupported_country_does_not_echo_input(self):
        with self.assertRaises(ValueError) as ctx:
            _country(self.secret)
        rendered = "".join(traceback.format_exception(ctx.exception))
        self.assertNotIn(self.secret, rendered)
        self.assertNotIn(self.secret, str(ctx.exception))


class ExceptionSanitizationSafetyAdversarialTests(SimpleTestCase):
    def _assert_no_sentinel_anywhere(self, exc, sentinel):
        rendered_parts = [
            str(exc),
            repr(exc),
            " ".join(map(repr, getattr(exc, "args", ()))),
            "".join(traceback.format_exception_only(type(exc), exc)),
        ]
        # NOTE: full traceback formatting of an exception that was raised inside
        # an `except` block re-attaches __context__ after scrubbing; the scrubber
        # contract covers the scrubbed object itself (args/str/repr/notes/chain
        # at scrub time). Use format_exception_only here.
        try:
            if exc.__traceback__ is None:
                rendered_parts.extend(traceback.format_exception(type(exc), exc, exc.__traceback__))
        except Exception:
            pass
        for key, value in list(getattr(exc, "__dict__", {}).items()):
            rendered_parts.append(f"{key}={value!r}")
        # Also scan the exception's context/cause chains' rendered text, but
        # NOT via the original object's __dict__ (scrubbed output has none).
        notes = getattr(exc, "__notes__", None)
        if notes:
            rendered_parts.extend(repr(n) for n in notes)
        cause = getattr(exc, "__cause__", None)
        context = getattr(exc, "__context__", None)
        if cause is not None:
            try:
                rendered_parts.extend([str(cause), repr(cause)])
            except Exception:
                rendered_parts.append("<cause-unrenderable>")
        if context is not None:
            try:
                rendered_parts.extend([str(context), repr(context)])
            except Exception:
                rendered_parts.append("<context-unrenderable>")
        self.assertNotIn(sentinel, "\n".join(rendered_parts))

    def test_scrub_replaces_original_when_custom_str_leaks_secret(self):
        sentinel = "SENTINEL_CUSTOM_STR_LEAK"

        class LeakyStrError(Exception):
            def __str__(self):
                return f"leak:{self.payload}"

        exc = LeakyStrError("safe")
        exc.payload = {"Authorization": sentinel}

        safe = _scrub_transport_exception(exc)

        self.assertIsNot(safe, exc)
        self.assertEqual(getattr(safe, "args", ()), ("scrubbed transport failure",))
        self._assert_no_sentinel_anywhere(safe, sentinel)

    def test_scrub_replaces_original_when_custom_repr_leaks_secret(self):
        sentinel = "SENTINEL_CUSTOM_REPR_LEAK"

        class LeakyReprError(Exception):
            def __repr__(self):
                return f"<LeakyReprError payload={self.payload!r}>"

        exc = LeakyReprError("safe")
        exc.payload = sentinel

        safe = _scrub_transport_exception(exc)

        self.assertIsNot(safe, exc)
        self.assertEqual(getattr(safe, "args", ()), ("scrubbed transport failure",))
        self._assert_no_sentinel_anywhere(safe, sentinel)

    def test_scrub_replaces_original_when_sensitive_attr_exists_but_args_clean(self):
        sentinel = "SENTINEL_ATTR_CLEAN_ARGS"

        class AttrOnlyError(Exception):
            pass

        exc = AttrOnlyError("safe-message")
        exc.response = type("R", (), {"text": sentinel, "headers": {"X": sentinel}})()

        safe = _scrub_transport_exception(exc)

        self.assertIsNot(safe, exc)
        self._assert_no_sentinel_anywhere(safe, sentinel)

    def test_scrub_replaces_original_when_notes_contain_sentinel(self):
        sentinel = "SENTINEL_NOTES_ONLY"
        exc = ValueError("safe")
        exc.__notes__ = [f"note={sentinel}"]
        safe = _scrub_transport_exception(exc)

        self.assertIsNot(safe, exc)
        self.assertEqual(getattr(safe, "__notes__", None) or [], [])
        self._assert_no_sentinel_anywhere(safe, sentinel)

    def test_scrub_replaces_original_when_chained_cause_or_context_contains_sentinel(self):
        sentinel = "SENTINEL_CHAINED_SECRET"
        cause = RuntimeError(f"cause-{sentinel}")
        context = ValueError(f"context-{sentinel}")
        exc = RuntimeError("safe-top")
        exc.__cause__ = cause
        exc.__context__ = context
        exc.__suppress_context__ = False

        safe = _scrub_transport_exception(exc)

        self.assertIsNot(safe, exc)
        self.assertIsNone(safe.__cause__)
        self.assertIsNone(safe.__context__)
        self.assertTrue(safe.__suppress_context__)
        self._assert_no_sentinel_anywhere(safe, sentinel)

    def test_scrubbed_exception_traceback_format_has_no_sentinel(self):
        sentinel = "SENTINEL_TRACEBACK_FMT"

        class LeakyStrError(Exception):
            def __str__(self):
                return self.payload

        exc = LeakyStrError("safe")
        exc.payload = sentinel
        try:
            raise exc
        except LeakyStrError as caught:
            safe = _scrub_transport_exception(caught)
            try:
                raise safe from None
            except Exception as raised_safe:
                formatted = "".join(traceback.format_exception(type(raised_safe), raised_safe, raised_safe.__traceback__))

        self.assertNotIn(sentinel, formatted)
        # `safe` was raised inside `except LeakyStrError`, so Python re-attached
        # __context__ to it. The scrubber contract covers the object at scrub
        # time; re-scrubbing must yield a clean object again.
        rescrubbed = _scrub_transport_exception(safe)
        self.assertNotIn(sentinel, "".join(traceback.format_exception_only(type(rescrubbed), rescrubbed)))
        self.assertNotIn(sentinel, str(rescrubbed))


    def test_scrub_replaces_when_custom_str_reads_closure_not_dict(self):
        sentinel = "SENTINEL_CLOSURE_STR_LEAK"

        def make():
            payload = {"Authorization": sentinel}

            class ClosureLeaky(Exception):
                def __str__(self):
                    return payload["Authorization"]

            return ClosureLeaky("safe")

        exc = make()
        safe = _scrub_transport_exception(exc)
        self.assertIsNot(safe, exc)
        self._assert_no_sentinel_anywhere(safe, sentinel)

    def test_scrub_replaces_when_payload_hidden_behind_property(self):
        sentinel = "SENTINEL_PROPERTY_LEAK"

        class PropertyLeaky(Exception):
            def __init__(self, secret):
                super().__init__("safe")
                self._secret = secret

            @property
            def payload(self):
                return self._secret

            def __str__(self):
                return self.payload

        exc = PropertyLeaky(sentinel)
        safe = _scrub_transport_exception(exc)
        self.assertIsNot(safe, exc)
        self._assert_no_sentinel_anywhere(safe, sentinel)

    def test_scrub_replaces_when_custom_str_clean_but_notes_leak(self):
        sentinel = "SENTINEL_STR_CLEAN_NOTES_LEAK"

        class CleanStrLeakyNotes(Exception):
            def __str__(self):
                return "clean"

        exc = CleanStrLeakyNotes("safe")
        exc.__notes__ = [sentinel]
        safe = _scrub_transport_exception(exc)
        self.assertIsNot(safe, exc)
        self._assert_no_sentinel_anywhere(safe, sentinel)

    def test_scrub_replaces_malformed_notte_with_sensitive_headers(self):
        sentinel = "SENTINEL_MALFORMED_HEADERS"
        from availability.sources.justwatch_transport import _MalformedNotteResponse

        exc = _MalformedNotteResponse(503, {"Authorization": sentinel})
        safe = _scrub_transport_exception(exc, scrub_args=False)
        self.assertIsNot(safe, exc)
        self.assertNotIn(sentinel, str(safe))
        self.assertNotIn(sentinel, repr(safe))
        self.assertEqual(getattr(safe, "__notes__", None) or [], [])
        self.assertIsNone(safe.__cause__)
        self.assertIsNone(safe.__context__)

    def test_scrub_replaces_when_cause_chain_leaks_via_custom_str(self):
        sentinel = "SENTINEL_CAUSE_CUSTOM_STR"

        class CauseLeaky(Exception):
            def __str__(self):
                return self.payload

        cause = CauseLeaky("safe")
        cause.payload = sentinel
        exc = ValueError("safe-top")
        exc.__cause__ = cause
        safe = _scrub_transport_exception(exc)
        self.assertIsNot(safe, exc)
        self._assert_no_sentinel_anywhere(safe, sentinel)

    def test_scrub_preserves_identity_only_for_safe_static_message(self):
        exc = ValueError("JustWatch refused the request with HTTP 429")
        safe = _scrub_transport_exception(exc, scrub_args=False)
        self.assertIs(safe, exc)
        self.assertEqual(safe.args, ("JustWatch refused the request with HTTP 429",))

    def test_scrub_replaces_nonstatic_message_even_for_std_exception(self):
        sentinel = "SENTINEL_NONSTATIC_MSG"
        exc = ValueError(sentinel)
        safe = _scrub_transport_exception(exc, scrub_args=False)
        self.assertIsNot(safe, exc)
        self._assert_no_sentinel_anywhere(safe, sentinel)


class JustWatchNotteNoRetryTests(SimpleTestCase):
    def test_retryable_status_does_not_reinvoke_notte(self):
        calls = []

        def post(*args, **kwargs):
            calls.append((args, kwargs))
            return type("Response", (), {"status_code": 503, "headers": {}, "text": ""})()

        client = JustWatchClient(http_post=post, retries=3, sleeper=lambda _delay: None)
        with mock.patch.dict(os.environ, {"AVAILABILITY_EGRESS": "notte"}):
            with self.assertRaises(JustWatchTransportError):
                client._execute({"query": "offline"}, "offline")
        self.assertEqual(len(calls), 1)

    def test_direct_transport_retains_bounded_retries(self):
        calls = []

        def post(*args, **kwargs):
            calls.append((args, kwargs))
            return type("Response", (), {"status_code": 503, "headers": {}, "text": ""})()

        client = JustWatchClient(http_post=post, retries=3, sleeper=lambda _delay: None)
        with mock.patch.dict(os.environ, {"AVAILABILITY_EGRESS": "direct"}):
            with self.assertRaises(JustWatchTransportError):
                client._execute({"query": "offline"}, "offline")
        self.assertEqual(len(calls), 3)


class JustWatchGraphQLErrorMalformedTests(SimpleTestCase):
    def test_page_too_large_handles_valid_string_messages(self):
        err = JustWatchGraphQLError([{"message": "page too large"}])
        self.assertTrue(err.page_too_large)

    def test_page_too_large_handles_malformed_error_entries(self):
        cases = [
            None,
            [None],
            [{"message": None}],
            [{}],
            [{"message": 123}],
            [{"message": True}],
            [{"message": False}],
            [{"message": ["bad"]}],
            [{"message": {"nested": "bad"}}],
            ["not-a-dict"],
            [123, False, {"message": None}],
            {"unexpected": "shape"},  # non-list container without message
            {"message": 123},         # non-list container with non-string message
        ]
        for errors in cases:
            with self.subTest(errors=errors):
                err = JustWatchGraphQLError(errors)
                self.assertFalse(err.page_too_large)

    def test_page_too_large_detects_valid_marker_among_malformed_entries(self):
        errors = [None, {"message": 1}, {"message": "operation has complexity 9 exceeds the limit 1"}]
        self.assertTrue(JustWatchGraphQLError(errors).page_too_large)

    def test_page_too_large_does_not_raise_on_mixed_unvalidated_types(self):
        errors = [object(), b"bytes", 3.14, {"message": object()}]
        self.assertFalse(JustWatchGraphQLError(errors).page_too_large)




class ExceptionSanitizationSafetyTests(SimpleTestCase):
    secret = "SYNTHETIC_SENTINEL_SHOULD_NOT_LEAK"

    def _assert_no_secret(self, exc):
        rendered = "".join(traceback.format_exception(exc))
        self.assertNotIn(self.secret, rendered)
        self.assertNotIn(self.secret, str(exc))
        self.assertNotIn(self.secret, repr(exc))
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)

    def test_scrub_returns_safe_replacement_when_args_read_only(self):
        class ReadOnlyArgs(Exception):
            @property
            def args(self):
                return (self._secret,)
            @args.setter
            def args(self, value):
                raise AttributeError("read-only")
            def __init__(self, secret):
                self._secret = secret

        exc = ReadOnlyArgs(self.secret)
        safe = _scrub_transport_exception(exc)
        self.assertIsNot(safe, exc)
        self._assert_no_secret(safe)
        self.assertEqual(safe.args, ("scrubbed transport failure",))

    def test_scrub_clears_chaining_and_traceback(self):
        try:
            try:
                raise ValueError(self.secret)
            except ValueError as inner:
                raise JustWatchTransportError(self.secret) from inner
        except JustWatchTransportError as exc:
            original = exc

        safe = _scrub_transport_exception(original)
        self._assert_no_secret(safe)
        self.assertIsNone(safe.__traceback__)
        self.assertTrue(safe.__suppress_context__)

    def test_scrub_clears_custom_attributes(self):
        exc = JustWatchTransportError(self.secret)
        exc.request = self.secret
        exc.response = {"body": self.secret}
        exc.body = self.secret
        exc.headers = {"Authorization": self.secret}
        exc.detail = self.secret
        exc.custom_payload = {"token": self.secret}
        safe = _scrub_transport_exception(exc)
        self._assert_no_secret(safe)
        for attr in ("request", "response", "body", "headers", "detail", "custom_payload"):
            self.assertIsNone(getattr(safe, attr, None))

    def test_scrub_never_returns_unsanitized_original_when_custom_str_leaks(self):
        class Leaky(Exception):
            def __init__(self, secret):
                super().__init__("safe")
                self._secret = secret
            def __str__(self):
                return self._secret

        exc = Leaky(self.secret)
        safe = _scrub_transport_exception(exc)
        # either sanitized in place (unlikely) or replaced; must not leak
        self._assert_no_secret(safe)
        if safe is exc:
            # then str() must not leak
            self.assertNotIn(self.secret, str(safe))

    def test_scrub_logs_do_not_require_original_secret(self):
        exc = JustWatchTransportError(self.secret)
        exc.body = self.secret
        safe = _scrub_transport_exception(exc)
        with self.assertLogs("availability.tests", level="ERROR") as logs:
            logging.getLogger("availability.tests").error("transport failed: %s", safe)
        joined = "\n".join(logs.output)
        self.assertNotIn(self.secret, joined)

    def test_scrub_handles_unusual_arg_objects(self):
        class Weird:
            def __repr__(self):
                return self.secretish
            secretish = "SYNTHETIC_SENTINEL_SHOULD_NOT_LEAK"
        exc = JustWatchTransportError(Weird())
        safe = _scrub_transport_exception(exc)
        self._assert_no_secret(safe)

class RetryAfterSafetyTests(SimpleTestCase):
    def test_retry_after_headers_accepts_safe_values(self):
        from django.utils import timezone
        now = timezone.now()
        cases = [
            ("30", {"Retry-After": "30"}),
            (30, {"Retry-After": "30"}),
            (30.0, {"Retry-After": "30"}),
            ("1.9", {"Retry-After": "1"}),  # fractional truncated safely
            (1.5, {"Retry-After": "1"}),
        ]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(_retry_after_headers({"Retry-After": value}), expected)

    def test_retry_after_headers_rejects_unsafe_or_malformed_values(self):
        bad = [
            None, "", "   ", "-1", -1, "-0.1", "nan", "NaN", "inf", "-inf", "Infinity",
            "1e3", "999999999999999999999999999999", 10**30, float("nan"), float("inf"),
            float("-inf"), True, False, [], {}, object(), "Wed, 21 Oct 2015 07:28:00",  # missing tz
            "not-a-date",
        ]
        for value in bad:
            with self.subTest(value=value):
                self.assertEqual(_retry_after_headers({"Retry-After": value}), {})

    def test_retry_after_headers_accepts_http_date_with_timezone(self):
        self.assertEqual(
            _retry_after_headers({"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"}),
            {"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"},
        )

    def test_retry_until_bounds_and_falls_back_safely(self):
        from django.utils import timezone
        from availability.sources.justwatch_transport import _retry_until, _MAX_RETRY_AFTER_SECONDS

        now = timezone.now()
        # valid numeric
        self.assertEqual(_retry_until("30", now), now + timedelta(seconds=600))
        self.assertEqual(_retry_until("700", now), now + timedelta(seconds=700))
        # http date
        dt = _retry_until("Wed, 21 Oct 2015 07:28:00 GMT", now)
        self.assertGreaterEqual(dt, now + timedelta(minutes=10))
        # malformed/unsafe fall back to 10 minutes, never raise
        bad = [None, "", "abc", "-1", -999, "nan", "inf", "-inf", "1e3", 10**30,
               float("nan"), float("inf"), float("-inf"), True, False, [], {}, object(),
               "Wed, 21 Oct 2015 07:28:00", "999999999999999999999999999"]
        for value in bad:
            with self.subTest(value=value):
                result = _retry_until(value, now)
                self.assertEqual(result, now + timedelta(minutes=10))

    def test_retry_until_rejects_excessive_delay(self):
        from django.utils import timezone
        from availability.sources.justwatch_transport import _retry_until, _MAX_RETRY_AFTER_SECONDS

        now = timezone.now()
        too_large = str(_MAX_RETRY_AFTER_SECONDS + 1)
        self.assertEqual(_retry_until(too_large, now), now + timedelta(minutes=10))
        self.assertEqual(_retry_until(_MAX_RETRY_AFTER_SECONDS, now), now + timedelta(seconds=_MAX_RETRY_AFTER_SECONDS))
