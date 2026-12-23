"""#112 — first ownership capture and same-ID link titles under concurrency.

Each interleaving runs the code under test on its own PostgreSQL session and
pauses it with Events or Barriers while the test session commits a change.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import patch

from django.db import connection, connections, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from rest_framework.test import APIClient

from tracker import views
from tracker.models import (
    Movie, MovieIdentityAudit, MovieIdentityRevision, RefreshRequest,
    RefreshRequestOutcome, RefreshRequestStatus, TitleAvailabilityCheck,
)
from tracker.services import enrichment
from tracker.services.identity_revisions import (
    capture_current_revision, current_revision, retire_current_revision,
)
from tracker.services.tmdb import TMDbItem

TIMEOUT = 15


def _backend_pid():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        return cursor.fetchone()[0]


def _on_own_connection(work):
    """Run *work* on this thread's session and return (backend pid, result)."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout = '10s'")
            cursor.execute("SET statement_timeout = '10s'")
        return _backend_pid(), work()
    finally:
        connections.close_all()


def _state(movie_pk):
    return Movie.objects.filter(pk=movie_pk).values().get()


def _relink(movie_pk, tmdb_id):
    """Change ownership with the revision lifecycle; the public gate stays shut."""
    with transaction.atomic():
        row = Movie.objects.select_for_update().get(pk=movie_pk)
        retire_current_revision(row)
        row.tmdb_id = tmdb_id
        row.save(update_fields=["tmdb_id"])
        capture_current_revision(row)


def _seed_unknown_history(movie):
    """Give *movie* the unattributed bucket with requests and a check in it."""
    unknown = MovieIdentityRevision.objects.create(
        movie=movie, origin=MovieIdentityRevision.Origin.UNKNOWN,
    )
    now = timezone.now()
    scope = {"movie": movie, "identity_revision": unknown, "country": "NL"}
    RefreshRequest.objects.create(
        **scope, source="justwatch", status=RefreshRequestStatus.PENDING,
        batch=uuid.uuid4(), attempts=1,
    )
    RefreshRequest.objects.create(
        **scope, source="justwatch", status=RefreshRequestStatus.DONE,
        outcome=RefreshRequestOutcome.TITLE_NOT_FOUND, completed_at=now,
    )
    RefreshRequest.objects.create(
        **scope, source="tmdb", status=RefreshRequestStatus.FAILED,
        last_error="upstream", completed_at=now,
    )
    TitleAvailabilityCheck.objects.create(
        movie=movie, identity_revision=unknown, tmdb_id=movie.tmdb_id,
        content_type=movie.content_type, country="NL", source="justwatch",
        last_attempted_at=now, in_progress=True,
    )
    return unknown


def _history(unknown):
    """Every stored field of the unknown bucket and all requests and checks."""
    return (
        MovieIdentityRevision.objects.filter(pk=unknown.pk).values().get(),
        list(RefreshRequest.objects.order_by("pk").values()),
        list(TitleAvailabilityCheck.objects.order_by("pk").values()),
    )


def _details(tmdb_id=999, title="Fetched"):
    return TMDbItem(
        tmdb_id=tmdb_id, title=title, year=2001, content_type="movie",
        overview="Fetched overview", poster_path="/provider.jpg",
    )


class _Interleaving(TransactionTestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")

    def interleave(self, work, meanwhile):
        """Run work(pause) elsewhere and meanwhile() here while it is paused."""
        paused, resume = Event(), Event()

        def pause():
            paused.set()
            if not resume.wait(TIMEOUT):
                raise AssertionError("worker was never resumed")

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_on_own_connection, lambda: work(pause))
            try:
                if not paused.wait(TIMEOUT):
                    future.result(timeout=0)  # surfaces the worker's own error
                    self.fail("worker never paused")
                meanwhile()
            finally:
                resume.set()
            worker_pid, result = future.result(timeout=TIMEOUT)
        self.assertNotEqual(worker_pid, _backend_pid())
        return result


@skipUnlessDBFeature("has_select_for_update")
class FirstOwnershipCaptureTests(_Interleaving):
    def capture_around(self, meanwhile):
        """Capture, running meanwhile() between observation and first capture."""
        real = enrichment._capture_first_revision

        def work(pause):
            movie = Movie.objects.get(pk=self.movie.pk)

            def capture(observed):
                pause()
                return real(observed)

            with patch.object(enrichment, "_capture_first_revision", side_effect=capture):
                return enrichment.capture_publication_snapshot(movie)

        return self.interleave(work, meanwhile)

    def test_delete_after_observation_fails_closed(self):
        self.assertIsNone(self.capture_around(lambda: Movie.objects.get(pk=self.movie.pk).delete()))
        self.assertFalse(MovieIdentityRevision.objects.exists())

    def test_quarantine_after_observation_creates_no_revision(self):
        rows = Movie.objects.filter(pk=self.movie.pk)
        self.assertIsNone(self.capture_around(lambda: rows.update(is_quarantined=True)))
        self.assertFalse(MovieIdentityRevision.objects.exists())

    def test_identity_change_after_observation_creates_no_revision(self):
        rows = Movie.objects.filter(pk=self.movie.pk)
        self.assertIsNone(self.capture_around(lambda: rows.update(tmdb_id=164)))
        self.assertFalse(MovieIdentityRevision.objects.exists())

    def test_retirement_after_observation_is_not_recaptured(self):
        def capture_and_retire():
            retire_current_revision(Movie.objects.get(pk=self.movie.pk))

        self.assertIsNone(self.capture_around(capture_and_retire))
        revision = MovieIdentityRevision.objects.get()
        self.assertIsNotNone(revision.retired_at)

    def test_aba_after_observation_is_not_attached(self):
        def aba():
            current_revision(Movie.objects.get(pk=self.movie.pk))
            _relink(self.movie.pk, 164)
            _relink(self.movie.pk, 999)

        self.assertIsNone(self.capture_around(aba))
        self.assertEqual(MovieIdentityRevision.objects.count(), 3)

    def test_first_revision_created_meanwhile_is_shared(self):
        created = []

        def first_capture():
            created.append(current_revision(Movie.objects.get(pk=self.movie.pk)).pk)

        snapshot = self.capture_around(first_capture)

        self.assertEqual([snapshot.revision_id], created)
        self.assertEqual(MovieIdentityRevision.objects.count(), 1)

    def test_concurrent_first_captures_create_one_revision(self):
        both_observed = Barrier(2, timeout=TIMEOUT)
        real = enrichment._capture_first_revision

        def capture(observed):
            both_observed.wait()
            return real(observed)

        def work():
            return enrichment.capture_publication_snapshot(Movie.objects.get(pk=self.movie.pk))

        with patch.object(enrichment, "_capture_first_revision", side_effect=capture) as first:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(_on_own_connection, work) for _ in range(2)]
                results = [future.result(timeout=TIMEOUT) for future in futures]

        self.assertEqual(first.call_count, 2)
        self.assertEqual(len({pid for pid, _ in results} | {_backend_pid()}), 3)
        revision = MovieIdentityRevision.objects.get()
        self.assertEqual([snapshot.revision_id for _, snapshot in results], [revision.pk] * 2)

    def test_unlinked_identity_is_not_claimed(self):
        unlinked = Movie.objects.create(tmdb_id=0, title="Unlinked")

        self.assertIsNone(enrichment.capture_publication_snapshot(unlinked))

        self.assertFalse(MovieIdentityRevision.objects.exists())

    def test_unknown_history_is_kept_beside_a_new_captured_revision(self):
        unknown = _seed_unknown_history(self.movie)
        before = _history(unknown)

        snapshot = enrichment.capture_publication_snapshot(self.movie)
        outcome = enrichment.sync_movie_fields(self.movie, _details(), snapshot=snapshot)

        self.assertIs(outcome, enrichment.PublicationOutcome.UPDATED)
        captured = MovieIdentityRevision.objects.get(pk=snapshot.revision_id)
        self.assertNotEqual(captured.pk, unknown.pk)
        self.assertEqual(
            (captured.origin, captured.tmdb_id, captured.content_type, captured.retired_at),
            (MovieIdentityRevision.Origin.CAPTURED, 999, "movie", None),
        )
        self.assertEqual(MovieIdentityRevision.objects.count(), 2)
        self.assertEqual(_history(unknown), before)

    def test_concurrent_captures_beside_unknown_history_share_one_revision(self):
        unknown = _seed_unknown_history(self.movie)
        before = _history(unknown)
        both_observed = Barrier(2, timeout=TIMEOUT)
        real = enrichment._capture_first_revision

        def capture(observed):
            both_observed.wait()
            return real(observed)

        def work():
            return enrichment.capture_publication_snapshot(Movie.objects.get(pk=self.movie.pk))

        with patch.object(enrichment, "_capture_first_revision", side_effect=capture):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(_on_own_connection, work) for _ in range(2)]
                results = [future.result(timeout=TIMEOUT) for future in futures]

        self.assertEqual(len({pid for pid, _ in results}), 2)
        captured = MovieIdentityRevision.objects.exclude(pk=unknown.pk).get()
        self.assertEqual([snapshot.revision_id for _, snapshot in results], [captured.pk] * 2)
        self.assertEqual(_history(unknown), before)

    def test_known_revision_retired_after_observation_beside_unknown_is_refused(self):
        unknown = _seed_unknown_history(self.movie)
        before = _history(unknown)

        def capture_and_retire():
            retire_current_revision(Movie.objects.get(pk=self.movie.pk))

        self.assertIsNone(self.capture_around(capture_and_retire))

        self.assertIsNotNone(MovieIdentityRevision.objects.exclude(pk=unknown.pk).get().retired_at)
        self.assertEqual(_history(unknown), before)

    def test_instance_disagreeing_with_the_active_revision_is_refused(self):
        _seed_unknown_history(self.movie)
        stale = Movie.objects.get(pk=self.movie.pk)
        _relink(self.movie.pk, 164)

        self.assertIsNone(enrichment.capture_publication_snapshot(stale))

    def test_resolve_reports_quarantine_during_capture(self):
        real = enrichment._capture_first_revision

        def work(pause):
            def capture(observed):
                pause()
                return real(observed)

            with patch.object(enrichment, "_capture_first_revision", side_effect=capture), \
                    patch.object(enrichment, "TMDbClient") as client:
                with self.assertRaises(Movie.DoesNotExist):
                    enrichment.resolve_or_create_movie(999)
                client.return_value.details.assert_not_called()

        self.interleave(work, lambda: Movie.objects.filter(pk=self.movie.pk).update(is_quarantined=True))
        self.assertFalse(MovieIdentityRevision.objects.exists())


@skipUnlessDBFeature("has_select_for_update")
class LinkTitleConcurrencyTests(_Interleaving):
    def post(self, body, *, details=None, movie=None):
        movie = movie or self.movie
        return APIClient().post(
            f"/api/movie/{movie.pk}/link-tmdb/",
            data={"tmdb_id": movie.tmdb_id, **body}, format="json",
        )

    def link_around(self, body, meanwhile, *, movie=None):
        """Link, running meanwhile() during the provider fetch."""
        movie = movie or self.movie

        def work(pause):
            def fetch(tmdb_id, content_type="movie"):
                pause()
                return _details(tmdb_id)

            with patch("tracker.views.TMDbClient") as client:
                client.return_value.details.side_effect = fetch
                return self.post(body, movie=movie)

        return self.interleave(work, meanwhile)

    def test_omitted_title_keeps_newer_edit_and_audits_persisted_fields(self):
        rows = Movie.objects.filter(pk=self.movie.pk)
        rows.update(poster_path="/custom.jpg")

        response = self.link_around(
            {}, lambda: rows.update(title="Newer", title_is_override=True),
        )

        self.assertEqual(response.status_code, 200, response.content)
        state = _state(self.movie.pk)
        self.assertEqual(
            (state["title"], state["title_is_override"], state["poster_path"], state["overview"]),
            ("Newer", True, "/custom.jpg", "Fetched overview"),
        )
        self.assertEqual(MovieIdentityAudit.objects.get().changes, {
            "canonical_title": {"old": "", "new": "Fetched"},
            "overview": {"old": "", "new": "Fetched overview"},
            "year": {"old": None, "new": 2001},
        })

    def test_explicit_choice_rejects_whole_publication_after_concurrent_edit(self):
        edits = ({"title": "Newer"}, {"title_is_override": True})
        bodies = ({"title": "Mine"}, {"title": None}, {"title": "   "})
        cases = [(body, edit) for body in bodies for edit in edits]
        for tmdb_id, (body, edit) in enumerate(cases, start=2000):
            with self.subTest(body=body, edit=edit):
                movie = Movie.objects.create(tmdb_id=tmdb_id, title="Placeholder")
                rows = Movie.objects.filter(pk=movie.pk)
                edited = []

                def meanwhile():
                    rows.update(**edit)
                    edited.append(_state(movie.pk))

                response = self.link_around(body, meanwhile, movie=movie)

                self.assertEqual(response.status_code, 409, response.content)
                self.assertEqual(response.json()["code"], "TITLE_EDIT_CONFLICT")
                self.assertIs(response.json()["retryable"], True)
                self.assertEqual(_state(movie.pk), edited[0])
                self.assertFalse(MovieIdentityAudit.objects.filter(movie_pk=movie.pk).exists())

    def test_retry_after_conflict_publishes(self):
        rows = Movie.objects.filter(pk=self.movie.pk)
        first = self.link_around({"title": "Mine"}, lambda: rows.update(title="Newer"))
        with patch("tracker.views.TMDbClient") as client:
            client.return_value.details.return_value = _details()
            second = self.post({"title": " Mine "})

        self.assertEqual((first.status_code, second.status_code), (409, 200))
        changes = MovieIdentityAudit.objects.get().changes
        self.assertEqual(changes["title"], {"old": "Newer", "new": "Mine"})
        self.assertEqual(changes["title_override"], {"old": False, "new": True})
        self.assertNotIn("title_is_override", changes)

    def test_stale_identity_revision_rejects_link(self):
        def aba(movie_pk, tmdb_id):
            _relink(movie_pk, tmdb_id + 5000)
            _relink(movie_pk, tmdb_id)

        def retire(movie_pk, tmdb_id):
            retire_current_revision(Movie.objects.get(pk=movie_pk))

        cases = [(body, change) for body in ({}, {"title": "Mine"}) for change in (aba, retire)]
        for tmdb_id, (body, change) in enumerate(cases, start=3000):
            with self.subTest(body=body, change=change.__name__):
                movie = Movie.objects.create(tmdb_id=tmdb_id, title="Placeholder")
                before = _state(movie.pk)

                response = self.link_around(
                    body, lambda: change(movie.pk, tmdb_id), movie=movie,
                )

                self.assert_stale_ownership(response)
                self.assertEqual(_state(movie.pk), before)
                self.assertFalse(MovieIdentityAudit.objects.exists())

    def assert_stale_ownership(self, response):
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(response.json()["code"], "STALE_TITLE_IDENTITY")
        self.assertIs(response.json()["retryable"], True)

    @patch("tracker.views.TMDbClient")
    def test_refused_capture_says_whether_a_retry_can_help(self, client):
        real = views.capture_publication_snapshot

        def quarantined_first(movie):
            Movie.objects.filter(pk=movie.pk).update(is_quarantined=True)
            return real(movie)

        with patch.object(views, "capture_publication_snapshot", side_effect=quarantined_first):
            self.assert_stale_ownership(self.post({}))
        # Quarantine seen by the first read is a 404, and the row stays quarantined.
        self.assertEqual(self.post({}).status_code, 404)
        self.assertIs(_state(self.movie.pk)["is_quarantined"], True)

        retired = Movie.objects.create(tmdb_id=1001, title="Retired")
        retire_current_revision(retired)
        response = self.post({}, movie=retired)

        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(response.json()["code"], "TITLE_IDENTITY_UNVERIFIED")
        self.assertIs(response.json()["retryable"], False)
        client.return_value.details.assert_not_called()
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_quarantine_or_delete_during_fetch_rejects_link(self):
        rows = Movie.objects.filter(pk=self.movie.pk)
        before = _state(self.movie.pk)
        response = self.link_around({}, lambda: rows.update(is_quarantined=True))
        self.assert_stale_ownership(response)
        self.assertEqual(_state(self.movie.pk), {**before, "is_quarantined": True})

        movie = Movie.objects.create(tmdb_id=1000, title="Deleted")
        response = self.link_around(
            {}, lambda: Movie.objects.get(pk=movie.pk).delete(), movie=movie,
        )
        self.assert_stale_ownership(response)
        self.assertFalse(Movie.objects.filter(pk=movie.pk).exists())
        self.assertFalse(MovieIdentityAudit.objects.exists())

    @patch("tracker.views.TMDbClient")
    def test_invalid_title_is_rejected_before_capture_or_fetch(self, client):
        before = _state(self.movie.pk)
        for title in (5, 0, False, True, [], {}, "x" * 256):
            with self.subTest(title=title):
                self.assertEqual(self.post({"title": title}).status_code, 400)

        client.return_value.details.assert_not_called()
        self.assertEqual(_state(self.movie.pk), before)
        self.assertFalse(MovieIdentityRevision.objects.exists())
        self.assertFalse(MovieIdentityAudit.objects.exists())

    @patch("tracker.views.TMDbClient")
    def test_reset_without_usable_canonical_title_is_refused(self, client):
        Movie.objects.filter(pk=self.movie.pk).update(title_is_override=True)
        before = _state(self.movie.pk)
        for provider_title in ("", "   ", None, "x" * 256):
            for body in ({}, {"title": None}, {"title": ""}):
                with self.subTest(provider_title=provider_title, body=body):
                    client.return_value.details.return_value = _details(title=provider_title)
                    self.assertEqual(self.post(body).status_code, 502)

        self.assertEqual(_state(self.movie.pk), before)
        self.assertFalse(MovieIdentityAudit.objects.exists())

    @patch("tracker.views.TMDbClient")
    def test_explicit_reset_audits_the_cleared_flag(self, client):
        for tmdb_id, body in enumerate(({}, {"title": None}, {"title": " "}), start=4000):
            with self.subTest(body=body):
                client.return_value.details.return_value = _details(tmdb_id)
                movie = Movie.objects.create(tmdb_id=tmdb_id, title="Alias", title_is_override=True)

                self.assertEqual(self.post(body, movie=movie).status_code, 200)

                changes = MovieIdentityAudit.objects.get(movie_pk=movie.pk).changes
                self.assertEqual(changes["title"], {"old": "Alias", "new": "Fetched"})
                self.assertEqual(changes["title_override"], {"old": True, "new": False})
                self.assertNotIn("title_is_override", changes)

    @patch("tracker.views.TMDbClient")
    def test_failed_audit_rolls_back_publication(self, client):
        client.return_value.details.return_value = _details()
        before = _state(self.movie.pk)

        with patch.object(MovieIdentityAudit.objects, "create", side_effect=RuntimeError("audit")):
            with self.assertRaises(RuntimeError):
                self.post({"title": "Mine"})

        self.assertEqual(_state(self.movie.pk), before)
