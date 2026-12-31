from concurrent.futures import Future
from threading import Event, Thread
from unittest.mock import Mock

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase

from tracker.models import Provider, ScrapedContentMapping
from tracker.services.legacy_manual_review import confirm_mapping

from ..domain.enums import CandidateResolutionCategory, ContentType, MatchMethod
from ..models import (
    CandidateReviewAudit, ContentMapping, ProviderContent, ProviderContentCandidate,
    Source, TmdbDetailsCache,
)
from ..persistence.repositories import MappingRepository
from ..services.candidate_acceptance import (
    CandidateAcceptanceError, CandidateAcceptanceService, CandidateRejectionService,
)
from ..services.legacy_ingest import ingest_scraped_mapping


class MappingOwnershipTests(TransactionTestCase):
    def setUp(self):
        self.provider = Provider.objects.create(slug="fixture", name="Fixture")
        self.source = Source.objects.create(slug="fixture", name="Fixture", type="api")

    def _record(self, slot, method):
        return MappingRepository().record(
            provider=self.provider, source=self.source, content=slot,
            provider_content_id=slot.provider_content_id, content_type=slot.content_type,
            tmdb_id=100, confidence=1.0 if method == MatchMethod.MANUAL else 0.8,
            match_method=method,
        )

    def _accept(self, candidate, revision):
        gateway = Mock()
        gateway.get_details.return_value = {
            "tmdb_id": candidate.tmdb_id, "title": "Fixture", "content_type": candidate.content_type,
        }
        try:
            return CandidateAcceptanceService(gateway=gateway).accept(
                provider_content_id=candidate.provider_content_id, tmdb_id=candidate.tmdb_id,
                reason="Fixture review", expected_revision=revision, has_expected_revision=True,
            )
        except CandidateAcceptanceError as error:
            return error

    def _concurrent(self, first, second):
        # Hold the first mapping lock until the other connection asks for a lock that
        # the first one has: the movie if both accept the same one, else the mapping.
        same_movie = (first.tmdb_id, first.content_type) == (second.tmdb_id, second.content_type)
        locked, reading = Event(), Event()
        result = Future()

        def mapping_lock(sql):
            return '"availability_contentmapping"' in sql and 'FOR UPDATE' in sql

        def hold(execute, sql, params, many, context):
            value = execute(sql, params, many, context)
            if mapping_lock(sql):
                locked.set()
                self.assertTrue(reading.wait(10))
            return value

        def signal(execute, sql, params, many, context):
            if mapping_lock(sql) or (same_movie and '"tracker_movie"' in sql and 'FOR UPDATE' in sql):
                reading.set()
            return execute(sql, params, many, context)

        def worker():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '10s'")
                self.assertTrue(locked.wait(10))
                with connection.execute_wrapper(signal):
                    result.set_result(self._accept(second, 1))
            except BaseException as error:
                result.set_exception(error)
            finally:
                connections.close_all()

        thread = Thread(target=worker, daemon=True)
        thread.start()
        try:
            with connection.execute_wrapper(hold):
                accepted = self._accept(first, 1)
        finally:
            thread.join(20)
            self.assertFalse(thread.is_alive())
        return accepted, result.result(timeout=1)

    def _case(self, method, target, concurrent):
        native = f"{method}-{target}-{concurrent}"
        slots, candidates = [], []
        for season, (tmdb_id, kind) in enumerate(((100, ContentType.SERIES), target), 1):
            slot = ProviderContent.objects.create(
                provider=self.provider, source=self.source, provider_content_id=native,
                title="Fixture", content_type=kind, season_number=season,
            )
            slots.append(slot)
            candidates.append(ProviderContentCandidate.objects.create(
                provider_content=slot, tmdb_id=tmdb_id, content_type=kind, title="Fixture",
                resolution_category=CandidateResolutionCategory.UNIQUE_CANDIDATE,
            ))
        mapping, _ = self._record(slots[0], method)
        revision = 1 if method == MatchMethod.MANUAL else 2
        if concurrent:
            responses = self._concurrent(*candidates)
        else:
            responses = self._accept(candidates[0], 1), self._accept(candidates[1], revision)
        stale = concurrent and revision == 2
        both = not stale and target == (100, ContentType.SERIES)

        def check_state():
            mapping.refresh_from_db()
            self.assertEqual(mapping.content_id, slots[0].pk)
            self.assertEqual((mapping.tmdb_id, mapping.content_type, mapping.revision,
                              mapping.match_method), (100, ContentType.SERIES, revision, MatchMethod.MANUAL))
            for index, candidate in enumerate(candidates):
                candidate.refresh_from_db()
                audits = CandidateReviewAudit.objects.filter(provider_content=slots[index])
                if index and not both:
                    self.assertEqual(candidate.review_state, "pending")
                    self.assertFalse(audits.exists())
                    continue
                self.assertEqual(candidate.review_state, "accepted")
                audit = audits.get()
                self.assertEqual((audit.action, audit.candidate_tmdb_id, audit.verified_tmdb_id,
                                  audit.verified_content_type, audit.previous_review_state,
                                  audit.resulting_review_state, audit.resulting_revision),
                                 ("accept", 100, 100, ContentType.SERIES, "pending", "accepted", revision))
                self.assertEqual(responses[index]["audit"]["id"], audit.pk)

        for index, response in enumerate(responses):
            if index and not both:
                self.assertIsInstance(response, CandidateAcceptanceError)
                self.assertEqual((response.status_code, response.code), (409,
                    "STALE_MAPPING_REVISION" if stale else "CORRECTION_AUTHORIZATION_REQUIRED"))
                continue
            self.assertEqual(response["status"], "accepted")
            self.assertEqual(response["candidate"], {
                "id": candidates[index].pk, "tmdb_id": 100, "review_state": "accepted",
            })
            self.assertEqual(response["mapping"]["id"], mapping.pk)
            self.assertEqual(response["mapping"]["revision"], revision)
            for key in ("movie", "mapping"):
                self.assertEqual((response[key]["tmdb_id"], response[key]["content_type"]),
                                 (100, ContentType.SERIES))
        check_state()
        repeat = self._accept(candidates[0], revision)
        expected = dict(responses[0], status="already_accepted")
        del expected["audit"]
        self.assertEqual(repeat, expected)
        check_state()
        for slot in slots:
            refreshed, changed = self._record(slot, MatchMethod.EXTERNAL_ID)
            self.assertFalse(changed)
            self.assertEqual(refreshed.pk, mapping.pk)
            self.assertEqual(refreshed.content_id, slots[0].pk)
            check_state()

        if target != (100, ContentType.SERIES):
            rejected = CandidateRejectionService().reject(
                provider_content_id=slots[1].pk, tmdb_id=target[0], reason="Different target",
            )
            self.assertEqual(rejected["status"], "rejected")
            mapping.refresh_from_db()
            self.assertEqual((mapping.content_id, mapping.tmdb_id, mapping.content_type),
                             (slots[0].pk, 100, ContentType.SERIES))
            for candidate in candidates:
                candidate.refresh_from_db()
            self.assertEqual([c.review_state for c in candidates], ["accepted", "rejected"])
            self.assertEqual(slots[0].review_audits.get().pk, responses[0]["audit"]["id"])
            self.assertEqual(slots[1].review_audits.get().pk, rejected["audit"]["id"])

    def test_shared_native_key(self):
        for method in (MatchMethod.EXTERNAL_ID, MatchMethod.MANUAL):
            for target in ((100, ContentType.SERIES), (200, ContentType.SERIES), (100, ContentType.MOVIE)):
                for concurrent in (False, True):
                    with self.subTest(method=method, target=target, concurrent=concurrent):
                        self._case(method, target, concurrent)


class LegacyOwnershipTests(TestCase):
    def test_confirmation_with_shared_native_key(self):
        provider = Provider.objects.get(slug="nhk_world")
        legacy = ScrapedContentMapping.objects.create(
            provider=provider, scraped_title="Fixture Identity", scraped_year=2020,
            scraped_content_type="movie", raw_payload={"content_type": "movie"},
        )
        slot = ingest_scraped_mapping(legacy)
        other = ProviderContent.objects.create(
            provider=provider, source=slot.source, provider_content_id=slot.provider_content_id,
            title=slot.title, content_type="movie", season_number=2,
        )
        mapping, _ = MappingRepository().record(
            provider=provider, source=slot.source, provider_content_id=slot.provider_content_id,
            content_type="movie", tmdb_id=100, confidence=1.0, match_method=MatchMethod.MANUAL,
            content=other,
        )
        pending = ProviderContentCandidate.objects.create(
            provider_content=other, tmdb_id=100, content_type="movie", title=slot.title,
            resolution_category=CandidateResolutionCategory.UNIQUE_CANDIDATE,
        )
        TmdbDetailsCache.objects.create(tmdb_id=100, content_type="movie", details={
            "tmdb_id": 100, "title": slot.title, "year": 2020, "content_type": "movie",
        })
        result = confirm_mapping(legacy.pk, 100)
        self.assertEqual((result.is_confirmed, result.movie.tmdb_id, result.movie.content_type),
                         (True, 100, "movie"))
        mapping.refresh_from_db()
        self.assertEqual(mapping.content_id, other.pk)
        self.assertEqual((mapping.tmdb_id, mapping.content_type), (100, "movie"))
        pending.refresh_from_db()
        self.assertEqual(pending.review_state, "pending")
        self.assertEqual(ProviderContentCandidate.objects.get(provider_content=slot).review_state, "accepted")
        audit = CandidateReviewAudit.objects.get()
        self.assertEqual((audit.provider_content_id, audit.verified_tmdb_id, audit.verified_content_type,
                          audit.resulting_revision), (slot.pk, 100, "movie", mapping.revision))
