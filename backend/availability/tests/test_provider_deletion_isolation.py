from contextlib import contextmanager
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib import admin
from django.db import connection, transaction
from django.test import Client, TransactionTestCase

from tracker.models import (
    CatalogueReconciliationRecord, CatalogueReconciliationRun, Movie, Provider,
    ScrapedContentMapping, Subscription,
)
from tracker.scrapers.base import ScrapedItem
from tracker.services.catalogue_discovery import _persist_unclassified_observation
from tracker.services.incremental_catalogue_reconciliation import run_incremental_reconciliation
from tracker.tests.discovery_fixtures import enable_discovery_fixtures

from ..domain.enums import CandidateResolutionCategory, CandidateReviewState, ContentType
from ..domain.models import DiscoveredContent
from ..models import ContentMapping, ProviderContent, ProviderContentCandidate
from ..services.candidate_acceptance import CandidateAcceptanceService
from ..services.legacy_ingest import ingest_scraped_mapping
from ..services.refresh import AvailabilityRefreshService
from ..services.write_barrier import deletion_barrier
from ..sources.base import SourceCapabilities, SourceFetchResult


class ProviderDeletionTests(TransactionTestCase):
    def setUp(self):
        self.provider = Provider.objects.create(slug="race", name="Race", is_enabled=True)
        self.url = "/api/providers/race/"
        movie = Movie.objects.create(tmdb_id=200, title="Synthetic", year=2020)
        self.row = ScrapedContentMapping.objects.create(
            provider=self.provider, scraped_title=movie.title, scraped_year=2020, movie=movie,
        )
        ingest_scraped_mapping(self.row)
        self.content = ProviderContent.objects.get(provider=self.provider)
        self.mapping = ContentMapping.objects.get(provider=self.provider)
        ProviderContentCandidate.objects.create(
            provider_content=self.content, tmdb_id=200, title=movie.title,
            content_type=ContentType.MOVIE, review_state=CandidateReviewState.PENDING,
            resolution_category=CandidateResolutionCategory.UNIQUE_CANDIDATE,
        )

    def _accept(self):
        gateway = MagicMock()
        gateway.get_details.return_value = {
            "tmdb_id": 200, "title": "Synthetic", "content_type": ContentType.MOVIE,
        }
        result = CandidateAcceptanceService(gateway=gateway).accept(
            provider_content_id=self.content.pk, tmdb_id=200, reason="Synthetic review",
            expected_revision=self.mapping.revision, has_expected_revision=True,
        )
        self.assertEqual(result["status"], "accepted")

    @contextmanager
    def _during_write(self, write, model=ProviderContent):
        locked, resume = Event(), Event()
        errors = []
        table = f'FROM "{model._meta.db_table}"'

        def pause(execute, sql, params, many, context):
            result = execute(sql, params, many, context)
            if not locked.is_set() and (
                (table in sql and "FOR UPDATE" in sql) or sql.startswith(f'UPDATE "{model._meta.db_table}"')
            ):
                locked.set()
                self.assertTrue(resume.wait(10))
            return result

        def worker():
            try:
                with connection.execute_wrapper(pause):
                    write()
            except Exception as exc:
                errors.append(exc)
                locked.set()
            finally:
                connection.close()

        def release(execute, sql, params, many, context):
            # Before the fix deletion already owns the mapping/subscription
            # when it reaches the competing row. Afterwards it locks it first.
            if (table in sql and ("FOR UPDATE" in sql or sql.startswith("DELETE"))) or (
                model is ProviderContent and sql.startswith('DELETE FROM "availability_providercontentcandidate"')
            ):
                resume.set()
            return execute(sql, params, many, context)

        thread = Thread(target=worker, daemon=True)
        thread.start()
        try:
            self.assertTrue(locked.wait(10))
            with connection.execute_wrapper(release):
                yield
        finally:
            resume.set()
            thread.join(15)
            self.assertFalse(thread.is_alive())
            if errors:
                raise errors[0]

    def test_provider_deletion_is_refused_while_a_writer_saves(self):
        def refresh():
            source = SimpleNamespace(slug="race-api", name="Race API", source_type="api",
                                     capabilities=SourceCapabilities())
            content = DiscoveredContent(
                provider_id=self.provider.slug, provider_content_id=self.content.provider_content_id,
                content_type=ContentType.MOVIE, title="Refreshed", external_ids={"tmdb": "200"},
            )
            AvailabilityRefreshService(source=source)._persist_catalogue(SourceFetchResult(contents=[content]))
            self.content.refresh_from_db()
            self.assertEqual(self.content.title, "Refreshed")

        for write in (self._accept, refresh):
            with self.subTest(writer=write.__name__), self._during_write(write):
                self.assertEqual(self.client.delete(self.url).status_code, 503)
                self.assertTrue(ContentMapping.objects.filter(pk=self.mapping.pk).exists())

    def test_provider_deletion_and_subscription_change_both_finish(self):
        Subscription.objects.create(provider=self.provider)

        def unsubscribe():
            response = Client().post(self.url + "toggle/")
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json()["is_subscribed"])

        with self._during_write(unsubscribe, Provider):
            self.assertEqual(self.client.delete(self.url).status_code, 204)
        self.assertFalse(Provider.objects.filter(pk=self.provider.pk).exists())
        self.assertFalse(Subscription.objects.filter(provider=self.provider).exists())

    def test_provider_deletion_ignores_unrelated_advisory_locks(self):
        def unrelated_work():
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("SELECT pg_try_advisory_xact_lock(12345)")
                self.assertTrue(cursor.fetchone()[0])
                Movie.objects.select_for_update().get(pk=self.row.movie_id)

        with self._during_write(unrelated_work, Movie):
            self.assertEqual(self.client.delete(self.url).status_code, 204)

    def test_scraped_row_deletion_and_acceptance_both_finish(self):
        with self._during_write(self._accept):
            self.row.delete()
        self.assertFalse(ContentMapping.objects.filter(pk=self.mapping.pk).exists())
        self.assertFalse(ProviderContent.objects.filter(pk=self.content.pk).exists())

    def test_provider_content_cannot_be_deleted_in_admin(self):
        model_admin = admin.site.get_model_admin(ProviderContent)
        request = MagicMock()
        request.user.has_perm.return_value = True
        self.assertFalse(model_admin.has_delete_permission(request, self.content))
        self.assertNotIn("delete_selected", model_admin.get_actions(request))

    def _hold_deletion_barrier(self):
        with deletion_barrier("test deletion"), transaction.atomic():
            Provider.objects.select_for_update().get(pk=self.provider.pk)

    def test_refused_reconciliation_ends_partial_and_keeps_its_checkpoint(self):
        enable_discovery_fixtures(self)
        provider, _ = Provider.objects.get_or_create(slug="hydrahd", defaults={"name": "HydraHD"})
        item = ScrapedItem(title="Synthetic", provider_slug=provider.slug, content_type="movie",
                           source_url="https://hydrahd.gd/movie/synthetic", raw_payload={"id": "synthetic"})
        _persist_unclassified_observation(provider=provider, item=item, partition="movies")
        with self._during_write(self._hold_deletion_barrier, Provider):
            report = run_incremental_reconciliation(provider.slug, apply=True, interval=0)
        self.assertEqual(report["status"], "PARTIAL")
        self.assertEqual(report["last_error"], "MaintenanceInProgress")
        run = CatalogueReconciliationRun.objects.get(provider=provider)
        self.assertEqual(run.status, "PARTIAL")
        self.assertEqual(run.lease_owner, "")
        self.assertIsNone(run.lease_expires_at)
        self.assertIsNone(run.last_completed_record_id)
        self.assertFalse(CatalogueReconciliationRecord.objects.exists())
        resumed = run_incremental_reconciliation(provider.slug, apply=True, interval=0)
        self.assertEqual(len(resumed["records"]), 1)

    def test_review_actions_answer_503_while_the_barrier_is_held(self):
        base = f"/api/admin/provider-content/{self.content.pk}/candidates/200/"
        review = {"reason": "Synthetic review", "expected_revision": self.mapping.revision}
        confirm = {"mapping_id": self.row.pk, "tmdb_id": 200}
        details = {"tmdb_id": 200, "title": "Synthetic", "content_type": ContentType.MOVIE}
        with self._during_write(self._hold_deletion_barrier, Provider), patch(
            "availability.services.candidate_acceptance.TMDbCandidateGateway.get_details", return_value=details,
        ):
            for url, body in ((base + "accept/", review), (base + "reject/", review),
                              ("/api/scrapers/confirm-match/", confirm)):
                with self.subTest(url=url):
                    response = self.client.post(url, body, content_type="application/json",
                                                HTTP_X_OPERATOR_ROLE="admin")
                    self.assertEqual(response.status_code, 503, response.content)
                    self.assertIn("try again", response.json()["error"].lower())
