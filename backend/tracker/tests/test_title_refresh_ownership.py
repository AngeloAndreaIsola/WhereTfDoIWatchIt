"""Transactional ownership tests. Every interleaving uses two PostgreSQL sessions."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.db import connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from availability.services.refresh import AvailabilityRefreshService, RefreshIdentityChanged
from availability.sources import DEFAULT_SOURCE_SLUG
from tracker.models import Movie, MovieIdentityRevision, RefreshPriority, RefreshRequest, TitleRefreshAttempt, WatchlistItem
from tracker.services import refresh_requests as queue
from tracker.services.availability_report import _latest_request_evidence, _permanent_miss_sources, _last_attempted_per_source
from tracker.services.bulk_refresh import process_watchlist_refresh
from tracker.services.identity_revisions import capture_current_revision, current_revision, retire_current_revision
from tracker.services.streaming_api import UpstreamTitleNotFound
from tracker.services.title_availability_cache import record_title_attempt, record_title_completion


class TitleRefreshOwnershipTests(TransactionTestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=7001, title="Ownership fixture")
        self.revision = current_revision(self.movie)
        self.service = Mock()
        self.limiter = Mock()
        self.limiter.remaining.return_value = 10

    def change_identity(self, tmdb_id):
        with transaction.atomic():
            retire_current_revision(self.movie)
            self.movie.tmdb_id = tmdb_id
            self.movie.save(update_fields=["tmdb_id"])
            return capture_current_revision(self.movie)

    def interleave(self, work, observe):
        reached = Barrier(2, timeout=15)
        resume = Barrier(2, timeout=15)
        def pause():
            reached.wait()
            resume.wait()

        def run():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    worker_pid = cursor.fetchone()[0]
                return worker_pid, work(pause)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(run)
            reached.wait()
            try:
                observe()
            finally:
                resume.wait()
            worker_pid, result = future.result(timeout=15)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            self.assertNotEqual(worker_pid, cursor.fetchone()[0])
        return result

    def test_enqueue_rejects_aba_between_capture_and_locked_validation(self):
        def work(pause):
            movie = Movie.objects.get(pk=self.movie.pk)
            def capture(movie, *, lock=False):
                revision = current_revision(movie, lock=lock)
                if not lock:
                    pause()
                return revision
            with patch.object(queue, "current_revision", side_effect=capture):
                return queue.request_availability_refresh(movie, country="NL", if_stale=False)

        def aba():
            self.change_identity(7002)
            self.assertNotEqual(self.change_identity(7001).pk, self.revision.pk)

        self.assertIsNone(self.interleave(work, aba))
        self.assertFalse(RefreshRequest.objects.exists())

    def race_completion(self, error=None):
        claimed = RefreshRequest.objects.create(movie=self.movie, country="NL", priority=RefreshPriority.EXPLICIT)
        unclaimed = RefreshRequest.objects.create(movie=self.movie, country="US", priority=RefreshPriority.STALE)

        def work(pause):
            def fetch(movie, *, country, identity_revision_id, attempt_token):
                pause()
                if error:
                    raise error
                return SimpleNamespace(sync_runs=[])
            self.service.refresh_content.side_effect = fetch
            return queue.process_refresh_queue(budget=1, service=self.service, limiter=self.limiter)

        def retire():
            self.assertTrue(TitleRefreshAttempt.objects.filter(request=claimed, settled_at=None).exists())
            self.change_identity(7002)
            self.change_identity(7001)

        result = self.interleave(work, retire)
        self.assertEqual((result["refreshed"], result["errors"]), (0, 0))
        claimed.refresh_from_db()
        unclaimed.refresh_from_db()
        self.assertEqual((claimed.status, claimed.blocked_reason, claimed.attempts),
                         ("blocked", "superseded", 1))
        self.assertEqual((unclaimed.status, unclaimed.blocked_reason, unclaimed.attempts),
                         ("blocked", "superseded", 0))
        self.assertFalse(record_title_completion(TitleRefreshAttempt.objects.get(), succeeded=True))

    def test_late_success(self):
        self.race_completion()

    def test_late_failure(self):
        self.race_completion(RuntimeError("simulated failure"))

    def test_late_title_not_found(self):
        self.race_completion(UpstreamTitleNotFound("simulated 404"))

    def test_publication_and_settlement_require_live_single_use_token(self):
        service = AvailabilityRefreshService(source=SimpleNamespace(slug="youtube"))
        def publish(token):
            return service._persist(object(), movie_id=self.movie.pk, tmdb_id=7001, content_type="movie",
                                    country="NL", identity_revision_id=self.revision.pk, attempt_token=token)

        first = record_title_attempt(self.movie, "youtube", "NL")
        with patch.object(service, "_persist_locked") as write:
            for token in [None, uuid.uuid4()]:
                with self.assertRaises(RefreshIdentityChanged):
                    publish(token)
            publish(first.pk)
            with self.assertRaises(RefreshIdentityChanged):
                publish(first.pk)
            self.assertTrue(record_title_completion(first, succeeded=True))
            self.assertFalse(record_title_completion(first))
            second = record_title_attempt(self.movie, "youtube", "NL")
            TitleRefreshAttempt.objects.filter(pk=second.pk).update(expires_at=timezone.now())
            with self.assertRaises(RefreshIdentityChanged):
                publish(second.pk)
            self.assertFalse(record_title_completion(second))
            write.assert_called_once()

    def test_production_publication_rejects_retirement_during_fetch(self):
        source = Mock(slug="youtube")
        service = AvailabilityRefreshService(source=source)

        def work(pause):
            source.fetch.side_effect = lambda *args, **kwargs: pause()
            movie = Movie.objects.get(pk=self.movie.pk)
            with self.assertRaises(RefreshIdentityChanged):
                service.refresh_content(movie, country="NL")

        def retire():
            self.assertTrue(TitleRefreshAttempt.objects.filter(source="youtube", settled_at=None).exists())
            self.change_identity(7002)
            self.change_identity(7001)

        with patch.object(service, "_persist_locked") as write:
            self.interleave(work, retire)
            write.assert_not_called()

    def test_service_without_claim_parameters_fails_closed(self):
        from tracker.services.identity_revisions import refresh_content_for_revision
        class Legacy:
            def refresh_content(self, movie, *, country):
                raise AssertionError("Unfenced adapter was entered")

        claim = record_title_attempt(self.movie, "youtube", "NL")
        with self.assertRaises(TypeError):
            refresh_content_for_revision(Legacy(), self.movie, country="NL", revision=self.revision, attempt=claim)

    def test_background_claim_committed_before_fetch(self):
        WatchlistItem.objects.create(movie=self.movie, user_id=1)
        def work(pause):
            self.service.refresh_content.side_effect = lambda *args, **kwargs: pause()
            with patch("tracker.services.bulk_refresh.stale_refresh_scopes", return_value=[DEFAULT_SOURCE_SLUG]):
                return process_watchlist_refresh(budget=1, refresh_service=self.service, limiter=self.limiter)
        def observe():
            self.assertTrue(TitleRefreshAttempt.objects.filter(identity_revision=self.revision, request=None,
                                                               source=DEFAULT_SOURCE_SLUG, settled_at=None).exists())
        self.interleave(work, observe)
        self.assertIsNotNone(TitleRefreshAttempt.objects.get().settled_at)

    def test_unattributed_pending_requests_remain_unclaimed(self):
        unknown = MovieIdentityRevision.objects.create(movie=self.movie, origin="unknown")
        first = RefreshRequest.objects.create(movie=self.movie, identity_revision=unknown, country="US")
        other = RefreshRequest.objects.create(movie=self.movie, country="NL")
        RefreshRequest.objects.filter(pk=other.pk).update(identity_revision=None)
        self.assertIsNone(queue.process_refresh_queue(budget=2, service=self.service, limiter=self.limiter))
        self.service.refresh_content.assert_not_called()
        for request, owner in [(first, unknown.pk), (other, None)]:
            request.refresh_from_db()
            self.assertEqual((request.status, request.identity_revision_id), ("pending", owner))

    def test_current_and_batch_evidence_after_aba(self):
        batch = uuid.uuid4()
        for source, country, status, outcome, reason in [
            ("watchmode", "NL", "done", "title_not_found", ""),
            ("youtube", "NL", "done", "no_offer", ""),
            ("justwatch", "US", "failed", "", ""),
            (DEFAULT_SOURCE_SLUG, "US", "blocked", "", "quota_exhausted"),
        ]:
            RefreshRequest.objects.create(movie=self.movie, source=source, country=country, status=status,
                                          outcome=outcome, blocked_reason=reason, batch=batch)
        ids = [self.movie.pk]
        self.change_identity(7002)
        self.change_identity(7001)
        for country in ("NL", "US"):
            self.assertEqual(_latest_request_evidence(ids, country=country), {})
            self.assertEqual(_permanent_miss_sources(ids, country=country), {})
            self.assertEqual(_last_attempted_per_source(ids, country=country), {})
            self.assertEqual(len(_latest_request_evidence(ids, batch=batch, country=country)[self.movie.pk]), 2)
        self.assertEqual(_permanent_miss_sources(ids, batch=batch, country="NL")[self.movie.pk], {"watchmode"})
