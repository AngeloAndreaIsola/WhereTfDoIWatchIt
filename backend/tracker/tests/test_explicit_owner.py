"""#96 — code names the person it works for; nothing silently means user 1."""
import ast
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

import tracker
from tracker.models import Movie, Preference, RefreshRequest, WatchlistItem
from tracker.services.owner import legacy_owner_id
from tracker.services.refresh_requests import request_availability_refresh, request_watchlist_refresh

OWNER, SECOND = 9701, 9702
PROCESS = "tracker.management.commands.refresh_availability.process_watchlist_refresh"


class NoDefaultPersonTests(SimpleTestCase):
    def test_no_function_has_a_default_person(self):
        root = Path(tracker.__file__).parent
        found = []
        for path in root.rglob("*.py"):
            if {"tests", "migrations"} & set(path.relative_to(root).parts):
                continue
            for node in ast.walk(ast.parse(path.read_text())):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                args = node.args
                positional = [*args.posonlyargs, *args.args]
                defaults = [
                    *zip(positional[len(positional) - len(args.defaults):], args.defaults),
                    *zip(args.kwonlyargs, args.kw_defaults),
                ]
                found += [
                    f"{path.relative_to(root)}:{node.lineno} {node.name}"
                    for arg, default in defaults
                    if arg.arg in ("user_id", "owner_id")
                    and isinstance(default, ast.Constant) and default.value is not None
                ]
        self.assertEqual(found, [])

    def test_installation_owner(self):
        for configured, expected in ((None, 1), (OWNER, OWNER), (str(OWNER), OWNER)):
            with override_settings(WTDW_LEGACY_OWNER_ID=configured):
                self.assertEqual(legacy_owner_id(), expected)


@override_settings(WTDW_LEGACY_OWNER_ID=OWNER)
class RefreshOwnerTests(TestCase):
    def setUp(self):
        self.movies = [Movie.objects.create(tmdb_id=97000 + i, title=f"Title {i}") for i in range(2)]
        for user_id, country in ((OWNER, "IT"), (SECOND, "FR")):
            Preference.objects.create(user_id=user_id, current_country=country)

    def watch(self, user_id, movie):
        return WatchlistItem.objects.create(user_id=user_id, movie=movie)

    def countries(self):
        return set(RefreshRequest.objects.values_list("movie_id", "country"))

    def test_refresh_all_uses_that_persons_list_and_country(self):
        self.watch(OWNER, self.movies[0])
        self.watch(SECOND, self.movies[1])
        request_watchlist_refresh(SECOND, sources=["streaming_availability"])
        self.assertEqual(self.countries(), {(self.movies[1].pk, "FR")})

    def test_shared_request_without_a_country_uses_the_installation_owners(self):
        request_availability_refresh(self.movies[0])
        self.assertEqual(self.countries(), {(self.movies[0].pk, "IT")})

    def run_daily(self, *left):
        with patch(PROCESS, side_effect=[{"remaining_budget": n, "rate_limited": False} for n in left]) as process:
            call_command("refresh_availability", "--budget", "50", stdout=StringIO())
        return [(call.kwargs["user_id"], call.kwargs["budget"]) for call in process.call_args_list]

    def test_daily_refresh_covers_everyone_within_one_budget(self):
        self.watch(SECOND, self.movies[0])
        self.watch(OWNER, self.movies[0])
        self.watch(OWNER, self.movies[1])
        self.assertEqual(self.run_daily(20, 5), [(OWNER, 50), (SECOND, 20)])
        self.assertEqual(self.run_daily(0), [(OWNER, 50)])

    def test_daily_refresh_ignores_a_list_it_cannot_use(self):
        self.watch(OWNER, self.movies[0])
        self.watch(SECOND, self.movies[1])
        Movie.objects.filter(pk=self.movies[1].pk).update(is_quarantined=True)
        self.assertEqual(self.run_daily(50), [(OWNER, 50)])

    def test_daily_refresh_without_any_watchlist_runs_once_as_the_owner(self):
        self.assertEqual(self.run_daily(50), [(OWNER, 50)])
