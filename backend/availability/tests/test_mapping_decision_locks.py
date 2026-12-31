from threading import Event, Thread
from time import monotonic

from django.db import connection, transaction

from tracker.models import Movie, Provider, ScrapedContentMapping
from tracker.services.legacy_manual_review import confirm_mapping

from ..domain.enums import CandidateResolutionCategory, ContentType, MatchMethod
from ..domain.models import DiscoveredContent
from ..models import ContentMapping, ProviderContent, ProviderContentCandidate, TmdbDetailsCache
from ..services.candidate_scoring import persist_candidates
from ..services.legacy_ingest import ingest_scraped_mapping
from ..services.refresh import AvailabilityRefreshService, _content_row_key
from .source_stubs import StubSource, fetch_result, normalized_offer
from .test_mapping_insert_race import MappingRaceTestCase


class MappingDecisionLockTests(MappingRaceTestCase):
    def _race_after_read(self, table, first, second):
        """Resume the reader when the competitor commits or waits on it."""
        started = Event()
        done = Event()
        errors = []

        def compete():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '15s'")
                second()
            except Exception as exc:
                errors.append(exc)
            finally:
                connection.close()
                done.set()

        worker = Thread(target=compete, daemon=True)

        def observe(execute, sql, params, many, context):
            result = execute(sql, params, many, context)
            if not started.is_set() and f'FROM "{table}"' in sql and 'LIMIT' in sql and (
                table == ContentMapping._meta.db_table or 'FOR UPDATE' in sql
            ):
                started.set()
                worker.start()
                deadline = monotonic() + 10
                with connection.cursor() as cursor:
                    while not done.is_set():
                        # The activity view is otherwise cached for the whole transaction.
                        cursor.execute("SELECT pg_stat_clear_snapshot()")
                        cursor.execute("SELECT EXISTS (SELECT FROM pg_stat_activity "
                                       "WHERE pg_backend_pid() = ANY(pg_blocking_pids(pid)))")
                        if cursor.fetchone()[0]:
                            break
                        self.assertLess(monotonic(), deadline)
            return result

        try:
            with transaction.atomic(), connection.execute_wrapper(observe):
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL statement_timeout = '15s'")
                first()
        finally:
            if started.is_set():
                worker.join(20)
                self.assertFalse(worker.is_alive())
        self.assertTrue(started.is_set())
        if errors:
            raise errors[0]

    def test_manual_decision_survives_a_refresh_that_read_first(self):
        self._record(100, 0.5, self.now)
        self._race_after_read(
            ContentMapping._meta.db_table,
            lambda: self._record(200, 0.9, self.now),
            lambda: self._record(300, 1.0, self.now, method=MatchMethod.MANUAL),
        )
        mapping = ContentMapping.objects.get()
        self.assertEqual((mapping.tmdb_id, mapping.match_method), (300, MatchMethod.MANUAL))

    def test_deleted_mapping_is_not_restored_by_a_refresh(self):
        self._record(100, 1.0, self.now, method=MatchMethod.MANUAL)
        service = AvailabilityRefreshService(StubSource())
        result = fetch_result(
            normalized_offer(provider_id="race", provider_content_id="pid-1", tmdb_id=None),
            contents=[DiscoveredContent("race", "pid-1", ContentType.SERIES)],
        )

        def refresh():
            attached = service._attach_tmdb_ids(result, self.source, {})
            self.assertEqual(attached.offers[0].tmdb_id, 100)

        self._race_after_read(ContentMapping._meta.db_table, refresh, ContentMapping.objects.all().delete)
        self.assertFalse(ContentMapping.objects.exists())

    def test_refresh_locks_mappings_in_key_order_and_keeps_first_link(self):
        other = Provider.objects.create(slug="race-two", name="Race two")
        for provider, native_id in ((self.provider, "pid-1"), (self.provider, "pid-2"), (other, "pid-3")):
            ContentMapping.objects.create(
                provider=provider, source=self.source, provider_content_id=native_id,
                content_type=ContentType.SERIES, tmdb_id=100, confidence=0.5,
                match_method=MatchMethod.EXTERNAL_ID,
            )
        entries = [
            DiscoveredContent(slug, native_id, ContentType.SERIES, season_number=season,
                              external_ids={"tmdb": "100"})
            for slug, native_id, season in (
                ("race-two", "pid-3", None), ("race", "pid-2", None),
                ("race", "pid-1", 2), ("race", "pid-1", 1),
            )
        ]
        result = fetch_result(contents=entries)
        service = AvailabilityRefreshService(StubSource())
        reads = []

        def observe(execute, sql, params, many, context):
            if sql.startswith("SELECT") and 'FROM "availability_contentmapping"' in sql:
                reads.append((sql, params))
            return execute(sql, params, many, context)

        with transaction.atomic():
            contents = service._persist_contents(result, self.source)
            with connection.execute_wrapper(observe):
                service._attach_tmdb_ids(result, self.source, contents)

        self.assertEqual(
            [set(params) for _sql, params in reads[:2]],
            [{self.provider.pk, "pid-1", "pid-2"}, {other.pk, "pid-3"}],
        )
        for sql, _params in reads[:2]:
            self.assertTrue(sql.endswith(
                'ORDER BY "availability_contentmapping"."provider_content_id" ASC FOR UPDATE'), sql)
        first_seen = contents[_content_row_key(self.provider, entries[2], ContentType.SERIES)]
        self.assertEqual(ContentMapping.objects.get(provider_content_id="pid-1").content, first_seen)

    def test_shortened_id_finds_the_stored_mapping(self):
        long_id = "x" * 125
        ContentMapping.objects.create(
            provider=self.provider, source=self.source, provider_content_id=long_id[:100],
            content_type=ContentType.SERIES, tmdb_id=100, confidence=1.0,
            match_method=MatchMethod.MANUAL,
        )
        result = fetch_result(
            normalized_offer(provider_id="race", provider_content_id=long_id, tmdb_id=None),
            contents=[DiscoveredContent("race", long_id, ContentType.SERIES)],
        )
        with transaction.atomic():
            attached = AvailabilityRefreshService(StubSource())._attach_tmdb_ids(result, self.source, {})
        self.assertEqual(attached.offers[0].tmdb_id, 100)

    def test_candidate_discovery_and_legacy_confirmation_both_finish(self):
        provider, _ = Provider.objects.get_or_create(slug="nhk_world", defaults={"name": "NHK"})
        legacy = ScrapedContentMapping.objects.create(
            provider=provider, scraped_title="Synthetic", scraped_year=2020,
            scraped_content_type="movie", raw_payload={"content_type": "movie"},
        )
        ingest_scraped_mapping(legacy)
        content = ProviderContent.objects.get(provider=provider)
        Movie.objects.create(tmdb_id=200, content_type="movie", title="Synthetic", year=2020)
        TmdbDetailsCache.objects.create(tmdb_id=200, content_type="movie", details={
            "tmdb_id": 200, "title": "Synthetic", "year": 2020, "content_type": "movie",
        })

        def discover():
            persisted = persist_candidates(content, [{
                "tmdb_id": 200, "confidence_score": 0.9, "scoring_evidence": {},
            }], CandidateResolutionCategory.UNIQUE_CANDIDATE)
            self.assertEqual(persisted, [])

        self._race_after_read(ProviderContent._meta.db_table, lambda: confirm_mapping(legacy.pk, 200), discover)
        legacy.refresh_from_db()
        self.assertTrue(legacy.is_confirmed)
        self.assertEqual(ProviderContentCandidate.objects.get().review_state, "accepted")
        self.assertEqual(ContentMapping.objects.get().match_method, MatchMethod.MANUAL)

    def test_candidate_discovery_saves_nothing_for_a_removed_content(self):
        content = ProviderContent.objects.get(pk=self.content.pk)
        self.content.delete()
        persisted = persist_candidates(content, [{
            "tmdb_id": 200, "confidence_score": 0.9, "scoring_evidence": {},
        }], CandidateResolutionCategory.UNIQUE_CANDIDATE)
        self.assertEqual(persisted, [])
        self.assertFalse(ProviderContentCandidate.objects.exists())
