from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase

from tracker.models import Movie, Provider, ScrapedContentMapping
from tracker.services.legacy_manual_review import confirm_mapping
from tracker.services.title_availability_cache import record_title_attempt

from ..domain.enums import CandidateResolutionCategory, ContentType, MatchMethod
from ..domain.models import DiscoveredContent
from ..models import (
    CandidateReviewAudit, ContentMapping, Country, Offer, ProviderContentCandidate, Source,
    TmdbDetailsCache,
)
from ..persistence.repositories import ProviderContentRepository
from ..services.candidate_acceptance import CandidateAcceptanceError, CandidateAcceptanceService
from ..services.legacy_ingest import ingest_scraped_mapping
from ..services.mapping_correction_impact import MappingCorrectionImpactPlanner
from ..services.refresh import AvailabilityRefreshService
from .source_stubs import StubSource, fetch_result, normalized_offer

TIMEOUT = 10


def _locks(sql, table):
    return f'FROM "{table}"' in sql and sql.endswith("FOR UPDATE")


def _accept(content, revision=None):
    gateway = Mock()
    gateway.get_details.return_value = {
        "tmdb_id": 200, "title": "Verified", "content_type": ContentType.MOVIE,
    }
    return CandidateAcceptanceService(gateway=gateway).accept(
        provider_content_id=content.pk, tmdb_id=200, reason="Synthetic review",
        expected_revision=revision,
    )


def _candidate_content():
    provider = Provider.objects.create(slug="order", name="Order")
    source = Source.objects.create(slug=StubSource.slug, name=StubSource.name, type="api")
    content, _created = ProviderContentRepository().upsert(
        provider=provider, source=source, provider_content_id="pid-1",
        content_type=ContentType.MOVIE, title="Synthetic",
    )
    ProviderContentCandidate.objects.create(
        provider_content=content, tmdb_id=200, title="Synthetic", content_type=ContentType.MOVIE,
        resolution_category=CandidateResolutionCategory.UNIQUE_CANDIDATE,
    )
    return content


class MovieFirstAnswerTests(TestCase):
    def _refusal(self, content, revision=None):
        with self.assertRaises(CandidateAcceptanceError) as caught, transaction.atomic():
            _accept(content, revision)
        return caught.exception

    def test_repeat_and_conflict_answers_are_unchanged(self):
        content = _candidate_content()
        key = {"provider": content.provider, "provider_content_id": "pid-1"}
        for state in ("missing", "visible", "quarantined"):
            with self.subTest(movie=state):
                Movie.objects.all().delete()
                ContentMapping.objects.all().delete()
                ProviderContentCandidate.objects.update(review_state="pending")
                if state != "missing":
                    Movie.objects.create(tmdb_id=200, content_type="movie", title="Synthetic",
                                         is_quarantined=state == "quarantined")
                movies = list(Movie.objects.values())

                mapping = ContentMapping.objects.create(
                    **key, source=content.source, content_type="movie", tmdb_id=100,
                    confidence=1.0, match_method=MatchMethod.MANUAL)
                plan = MappingCorrectionImpactPlanner(
                    **key, proposed_tmdb_id=200, proposed_content_type="movie").plan()
                error = self._refusal(content, 1)
                self.assertEqual((error.code, error.status_code),
                                 ("CORRECTION_AUTHORIZATION_REQUIRED", 409))
                self.assertEqual((error.extra["digest"], error.extra["manifest"]["report"]),
                                 (plan["digest"], plan["report"]))
                self.assertEqual(plan["report"]["proposed_tmdb_target"]["in_tracker_movies"],
                                 state != "missing")
                mapping.delete()

                if state == "quarantined":
                    error = self._refusal(content)
                    self.assertEqual((error.code, error.status_code), ("MOVIE_QUARANTINED", 409))
                self.assertEqual(list(Movie.objects.values()), movies)

                ContentMapping.objects.create(
                    **key, source=content.source, content_type="movie", tmdb_id=200,
                    confidence=1.0, match_method=MatchMethod.MANUAL)
                ProviderContentCandidate.objects.update(review_state="accepted")
                CandidateReviewAudit.objects.create(
                    provider_content=content, candidate_tmdb_id=200, action="accept")
                audits = CandidateReviewAudit.objects.count()
                repeat = _accept(content, 1)
                self.assertEqual(repeat["status"], "already_accepted")
                self.assertEqual(repeat["movie"], None if state == "missing" else {
                    "id": movies[0]["id"], "tmdb_id": 200, "title": "Synthetic",
                    "content_type": "movie"})
                self.assertEqual(list(Movie.objects.values()), movies)
                self.assertEqual(CandidateReviewAudit.objects.count(), audits)

    def test_confirmation_locks_movie_before_content(self):
        legacy = ScrapedContentMapping.objects.create(
            provider=Provider.objects.get(slug="nhk_world"), scraped_title="Synthetic",
            scraped_year=2020, scraped_content_type="movie", raw_payload={"content_type": "movie"},
        )
        ingest_scraped_mapping(legacy)
        Movie.objects.create(tmdb_id=200, content_type="movie", title="Synthetic", year=2020)
        TmdbDetailsCache.objects.create(tmdb_id=200, content_type="movie", details={
            "tmdb_id": 200, "title": "Synthetic", "year": 2020, "content_type": "movie",
        })
        tables = ("tracker_scrapedcontentmapping", "tracker_movie", "availability_providercontent",
                  "availability_contentmapping", "availability_providercontentcandidate")
        locked = []

        def observe(execute, sql, params, many, context):
            locked.extend(table for table in tables if _locks(sql, table))
            return execute(sql, params, many, context)

        with connection.execute_wrapper(observe):
            self.assertTrue(confirm_mapping(legacy.pk, 200).is_confirmed)
        # Storing the decision locks the mapping again, just before it decides.
        self.assertEqual(locked, [*tables, "availability_contentmapping"])


class RefreshAcceptanceLockOrderTests(TransactionTestCase):
    def _on_own_connection(self, work, observe):
        try:
            with connection.cursor() as cursor:
                cursor.execute(f"SET lock_timeout = '{TIMEOUT}s'")
            with connection.execute_wrapper(observe):
                return work()
        finally:
            connection.close()

    def test_title_refresh_and_acceptance_of_one_movie_both_finish(self):
        content = _candidate_content()
        Country.objects.get_or_create(code="US", defaults={"name": "United States"})
        movie = Movie.objects.create(tmdb_id=200, content_type="movie", title="Synthetic")
        attempt = record_title_attempt(movie, StubSource.slug, None, track_cache=False)
        service = AvailabilityRefreshService(source=StubSource(fetch_result(
            normalized_offer(provider_id="order", provider_content_id="pid-1", tmdb_id=200),
            contents=[DiscoveredContent("order", "pid-1", "movie", title="Synthetic")],
        )))
        movie_locked, acceptance_ready = Event(), Event()

        def hold_movie(execute, sql, params, many, context):
            result = execute(sql, params, many, context)
            if _locks(sql, "tracker_movie"):
                movie_locked.set()
                self.assertTrue(acceptance_ready.wait(TIMEOUT))
            return result

        def report_lock(execute, sql, params, many, context):
            # Ready once it holds the content, or once it asks for the movie first.
            if _locks(sql, "tracker_movie"):
                acceptance_ready.set()
            result = execute(sql, params, many, context)
            if _locks(sql, "availability_providercontent"):
                acceptance_ready.set()
            return result

        def accept():
            self.assertTrue(movie_locked.wait(TIMEOUT))
            return _accept(content)

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(self._on_own_connection, lambda: service.refresh_content(
                    movie, identity_revision_id=attempt.identity_revision_id,
                    attempt_token=attempt.pk), hold_movie),
                pool.submit(self._on_own_connection, accept, report_lock),
            ]
            errors = [future.exception(timeout=3 * TIMEOUT) for future in futures]
        self.assertEqual(
            [getattr(error.__cause__, "sqlstate", None) or error for error in errors if error], [])

        self.assertEqual(futures[1].result()["status"], "accepted")
        mapping = ContentMapping.objects.get()
        self.assertEqual((mapping.tmdb_id, mapping.match_method), (200, MatchMethod.MANUAL))
        self.assertEqual(Offer.objects.get().tmdb_id, 200)
        movie.refresh_from_db()
        self.assertEqual(movie.canonical_title, "Verified")
