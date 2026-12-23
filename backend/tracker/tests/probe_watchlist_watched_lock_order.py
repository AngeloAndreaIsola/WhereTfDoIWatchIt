"""#112 exploratory probe — lock order of watchlist add against mark-watched.

Not part of the suite: the file name falls outside test discovery. Run it by name:

    python manage.py test tracker.tests.probe_watchlist_watched_lock_order

Both real endpoints run on their own PostgreSQL sessions. One is paused inside
its transaction and released only once ``pg_blocking_pids`` shows the other
waiting on it. Each scenario prints a ``LOCK_ORDER`` line with the observed wait
edges and any error the views caught.

When mark-watched wrote personal state before touching the Movie row, two
scenarios here failed with SQLSTATE 40P01: add waited on the personal row's
unique key, and mark waited at COMMIT on the deferred Movie foreign key. Both
endpoints now lock the Movie first, so the second request always waits there.
"""
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import date
from time import monotonic
from unittest.mock import patch

from django.db import connection, connections
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from rest_framework.test import APIClient

from tracker import views
from tracker.models import (
    Movie, MovieWatchEvent, UserMovieData, WatchlistItem,
)
from tracker.services import enrichment, refresh_requests
from tracker.services.identity_revisions import current_revision

from .test_publication_concurrency import TIMEOUT, _backend_pid, _details

WATCHED = {"watched_date": "2024-01-15"}


def _describe(error):
    cause = error.__cause__ or error
    diag = getattr(cause, "diag", None)
    return {
        "type": type(cause).__name__,
        "sqlstate": getattr(cause, "sqlstate", None),
        # For a deadlock, PostgreSQL lists here who waited for whom.
        "detail": getattr(diag, "message_detail", None),
    }


@skipUnlessDBFeature("has_select_for_update")
class WatchlistWatchedLockOrderProbe(TransactionTestCase):
    def setUp(self):
        self.session = threading.local()
        self.errors = {}

    def make_title(self):
        movie = Movie.objects.create(tmdb_id=999, title="Placeholder")
        current_revision(movie)
        return movie

    def schema(self):
        tables = [
            model._meta.db_table
            for model in (UserMovieData, WatchlistItem, MovieWatchEvent)
        ]
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT c.relname, k.contype, k.condeferrable, k.condeferred, "
                "pg_get_constraintdef(k.oid) FROM pg_constraint k "
                "JOIN pg_class c ON c.oid = k.conrelid "
                "WHERE c.relname = ANY(%s) AND k.contype IN ('f', 'u') ORDER BY 1, 2, 5",
                [tables],
            )
            constraints = [
                dict(zip(("table", "type", "deferrable", "initially_deferred", "definition"), row))
                for row in cursor.fetchall()
            ]
            cursor.execute("SHOW deadlock_timeout")
            deadlock_timeout = cursor.fetchone()[0]
        return {
            "constraints": constraints,
            "atomic_requests": connection.settings_dict.get("ATOMIC_REQUESTS"),
            "deadlock_timeout": deadlock_timeout,
        }

    def observe(self, pids, edges):
        """Record the current wait edges; return the sessions that are blocked."""
        names = {pid: name for name, pid in pids.items()}
        blocked = set()
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pid, wait_event_type, wait_event, query, pg_blocking_pids(pid) "
                "FROM pg_stat_activity WHERE pid = ANY(%s)",
                [list(names)],
            )
            for pid, kind, event, query, blockers in cursor.fetchall():
                for blocker in blockers:
                    blocked.add(names[pid])
                    edge = f"{names[pid]}->{names.get(blocker, 'other')}"
                    wait = {"wait": f"{kind}:{event}", "query": query[:240]}
                    if wait not in edges.setdefault(edge, []):
                        edges[edge].append(wait)
        return blocked

    def race(self, scenario, *, holder, pause_on, fail=False, mark_user=None, search_only=False):
        """Pause *holder* before it calls *pause_on*, then run the other request."""
        other = "add" if holder == "mark" else "mark"
        paused, resume = threading.Event(), threading.Event()
        pids, edges = {}, {}
        target, attribute = pause_on
        real = getattr(target, attribute)

        def hook(*args, **kwargs):
            if getattr(self.session, "name", None) == holder and not paused.is_set():
                paused.set()
                if not resume.wait(TIMEOUT):
                    raise AssertionError("holder was never resumed")
                if fail:
                    raise RuntimeError("forced rollback")
            return real(*args, **kwargs)

        def record(message, *args, **kwargs):
            error = sys.exc_info()[1]
            if error is not None:
                self.errors.setdefault(self.session.name, []).append(_describe(error))

        def mark():
            client = APIClient()
            url = "/api/watched/999/" + ("?content_type=movie" if search_only else "")
            if mark_user is None:
                return client.post(url, data=WATCHED, format="json")
            # The add endpoint is fixed to user 1; only mark-watched follows this setting.
            with override_settings(WTDW_LEGACY_OWNER_ID=mark_user):
                return client.post(url, data=WATCHED, format="json")

        def add():
            return APIClient().post("/api/watchlist/add/", data={"tmdb_id": 999}, format="json")

        def run(name):
            self.session.name = name
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                    cursor.execute("SET statement_timeout = '10s'")
                pids[name] = _backend_pid()
                return {"mark": mark, "add": add}[name]().status_code
            finally:
                connections.close_all()

        metadata = {
            "title": "Searched", "year": 2001, "poster_path": "", "overview": "",
        }
        with ExitStack() as patches:
            patches.enter_context(patch.object(target, attribute, side_effect=hook))
            patches.enter_context(patch.object(views.logger, "exception", side_effect=record))
            patches.enter_context(
                patch.object(refresh_requests.logger, "exception", side_effect=record),
            )
            patches.enter_context(
                patch.object(views, "searched_title_metadata", return_value=metadata),
            )
            client = patches.enter_context(patch.object(enrichment, "TMDbClient"))
            client.return_value.details.return_value = _details()

            tick = threading.Event()
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = {holder: pool.submit(run, holder)}
                try:
                    if not paused.wait(TIMEOUT):
                        futures[holder].result(timeout=0)
                        self.fail("holder never reached its pause point")
                    futures[other] = pool.submit(run, other)
                    deadline = monotonic() + TIMEOUT
                    while True:
                        self.observe(pids, edges)
                        if f"{other}->{holder}" in edges:
                            break
                        self.assertFalse(futures[other].done(), "second request never waited")
                        self.assertLess(monotonic(), deadline, "second request made no progress")
                        tick.wait(0.01)
                finally:
                    resume.set()
                deadline = monotonic() + TIMEOUT
                while not all(future.done() for future in futures.values()):
                    self.observe(pids, edges)
                    self.assertLess(monotonic(), deadline, "requests never finished")
                    tick.wait(0.01)
            statuses = {name: future.result() for name, future in futures.items()}

        result = {
            "scenario": scenario,
            "statuses": statuses,
            "wait_edges": edges,
            "errors": self.errors,
            "rows": {
                "movies": Movie.objects.count(),
                "personal_users": sorted(UserMovieData.objects.values_list("user_id", flat=True)),
                "memberships": WatchlistItem.objects.count(),
                "watch_events": MovieWatchEvent.objects.count(),
            },
            "schema": self.schema(),
        }
        print("LOCK_ORDER " + json.dumps(result, sort_keys=True, default=str))
        return result

    def assert_outcome(self, result, *, failed=None, users=(1,)):
        # The only error allowed is the rollback a scenario forces.
        errors = {
            name: [(error["type"], error["sqlstate"]) for error in found]
            for name, found in result["errors"].items()
        }
        self.assertEqual(
            errors, {failed: [("RuntimeError", None)]} if failed else {}, result["errors"],
        )
        # Every wait is for the Movie row, or for its unique key while being created.
        for waits in result["wait_edges"].values():
            for wait in waits:
                self.assertIn(f'"{Movie._meta.db_table}"', wait["query"])
        expected = {"add": 201, "mark": 200}
        if failed:
            expected[failed] = 502
        self.assertEqual(result["statuses"], expected, result["errors"])
        self.assertEqual(result["rows"]["personal_users"], list(users))
        self.assertEqual(result["rows"]["memberships"], 0 if failed == "add" else 1)
        self.assertEqual(result["rows"]["watch_events"], 0 if failed == "mark" else 1)
        marker = max(users)  # user 2 when the two requests act for different users
        watched = list(
            UserMovieData.objects.filter(is_watched=True)
            .values_list("user_id", "watched_date")
        )
        self.assertEqual(
            watched, [] if failed == "mark" else [(marker, date(2024, 1, 15))],
        )
        if failed != "mark":
            self.assertEqual(MovieWatchEvent.objects.get().user_id, marker)

    # Pause points: each is the next call the holder makes after the state named.
    mark_holds_personal = (MovieWatchEvent.objects, "update_or_create")
    add_holds_movie = (UserMovieData.objects, "get_or_create")
    add_holds_personal = (views, "request_availability_refresh")

    def test_mark_inserts_personal_row_then_add_takes_the_movie(self):
        self.make_title()
        self.assert_outcome(self.race(
            "mark_first_new_personal", holder="mark", pause_on=self.mark_holds_personal,
        ))

    def test_add_takes_the_movie_then_mark_inserts_personal_row(self):
        self.make_title()
        self.assert_outcome(self.race(
            "add_holds_movie_new_personal", holder="add", pause_on=self.add_holds_movie,
        ))

    def test_add_inserts_personal_row_first(self):
        self.make_title()
        self.assert_outcome(self.race(
            "add_first_new_personal", holder="add", pause_on=self.add_holds_personal,
        ))

    def test_existing_personal_row_mark_first(self):
        UserMovieData.objects.create(user_id=1, movie=self.make_title())
        self.assert_outcome(self.race(
            "mark_first_existing_personal", holder="mark", pause_on=self.mark_holds_personal,
        ))

    def test_existing_personal_row_add_first(self):
        UserMovieData.objects.create(user_id=1, movie=self.make_title())
        self.assert_outcome(self.race(
            "add_first_existing_personal", holder="add", pause_on=self.add_holds_personal,
        ))

    def test_different_users_mark_first(self):
        self.make_title()
        self.assert_outcome(self.race(
            "mark_first_different_users", holder="mark",
            pause_on=self.mark_holds_personal, mark_user=2,
        ), users=(1, 2))

    def test_different_users_add_first(self):
        self.make_title()
        self.assert_outcome(self.race(
            "add_first_different_users", holder="add",
            pause_on=self.add_holds_personal, mark_user=2,
        ), users=(1, 2))

    def test_search_only_title_created_by_mark_first(self):
        self.assert_outcome(self.race(
            "mark_first_search_only", holder="mark",
            pause_on=self.mark_holds_personal, search_only=True,
        ))

    def test_mark_rolls_back_while_add_waits(self):
        self.make_title()
        self.assert_outcome(self.race(
            "mark_rolls_back", holder="mark", pause_on=self.mark_holds_personal, fail=True,
        ), failed="mark")

    def test_add_rolls_back_while_mark_waits(self):
        self.make_title()
        self.assert_outcome(self.race(
            "add_rolls_back", holder="add", pause_on=self.add_holds_personal, fail=True,
        ), failed="add")
