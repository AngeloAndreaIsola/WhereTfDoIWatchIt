"""#112 — mark watched writes only for the ownership it captured; wrong TMDb answers.

The interleavings run the request on its own PostgreSQL session and pause it
while the test session commits a change.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from time import monotonic
from unittest.mock import patch

import requests
from django.db import connection, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature
from rest_framework.test import APIClient

from tracker import views
from tracker.models import (
    Movie, MovieIdentityAudit, MovieIdentityRevision, MovieWatchEvent,
    RefreshPriority, RefreshRequest, RefreshRequestStatus, UserMovieData, WatchlistItem,
)
from tracker.services import enrichment
from tracker.services.identity_revisions import current_revision

from . import test_manual_edit_concurrency as manual
from .availability_factories import local_offer
from .test_publication_concurrency import (
    TIMEOUT, _backend_pid, _details, _Interleaving, _on_own_connection, _relink, _state,
)
from .test_watchlist_add_ownership import _aba, _add, _provider, _retire

WATCHED = {"watched_date": "2024-01-15"}


def _mark(tmdb_id=999, query=""):
    return APIClient().post(f"/api/watched/{tmdb_id}/{query}", data=WATCHED, format="json")


def _quarantine(movie_pk):
    Movie.objects.filter(pk=movie_pk).update(is_quarantined=True)


def _delete(movie_pk):
    Movie.objects.get(pk=movie_pk).delete()


def _revisions():
    return list(MovieIdentityRevision.objects.order_by("pk").values())


def _watched_rows():
    return (
        list(UserMovieData.objects.order_by("pk").values()),
        list(MovieWatchEvent.objects.order_by("pk").values()),
    )


@contextmanager
def _searched(hook=None):
    """A title known only from recent search; hook() runs as the cache is read."""
    def metadata(tmdb_id, content_type):
        if hook:
            hook()
        return {"title": "Searched", "year": 2001, "poster_path": "", "overview": ""}

    with patch.object(views, "searched_title_metadata", side_effect=metadata):
        yield


class _Assertions:
    def assert_refused(self, response, code, retryable):
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(response.json()["code"], code)
        self.assertIs(response.json()["retryable"], retryable)

    def assert_nothing_recorded(self):
        self.assertFalse(UserMovieData.objects.exists())
        self.assertFalse(MovieWatchEvent.objects.exists())
        self.assertFalse(RefreshRequest.objects.exists())


@skipUnlessDBFeature("has_select_for_update")
class MarkWatchedCaptureTests(_Assertions, _Interleaving):
    def mark_around(self, meanwhile):
        """Mark watched, running meanwhile() between capture and the write."""
        real = views.capture_publication_snapshot

        def work(pause):
            def capture(movie):
                snapshot = real(movie)
                pause()
                return snapshot

            with patch.object(views, "capture_publication_snapshot", side_effect=capture):
                return _mark()

        return self.interleave(work, meanwhile)

    def test_changed_ownership_is_stale_and_records_nothing(self):
        changes = {
            "a_to_b": lambda pk: _relink(pk, 164),
            "aba": _aba,
            "retired": _retire,
            "quarantined": _quarantine,
            "deleted": _delete,
        }
        for name, change in changes.items():
            with self.subTest(change=name):
                Movie.objects.all().delete()
                self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")

                response = self.mark_around(lambda: change(self.movie.pk))

                self.assert_refused(response, "STALE_TITLE_IDENTITY", True)
                self.assert_nothing_recorded()

    def test_stale_mark_leaves_existing_personal_state_and_history_alone(self):
        UserMovieData.objects.create(movie=self.movie, rating=4.0, review="Kept")
        MovieWatchEvent.objects.create(movie=self.movie, rating=4.0)
        before = (
            list(UserMovieData.objects.values()), list(MovieWatchEvent.objects.values()),
        )

        response = self.mark_around(lambda: _aba(self.movie.pk))

        self.assert_refused(response, "STALE_TITLE_IDENTITY", True)
        self.assertEqual(
            (list(UserMovieData.objects.values()), list(MovieWatchEvent.objects.values())),
            before,
        )


@skipUnlessDBFeature("has_select_for_update")
class MarkWatchedLockTests(_Assertions, TransactionTestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")
        current_revision(self.movie)

    def mark_behind_the_movie_lock(self, meanwhile):
        worker = {}
        started = Event()

        def work():
            worker["pid"] = _backend_pid()
            started.set()
            return _mark()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Movie.objects.select_for_update().get(pk=self.movie.pk)
                future = pool.submit(_on_own_connection, work)
                self.assertTrue(started.wait(TIMEOUT), "worker never started")
                manual.MovieRowLockContentionTests.wait_until_blocked(
                    self, worker["pid"], future,
                )
                meanwhile()
            _, response = future.result(timeout=TIMEOUT)
        return response

    def test_mark_holds_no_personal_row_while_waiting_for_the_movie(self):
        def insert_personal_row():
            # Would block on the unique key had mark written its row first.
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '2s'")
            UserMovieData.objects.create(movie=self.movie, rating=4.0)

        response = self.mark_behind_the_movie_lock(insert_personal_row)

        self.assertEqual(response.status_code, 200, response.content)
        row = UserMovieData.objects.get()
        self.assertEqual((row.is_watched, row.rating), (True, 4.0))
        self.assertEqual(MovieWatchEvent.objects.count(), 1)

    def test_mark_waiting_on_the_lock_rejects_changed_ownership(self):
        for change in (lambda pk: _relink(pk, 164), _aba):
            with self.subTest(change=change):
                Movie.objects.all().delete()
                self.setUp()

                response = self.mark_behind_the_movie_lock(lambda: change(self.movie.pk))

                self.assert_refused(response, "STALE_TITLE_IDENTITY", True)
                self.assert_nothing_recorded()


@skipUnlessDBFeature("has_select_for_update")
class MarkWatchedContractTests(_Assertions, TransactionTestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")

    def test_unverifiable_ownership_cannot_be_retried(self):
        _retire(self.movie.pk)

        response = _mark()

        self.assert_refused(response, "TITLE_IDENTITY_UNVERIFIED", False)
        self.assert_nothing_recorded()

    def test_missing_or_quarantined_title_is_not_found(self):
        self.assertEqual(_mark(998).status_code, 404)
        _quarantine(self.movie.pk)
        self.assertEqual(_mark().status_code, 404)
        self.assert_nothing_recorded()

    def test_search_only_title_gets_ownership_and_a_request_for_it(self):
        Movie.objects.all().delete()

        with _searched():
            response = _mark(query="?content_type=movie")

        self.assertEqual(response.status_code, 200, response.content)
        revision = MovieIdentityRevision.objects.get(retired_at=None)
        request = RefreshRequest.objects.get()
        self.assertEqual(
            (request.movie_id, request.identity_revision_id),
            (Movie.objects.get().pk, revision.pk),
        )

    def test_search_only_title_that_appeared_must_be_ownable(self):
        cases = (("retired", _retire, 409), ("quarantined", _quarantine, 404))
        for name, change, expected in cases:
            with self.subTest(change=name):
                Movie.objects.all().delete()

                def appear():
                    change(Movie.objects.create(tmdb_id=999, title="Appeared").pk)

                # The first lookup misses; the row exists by the time of the write.
                with _searched(appear):
                    response = _mark(query="?content_type=movie")

                self.assertEqual(response.status_code, expected, response.content)
                if expected == 409:
                    self.assert_refused(response, "TITLE_IDENTITY_UNVERIFIED", False)
                self.assert_nothing_recorded()

    def test_change_after_commit_queues_nothing_and_the_watch_stands(self):
        changes = {
            "a_to_b": lambda pk: _relink(pk, 164), "aba": _aba, "retired": _retire,
            "quarantined": _quarantine, "deleted": _delete,
        }
        real = views._queue_watched_refresh
        for name, change in changes.items():
            with self.subTest(change=name):
                Movie.objects.all().delete()
                Movie.objects.create(tmdb_id=999, title="Placeholder")
                after_change = []

                def queue(receipt, revision, request):
                    self.assertFalse(connection.in_atomic_block)
                    self.assertEqual(MovieWatchEvent.objects.count(), 1)
                    change(receipt.movie_pk)
                    after_change.append((_revisions(), _watched_rows()))
                    real(receipt, revision, request)

                with patch.object(views, "_queue_watched_refresh", side_effect=queue), \
                        patch.object(views, "request_availability_refresh") as enqueue:
                    response = _mark()

                self.assertEqual(response.status_code, 200, response.content)
                self.assertTrue(response.json()["user_data"]["is_watched"])
                enqueue.assert_not_called()
                self.assertFalse(RefreshRequest.objects.exists())
                # No successor revision, and the fence leaves the watch as it was.
                self.assertEqual([(_revisions(), _watched_rows())], after_change)
                expected = 0 if name == "deleted" else 1
                self.assertEqual(UserMovieData.objects.filter(is_watched=True).count(), expected)
                self.assertEqual(MovieWatchEvent.objects.count(), expected)

    def test_unchanged_ownership_queues_for_the_original_revision(self):
        original = current_revision(self.movie)

        response = _mark()

        self.assertEqual(response.status_code, 200, response.content)
        request = RefreshRequest.objects.get()
        self.assertEqual(
            (request.movie_id, request.identity_revision_id, request.priority),
            (self.movie.pk, original.pk, RefreshPriority.NEW),
        )
        self.assertEqual(MovieIdentityRevision.objects.get().pk, original.pk)

    def test_fresh_title_queues_nothing_and_the_watch_stands(self):
        local_offer(self.movie)

        response = _mark()

        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(RefreshRequest.objects.exists())
        self.assertTrue(UserMovieData.objects.get().is_watched)
        self.assertEqual(MovieWatchEvent.objects.count(), 1)

    def test_enqueue_error_rolls_back_only_the_request(self):
        real = views.request_availability_refresh

        def enqueue_then_fail(*args, **kwargs):
            self.assertIsNotNone(real(*args, **kwargs))
            raise RuntimeError("forced")

        with patch.object(
            views, "request_availability_refresh", side_effect=enqueue_then_fail,
        ), patch.object(views.logger, "exception") as logged:
            response = _mark()

        self.assertEqual(response.status_code, 200, response.content)
        logged.assert_called_once()
        self.assertFalse(RefreshRequest.objects.exists())
        self.assertTrue(UserMovieData.objects.get().is_watched)
        self.assertEqual(MovieWatchEvent.objects.count(), 1)


@skipUnlessDBFeature("has_select_for_update")
class MarkWatchedQueueFenceTests(TransactionTestCase):
    """The postcommit check and enqueue share one Movie row lock."""

    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")
        self.original = current_revision(self.movie)

    def assert_watched(self, response, count=1):
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(UserMovieData.objects.filter(is_watched=True).count(), count)
        self.assertEqual(MovieWatchEvent.objects.count(), count)

    def test_fence_waits_for_an_ownership_change_then_queues_nothing(self):
        changes = {
            "a_to_b": lambda pk: _relink(pk, 164), "aba": _aba, "retired": _retire,
            "quarantined": _quarantine, "deleted": _delete,
        }
        real = views._queue_watched_refresh
        for name, change in changes.items():
            with self.subTest(change=name):
                Movie.objects.all().delete()
                self.setUp()
                paused, resume = Event(), Event()
                worker = {}

                def queue(*args):
                    worker["pid"] = _backend_pid()
                    paused.set()
                    if not resume.wait(TIMEOUT):
                        raise AssertionError("worker was never resumed")
                    real(*args)

                with patch.object(views, "_queue_watched_refresh", side_effect=queue), \
                        patch.object(views, "request_availability_refresh") as enqueue, \
                        ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(_on_own_connection, _mark)
                    try:
                        if not paused.wait(TIMEOUT):
                            future.result(timeout=0)  # surfaces the worker's own error
                            self.fail("worker never paused")
                        with transaction.atomic():
                            Movie.objects.select_for_update().get(pk=self.movie.pk)
                            resume.set()
                            manual.MovieRowLockContentionTests.wait_until_blocked(
                                self, worker["pid"], future,
                            )
                            change(self.movie.pk)
                            revisions = _revisions()
                    finally:
                        resume.set()
                    _, response = future.result(timeout=TIMEOUT)

                self.assert_watched(response, 0 if name == "deleted" else 1)
                enqueue.assert_not_called()
                self.assertFalse(RefreshRequest.objects.exists())
                self.assertEqual(_revisions(), revisions)

    def test_ownership_change_waits_for_the_fenced_enqueue(self):
        # Delete is left out: Movie.delete() does not lock the row before it
        # removes dependents.
        superseded = RefreshRequestStatus.BLOCKED
        changes = {
            "a_to_b": (lambda pk: _relink(pk, 164), superseded),
            "aba": (_aba, superseded),
            "retired": (_retire, superseded),
            "quarantined": (_quarantine, RefreshRequestStatus.PENDING),
        }
        real = views.request_availability_refresh
        for name, (change, expected_status) in changes.items():
            with self.subTest(change=name):
                Movie.objects.all().delete()
                self.setUp()
                paused, resume, started = Event(), Event(), Event()
                pids = {}

                def enqueue(*args, **kwargs):
                    pids["mark"] = _backend_pid()
                    paused.set()
                    if not resume.wait(TIMEOUT):
                        raise AssertionError("worker was never resumed")
                    return real(*args, **kwargs)

                def transition():
                    pids["change"] = _backend_pid()
                    started.set()
                    change(self.movie.pk)

                with patch.object(views, "request_availability_refresh", side_effect=enqueue), \
                        ThreadPoolExecutor(max_workers=2) as pool:
                    marking = pool.submit(_on_own_connection, _mark)
                    try:
                        if not paused.wait(TIMEOUT):
                            marking.result(timeout=0)
                            self.fail("enqueue never reached")
                        changing = pool.submit(_on_own_connection, transition)
                        self.assertTrue(started.wait(TIMEOUT), "transition never started")
                        self.wait_until_blocked_by(pids["change"], pids["mark"], changing)
                    finally:
                        resume.set()
                    _, response = marking.result(timeout=TIMEOUT)
                    changing.result(timeout=TIMEOUT)

                self.assert_watched(response)
                request = RefreshRequest.objects.get()
                self.assertEqual(
                    (request.identity_revision_id, request.status),
                    (self.original.pk, expected_status),
                )

    def wait_until_blocked_by(self, waiter_pid, holder_pid, future):
        deadline = monotonic() + 5
        tick = Event()
        with connection.cursor() as cursor:
            while True:
                cursor.execute("SELECT pg_blocking_pids(%s)", [waiter_pid])
                if holder_pid in cursor.fetchone()[0]:
                    return
                if future.done():
                    future.result()
                    self.fail("ownership changed without waiting for the row lock")
                self.assertLess(monotonic(), deadline, "transition never waited")
                tick.wait(0.01)


@skipUnlessDBFeature("has_select_for_update")
class ProviderIdentityMismatchTests(TransactionTestCase):
    def wrong_answers(self):
        series = _details()
        series.content_type = "series"
        return (_details(998), series)

    def assert_mismatch(self, response):
        self.assertEqual(response.status_code, 502, response.content)
        self.assertEqual(response.json()["code"], "PROVIDER_IDENTITY_MISMATCH")
        self.assertIs(response.json()["retryable"], False)

    def assert_nothing_written(self):
        self.assertFalse(MovieIdentityAudit.objects.exists())
        self.assertFalse(WatchlistItem.objects.exists())
        self.assertFalse(UserMovieData.objects.exists())
        self.assertFalse(RefreshRequest.objects.exists())

    def test_add_creates_no_title(self):
        for details in self.wrong_answers():
            with self.subTest(details=details), _provider(details):
                self.assert_mismatch(_add())
                self.assertFalse(Movie.objects.exists())
                self.assert_nothing_written()

    def test_add_and_link_leave_an_existing_title_unchanged(self):
        movie = Movie.objects.create(tmdb_id=999, title="Placeholder")
        before = _state(movie.pk)
        for details in self.wrong_answers():
            with self.subTest(details=details):
                with _provider(details):
                    self.assert_mismatch(_add())
                with patch.object(views, "TMDbClient") as client:
                    client.return_value.details.return_value = details
                    self.assert_mismatch(APIClient().post(
                        f"/api/movie/{movie.pk}/link-tmdb/",
                        data={"tmdb_id": 999}, format="json",
                    ))
                self.assertEqual(_state(movie.pk), before)
                self.assert_nothing_written()

    def test_watch_redirect_does_not_fall_back_to_the_other_media_type(self):
        not_found = requests.Response()
        not_found.status_code = 404
        missing = requests.HTTPError("404 Client Error", response=not_found)
        wrong_id, wrong_type = self.wrong_answers()
        # The last case is a movie 404 followed by a movie answer from the TV endpoint.
        cases = (([wrong_id], 1), ([wrong_type], 1), ([missing, _details()], 2))

        for answers, fetches in cases:
            with self.subTest(fetches=fetches, answers=answers):
                with _provider(side_effect=answers) as fetch:
                    response = APIClient().get("/api/watch/999/")

                self.assert_mismatch(response)
                self.assertEqual(fetch.call_count, fetches)
                self.assertFalse(Movie.objects.exists())
