"""#112 — manual PATCH fencing and real Movie row-lock contention.

Every mutation under test runs on its own PostgreSQL session while the test
session changes the same title.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic
from unittest.mock import patch

from django.db import connection, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature
from rest_framework.test import APIClient

from tracker import views
from tracker.models import Movie, MovieIdentityAudit, MovieIdentityRevision, UserMovieData
from tracker.services.identity_revisions import current_revision, retire_current_revision

from .test_publication_concurrency import (
    TIMEOUT, _details, _history, _Interleaving, _on_own_connection, _relink,
    _seed_unknown_history, _state,
)


def _patch_movie(body, tmdb_id=999):
    return APIClient().patch(f"/api/movie/{tmdb_id}/", data=body, format="json")


def _retire(movie_pk):
    retire_current_revision(Movie.objects.get(pk=movie_pk))


def _a_to_b(movie_pk):
    _relink(movie_pk, 164)


def _aba(movie_pk):
    _relink(movie_pk, 164)
    _relink(movie_pk, 999)


EDIT = {"title": "Mine", "poster_path": "/mine.jpg", "tmdb_rating": 7.5}


@skipUnlessDBFeature("has_select_for_update")
class ManualPatchConcurrencyTests(_Interleaving):
    def patch_around(self, body, meanwhile):
        """PATCH, running meanwhile() between ownership capture and the lock."""
        real = views.capture_publication_snapshot

        def work(pause):
            def capture(movie):
                snapshot = real(movie)
                pause()
                return snapshot

            with patch.object(views, "capture_publication_snapshot", side_effect=capture):
                return _patch_movie(body)

        return self.interleave(work, meanwhile)

    def test_unrelated_concurrent_metadata_survives(self):
        rows = Movie.objects.filter(pk=self.movie.pk)
        newer = {
            "overview": "Newer overview", "canonical_title": "Canonical",
            "poster_path": "/custom.jpg", "cast": ["Someone"], "runtime_minutes": 90,
        }

        response = self.patch_around({"title": "Mine"}, lambda: rows.update(**newer))

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["poster_path"], "/custom.jpg")
        state = _state(self.movie.pk)
        self.assertEqual({field: state[field] for field in newer}, newer)
        self.assertEqual((state["title"], state["title_is_override"]), ("Mine", True))
        self.assertEqual(MovieIdentityAudit.objects.get().changes, {
            "title": {"old": "Placeholder", "new": "Mine"},
            "title_override": {"old": False, "new": True},
        })

    def test_changes_are_computed_from_the_persisted_row(self):
        rows = Movie.objects.filter(pk=self.movie.pk)

        response = self.patch_around(
            {"title": "Mine"}, lambda: rows.update(title="Newer", title_is_override=True),
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            MovieIdentityAudit.objects.get().changes,
            {"title": {"old": "Newer", "new": "Mine"}},
        )

    def test_value_already_persisted_writes_and_audits_nothing(self):
        rows = Movie.objects.filter(pk=self.movie.pk)

        response = self.patch_around({"title": "Mine"}, lambda: rows.update(title="Mine"))

        self.assertEqual(response.status_code, 200, response.content)
        self.assertIs(response.json()["title_is_override"], False)
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_stale_ownership_is_refused(self):
        # Every mutation and check takes the PK of the row made for its subtest.
        def assert_relinked(movie_pk, captured_pk, tmdb_id, revisions):
            self.assertEqual(Movie.objects.get(pk=movie_pk).tmdb_id, tmdb_id)
            owned = MovieIdentityRevision.objects.filter(movie_id=movie_pk)
            self.assertEqual(owned.count(), revisions)
            self.assertIsNotNone(owned.get(pk=captured_pk).retired_at)
            active = owned.get(retired_at=None)
            self.assertNotEqual(active.pk, captured_pk)
            self.assertEqual(active.tmdb_id, tmdb_id)

        def assert_retired(movie_pk, captured_pk):
            revision = MovieIdentityRevision.objects.get(movie_id=movie_pk)
            self.assertEqual(revision.pk, captured_pk)
            self.assertIsNotNone(revision.retired_at)

        def quarantine(movie_pk):
            self.assertEqual(
                Movie.objects.filter(pk=movie_pk).update(is_quarantined=True), 1,
            )

        def assert_quarantined(movie_pk, captured_pk):
            self.assertIs(Movie.objects.get(pk=movie_pk).is_quarantined, True)

        def delete(movie_pk):
            Movie.objects.get(pk=movie_pk).delete()

        def assert_deleted(movie_pk, captured_pk):
            self.assertFalse(Movie.objects.filter(pk=movie_pk).exists())
            self.assertFalse(MovieIdentityRevision.objects.filter(movie_id=movie_pk).exists())

        changes = {
            "a_to_b": (_a_to_b, lambda pk, old: assert_relinked(pk, old, 164, 2)),
            "aba": (_aba, lambda pk, old: assert_relinked(pk, old, 999, 3)),
            "retired": (_retire, assert_retired),
            "quarantined": (quarantine, assert_quarantined),
            "deleted": (delete, assert_deleted),
        }
        for name, (change, assert_changed) in changes.items():
            with self.subTest(change=name):
                Movie.objects.all().delete()
                self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")
                movie_pk = self.movie.pk
                captured, movies, audits = [], [], []

                def meanwhile():
                    captured.append(
                        MovieIdentityRevision.objects.get(movie_id=movie_pk).pk,
                    )
                    change(movie_pk)
                    assert_changed(movie_pk, captured[0])
                    movies.append(list(Movie.objects.order_by("pk").values()))
                    audits.append(list(MovieIdentityAudit.objects.order_by("pk").values()))

                response = self.patch_around(EDIT, meanwhile)

                self.assertEqual(response.status_code, 409, response.content)
                self.assertIs(response.json()["retryable"], True)
                assert_changed(movie_pk, captured[0])
                self.assertEqual(list(Movie.objects.order_by("pk").values()), movies[0])
                self.assertEqual(
                    list(MovieIdentityAudit.objects.order_by("pk").values()), audits[0],
                )

    def test_change_before_ownership_capture_is_retryable(self):
        real = views.capture_publication_snapshot

        def capture(movie):
            _a_to_b(movie.pk)
            return real(movie)

        with patch.object(views, "capture_publication_snapshot", side_effect=capture):
            response = _patch_movie(EDIT)

        self.assertEqual(response.status_code, 409, response.content)
        self.assertIs(response.json()["retryable"], True)
        self.assertEqual(_state(self.movie.pk)["title"], "Placeholder")
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_edit_is_not_retargeted_to_the_new_owner_of_the_id(self):
        def meanwhile():
            _a_to_b(self.movie.pk)
            Movie.objects.create(tmdb_id=999, title="Successor")

        response = self.patch_around(EDIT, meanwhile)

        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(
            sorted(Movie.objects.values_list("tmdb_id", "title", "poster_path")),
            [(164, "Placeholder", ""), (999, "Successor", "")],
        )
        self.assertFalse(MovieIdentityAudit.objects.exists())


@skipUnlessDBFeature("has_select_for_update")
class ManualPatchContractTests(TransactionTestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")

    def test_valid_edit_returns_and_stores_normalised_values(self):
        Movie.objects.filter(pk=self.movie.pk).update(
            canonical_title="Canonical", overview="Overview",
        )
        UserMovieData.objects.create(user_id=1, movie=self.movie, rating=3.5)
        before = _state(self.movie.pk)
        poster = "https://example.test/custom.jpg"

        response = _patch_movie(
            {"title": "  Mine ", "poster_path": f" {poster} ", "tmdb_rating": "7.5"},
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {
            "tmdb_id": 999, "content_type": "movie", "title": "Mine",
            "title_is_override": True, "poster_path": poster, "tmdb_rating": 7.5,
        })
        self.assertEqual(_state(self.movie.pk), {
            **before, "title": "Mine", "title_is_override": True,
            "poster_path": poster, "tmdb_rating": 7.5,
        })
        self.assertEqual(UserMovieData.objects.get().rating, 3.5)
        self.assertEqual(MovieIdentityAudit.objects.get().changes, {
            "title": {"old": "Placeholder", "new": "Mine"},
            "title_override": {"old": False, "new": True},
            "poster_path": {"old": "", "new": poster},
            "tmdb_rating": {"old": None, "new": 7.5},
        })

    def test_null_is_ignored_and_blank_poster_and_rating_bounds_are_accepted(self):
        Movie.objects.filter(pk=self.movie.pk).update(poster_path="/old.jpg", tmdb_rating=5)

        response = _patch_movie(
            {"title": None, "poster_path": None, "tmdb_rating": None},
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(MovieIdentityAudit.objects.exists())

        for rating in (0, 10):
            with self.subTest(rating=rating):
                response = _patch_movie({"poster_path": "", "tmdb_rating": rating})
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(
                    (response.json()["poster_path"], response.json()["tmdb_rating"]),
                    ("", rating),
                )

    def test_invalid_input_is_400_before_capture(self):
        before = _state(self.movie.pk)
        fields = {
            "title": (5, False, [], {}, "", "   ", "x" * 256, "a\x00b"),
            "poster_path": (5, False, [], {}, "/" + "x" * 255, "/a\x00.jpg"),
            "tmdb_rating": ("high", "", True, [], {}, -1, 10.5, "nan", "inf", 10 ** 400),
        }
        bodies = [{field: value} for field, values in fields.items() for value in values]
        # One bad field rejects the whole request.
        bodies.append({"title": "Valid", "tmdb_rating": "high"})
        bodies += [["title"], "title"]

        for body in bodies:
            with self.subTest(body=body):
                response = _patch_movie(body)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn("error", response.json())

        self.assertEqual(_state(self.movie.pk), before)
        self.assertFalse(MovieIdentityRevision.objects.exists())
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_unlinked_title_is_refused(self):
        unlinked = Movie.objects.create(tmdb_id=0, title="Unlinked")
        before = _state(unlinked.pk)

        response = _patch_movie({"title": "Mine"}, tmdb_id=0)

        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(response.json()["code"], "TITLE_IDENTITY_UNVERIFIED")
        self.assertIs(response.json()["retryable"], False)
        self.assertEqual(_state(unlinked.pk), before)
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_failed_audit_rolls_back_the_edit(self):
        before = _state(self.movie.pk)

        with patch.object(MovieIdentityAudit.objects, "create", side_effect=RuntimeError("audit")):
            with self.assertRaises(RuntimeError):
                _patch_movie(EDIT)

        self.assertEqual(_state(self.movie.pk), before)

    def test_edit_beside_unknown_history_leaves_it_unchanged(self):
        unknown = _seed_unknown_history(self.movie)
        before = _history(unknown)

        response = _patch_movie({"title": "Mine"})

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(MovieIdentityRevision.objects.count(), 2)
        self.assertEqual(_history(unknown), before)


@skipUnlessDBFeature("has_select_for_update")
class MovieRowLockContentionTests(TransactionTestCase):
    def make_movie(self):
        Movie.objects.all().delete()
        movie = Movie.objects.create(tmdb_id=999, title="Placeholder")
        # With a revision in place, a mutation first waits at its publication lock.
        current_revision(movie)
        return movie

    def contend(self, movie, send, change):
        """Hold the row lock, let send() queue behind it, then commit change().

        Returns send()'s result and the title as the lock holder committed it.
        """
        started = Event()
        worker = {}

        def work():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                worker["pid"] = cursor.fetchone()[0]
            started.set()
            return send()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Movie.objects.select_for_update().get(pk=movie.pk)
                change()
                future = pool.submit(_on_own_connection, work)
                self.assertTrue(started.wait(TIMEOUT), "worker never started")
                self.wait_until_blocked(worker["pid"], future)
                self.assertFalse(future.done())
                committed = _state(movie.pk)
            pid, result = future.result(timeout=TIMEOUT)
        self.assertEqual(pid, worker["pid"])
        return result, committed

    def wait_until_blocked(self, worker_pid, future):
        """Poll PostgreSQL until the worker waits on this session's Movie lock."""
        deadline = monotonic() + 5
        tick = Event()
        with connection.cursor() as cursor:
            while True:
                cursor.execute(
                    "SELECT pg_backend_pid(), pg_blocking_pids(%s)", [worker_pid],
                )
                holder_pid, blockers = cursor.fetchone()
                self.assertNotEqual(holder_pid, worker_pid)
                if holder_pid in blockers:
                    break
                if future.done():
                    future.result()  # surfaces the worker's own error
                    self.fail("mutation finished without waiting for the row lock")
                self.assertLess(monotonic(), deadline, "mutation never waited on the row lock")
                tick.wait(0.01)
            cursor.execute("SELECT query FROM pg_stat_activity WHERE pid = %s", [worker_pid])
            waiting_query = cursor.fetchone()[0]
        self.assertIn(Movie._meta.db_table, waiting_query)
        self.assertIn("FOR UPDATE", waiting_query)

    def assert_refused_after_wait(self, send):
        for change in (_a_to_b, _aba):
            with self.subTest(change=change.__name__):
                movie = self.make_movie()

                response, committed = self.contend(
                    movie, lambda: send(movie), lambda: change(movie.pk),
                )

                self.assertEqual(response.status_code, 409, response.content)
                self.assertEqual(_state(movie.pk), committed)
                self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_patch_waiting_on_the_lock_rejects_changed_ownership(self):
        self.assert_refused_after_wait(lambda movie: _patch_movie(EDIT))

    def test_link_waiting_on_the_lock_rejects_changed_ownership(self):
        def send(movie):
            return APIClient().post(
                f"/api/movie/{movie.pk}/link-tmdb/",
                data={"tmdb_id": 999, "title": "Mine"}, format="json",
            )

        with patch("tracker.views.TMDbClient") as client:
            client.return_value.details.return_value = _details()
            self.assert_refused_after_wait(send)

    def test_patch_waiting_on_the_lock_keeps_the_holders_metadata(self):
        movie = self.make_movie()
        rows = Movie.objects.filter(pk=movie.pk)

        response, committed = self.contend(
            movie, lambda: _patch_movie({"title": "Mine"}),
            lambda: rows.update(overview="Held overview"),
        )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            _state(movie.pk), {**committed, "title": "Mine", "title_is_override": True},
        )
