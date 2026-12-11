"""Comprehensive tests for the transport abstraction layer (Task #247 / PR #246)."""

from unittest.mock import Mock, patch
from django.test import TestCase, override_settings

from availability.sources.justwatch_client import SEARCH_TITLES_QUERY, SEASONS_QUERY
from availability.sources.justwatch_transport import (
    TransportResponse,
    DirectHTTPTransport,
    NotteFunctionTransport,
    get_transport,
    post,
)
from availability.sources.base import SourceFetchStopped


class TransportAbstractionTests(TestCase):
    def test_transport_response_validation_numeric_status(self):
        with self.assertRaises(ValueError):
            TransportResponse("invalid", {"data": {}})
        with self.assertRaises(ValueError):
            TransportResponse(0, {"data": {}})

    def test_transport_response_malformed_body(self):
        class BadObj:
            def __repr__(self):
                raise TypeError("cannot serialize")

        with self.assertRaises(ValueError):
            TransportResponse(200, BadObj())

    def test_direct_http_transport_execution(self):
        transport = DirectHTTPTransport()
        request = {
            "destination": "https://apis.justwatch.com/graphql",
            "json_payload": {"query": SEARCH_TITLES_QUERY, "operationName": "GetSearchTitles", "variables": {"country": "NL"}},
            "operation": "search",
        }
        with patch("requests.Session.post") as mock_post:
            mock_post.return_value = Mock(
                status_code=200,
                text='{"data": {"__typename": "Query"}}',
                headers={"Content-Type": "application/json"}
            )
            response = transport._send(request)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"data": {"__typename": "Query"}})
            self.assertEqual(response.transport_identity, "direct")

    def test_direct_http_transport_missing_destination(self):
        transport = DirectHTTPTransport()
        with self.assertRaises(ValueError):
            transport._send({"json_payload": {"query": "{}"}, "operation": "search"})

    def test_direct_http_transport_missing_query(self):
        transport = DirectHTTPTransport()
        with self.assertRaises(ValueError):
            transport._send({"destination": "https://apis.justwatch.com/graphql", "json_payload": {}, "operation": "search"})

    def test_notte_function_transport_execution(self):
        transport = NotteFunctionTransport()
        request = {
            "destination": "https://apis.justwatch.com/graphql",
            "json_payload": {"query": SEARCH_TITLES_QUERY, "operationName": "GetSearchTitles", "variables": {"country": "NL"}},
            "operation": "search",
            "function_id": "09303f5b-32b0-4fc3-8ae9-332838cbc53b",
            "function_version": "v20261201_085723",
        }
        with patch.dict("os.environ", {"NOTTE_API_KEY": "test-key", "NOTTE_API_KEY_FILE": ""}):
            with patch("notte_sdk.NotteClient") as mock_client_cls:
                mock_run = Mock()
                mock_run.result = {"status": 200, "body": {"data": {"__typename": "Query"}}, "headers": {}}
                mock_client_cls.return_value.Function.return_value.run.return_value = mock_run

                response = transport._send(request)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"data": {"__typename": "Query"}})
            self.assertEqual(response.transport_identity, "notte")

    def test_notte_function_transport_malformed_result(self):
        transport = NotteFunctionTransport()
        request = {
            "destination": "https://apis.justwatch.com/graphql",
            "json_payload": {"query": SEARCH_TITLES_QUERY, "operationName": "GetSearchTitles", "variables": {"country": "NL"}},
            "operation": "search",
        }
        with patch.dict("os.environ", {"NOTTE_API_KEY": "test-key", "NOTTE_API_KEY_FILE": ""}):
            with patch("notte_sdk.NotteClient") as mock_client_cls:
                mock_run = Mock()
                mock_run.result = "not-a-dict"
                mock_client_cls.return_value.Function.return_value.run.return_value = mock_run

                with self.assertRaises(SourceFetchStopped):
                    transport._send(request)

    def test_notte_function_transport_non_numeric_status(self):
        transport = NotteFunctionTransport()
        request = {
            "destination": "https://apis.justwatch.com/graphql",
            "json_payload": {"query": SEARCH_TITLES_QUERY, "operationName": "GetSearchTitles", "variables": {"country": "NL"}},
            "operation": "search",
        }
        with patch.dict("os.environ", {"NOTTE_API_KEY": "test-key", "NOTTE_API_KEY_FILE": ""}):
            with patch("notte_sdk.NotteClient") as mock_client_cls:
                mock_run = Mock()
                mock_run.result = {"status": "bad", "body": {}}
                mock_client_cls.return_value.Function.return_value.run.return_value = mock_run

                with self.assertRaises(SourceFetchStopped):
                    transport._send(request)

    @override_settings(DEBUG=False)
    def test_route_selection_explicit_and_env(self):
        # Route selection is explicit and observable; no automatic fallback.
        self.assertIsInstance(get_transport(selected_transport="direct"), DirectHTTPTransport)
        self.assertIsInstance(get_transport(selected_transport="notte"), NotteFunctionTransport)

        # Missing scope fails closed: post() never invents search/NL defaults.
        with self.assertRaises(SourceFetchStopped):
            post("https://apis.justwatch.com/graphql", json={"query": "{}"}, operation="search", countries=None)

        # Unknown route validation
        with self.assertRaises(ValueError):
            get_transport(selected_transport="unknown_transport")

        with override_settings(DEBUG=False):
            with patch.dict("os.environ", {"AVAILABILITY_EGRESS": "unknown_mode"}):
                with self.assertRaises(ValueError):
                    get_transport()
