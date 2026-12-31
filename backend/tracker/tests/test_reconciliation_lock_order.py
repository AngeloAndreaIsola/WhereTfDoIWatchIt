"""Incremental reconciliation follows the shared movie, content, mapping lock order."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic
from types import SimpleNamespace

from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature

from availability.domain.enums import CandidateResolutionCategory, CandidateReviewState, MatchMethod
from availability.domain.models import DiscoveredContent
from availability.models import ContentMapping, ProviderContent, ProviderContentCandidate
from availability.services.candidate_acceptance import CandidateAcceptanceError, CandidateRejectionService
from availability.services.refresh import AvailabilityRefreshService
from availability.sources.base import SourceCapabilities, SourceFetchResult
from tracker.models import DiscoveredCatalogueRecord, Movie, Provider
from tracker.services.title_availability_cache import record_title_attempt

from .test_publication_concurrency import TIMEOUT, _backend_pid, _on_own_connection
from .test_reconciliation_parity import ParityFixtures


@skipUnlessDBFeature("has_select_for_update")
@override_settings(TMDB_API_KEY="fixture-only")
class ReconciliationLockOrderTests(ParityFixtures, TransactionTestCase):
    def setUp(self):
        super().setUp()
        Provider.objects.filter(pk=self.provider.pk).update(is_enabled=True)
        self.cache()

    def pause_after_lock(self, work, model, meanwhile, *, occurrence=1):
        """Run meanwhile() here while work() holds its nth lock on model elsewhere."""
        paused, resume = Event(), Event()
        pids, seen = [], []

        def pause(execute, sql, params, many, context):
            result = execute(sql, params, many, context)
            if f'FROM "{model._meta.db_table}"' in sql and "FOR UPDATE" in sql:
                seen.append(sql)
                if len(seen) == occurrence:
                    paused.set()
                    if not resume.wait(TIMEOUT):
                        raise AssertionError("worker was never resumed")
            return result

        def worker():
            pids.append(_backend_pid())
            with connection.execute_wrapper(pause):
                return work()

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(_on_own_connection, worker)
            try:
                if not paused.wait(TIMEOUT):
                    future.result(timeout=0)
                    self.fail("worker never reached its lock")
                meanwhile(pids[0])
            finally:
                resume.set()
            return future.exception(timeout=TIMEOUT)

    def reconcile_against(self, writer, model):
        """Release writer only once reconciliation waits for it; both must finish."""
        with ThreadPoolExecutor(max_workers=1) as pool:
            jobs, pids = [], []

            def reconcile():
                pids.append(_backend_pid())
                return self.job(apply=True)

            def start(writer_pid):
                jobs.append(pool.submit(_on_own_connection, reconcile))
                deadline, tick = monotonic() + 5, Event()
                while not (pids and writer_pid in self.blockers(pids[0])):
                    if jobs[0].done():
                        jobs[0].result()
                        self.fail("reconciliation never waited for the writer")
                    self.assertLess(monotonic(), deadline, "reconciliation never waited")
                    tick.wait(0.01)

            writer_error = self.pause_after_lock(writer, model, start)
            job_error = jobs[0].exception(timeout=TIMEOUT)
        self.assertEqual((writer_error, job_error), (None, None))
        report = jobs[0].result()[1]
        self.assertEqual(report["records"][0]["status"], "ASSOCIATED")

    def blockers(self, pid):
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_blocking_pids(%s)", [pid])
            return cursor.fetchone()[0]

    def test_title_refresh_and_reconciliation_both_finish(self):
        mapping = self.mapping()
        movie = Movie.objects.get(tmdb_id=mapping.tmdb_id)
        source = SimpleNamespace(slug="race-api", name="Race API", source_type="api",
                                 capabilities=SourceCapabilities())
        attempt = record_title_attempt(movie, source.slug, "NL", track_cache=False)
        content = DiscoveredContent(
            provider_id=self.provider.slug, provider_content_id=mapping.provider_content_id,
            content_type="movie", title="Refreshed", external_ids={"tmdb": str(movie.tmdb_id)},
        )

        def refresh():
            AvailabilityRefreshService(source=source)._persist(
                SourceFetchResult(contents=[content]), tmdb_id=movie.tmdb_id, movie_id=movie.pk,
                identity_revision_id=attempt.identity_revision_id, content_type="movie",
                attempt_token=attempt.pk, country="NL",
            )

        self.reconcile_against(refresh, Movie)
        mapping.refresh_from_db()
        self.assertEqual(mapping.tmdb_id, movie.tmdb_id)
        self.assertEqual(mapping.content.title, "Refreshed")

    def test_rejection_and_reconciliation_both_finish(self):
        mapping = self.mapping()
        ContentMapping.objects.filter(pk=mapping.pk).update(match_method=MatchMethod.MANUAL)
        candidate = ProviderContentCandidate.objects.create(
            provider_content=mapping.content, tmdb_id=mapping.tmdb_id, title=self.record.title,
            content_type="movie", review_state=CandidateReviewState.PENDING,
            resolution_category=CandidateResolutionCategory.UNIQUE_CANDIDATE,
        )

        def reject():
            with self.assertRaises(CandidateAcceptanceError) as refused:
                CandidateRejectionService().reject(
                    provider_content_id=mapping.content_id, tmdb_id=mapping.tmdb_id, reason="Synthetic",
                )
            self.assertEqual(refused.exception.code, "CORRECTION_AUTHORIZATION_REQUIRED")

        self.reconcile_against(reject, ProviderContent)
        candidate.refresh_from_db()
        mapping.refresh_from_db()
        self.assertEqual(candidate.review_state, CandidateReviewState.PENDING)
        self.assertEqual(mapping.match_method, MatchMethod.MANUAL)

    def test_reconciliation_does_not_lock_the_provider(self):
        def lock_provider(_pid):
            with transaction.atomic():
                Provider.objects.select_for_update(nowait=True).get(pk=self.provider.pk)

        # The second record lock is the one in persist_verified.
        error = self.pause_after_lock(
            lambda: self.job(apply=True), DiscoveredCatalogueRecord, lock_provider, occurrence=2)
        self.assertIsNone(error)
        self.assertTrue(ContentMapping.objects.filter(provider=self.provider).exists())
