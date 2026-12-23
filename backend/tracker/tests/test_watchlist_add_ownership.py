"""#112 — watchlist add associates only with the ownership it resolved.

Each interleaving runs the request on its own PostgreSQL session and pauses it
with Events or Barriers while the test session commits a change.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Event
from time import monotonic
from unittest.mock import patch

import requests
from django.db import connection, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature
from rest_framework.test import APIClient

from tracker import views
from tracker.models import (
    Movie, MovieIdentityAudit, MovieIdentityRevision, RefreshRequest,
    UserMovieData, WatchlistItem,
)
from tracker.services import enrichment
from tracker.services.identity_revisions import current_revision, retire_current_revision

from . import test_manual_edit_concurrency as manual
from .availability_factories import local_offer
from .test_publication_concurrency import (
    TIMEOUT, _backend_pid, _details, _Interleaving, _on_own_connection, _relink, _state,
)


def _add(tmdb_id=999):
    return APIClient().post("/api/watchlist/add/", data={"tmdb_id": tmdb_id}, format="json")


@contextmanager
def _provider(details=None, **kwargs):
    with patch.object(enrichment, "TMDbClient") as client:
        fetch = client.return_value.details
        if kwargs:
            fetch.configure_mock(**kwargs)
        else:
            fetch.return_value = details or _details()
        yield fetch


@contextmanager
def _after_resolve(hook):
    """Run hook() between resolution and association."""
    real = views.resolve_movie_for_association

    def resolve(*args, **kwargs):
        result = real(*args, **kwargs)
        hook()
        return result

    with patch.object(views, "resolve_movie_for_association", side_effect=resolve):
        yield


def _aba(movie_pk):
    _relink(movie_pk, 164)
    _relink(movie_pk, 999)


def _retire(movie_pk):
    retire_current_revision(Movie.objects.get(pk=movie_pk))


class _Assertions:
    def assert_nothing_associated(self):
        self.assertFalse(WatchlistItem.objects.exists())
        self.assertFalse(UserMovieData.objects.exists())
        self.assertFalse(RefreshRequest.objects.exists())
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def assert_stale(self, response):
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(response.json()["code"], "STALE_TITLE_IDENTITY")
        self.assertIs(response.json()["retryable"], True)

    def assert_unverified(self, response):
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(response.json()["code"], "TITLE_IDENTITY_UNVERIFIED")
        self.assertIs(response.json()["retryable"], False)

    def assert_associated(self, movie_pk):
        """One membership, personal row and request, on the active revision."""
        self.assertEqual(WatchlistItem.objects.get().movie_id, movie_pk)
        self.assertEqual(UserMovieData.objects.get().movie_id, movie_pk)
        revision = MovieIdentityRevision.objects.get(movie_id=movie_pk, retired_at=None)
        request = RefreshRequest.objects.get()
        self.assertEqual(
            (request.movie_id, request.identity_revision_id), (movie_pk, revision.pk),
        )


@skipUnlessDBFeature("has_select_for_update")
class OwnershipChangeAfterResolveTests(_Assertions, _Interleaving):
    def add_around(self, meanwhile):
        def work(pause):
            with _provider(), _after_resolve(pause):
                return _add()

        return self.interleave(work, meanwhile)

    def test_changed_ownership_is_stale_and_associates_nothing(self):
        changes = {
            "a_to_b": lambda pk: _relink(pk, 164),
            "aba": _aba,
            "retired": _retire,
            "quarantined": lambda pk: Movie.objects.filter(pk=pk).update(is_quarantined=True),
            "deleted": lambda pk: Movie.objects.get(pk=pk).delete(),
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                Movie.objects.all().delete()
                self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")
                rows = []

                def meanwhile():
                    change(self.movie.pk)
                    rows.append(list(Movie.objects.order_by("pk").values()))

                response = self.add_around(meanwhile)

                self.assert_stale(response)
                self.assert_nothing_associated()
                self.assertEqual(list(Movie.objects.order_by("pk").values()), rows[0])

    def test_relink_during_fetch_is_stale_not_a_gateway_error(self):
        def work(pause):
            def fetch(tmdb_id, content_type="movie"):
                pause()
                return _details()

            with _provider(side_effect=fetch):
                return _add()

        response = self.interleave(work, lambda: _relink(self.movie.pk, 164))

        self.assert_stale(response)
        self.assert_nothing_associated()
        self.assertEqual(_state(self.movie.pk)["overview"], "")


@skipUnlessDBFeature("has_select_for_update")
class AssociationLockContentionTests(_Assertions, TransactionTestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")
        current_revision(self.movie)

    def test_add_waiting_on_the_lock_rejects_changed_ownership(self):
        for change in (lambda pk: _relink(pk, 164), _aba):
            with self.subTest(change=change):
                Movie.objects.all().delete()
                self.setUp()
                resolved, resume = Event(), Event()
                worker = {}

                def hook():
                    resolved.set()
                    if not resume.wait(TIMEOUT):
                        raise AssertionError("worker was never resumed")

                def work():
                    worker["pid"] = _backend_pid()
                    with _provider(), _after_resolve(hook):
                        return _add()

                with ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(_on_own_connection, work)
                    try:
                        self.assertTrue(resolved.wait(TIMEOUT), "worker never resolved")
                        with transaction.atomic():
                            Movie.objects.select_for_update().get(pk=self.movie.pk)
                            change(self.movie.pk)
                            resume.set()
                            manual.MovieRowLockContentionTests.wait_until_blocked(
                                self, worker["pid"], future,
                            )
                    finally:
                        resume.set()
                    _, response = future.result(timeout=TIMEOUT)

                self.assert_stale(response)
                self.assert_nothing_associated()

    def wait_until_all_blocked(self, pids):
        """Each pid waits on a Movie lock, queued behind this session."""
        deadline = monotonic() + 5
        tick = Event()
        holder = _backend_pid()
        with connection.cursor() as cursor:
            while True:
                blockers = {}
                for pid in pids:
                    cursor.execute("SELECT pg_blocking_pids(%s)", [pid])
                    blockers[pid] = set(cursor.fetchone()[0])
                if all(blockers.values()) and holder in set().union(*blockers.values()):
                    break
                self.assertLess(monotonic(), deadline, "requests never waited on the row lock")
                tick.wait(0.01)
            for pid in pids:
                self.assertLessEqual(blockers[pid], {holder, *pids})
                cursor.execute("SELECT query FROM pg_stat_activity WHERE pid = %s", [pid])
                query = cursor.fetchone()[0]
                self.assertIn(Movie._meta.db_table, query)
                self.assertIn("FOR UPDATE", query)

    def test_concurrent_adds_create_one_membership(self):
        both_resolved = Barrier(3, timeout=TIMEOUT)
        resume = Event()
        pids = []

        def hook():
            both_resolved.wait()
            if not resume.wait(TIMEOUT):
                raise AssertionError("worker was never resumed")

        def work():
            pids.append(_backend_pid())
            return _add()

        # Patched once, around both threads: patching is not thread safe.
        with _provider(), _after_resolve(hook):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(_on_own_connection, work) for _ in range(2)]
                try:
                    both_resolved.wait()
                    with transaction.atomic():
                        Movie.objects.select_for_update().get(pk=self.movie.pk)
                        resume.set()
                        self.wait_until_all_blocked(pids)
                finally:
                    resume.set()
                results = [future.result(timeout=TIMEOUT) for future in futures]

        self.assertEqual(len({pid for pid, _ in results} | {_backend_pid()}), 3)
        self.assertCountEqual([response.status_code for _, response in results], [200, 201])
        self.assert_associated(self.movie.pk)


@skipUnlessDBFeature("has_select_for_update")
class WatchlistAddContractTests(_Assertions, _Interleaving):
    def test_tmdb_id_must_be_a_positive_integer_before_any_work(self):
        with _provider() as fetch, patch.object(
            views, "resolve_movie_for_association",
        ) as resolve:
            for tmdb_id in (True, False, 0, -1, 999.0, "999", None, [999]):
                with self.subTest(tmdb_id=tmdb_id):
                    self.assertEqual(_add(tmdb_id).status_code, 400)

        resolve.assert_not_called()
        fetch.assert_not_called()
        self.assertFalse(MovieIdentityRevision.objects.exists())
        self.assert_nothing_associated()

    def test_new_title_is_created_associated_and_then_reused(self):
        Movie.objects.all().delete()

        with _provider():
            first = _add()
            movie = Movie.objects.get()
            self.assertEqual(first.status_code, 201, first.content)
            self.assert_associated(movie.pk)
            second = _add()

        self.assertEqual(second.status_code, 200, second.content)
        self.assert_associated(movie.pk)
        self.assertEqual(Movie.objects.count(), 1)
        self.assertEqual(MovieIdentityRevision.objects.count(), 1)
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_row_appearing_during_fetch_is_owned_without_publishing(self):
        Movie.objects.all().delete()

        def fetch(tmdb_id, content_type="movie"):
            Movie.objects.create(tmdb_id=999, title="Appeared")
            return _details()

        with _provider(side_effect=fetch):
            response = _add()

        self.assertEqual(response.status_code, 201, response.content)
        movie = Movie.objects.get()
        self.assertEqual((movie.title, movie.overview, movie.year), ("Appeared", "", None))
        self.assert_associated(movie.pk)

    def test_appeared_row_that_cannot_be_owned_is_unverified(self):
        Movie.objects.all().delete()

        def fetch(tmdb_id, content_type="movie"):
            _retire(Movie.objects.create(tmdb_id=999, title="Appeared").pk)
            return _details()

        with _provider(side_effect=fetch):
            response = _add()

        self.assert_unverified(response)
        self.assert_nothing_associated()

    def test_appeared_row_relinked_after_resolve_is_not_retargeted(self):
        Movie.objects.all().delete()

        def fetch(tmdb_id, content_type="movie"):
            Movie.objects.create(tmdb_id=999, title="Appeared")
            return _details()

        def relink():
            _relink(Movie.objects.get().pk, 164)

        with _provider(side_effect=fetch), _after_resolve(relink):
            response = _add()

        self.assert_stale(response)
        self.assert_nothing_associated()
        self.assertEqual(list(Movie.objects.values_list("tmdb_id", flat=True)), [164])

    def test_retired_ownership_is_unverified_before_any_fetch(self):
        _retire(self.movie.pk)

        with _provider() as fetch:
            response = _add()

        self.assert_unverified(response)
        fetch.assert_not_called()
        self.assert_nothing_associated()

    def test_existing_membership_keeps_source_and_gains_no_personal_row(self):
        item = WatchlistItem.objects.create(movie=self.movie, source="letterboxd")

        with _provider():
            response = _add()

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["watchlist_item"]["source"], "letterboxd")
        self.assertEqual(list(WatchlistItem.objects.values_list("pk", "source")),
                         [(item.pk, "letterboxd")])
        self.assertFalse(UserMovieData.objects.exists())
        self.assertFalse(RefreshRequest.objects.exists())

    def test_new_membership_keeps_existing_personal_state(self):
        UserMovieData.objects.create(movie=self.movie, is_watched=True, rating=4.0)
        before = list(UserMovieData.objects.values())

        with _provider():
            response = _add()

        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(list(UserMovieData.objects.values()), before)

    def test_fresh_title_is_added_without_a_refresh_request(self):
        local_offer(self.movie)

        with _provider():
            response = _add()

        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(WatchlistItem.objects.count(), 1)
        self.assertEqual(UserMovieData.objects.count(), 1)
        self.assertFalse(RefreshRequest.objects.exists())

    def test_failed_enqueue_does_not_break_the_add(self):
        with _provider(), patch.object(
            RefreshRequest.objects, "get_or_create", side_effect=RuntimeError("queue"),
        ):
            response = _add()

        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(WatchlistItem.objects.count(), 1)
        self.assertEqual(UserMovieData.objects.count(), 1)
        self.assertFalse(RefreshRequest.objects.exists())

    def test_personal_state_failure_rolls_back_the_membership(self):
        with _provider(), patch.object(
            UserMovieData.objects, "get_or_create", side_effect=RuntimeError("personal"),
        ):
            response = _add()

        self.assertEqual(response.status_code, 502, response.content)
        self.assert_nothing_associated()
        # The metadata phase commits on its own.
        self.assertEqual(_state(self.movie.pk)["overview"], "Fetched overview")

    def test_queued_request_does_not_escape_a_rollback(self):
        real = views.request_availability_refresh
        queued = []

        def enqueue_then_fail(*args, **kwargs):
            queued.append(real(*args, **kwargs))
            raise RuntimeError("after enqueue")

        with _provider(), patch.object(
            views, "request_availability_refresh", side_effect=enqueue_then_fail,
        ):
            response = _add()

        self.assertEqual(response.status_code, 502, response.content)
        self.assertIsNotNone(queued[0])
        self.assert_nothing_associated()

    def test_provider_identity_mismatch_creates_and_associates_nothing(self):
        Movie.objects.all().delete()
        series = _details()
        series.content_type = "series"
        for details in (_details(998), series):
            with self.subTest(tmdb_id=details.tmdb_id, content_type=details.content_type):
                with _provider(details):
                    response = _add()

                self.assertEqual(response.status_code, 502, response.content)
                self.assertFalse(Movie.objects.exists())
                self.assert_nothing_associated()

    def test_watch_redirect_tries_series_only_after_an_http_404(self):
        Movie.objects.all().delete()
        unavailable = requests.Response()
        unavailable.status_code = 503
        errors = (
            requests.HTTPError("503 upstream not found", response=unavailable),
            RuntimeError("404 Not Found"),
        )
        for error in errors:
            with self.subTest(error=error):
                with _provider(side_effect=error) as fetch:
                    response = APIClient().get("/api/watch/999/")

                self.assertEqual(response.status_code, 404, response.content)
                self.assertEqual(fetch.call_count, 1)
                self.assertFalse(Movie.objects.exists())
