"""Offline safety tests for the development-only JustWatch/Notte probe."""

from types import SimpleNamespace
from unittest.mock import patch, sentinel

from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from availability.sources.justwatch_client import GRAPHQL_URL, SEARCH_TITLES_QUERY
from tracker.management.commands.probe_justwatch_passthrough import (
    Command,
    _collect_tmdb_ids,
)


class ProbeIdentityTests(SimpleTestCase):
    def test_graphql_tmdb_strings_and_integers_are_collected(self):
        payload = {
            "data": {"popularTitles": {"edges": [
                {"node": {"content": {"externalIds": {"tmdbId": "550"}}}},
                {"node": {"content": {"externalIds": {"tmdbId": 238}}}},
                {"node": {"content": {"externalIds": {"tmdbId": "n/a"}}}},
            ]}}
        }
        self.assertEqual(_collect_tmdb_ids(payload), {238, 550})

    @patch("tracker.management.commands.probe_justwatch_passthrough.Movie.objects.filter")
    def test_movie_lookup_requires_matching_content_type(self, lookup):
        movie = sentinel.movie
        lookup.return_value.first.return_value = movie
        result = Command()._movie({
            "tmdb_id": 238, "content_type": "series", "title": None, "year": None,
        })
        self.assertIs(result, movie)
        lookup.assert_called_once_with(tmdb_id=238, content_type="series")


class ProbeEgressTests(SimpleTestCase):
    def setUp(self):
        self.command = Command()
        self.movie = SimpleNamespace(title="Fight Club", content_type="movie")
        self.variables = {
            "country": "NL", "first": 20, "offset": None,
            "popularTitlesFilter": {"searchQuery": "Fight Club", "objectTypes": ["MOVIE"]},
            "searchTitlesFilter": {"searchQuery": "Fight Club", "objectTypes": ["MOVIE"]},
        }

    @patch("availability.sources.justwatch_client._requests_post", return_value=sentinel.response)
    def test_raw_diagnostics_use_validated_budgeted_client_path(self, send):
        result = self.command._send_raw_query(
            query=SEARCH_TITLES_QUERY, variables=self.variables,
            movie=self.movie, country="NL",
        )
        self.assertIs(result, sentinel.response)
        send.assert_called_once()
        args, kwargs = send.call_args
        self.assertEqual(args, (GRAPHQL_URL,))
        self.assertEqual(kwargs["json"]["operationName"], "GetSearchTitles")
        self.assertEqual(kwargs["json"]["variables"], self.variables)

    @patch("availability.sources.justwatch_client._requests_post")
    def test_raw_diagnostics_refuse_broad_or_drifting_requests_before_send(self, send):
        variations = [
            ("query { __typename }", self.variables, "NL"),
            (SEARCH_TITLES_QUERY, {**self.variables, "country": "US"}, "NL"),
            (SEARCH_TITLES_QUERY, {**self.variables, "first": 200}, "NL"),
            (SEARCH_TITLES_QUERY, {**self.variables, "offset": 20}, "NL"),
            (SEARCH_TITLES_QUERY, {
                **self.variables,
                "popularTitlesFilter": {"searchQuery": "Other", "objectTypes": ["MOVIE"]},
            }, "NL"),
        ]
        for query, variables, country in variations:
            with self.subTest(variables=variables):
                with self.assertRaises(CommandError):
                    self.command._send_raw_query(
                        query=query, variables=variables, movie=self.movie, country=country,
                    )
        send.assert_not_called()

    @override_settings(DEBUG=False)
    def test_probe_rejects_production_execution(self):
        with self.assertRaisesMessage(CommandError, "local/development-only"):
            self.command.handle(force=False)

    @override_settings(DEBUG=True)
    def test_force_cannot_bypass_guards(self):
        with self.assertRaisesMessage(CommandError, "--force cannot bypass"):
            self.command.handle(force=True)
