"""Transactional ownership tests. Every interleaving uses two PostgreSQL sessions."""

import uuid
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.db import connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from availability.models import ContentType, Country, Offer, Source, SyncRun
from availability.services.refresh import AvailabilityRefreshService, RefreshIdentityChanged
from availability.sources import DEFAULT_SOURCE_SLUG
from tracker.models import (
    ApiCallCounter,
    AvailabilityRefresh,
    AvailabilityRefreshStatus,
    AvailabilityRefreshType,
    Movie,
    MovieIdentityRevision,
    Provider,
    RefreshPriority,
    RefreshRequest,
    RefreshRequestOutcome,
    TitleAvailabilityCheck,
    TitleRefreshAttempt,
    WatchlistItem,
)
from tracker.services import refresh_requests as queue
from tracker.services.availability_report import _latest_request_evidence, _permanent_miss_sources, _last_attempted_per_source
from tracker.services.bulk_refresh import process_watchlist_refresh
from tracker.services.identity_revisions import capture_current_revision, current_revision, retire_current_revision
from tracker.services.rate_limit import SOURCE_DAILY_LIMITS
from tracker.services.refresh_lifecycle import finalise_run
from tracker.services.streaming_api import UpstreamTitleNotFound
from tracker.services.title_availability_cache import (
    TITLE_ATTEMPT_EXPIRED_ERROR,
    reconcile_expired_current_attempts,
    reconcile_expired_retired_attempts,
    record_historical_title_completion,
    record_title_attempt,
    record_title_completion,
    title_attempted_recently,
    title_check_is_due,
)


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

    def race_completion(self, error=None, *, status="done", outcome="inconclusive"):
        claimed = RefreshRequest.objects.create(movie=self.movie, country="NL", priority=RefreshPriority.EXPLICIT)
        unclaimed = RefreshRequest.objects.create(movie=self.movie, country="US", priority=RefreshPriority.STALE)

        def work(pause):
            def fetch(movie, *, country, identity_revision_id, attempt_token):
                pause()
                if error is not None:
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
        self.assertEqual((claimed.status, claimed.outcome, claimed.attempts, claimed.identity_revision_id),
                         (status, outcome, 1, self.revision.pk))
        self.assertEqual((unclaimed.status, unclaimed.blocked_reason, unclaimed.attempts),
                         ("blocked", "superseded", 0))
        attempt = TitleRefreshAttempt.objects.get(request=claimed)
        self.assertEqual(attempt.identity_revision_id, self.revision.pk)
        before = (claimed.status, claimed.outcome, claimed.attempts, claimed.identity_revision_id)
        self.assertFalse(record_historical_title_completion(attempt, succeeded=True))
        self.assertFalse(record_title_completion(attempt, succeeded=True))
        claimed.refresh_from_db()
        self.assertEqual((claimed.status, claimed.outcome, claimed.attempts, claimed.identity_revision_id), before)
        self.assertEqual(RefreshRequest.objects.count(), 2)
        self.assertEqual(RefreshRequest.objects.filter(status="failed").count(), 1 if status == "failed" else 0)
        ids = [self.movie.pk]
        for country in ("NL", "US"):
            self.assertEqual(_latest_request_evidence(ids, country=country), {})
            self.assertEqual(_permanent_miss_sources(ids, country=country), {})
            self.assertEqual(_last_attempted_per_source(ids, country=country), {})

    def test_late_success(self):
        self.race_completion()

    def test_late_failure(self):
        self.race_completion(RuntimeError("simulated failure"), status="failed", outcome="")

    def test_unrelated_transport_404_is_not_title_not_found(self):
        self.race_completion(
            RuntimeError("transport returned HTTP 404 in unrelated request"),
            status="failed",
            outcome="",
        )

    def test_late_title_not_found(self):
        self.race_completion(UpstreamTitleNotFound("simulated 404"), status="done", outcome="title_not_found")

    def test_late_identity_changed_after_fetch_is_inconclusive(self):
        error = RefreshIdentityChanged("fixture")
        error.fetch_completed = True
        self.race_completion(error, status="done", outcome="inconclusive")
        self.assertFalse(RefreshRequest.objects.filter(status="failed").exists())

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
            with self.assertRaises(RefreshIdentityChanged) as raised:
                service.refresh_content(movie, country="NL")
            self.assertTrue(raised.exception.fetch_completed)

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
                return process_watchlist_refresh(budget=1, refresh_service=self.service, limiter=self.limiter, user_id=1)
        def observe():
            self.assertTrue(TitleRefreshAttempt.objects.filter(identity_revision=self.revision, request=None,
                                                               source=DEFAULT_SOURCE_SLUG, settled_at=None).exists())
        self.interleave(work, observe)
        self.assertIsNotNone(TitleRefreshAttempt.objects.get().settled_at)

    def test_direct_background_historical_completion_records_linked_request_once(self):
        claim = record_title_attempt(self.movie, "youtube", "NL")
        self.assertIsNone(claim.request_id)
        self.change_identity(7002)
        self.change_identity(7001)
        self.assertTrue(record_historical_title_completion(claim, succeeded=True))
        request = RefreshRequest.objects.get(movie=self.movie)
        claim.refresh_from_db()
        self.assertEqual(claim.request_id, request.pk)
        self.assertEqual(request.identity_revision_id, self.revision.pk)
        self.assertEqual((request.source, request.country), ("youtube", "NL"))
        self.assertEqual((request.status, request.outcome), ("done", "inconclusive"))
        self.assertFalse(record_historical_title_completion(claim, succeeded=True))
        self.assertEqual(RefreshRequest.objects.filter(movie=self.movie).count(), 1)

    def test_expired_historical_claim_records_failed_interrupted(self):
        claim = record_title_attempt(self.movie, "youtube", "NL")
        TitleRefreshAttempt.objects.filter(pk=claim.pk).update(expires_at=timezone.now())
        self.change_identity(7002)
        self.change_identity(7001)
        self.assertFalse(record_historical_title_completion(claim, succeeded=True))
        request = RefreshRequest.objects.get(movie=self.movie)
        claim.refresh_from_db()
        self.assertEqual(claim.request_id, request.pk)
        self.assertEqual(request.identity_revision_id, self.revision.pk)
        self.assertEqual((request.status, request.outcome, request.attempts), ("failed", "", 1))
        self.assertIn("expired", request.last_error)
        self.assertFalse(record_title_completion(claim, succeeded=True))
        self.assertFalse(record_historical_title_completion(claim, succeeded=True))
        request.refresh_from_db()
        self.assertEqual((request.status, request.outcome, request.attempts), ("failed", "", 1))
        self.assertIn("expired", request.last_error)

    def test_queue_tick_settles_claim_that_expires_after_retirement_without_callback(self):
        request = self.pending_request()
        claim = record_title_attempt(self.movie, DEFAULT_SOURCE_SLUG, "NL", request=request)
        self.assertIsNotNone(claim)
        replacement = self.change_identity(7002)
        request.refresh_from_db()
        claim.refresh_from_db()
        self.assertEqual(request.status, "pending")
        self.assertIsNone(claim.settled_at)
        TitleRefreshAttempt.objects.filter(pk=claim.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertIsNone(queue.process_refresh_queue(budget=1, service=self.service, limiter=self.limiter))
        self.service.refresh_content.assert_not_called()
        claim.refresh_from_db()
        request.refresh_from_db()
        self.assertIsNotNone(claim.settled_at)
        self.assertEqual(request.identity_revision_id, self.revision.pk)
        self.assertEqual((request.status, request.attempts), ("failed", 1))
        self.assertIn("expired", request.last_error)
        self.assertFalse(TitleRefreshAttempt.objects.filter(identity_revision=replacement).exists())
        self.assertIsNone(queue.process_refresh_queue(budget=1, service=self.service, limiter=self.limiter))
        request.refresh_from_db()
        self.assertEqual(request.attempts, 1)

    def test_retired_expiry_reconciliation_is_bounded_and_leaves_current_or_future_claims_unsettled(self):
        first = record_title_attempt(self.movie, "youtube", "NL")
        second = record_title_attempt(self.movie, "watchmode", "NL")
        future = record_title_attempt(self.movie, DEFAULT_SOURCE_SLUG, "NL")
        replacement = self.change_identity(7002)
        current = record_title_attempt(self.movie, "youtube", "NL")
        past = timezone.now() - timedelta(seconds=1)
        TitleRefreshAttempt.objects.filter(pk__in=[first.pk, second.pk]).update(expires_at=past)
        self.assertEqual(reconcile_expired_retired_attempts(limit=1), 1)
        self.assertEqual(TitleRefreshAttempt.objects.filter(pk__in=[first.pk, second.pk], settled_at__isnull=False).count(), 1)
        self.assertEqual(reconcile_expired_retired_attempts(limit=1), 1)
        self.assertEqual(reconcile_expired_retired_attempts(limit=1), 0)
        for claim in (first, second):
            claim.refresh_from_db()
            self.assertIsNotNone(claim.request_id)
            self.assertEqual(claim.request.identity_revision_id, self.revision.pk)
            self.assertEqual((claim.request.status, claim.request.attempts), ("failed", 1))
        for claim in (future, current):
            claim.refresh_from_db()
            self.assertIsNone(claim.settled_at)
            self.assertIsNone(claim.request_id)
        self.assertEqual(current.identity_revision_id, replacement.pk)

    def test_idle_queue_reconciles_at_most_default_64_retired_attempts_per_tick(self):
        claims = [
            record_title_attempt(self.movie, DEFAULT_SOURCE_SLUG, chr(65 + n // 26) + chr(65 + n % 26))
            for n in range(65)
        ]
        future = record_title_attempt(self.movie, DEFAULT_SOURCE_SLUG, "ZZ")
        replacement = self.change_identity(7002)
        current = record_title_attempt(self.movie, DEFAULT_SOURCE_SLUG, "AA")
        ids = [claim.pk for claim in claims]
        past = timezone.now() - timedelta(seconds=1)
        TitleRefreshAttempt.objects.filter(pk__in=ids).update(expires_at=past)

        for settled in (64, 65, 65):
            self.assertIsNone(queue.process_refresh_queue(budget=1, service=self.service, limiter=self.limiter))
            self.assertEqual(
                TitleRefreshAttempt.objects.filter(pk__in=ids, settled_at__isnull=False).count(), settled
            )
        self.service.refresh_content.assert_not_called()
        self.assertEqual(TitleRefreshAttempt.objects.filter(pk__in=ids, request__attempts=1).count(), 65)
        for claim in (future, current):
            claim.refresh_from_db()
            self.assertIsNone(claim.settled_at)
            self.assertIsNone(claim.request_id)
        self.assertEqual(current.identity_revision_id, replacement.pk)

    def test_mixed_old_batch_current_classification_matches_live_report_outside_batch(self):
        from tracker.services.availability_report import title_source_report
        old_batch = uuid.uuid4()
        old = self.historical_request(self.movie, self.revision, DEFAULT_SOURCE_SLUG, old_batch, outcome=RefreshRequestOutcome.OFFERS_FOUND)
        live = self.change_identity(7002)
        current = self.historical_request(self.movie, live, DEFAULT_SOURCE_SLUG, uuid.uuid4(), outcome=RefreshRequestOutcome.TITLE_NOT_FOUND)
        live_report = title_source_report([self.movie.pk], country="NL")[self.movie.pk]
        old_report = title_source_report([self.movie.pk], batch=old_batch, country="NL")[self.movie.pk]
        self.assertTrue(old_report["historical_batch"])
        old_source = next(row for row in old_report["sources"] if row["source"] == DEFAULT_SOURCE_SLUG)
        live_source = next(row for row in live_report["sources"] if row["source"] == DEFAULT_SOURCE_SLUG)
        self.assertEqual((old_source["status"], old_source["reason"]), (live_source["status"], live_source["reason"]))
        self.assertEqual(old_source["last_attempted_at"], live_source["last_attempted_at"])
        self.assertEqual(old_report["execution_evidence"][DEFAULT_SOURCE_SLUG]["revisions"][0]["request_id"], old.pk)
        self.assertNotEqual(old_report["execution_evidence"][DEFAULT_SOURCE_SLUG]["revisions"][0]["request_id"], current.pk)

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

    def test_failed_publication_retains_audit(self):
        provider = Provider.objects.create(slug="audit-test", name="Audit fixture")
        country, _ = Country.objects.get_or_create(code="NL", defaults={"name": "Netherlands"})
        claim = record_title_attempt(self.movie, "youtube", "NL")
        service = AvailabilityRefreshService(
            source=SimpleNamespace(slug="youtube", name="YouTube", source_type="api")
        )
        error = RuntimeError("fixture: failed publication")

        def fail(_result, *, tmdb_id, failed_scopes):
            Movie.objects.filter(pk=self.movie.pk).update(title="must roll back")
            failed_scopes.append((provider, country, "full", False))
            raise error

        with patch.object(service, "_persist_locked", side_effect=fail):
            with self.assertRaises(RuntimeError) as raised:
                service._persist(
                    object(),
                    movie_id=self.movie.pk,
                    tmdb_id=7001,
                    content_type="movie",
                    country="NL",
                    identity_revision_id=self.revision.pk,
                    attempt_token=claim.pk,
                )
        self.assertIs(raised.exception, error)
        self.movie.refresh_from_db()
        claim.refresh_from_db()
        self.assertEqual(self.movie.title, "Ownership fixture")
        self.assertIsNotNone(claim.published_at)
        sync_run = SyncRun.objects.get(source__slug="youtube", provider=provider, country=country)
        self.assertEqual(sync_run.status, "failed")

    def pending_request(self, *, source=DEFAULT_SOURCE_SLUG, attempts=0):
        return RefreshRequest.objects.create(
            movie=self.movie,
            identity_revision=self.revision,
            source=source,
            country="NL",
            priority=RefreshPriority.EXPLICIT,
            attempts=attempts,
        )

    def test_expired_linked_claim_releases_block_and_settles_once(self):
        request = self.pending_request()
        attempt = record_title_attempt(
            self.movie, DEFAULT_SOURCE_SLUG, "NL", request=request,
        )
        check = TitleAvailabilityCheck.objects.get(pk=attempt.title_check_id)
        self.assertTrue(check.in_progress)
        now = timezone.now()
        self.assertFalse(title_check_is_due(
            DEFAULT_SOURCE_SLUG, {}, None, check, {}, now,
        ))
        self.assertIn(DEFAULT_SOURCE_SLUG, title_attempted_recently(self.movie, "NL"))

        past = now - timedelta(hours=2)
        succeeded_at = now - timedelta(days=365)
        run_ids = [424242]
        TitleRefreshAttempt.objects.filter(pk=attempt.pk).update(expires_at=past)
        TitleAvailabilityCheck.objects.filter(pk=check.pk).update(
            last_attempted_at=past,
            last_succeeded_at=succeeded_at,
            successful_run_ids=run_ids,
        )
        check.refresh_from_db()
        self.assertTrue(check.in_progress)
        self.assertEqual(check.last_attempted_at, past)
        self.assertEqual(check.last_succeeded_at, succeeded_at)
        self.assertEqual(check.successful_run_ids, run_ids)

        now = timezone.now()
        self.assertTrue(title_check_is_due(
            DEFAULT_SOURCE_SLUG, {}, None, check, {}, now,
        ))
        self.assertNotIn(DEFAULT_SOURCE_SLUG, title_attempted_recently(self.movie, "NL"))

        outcome = reconcile_expired_current_attempts(
            self.movie, self.revision, DEFAULT_SOURCE_SLUG, "NL", now,
        )
        self.assertTrue(outcome["reconciled"])
        self.assertEqual(outcome["settled_attempts"], 1)
        self.assertEqual(outcome["settled_attempt_ids"], [attempt.pk])
        self.assertEqual(outcome["cleared_check_ids"], [check.pk])
        self.assertEqual(outcome["updated_request_ids"], [request.pk])
        self.assertEqual(outcome["terminal_request_ids"], [])
        attempt.refresh_from_db()
        check.refresh_from_db()
        request.refresh_from_db()
        self.assertIsNotNone(attempt.settled_at)
        self.assertFalse(check.in_progress)
        self.assertEqual(check.last_succeeded_at, succeeded_at)
        self.assertEqual(check.successful_run_ids, run_ids)
        self.assertEqual(request.status, "pending")
        self.assertEqual(request.attempts, 1)
        self.assertEqual(request.last_error, TITLE_ATTEMPT_EXPIRED_ERROR)

        repeated = reconcile_expired_current_attempts(
            self.movie, self.revision, DEFAULT_SOURCE_SLUG, "NL", now,
        )
        self.assertEqual(repeated["settled_attempts"], 0)
        self.assertEqual(repeated["cleared_check_ids"], [])
        request.refresh_from_db()
        self.assertEqual(
            (request.status, request.attempts, request.last_error),
            ("pending", 1, TITLE_ATTEMPT_EXPIRED_ERROR),
        )

        replacement = record_title_attempt(
            self.movie, DEFAULT_SOURCE_SLUG, "NL", request=request,
        )
        self.assertNotEqual(replacement.pk, attempt.pk)
        check.refresh_from_db()
        request.refresh_from_db()
        self.assertTrue(check.in_progress)
        self.assertEqual(request.attempts, 1)
        before = (
            check.in_progress,
            check.last_attempted_at,
            check.last_succeeded_at,
            check.successful_run_ids,
        )
        self.assertFalse(record_title_completion(attempt, succeeded=True))
        self.assertFalse(record_title_completion(attempt))
        check.refresh_from_db()
        self.assertEqual(
            (check.in_progress, check.last_attempted_at,
             check.last_succeeded_at, check.successful_run_ids),
            before,
        )
        replacement.refresh_from_db()
        self.assertIsNone(replacement.settled_at)
        self.assertEqual(replacement.request_id, request.pk)
        self.assertEqual(replacement.title_check_id, check.pk)

        active_outcome = reconcile_expired_current_attempts(
            self.movie, self.revision, DEFAULT_SOURCE_SLUG, "NL", timezone.now(),
        )
        self.assertEqual(active_outcome["settled_attempts"], 0)
        self.assertEqual(active_outcome["cleared_check_ids"], [])
        check.refresh_from_db()
        self.assertTrue(check.in_progress)
        self.assertEqual(
            (check.in_progress, check.last_attempted_at,
             check.last_succeeded_at, check.successful_run_ids),
            before,
        )
        replacement.refresh_from_db()
        self.assertIsNone(replacement.settled_at)
        request.refresh_from_db()
        self.assertEqual((request.status, request.attempts), ("pending", 1))

    def test_expired_linked_claim_at_retry_cap_marks_request_terminal(self):
        request = self.pending_request(attempts=queue.MAX_ATTEMPTS - 1)
        attempt = record_title_attempt(
            self.movie, DEFAULT_SOURCE_SLUG, "NL", request=request,
        )
        check = TitleAvailabilityCheck.objects.get(pk=attempt.title_check_id)
        past = timezone.now() - timedelta(hours=2)
        TitleRefreshAttempt.objects.filter(pk=attempt.pk).update(expires_at=past)
        TitleAvailabilityCheck.objects.filter(pk=check.pk).update(last_attempted_at=past)
        outcome = reconcile_expired_current_attempts(
            self.movie, self.revision, DEFAULT_SOURCE_SLUG, "NL", timezone.now(),
        )
        self.assertEqual(outcome["settled_attempts"], 1)
        self.assertEqual(outcome["settled_attempt_ids"], [attempt.pk])
        self.assertEqual(outcome["cleared_check_ids"], [check.pk])
        self.assertEqual(outcome["updated_request_ids"], [request.pk])
        self.assertEqual(outcome["terminal_request_ids"], [request.pk])
        request.refresh_from_db()
        attempt.refresh_from_db()
        check.refresh_from_db()
        self.assertIsNotNone(attempt.settled_at)
        self.assertFalse(check.in_progress)
        self.assertEqual(request.attempts, queue.MAX_ATTEMPTS)
        self.assertEqual(request.status, "failed")
        self.assertEqual(request.outcome, RefreshRequestOutcome.UNKNOWN)
        self.assertEqual(request.last_error, TITLE_ATTEMPT_EXPIRED_ERROR)
        self.assertEqual(request.blocked_reason, "")
        self.assertIsNotNone(request.completed_at)
        repeated = reconcile_expired_current_attempts(
            self.movie, self.revision, DEFAULT_SOURCE_SLUG, "NL", timezone.now(),
        )
        self.assertEqual(repeated["settled_attempts"], 0)
        self.assertEqual(repeated["terminal_request_ids"], [])
        request.refresh_from_db()
        self.assertEqual(request.attempts, queue.MAX_ATTEMPTS)

    def test_stale_in_progress_without_linked_expired_claim_is_conservative(self):
        request = self.pending_request()
        past = timezone.now() - timedelta(hours=2)
        check = TitleAvailabilityCheck.objects.create(
            movie=self.movie,
            tmdb_id=self.movie.tmdb_id,
            content_type=self.movie.content_type,
            identity_revision=self.revision,
            source=DEFAULT_SOURCE_SLUG,
            country="NL",
            last_attempted_at=past,
            in_progress=True,
            successful_run_ids=[],
        )
        unlinked = record_title_attempt(
            self.movie, DEFAULT_SOURCE_SLUG, "NL",
            request=request, track_cache=False,
        )
        self.assertIsNone(unlinked.title_check_id)
        TitleRefreshAttempt.objects.filter(pk=unlinked.pk).update(expires_at=past)
        now = timezone.now()
        self.assertFalse(title_check_is_due(
            DEFAULT_SOURCE_SLUG, {}, None, check, {}, now,
        ))
        self.assertIn(DEFAULT_SOURCE_SLUG, title_attempted_recently(self.movie, "NL"))
        outcome = reconcile_expired_current_attempts(
            self.movie, self.revision, DEFAULT_SOURCE_SLUG, "NL", now,
        )
        self.assertEqual(outcome["settled_attempts"], 1)
        self.assertEqual(outcome["settled_attempt_ids"], [unlinked.pk])
        self.assertEqual(outcome["cleared_check_ids"], [])
        check.refresh_from_db()
        self.assertTrue(check.in_progress)
        self.assertEqual(check.last_attempted_at, past)
        self.assertIn(DEFAULT_SOURCE_SLUG, title_attempted_recently(self.movie, "NL"))
        self.assertFalse(title_check_is_due(
            DEFAULT_SOURCE_SLUG, {}, None, check, {}, timezone.now(),
        ))

    def test_queue_process_reconciles_expired_linked_claim_before_reclaim(self):
        request = self.pending_request(source="")
        attempt = record_title_attempt(
            self.movie, DEFAULT_SOURCE_SLUG, "NL", request=request,
        )
        check = TitleAvailabilityCheck.objects.get(pk=attempt.title_check_id)
        past = timezone.now() - timedelta(hours=2)
        TitleRefreshAttempt.objects.filter(pk=attempt.pk).update(expires_at=past)
        TitleAvailabilityCheck.objects.filter(pk=check.pk).update(last_attempted_at=past)
        self.service.refresh_content.return_value = SimpleNamespace(sync_runs=[])
        summary = queue.process_refresh_queue(
            budget=1, service=self.service, limiter=self.limiter,
        )
        self.assertIsNotNone(summary)
        self.assertEqual(summary["refreshed"], 1)
        self.assertEqual(summary["errors"], 0)
        self.service.refresh_content.assert_called_once()
        request.refresh_from_db()
        attempt.refresh_from_db()
        check.refresh_from_db()
        self.assertIsNotNone(attempt.settled_at)
        self.assertFalse(check.in_progress)
        self.assertIsNotNone(check.last_succeeded_at)
        self.assertEqual(request.status, "done")
        self.assertEqual(request.attempts, 1)
        self.assertEqual(request.last_error, "")
        self.assertEqual(
            TitleRefreshAttempt.objects.filter(request=request).count(), 2,
        )

    def historical_request(
        self,
        movie,
        revision,
        source,
        batch,
        *,
        country="NL",
        status="done",
        outcome=RefreshRequestOutcome.NO_OFFER,
        last_error="",
        requested_at=None,
    ):
        moment = timezone.now()
        requested_at = requested_at or moment
        return RefreshRequest.objects.create(
            movie=movie,
            identity_revision=revision,
            source=source,
            country=country,
            status=status,
            outcome=outcome,
            last_error=last_error,
            batch=batch,
            requested_at=requested_at,
            completed_at=moment if status != "pending" else None,
        )

    def current_offer(self, slug, *, tmdb_id=None, country="NL"):
        provider, _ = Provider.objects.get_or_create(
            slug=f"{slug}-prov", defaults={"name": slug, "category": "stream"}
        )
        country_obj, _ = Country.objects.get_or_create(
            code=country, defaults={"name": country}
        )
        source, _ = Source.objects.get_or_create(
            slug=slug, defaults={"name": slug}
        )
        return Offer.objects.create(
            tmdb_id=self.movie.tmdb_id if tmdb_id is None else tmdb_id,
            provider=provider,
            country=country_obj,
            source=source,
            content_type=ContentType.MOVIE,
            offer_type="subscription",
            currently_available=True,
        )

    def report_payload(self, batch, *, country="NL"):
        response = self.client.get(
            "/api/availability/report/",
            {"batch": str(batch), "current_country": country},
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def report_source_row(self, payload, source):
        rows = [row for row in payload["sources"] if row["source"] == source]
        self.assertEqual(len(rows), 1, f"expected one {source} row")
        return rows[0]

    def report_execution_source(self, payload, source, movie=None):
        movie = movie or self.movie
        return payload["execution_evidence"][str(movie.pk)][source]

    def records_by_request(self, evidence):
        return {record["request_id"]: record for record in evidence["revisions"]}

    def finalise_watchlist_run(self, batch, *, country="NL", movie=None):
        movie = movie or self.movie
        run = AvailabilityRefresh.objects.create(
            run_type=AvailabilityRefreshType.WATCHLIST,
            status=AvailabilityRefreshStatus.RUNNING,
            batch=batch,
            country=country,
            title_filter=[movie.pk],
            started_at=timezone.now(),
        )
        finalise_run(run, [movie.pk])
        run.refresh_from_db()
        return run

    def test_mixed_a_to_b_historical_report_preserves_request_revision_identity_outcomes_and_country(self):
        WatchlistItem.objects.create(movie=self.movie, user_id=1)
        batch = uuid.uuid4()
        base = timezone.now() - timedelta(hours=1)
        revision_a = self.revision
        req_a_youtube = self.historical_request(
            self.movie, revision_a, "youtube", batch, country="NL", status="done",
            outcome=RefreshRequestOutcome.NO_OFFER, requested_at=base,
        )
        req_a_watchmode = self.historical_request(
            self.movie, revision_a, "watchmode", batch, country="NL", status="done",
            outcome=RefreshRequestOutcome.TITLE_NOT_FOUND,
            requested_at=base + timedelta(minutes=1),
        )
        off_country = self.historical_request(
            self.movie, revision_a, "youtube", batch, country="US", status="failed",
            outcome="", last_error="RuntimeError: off country",
            requested_at=base + timedelta(minutes=2),
        )
        blank_country = self.historical_request(
            self.movie, revision_a, "youtube", batch, country="", status="done",
            outcome=RefreshRequestOutcome.INCONCLUSIVE,
            requested_at=base + timedelta(minutes=3),
        )
        revision_b = self.change_identity(7002)
        req_b_youtube = self.historical_request(
            self.movie, revision_b, "youtube", batch, country="NL", status="done",
            outcome=RefreshRequestOutcome.OFFERS_FOUND,
            requested_at=base + timedelta(minutes=10),
        )
        req_b_watchmode = self.historical_request(
            self.movie, revision_b, "watchmode", batch, country="NL", status="done",
            outcome=RefreshRequestOutcome.NO_OFFER,
            requested_at=base + timedelta(minutes=11),
        )

        payload = self.report_payload(batch, country="NL")
        self.assertTrue(payload["historical_batch"])
        self.assertIn("execution_evidence", payload)

        youtube = self.report_execution_source(payload, "youtube")
        self.assertEqual(
            {record["request_id"] for record in youtube["revisions"]},
            {req_a_youtube.pk, req_b_youtube.pk},
        )
        youtube_ids = {record["request_id"] for record in youtube["revisions"]}
        self.assertNotIn(off_country.pk, youtube_ids)
        self.assertNotIn(blank_country.pk, youtube_ids)
        youtube_by_request = self.records_by_request(youtube)
        old = youtube_by_request[req_a_youtube.pk]
        current = youtube_by_request[req_b_youtube.pk]
        self.assertEqual(old["identity_revision_id"], revision_a.pk)
        self.assertEqual(old["revision_id"], revision_a.pk)
        self.assertEqual(old["revision_movie_id"], self.movie.pk)
        self.assertEqual(old["tmdb_id"], 7001)
        self.assertEqual(old["content_type"], "movie")
        self.assertEqual(old["typed_identity"], {"tmdb_id": 7001, "content_type": "movie"})
        self.assertEqual(old["country"], "NL")
        self.assertEqual(
            (old["status"], old["outcome"]),
            ("done", RefreshRequestOutcome.NO_OFFER),
        )
        self.assertFalse(old["is_current_identity"])
        self.assertIsNotNone(old["revision_retired_at"])
        self.assertIn(old["revision_origin"], ("baseline", "captured"))
        self.assertIsNone(old["offers"])
        self.assertFalse(old["offers_known"])
        self.assertEqual(current["identity_revision_id"], revision_b.pk)
        self.assertEqual(current["revision_id"], revision_b.pk)
        self.assertEqual(current["revision_movie_id"], self.movie.pk)
        self.assertEqual(current["tmdb_id"], 7002)
        self.assertEqual(current["content_type"], "movie")
        self.assertEqual(current["typed_identity"], {"tmdb_id": 7002, "content_type": "movie"})
        self.assertEqual(current["country"], "NL")
        self.assertEqual(
            (current["status"], current["outcome"]),
            ("done", RefreshRequestOutcome.OFFERS_FOUND),
        )
        self.assertTrue(current["is_current_identity"])
        self.assertIsNone(current["revision_retired_at"])
        self.assertEqual(youtube["request_id"], req_b_youtube.pk)
        self.assertEqual(youtube["outcome"], RefreshRequestOutcome.OFFERS_FOUND)

        watchmode = self.report_execution_source(payload, "watchmode")
        self.assertEqual(
            {record["request_id"] for record in watchmode["revisions"]},
            {req_a_watchmode.pk, req_b_watchmode.pk},
        )
        watchmode_by_request = self.records_by_request(watchmode)
        self.assertEqual(
            watchmode_by_request[req_a_watchmode.pk]["outcome"],
            RefreshRequestOutcome.TITLE_NOT_FOUND,
        )
        self.assertEqual(
            watchmode_by_request[req_b_watchmode.pk]["outcome"],
            RefreshRequestOutcome.NO_OFFER,
        )
        self.assertEqual(watchmode_by_request[req_a_watchmode.pk]["tmdb_id"], 7001)
        self.assertEqual(watchmode_by_request[req_b_watchmode.pk]["tmdb_id"], 7002)
        self.assertEqual(watchmode_by_request[req_a_watchmode.pk]["country"], "NL")
        self.assertEqual(watchmode_by_request[req_b_watchmode.pk]["country"], "NL")

    def test_a_to_b_to_a_historical_report_keeps_revisions_distinct_and_current_offer_unattributed(self):
        WatchlistItem.objects.create(movie=self.movie, user_id=1)
        batch = uuid.uuid4()
        base = timezone.now() - timedelta(hours=1)
        source = "streaming_availability"
        revision_a = self.revision
        req_a = self.historical_request(
            self.movie, revision_a, source, batch, country="NL", status="done",
            outcome=RefreshRequestOutcome.NO_OFFER, requested_at=base,
        )
        revision_b = self.change_identity(7002)
        req_b = self.historical_request(
            self.movie, revision_b, source, batch, country="NL", status="done",
            outcome=RefreshRequestOutcome.OFFERS_FOUND,
            requested_at=base + timedelta(minutes=5),
        )
        revision_c = self.change_identity(7001)
        self.assertNotEqual(revision_c.pk, revision_a.pk)
        req_c = self.historical_request(
            self.movie, revision_c, source, batch, country="NL", status="done",
            outcome=RefreshRequestOutcome.OFFERS_FOUND,
            requested_at=base + timedelta(minutes=10),
        )
        self.current_offer(source, tmdb_id=7001, country="NL")

        payload = self.report_payload(batch, country="NL")
        self.assertTrue(payload["historical_batch"])
        self.assertEqual(payload["totals"]["available"], 1)
        evidence = self.report_execution_source(payload, source)
        self.assertEqual(
            {record["request_id"] for record in evidence["revisions"]},
            {req_a.pk, req_b.pk, req_c.pk},
        )
        records = self.records_by_request(evidence)
        old_a = records[req_a.pk]
        self.assertEqual(old_a["revision_id"], revision_a.pk)
        self.assertEqual(old_a["revision_movie_id"], self.movie.pk)
        self.assertEqual(old_a["tmdb_id"], 7001)
        self.assertEqual(old_a["typed_identity"], {"tmdb_id": 7001, "content_type": "movie"})
        self.assertEqual(old_a["outcome"], RefreshRequestOutcome.NO_OFFER)
        self.assertFalse(old_a["is_current_identity"])
        self.assertIsNotNone(old_a["revision_retired_at"])
        self.assertIsNone(old_a["offers"])
        self.assertFalse(old_a["offers_known"])
        middle_b = records[req_b.pk]
        self.assertEqual(middle_b["revision_id"], revision_b.pk)
        self.assertEqual(middle_b["tmdb_id"], 7002)
        self.assertEqual(middle_b["typed_identity"], {"tmdb_id": 7002, "content_type": "movie"})
        self.assertEqual(middle_b["outcome"], RefreshRequestOutcome.OFFERS_FOUND)
        self.assertFalse(middle_b["is_current_identity"])
        self.assertIsNotNone(middle_b["revision_retired_at"])
        self.assertIsNone(middle_b["offers"])
        self.assertFalse(middle_b["offers_known"])
        current_a = records[req_c.pk]
        self.assertEqual(current_a["revision_id"], revision_c.pk)
        self.assertNotEqual(current_a["revision_id"], old_a["revision_id"])
        self.assertEqual(current_a["tmdb_id"], 7001)
        self.assertEqual(current_a["typed_identity"], {"tmdb_id": 7001, "content_type": "movie"})
        self.assertEqual(current_a["outcome"], RefreshRequestOutcome.OFFERS_FOUND)
        self.assertTrue(current_a["is_current_identity"])
        self.assertIsNone(current_a["revision_retired_at"])
        self.assertEqual(evidence["request_id"], req_c.pk)
        self.assertEqual(evidence["identity_revision_id"], revision_c.pk)

        row = self.report_source_row(payload, source)
        self.assertTrue(row["historical_batch"])
        self.assertIsNone(row["offers"])
        self.assertIsNone(row["quota"])
        self.assertFalse(row["offers_known"])
        self.assertFalse(row["quota_known"])

    def test_historical_report_nulls_live_offers_and_quota_but_keeps_terminal_outcome(self):
        WatchlistItem.objects.create(movie=self.movie, user_id=1)
        batch = uuid.uuid4()
        base = timezone.now() - timedelta(hours=1)
        source = "streaming_availability"
        ApiCallCounter.objects.create(
            service=source,
            count=SOURCE_DAILY_LIMITS[source],
            call_date=timezone.now().date(),
        )
        old_req = self.historical_request(
            self.movie, self.revision, source, batch, country="NL", status="done",
            outcome=RefreshRequestOutcome.OFFERS_FOUND, requested_at=base,
        )
        self.change_identity(7002)
        self.current_offer(source, tmdb_id=7002, country="NL")

        payload = self.report_payload(batch, country="NL")
        self.assertTrue(payload["historical_batch"])
        self.assertEqual(payload["totals"]["available"], 1)
        row = self.report_source_row(payload, source)
        self.assertTrue(row["historical_batch"])
        self.assertIsNone(row["offers"])
        self.assertIsNone(row["quota"])
        self.assertFalse(row["offers_known"])
        self.assertFalse(row["quota_known"])
        evidence = self.report_execution_source(payload, source)
        record = self.records_by_request(evidence)[old_req.pk]
        self.assertEqual(
            (record["status"], record["outcome"]),
            ("done", RefreshRequestOutcome.OFFERS_FOUND),
        )
        self.assertEqual(record["request_id"], old_req.pk)
        self.assertIsNone(record["offers"])
        self.assertFalse(record["offers_known"])

    def assert_historical_gap_keeps_run_partial(self, *, status, outcome, last_error=""):
        WatchlistItem.objects.create(movie=self.movie, user_id=1)
        batch = uuid.uuid4()
        base = timezone.now() - timedelta(hours=1)
        source = "streaming_availability"
        gap_request = self.historical_request(
            self.movie, self.revision, source, batch, country="NL",
            status=status, outcome=outcome, last_error=last_error, requested_at=base,
        )
        current_revision = self.change_identity(7002)
        current_request = self.historical_request(
            self.movie, current_revision, source, batch, country="NL",
            status="done", outcome=RefreshRequestOutcome.OFFERS_FOUND,
            requested_at=base + timedelta(minutes=5),
        )
        self.current_offer(source, tmdb_id=7002, country="NL")

        payload = self.report_payload(batch, country="NL")
        self.assertTrue(payload["historical_batch"])
        self.assertEqual(payload["totals"]["available"], 1)
        records = self.records_by_request(
            self.report_execution_source(payload, source)
        )
        self.assertEqual(records[gap_request.pk]["status"], status)
        self.assertEqual(records[gap_request.pk]["outcome"], outcome)
        self.assertTrue(records[current_request.pk]["is_current_identity"])

        run = self.finalise_watchlist_run(batch, country="NL")
        self.assertEqual(run.status, AvailabilityRefreshStatus.PARTIAL)
        self.assertEqual(run.available_titles, 1)

    def test_historical_inconclusive_revision_keeps_run_partial_despite_current_success(self):
        self.assert_historical_gap_keeps_run_partial(
            status="done",
            outcome=RefreshRequestOutcome.INCONCLUSIVE,
        )

    def test_historical_failed_revision_keeps_run_partial_despite_current_success(self):
        self.assert_historical_gap_keeps_run_partial(
            status="failed",
            outcome="",
            last_error="RuntimeError: simulated failure",
        )

    def test_current_only_batch_report_keeps_original_shape_without_historical_fields(self):
        WatchlistItem.objects.create(movie=self.movie, user_id=1)
        batch = uuid.uuid4()
        source = "streaming_availability"
        self.historical_request(
            self.movie, self.revision, source, batch, country="NL", status="done",
            outcome=RefreshRequestOutcome.NO_OFFER,
        )

        payload = self.report_payload(batch, country="NL")
        self.assertNotIn("historical_batch", payload)
        self.assertNotIn("execution_evidence", payload)
        row = self.report_source_row(payload, source)
        self.assertEqual(row["offers"], 0)
        self.assertIsInstance(row["quota"], dict)
        self.assertEqual(row["total"], 1)
        self.assertEqual(row["successful"], 1)
        for source_row in payload["sources"]:
            self.assertNotIn("historical_batch", source_row)
            self.assertNotIn("offers_known", source_row)
            self.assertNotIn("quota_known", source_row)

    def test_null_and_unknown_revision_attribution_is_historical_and_conservative(self):
        WatchlistItem.objects.create(movie=self.movie, user_id=1)
        batch = uuid.uuid4()
        base = timezone.now() - timedelta(hours=1)
        current_source = "streaming_availability"
        current_request = self.historical_request(
            self.movie, self.revision, current_source, batch, country="NL",
            status="done", outcome=RefreshRequestOutcome.OFFERS_FOUND,
            requested_at=base + timedelta(minutes=2),
        )
        null_request = self.historical_request(
            self.movie, self.revision, "youtube", batch, country="NL",
            status="failed", outcome="", last_error="RuntimeError: unattributed",
            requested_at=base,
        )
        RefreshRequest.objects.filter(pk=null_request.pk).update(identity_revision=None)
        unknown_revision = MovieIdentityRevision.objects.create(
            movie=self.movie, origin="unknown"
        )
        unknown_request = self.historical_request(
            self.movie, unknown_revision, "watchmode", batch, country="NL",
            status="done", outcome=RefreshRequestOutcome.INCONCLUSIVE,
            requested_at=base + timedelta(minutes=1),
        )
        self.current_offer(current_source, tmdb_id=7001, country="NL")

        payload = self.report_payload(batch, country="NL")
        self.assertTrue(payload["historical_batch"])
        self.assertEqual(payload["totals"]["available"], 1)
        null_record = self.records_by_request(
            self.report_execution_source(payload, "youtube")
        )[null_request.pk]
        self.assertEqual(null_record["request_id"], null_request.pk)
        self.assertIsNone(null_record["identity_revision_id"])
        self.assertIsNone(null_record["revision_id"])
        self.assertIsNone(null_record["revision_movie_id"])
        self.assertIsNone(null_record["tmdb_id"])
        self.assertIsNone(null_record["content_type"])
        self.assertEqual(
            null_record["typed_identity"], {"tmdb_id": None, "content_type": None}
        )
        self.assertEqual(null_record["revision_origin"], "")
        self.assertIsNone(null_record["revision_retired_at"])
        self.assertFalse(null_record["is_current_identity"])
        self.assertEqual(null_record["country"], "NL")
        self.assertEqual(
            (null_record["status"], null_record["outcome"]), ("failed", "")
        )
        self.assertIsNone(null_record["offers"])
        self.assertFalse(null_record["offers_known"])

        unknown_record = self.records_by_request(
            self.report_execution_source(payload, "watchmode")
        )[unknown_request.pk]
        self.assertEqual(unknown_record["identity_revision_id"], unknown_revision.pk)
        self.assertEqual(unknown_record["revision_id"], unknown_revision.pk)
        self.assertEqual(unknown_record["revision_movie_id"], self.movie.pk)
        self.assertIsNone(unknown_record["tmdb_id"])
        self.assertIsNone(unknown_record["content_type"])
        self.assertEqual(
            unknown_record["typed_identity"], {"tmdb_id": None, "content_type": None}
        )
        self.assertEqual(unknown_record["revision_origin"], "unknown")
        self.assertIsNone(unknown_record["revision_retired_at"])
        self.assertFalse(unknown_record["is_current_identity"])
        self.assertEqual(
            (unknown_record["status"], unknown_record["outcome"]),
            ("done", RefreshRequestOutcome.INCONCLUSIVE),
        )
        self.assertIsNone(unknown_record["offers"])
        self.assertFalse(unknown_record["offers_known"])

        current_record = self.records_by_request(
            self.report_execution_source(payload, current_source)
        )[current_request.pk]
        self.assertTrue(current_record["is_current_identity"])
        self.assertEqual(current_record["tmdb_id"], 7001)
        self.assertEqual(
            current_record["typed_identity"],
            {"tmdb_id": 7001, "content_type": "movie"},
        )
        for source in ("youtube", "watchmode", current_source):
            row = self.report_source_row(payload, source)
            self.assertTrue(row["historical_batch"])
            self.assertIsNone(row["offers"])
            self.assertIsNone(row["quota"])
            self.assertFalse(row["offers_known"])
            self.assertFalse(row["quota_known"])

        run = self.finalise_watchlist_run(batch, country="NL")
        self.assertEqual(run.status, AvailabilityRefreshStatus.PARTIAL)
        self.assertEqual(run.available_titles, 1)
