"""Per-item maintenance admission contracts on disposable PostgreSQL only.

The runner test pauses after the server executes the first real shared unlock,
not before a second raw write. No participant advisory lock is fabricated.
"""
from datetime import timedelta
import json
import threading
from unittest.mock import patch

from django.db import connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from availability.models import ContentMapping, Country, Offer, ProviderContent, Source
from availability.services.legacy_ingest import LegacyProjectionTypeConflict, ingest_scraped_mapping
from availability.services.write_barrier import (
    MaintenanceInProgress, WRITER_BARRIER_KEY, acquire_maintenance_barrier, writer_barrier,
)
from config.test_database import TEST_NAME, require_disposable_database
from tracker.models import Movie, Provider, ScrapedContentMapping
from tracker.scrapers.base import ScrapedItem
from tracker.services.scraped_mapping import persist_scraped_item
from tracker.services.scraper_policy import ScraperExecutionIneligible
from tracker.services.scraper_runner import run_provider_scraper

WAIT = 8
JOIN = 30
REFUSAL = "legacy scraper ingestion refused: availability maintenance holds the write barrier"
RAW_TABLE = '"' + ScrapedContentMapping._meta.db_table + '"'


def barrier_locks(conn=connection):
    with conn.cursor() as cursor:
        cursor.execute(
            """SELECT pid, mode, granted FROM pg_locks
               WHERE locktype='advisory' AND classid::bigint=%s AND objid::bigint=%s
                 AND objsubid=1 AND database=(SELECT oid FROM pg_database WHERE datname=current_database())
               ORDER BY pid,mode""",
            [WRITER_BARRIER_KEY >> 32, WRITER_BARRIER_KEY & 0xFFFFFFFF],
        )
        return [list(row) for row in cursor.fetchall()]


def pid(conn=connection):
    with conn.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        return cursor.fetchone()[0]


def emit(label, **data):
    print("P0_ADMISSION1 " + json.dumps({"case": label, **data}, default=str), flush=True)


class Actor(threading.Thread):
    def __init__(self, operation, *, pause_after_first_unlock=False):
        super().__init__(daemon=True)
        self.operation = operation
        self.pause_after_first_unlock = pause_after_first_unlock
        self.paused = threading.Event()
        self.release = threading.Event()
        self.done = threading.Event()
        self.pid = None
        self.error = None
        self.result = None
        self.events = []
        self.raw_requests = []
        self.after_first_unlock = False
        self.own_locks_before_close = None
        self.receipt_error = None

    def observe(self, execute, sql, params, many, context):
        normalized = ' '.join(sql.split())
        upper = normalized.upper()
        verb = upper.split(' ', 1)[0]
        if RAW_TABLE in normalized and verb in {'SELECT', 'INSERT', 'UPDATE', 'DELETE'}:
            self.raw_requests.append([verb, self.after_first_unlock])
        is_unlock = (
            'PG_ADVISORY_UNLOCK_SHARED(' in upper and list(params or ()) == [WRITER_BARRIER_KEY]
        )
        is_acquire = (
            'PG_TRY_ADVISORY_LOCK_SHARED(' in upper and list(params or ()) == [WRITER_BARRIER_KEY]
        )
        if is_acquire:
            self.events.append('SHARED_TRY_REQUEST')
        result = execute(sql, params, many, context)
        if is_acquire:
            self.events.append('SHARED_TRY_RETURNED')
        if is_unlock:
            self.events.append('SHARED_UNLOCK_RETURNED')
            if not self.after_first_unlock:
                self.after_first_unlock = True
                if self.pause_after_first_unlock:
                    self.paused.set()
                    if not self.release.wait(JOIN):
                        raise AssertionError('first actual unlock pause timed out')
        return result

    def run(self):
        conn = connections['default']
        try:
            with conn.cursor() as cursor:
                cursor.execute('SET lock_timeout = 10000')
                cursor.execute('SET statement_timeout = 20000')
            self.pid = pid(conn)
            with conn.execute_wrapper(self.observe):
                self.result = self.operation()
        except BaseException as exc:
            self.error = {'type': type(exc).__name__, 'message': str(exc)}
        finally:
            # Check from this same live connection before closing it. Closing
            # a leaked session lock is not a successful release receipt.
            if self.pid is not None:
                try:
                    self.own_locks_before_close = [row for row in barrier_locks(conn) if row[0] == self.pid]
                except BaseException as exc:
                    self.receipt_error = f'{type(exc).__name__}: {exc}'
            conn.close()
            self.done.set()

    def report(self):
        return {'pid': self.pid, 'result': self.result, 'error': self.error,
                'events': self.events, 'raw_requests': self.raw_requests,
                'own_locks_before_close': self.own_locks_before_close,
                'receipt_error': self.receipt_error}


class ScrapedMappingMaintenanceAdmissionTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        require_disposable_database(connection)
        if not str(connection.settings_dict['NAME']).startswith(TEST_NAME):
            raise RuntimeError('requires runner-created disposable PostgreSQL database')
        super().setUpClass()

    def setUp(self):
        guard = patch('socket.socket.connect', side_effect=AssertionError('network forbidden'))
        guard.start()
        self.addCleanup(guard.stop)
        # Existing policy expressly permits this legacy broadcaster path. Only
        # a synthetic adapter is resolved in the runner test; no real scraper.
        self.provider, _ = Provider.objects.get_or_create(
            slug='raiplay', defaults={'name': 'P0 synthetic', 'category': 'scraper'},
        )
        self.provider.is_enabled = True
        self.provider.last_scraped_at = timezone.now() - timedelta(days=2)
        self.provider.save(update_fields=['is_enabled', 'last_scraped_at'])
        source = Source.objects.create(slug='p0-synthetic-offers', name='P0 synthetic', type='api')
        country, _ = Country.objects.get_or_create(code='NL', defaults={'name': 'Netherlands', 'enabled': True})
        self.rows = []
        self.movies = []
        for i in (1, 2):
            movie = Movie.objects.create(tmdb_id=998861 + i, title=f'P0 movie {i}',
                content_type='movie', year=2000, overview=f'preserve {i}')
            row = persist_scraped_item(provider=self.provider, item=self.item(i, False))
            row.movie = movie
            row.is_confirmed = True
            row.confidence_score = 1
            row.save(update_fields=['movie', 'is_confirmed', 'confidence_score'])
            ingest_scraped_mapping(row)
            Offer.objects.create(provider=self.provider, country=country, source=source,
                content_type='movie', tmdb_id=movie.tmdb_id, offer_type='subscription',
                provider_content_id=f'legacy-{row.pk}', provider_url=f'https://synthetic.invalid/offer/{i}',
                audio_languages=['EN'], currently_available=True)
            self.rows.append(row)
            self.movies.append(movie)
        self.cids = [f'legacy-{row.pk}' for row in self.rows]
        self.before = self.snapshot()
        for key in ('raw', 'projection', 'mappings', 'offers', 'movies'):
            self.assertEqual(len(self.before[key]), 2, key)

    def item(self, i, new, *, native=True, title=None):
        payload = {'revision': 'new' if new else 'old'}
        if native:
            payload['id'] = f'p0-native-{i}'
        return ScrapedItem(title=title or f'P0 item {i} ' + ('new' if new else 'old'),
            provider_slug=self.provider.slug, year=2000, content_type='movie',
            source_url=f'https://synthetic.invalid/p0/{i}/' + ('new' if new else 'old'),
            raw_payload=payload, availability=True)

    def snapshot(self):
        p = self.provider.pk
        return {'stamp': Provider.objects.get(pk=p).last_scraped_at,
            'raw': list(ScrapedContentMapping.objects.filter(provider_id=p).order_by('pk').values()),
            'projection': list(ProviderContent.objects.filter(provider_id=p).order_by('pk').values()),
            'mappings': list(ContentMapping.objects.filter(provider_id=p).order_by('pk').values()),
            'offers': list(Offer.objects.filter(provider_id=p).order_by('pk').values()),
            'movies': list(Movie.objects.filter(pk__in=[m.pk for m in self.movies]).order_by('pk').values())}

    @staticmethod
    def by_id(state, key, cid):
        return next(row for row in state[key] if row['provider_content_id'] == cid)

    def assert_actor_receipt(self, actor):
        self.assertIsNone(actor.receipt_error, actor.report())
        self.assertEqual(actor.own_locks_before_close, [], actor.report())

    def assert_refusal(self, actor):
        self.assertEqual(actor.error, {'type': 'MaintenanceInProgress', 'message': REFUSAL}, actor.report())
        self.assert_actor_receipt(actor)

    def finish_actor(self, actor):
        actor.release.set()
        actor.join(JOIN)
        self.assertFalse(actor.is_alive(), actor.report())

    def verify_reacquire(self):
        self.assertEqual(barrier_locks(), [])
        token = acquire_maintenance_barrier()
        try:
            self.assertTrue(token.held and token.verified)
            self.assertIn([pid(), 'ExclusiveLock', True], barrier_locks())
        finally:
            token.release()
        self.assertEqual(barrier_locks(), [])

    def refused(self, label, operation, before):
        actor = Actor(operation)
        token = acquire_maintenance_barrier()
        try:
            holder = pid()
            held = barrier_locks()
            self.assertTrue(token.held and token.verified)
            self.assertIn([holder, 'ExclusiveLock', True], held)
            actor.start()
            self.assertTrue(actor.done.wait(JOIN), actor.report())
            self.assertNotEqual(holder, actor.pid)
            after = self.snapshot()
            still_held = barrier_locks()
            emit(label, before=before, after=after, holder=holder, held=held,
                 still_held=still_held, actor=actor.report())
            self.assertIn([holder, 'ExclusiveLock', True], still_held)
            self.assert_actor_receipt(actor)
        finally:
            token.release()
            if actor.ident is not None:
                self.finish_actor(actor)
        self.verify_reacquire()
        return actor, after

    def test_runner_refuses_second_item_before_raw_orm_and_preserves_first(self):
        items = [self.item(i, True) for i in (1, 2)]
        calls = []

        class FixtureScraper:
            def run(self, query=None):
                calls.append(query)
                return items

        def run():
            self.assertTrue(connection.get_autocommit())
            return run_provider_scraper(Provider.objects.get(pk=self.provider.pk), query='synthetic only')

        actor = Actor(run, pause_after_first_unlock=True)
        token = None
        with patch('tracker.services.scraper_selection.resolve_scraper_class', return_value=FixtureScraper):
            try:
                actor.start()
                self.assertTrue(actor.paused.wait(WAIT), actor.report())
                self.assertEqual(actor.events.count('SHARED_UNLOCK_RETURNED'), 1)
                released = barrier_locks()
                self.assertFalse(any(row[0] == actor.pid for row in released), released)
                mid = self.snapshot()
                token = acquire_maintenance_barrier()
                self.assertTrue(token.held and token.verified)
                holder = pid()
                held = barrier_locks()
                self.assertNotEqual(holder, actor.pid)
                self.assertIn([holder, 'ExclusiveLock', True], held)
                actor.release.set()
                self.assertTrue(actor.done.wait(JOIN), actor.report())
                after = self.snapshot()
                still_held = barrier_locks()
                emit('runner_second_item', before=self.before, first_committed=mid, after=after,
                    released=released, holder=holder, held=held, still_held=still_held,
                    actor=actor.report(), stub_calls=calls)
                self.assert_refusal(actor)
                self.assertIn([holder, 'ExclusiveLock', True], still_held)
                self.assertEqual(calls, ['synthetic only'])
                self.assertGreater(mid['stamp'], self.before['stamp'])
                self.assertEqual(after['stamp'], mid['stamp'])
                self.assertEqual(mid['raw'][0]['scraped_url'], items[0].source_url)
                self.assertEqual(self.by_id(mid, 'projection', self.cids[0])['provider_url'], items[0].source_url)
                self.assertEqual(mid['raw'][1], self.before['raw'][1])
                self.assertEqual(self.by_id(mid, 'projection', self.cids[1]), self.by_id(self.before, 'projection', self.cids[1]))
                self.assertEqual(after['raw'][0], mid['raw'][0])
                self.assertEqual(after['projection'], mid['projection'])
                self.assertEqual(after['mappings'], mid['mappings'])
                self.assertEqual(mid['offers'], self.before['offers'])
                self.assertEqual(after['offers'], self.before['offers'])
                self.assertEqual(after['movies'], self.before['movies'])
                for i, original in enumerate(self.before['raw']):
                    for key in ('id', 'provider_id', 'provider_content_id', 'movie_id', 'is_confirmed', 'confidence_score'):
                        self.assertEqual(after['raw'][i][key], original[key], key)
                    for key in ('id', 'tmdb_id', 'match_method', 'content_id'):
                        self.assertEqual(self.by_id(after, 'mappings', self.cids[i])[key],
                                         self.by_id(self.before, 'mappings', self.cids[i])[key], key)
            finally:
                actor.release.set()
                if token is not None:
                    token.release()
                if actor.ident is not None:
                    self.finish_actor(actor)
        # Record release/reacquisition *before* asserting the deliberately RED
        # product invariant, so the baseline proves teardown too.
        self.verify_reacquire()
        emit('runner_release_reacquired', remaining=barrier_locks())
        self.assertEqual(after, mid, 'second refused item mutated raw observation')
        self.assertEqual([x for x in actor.raw_requests if x[1]], [], actor.report())
        self.assertEqual(sum(x[0] == 'UPDATE' for x in actor.raw_requests), 1)

    def test_maintenance_refuses_absent_item_without_legacy_or_projection_insert(self):
        item = self.item(3, True)
        actor, after = self.refused('absent', lambda: persist_scraped_item(provider=self.provider, item=item).pk, self.before)
        self.assert_refusal(actor)
        self.assertEqual(after, self.before, 'refused absent item inserted a legacy row')
        self.assertEqual(actor.raw_requests, [], actor.report())

    def test_maintenance_refuses_native_promotion_without_mutating_existing_row(self):
        row = self.rows[1]
        row.provider_content_id = ''
        row.save(update_fields=['provider_content_id'])
        before = self.snapshot()
        item = self.item(2, True, title=row.scraped_title)
        actor, after = self.refused('native_promotion', lambda: persist_scraped_item(provider=self.provider, item=item).pk, before)
        self.assert_refusal(actor)
        self.assertEqual(after, before, 'refused item promoted existing native identity')
        self.assertEqual(actor.raw_requests, [], actor.report())

    def test_outer_atomic_caught_refusal_leaves_item_untouched_and_prior_write_commits(self):
        def operation():
            with transaction.atomic():
                Movie.objects.filter(pk=self.movies[0].pk).update(overview='outer prior write')
                try:
                    persist_scraped_item(provider=self.provider, item=self.item(2, True))
                except MaintenanceInProgress as exc:
                    return {'type': type(exc).__name__, 'message': str(exc), 'needs_rollback': connection.needs_rollback}
                raise AssertionError('expected maintenance refusal')
        actor, after = self.refused('outer_catch', operation, self.before)
        self.assertIsNone(actor.error, actor.report())
        self.assertEqual(actor.result, {'type': 'MaintenanceInProgress', 'message': REFUSAL, 'needs_rollback': False})
        expected = dict(self.before)
        expected['movies'] = [dict(x) for x in self.before['movies']]
        expected['movies'][0]['overview'] = 'outer prior write'
        self.assertEqual(after, expected, 'caught refusal committed the raw mutation alongside caller prior write')
        self.assertEqual(actor.raw_requests, [], actor.report())

    def test_unrelated_real_projection_type_conflict_preserves_raw_autocommit(self):
        ProviderContent.objects.create(provider=self.provider, provider_content_id=self.cids[1],
            content_type='series', title='synthetic historical type drift')
        before = self.snapshot()
        actor = Actor(lambda: persist_scraped_item(provider=self.provider, item=self.item(2, True)).pk)
        actor.start()
        try:
            self.assertTrue(actor.done.wait(JOIN), actor.report())
            after = self.snapshot()
            emit('nonmaintenance_conflict', before=before, after=after, actor=actor.report())
            self.assert_actor_receipt(actor)
            self.assertEqual(actor.error['type'], LegacyProjectionTypeConflict.__name__)
            self.assertIn('projection_type_drift', actor.error['message'])
            self.assertEqual(after['raw'][0], before['raw'][0])
            self.assertEqual(after['raw'][1]['scraped_url'], self.item(2, True).source_url)
            self.assertEqual(after['raw'][1]['raw_payload']['revision'], 'new')
            for k in ('id', 'movie_id', 'is_confirmed', 'confidence_score', 'provider_content_id'):
                self.assertEqual(after['raw'][1][k], before['raw'][1][k], k)
            for k in ('projection', 'mappings', 'offers', 'movies', 'stamp'):
                self.assertEqual(after[k], before[k], k)
        finally:
            self.finish_actor(actor)
        self.verify_reacquire()

    def test_successful_raw_update_preserves_association_and_reentrant_barrier_balance(self):
        with writer_barrier('fixture outer shared owner'):
            holder = pid()
            before_locks = barrier_locks()
            self.assertEqual(before_locks, [[holder, 'ShareLock', True]])
            row = persist_scraped_item(provider=self.provider, item=self.item(1, True))
            inside_locks = barrier_locks()
            self.assertEqual(inside_locks, before_locks)
            self.assertEqual(row.pk, self.rows[0].pk)
            after = self.snapshot()
            emit('reentrant_success', before=self.before, after=after, before_locks=before_locks, inside_locks=inside_locks)
            self.assertEqual(after['raw'][0]['scraped_url'], self.item(1, True).source_url)
            self.assertEqual(self.by_id(after, 'projection', self.cids[0])['provider_url'], self.item(1, True).source_url)
            for k in ('id', 'movie_id', 'is_confirmed', 'confidence_score', 'provider_content_id'):
                self.assertEqual(after['raw'][0][k], self.before['raw'][0][k], k)
            for k in ('id', 'tmdb_id', 'match_method', 'content_id'):
                self.assertEqual(self.by_id(after, 'mappings', self.cids[0])[k], self.by_id(self.before, 'mappings', self.cids[0])[k], k)
            self.assertEqual(after['raw'][1], self.before['raw'][1])
            for k in ('offers', 'movies', 'stamp'):
                self.assertEqual(after[k], self.before[k], k)
        self.verify_reacquire()

    def test_apply_match_policy_precedence_while_maintenance_exclusive(self):
        denied = Provider.objects.create(slug='p0-disabled-fixture', name='disabled fixture', is_enabled=False)
        # Actual policy refusal, not a mock; verify no side effects on that
        # provider (as well as the populated controls on the main provider).
        denied_item = ScrapedItem(title='Denied item', provider_slug=denied.slug, year=2000,
            content_type='movie', source_url='https://synthetic.invalid/denied')
        expected = ScraperExecutionIneligible(code='source_disabled', provider_slug=denied.slug)
        actor, after = self.refused('policy_precedence', lambda: persist_scraped_item(provider=denied, item=denied_item, apply_match=True).pk, self.before)
        self.assertEqual(actor.error, {'type': type(expected).__name__, 'message': str(expected)})
        self.assertEqual(actor.raw_requests, [])
        self.assertNotIn('SHARED_TRY_REQUEST', actor.events)
        self.assertFalse(ScrapedContentMapping.objects.filter(provider=denied).exists())
        self.assertFalse(ProviderContent.objects.filter(provider=denied).exists())
        self.assertEqual(after, self.before)

    def test_outer_atomic_propagated_refusal_rolls_back_caller_prior_write(self):
        def operation():
            with transaction.atomic():
                Movie.objects.filter(pk=self.movies[0].pk).update(overview='outer prior write')
                return persist_scraped_item(provider=self.provider, item=self.item(2, True)).pk
        actor, after = self.refused('outer_propagate', operation, self.before)
        self.assert_refusal(actor)
        self.assertEqual(after, self.before)
