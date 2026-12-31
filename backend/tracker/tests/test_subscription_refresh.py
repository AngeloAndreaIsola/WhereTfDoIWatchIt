from datetime import timedelta
from queue import Queue
from threading import Barrier, Thread
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError, connection, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from tracker.models import CatalogueSourceWork, Provider, Subscription
from tracker.services import provider_status

URL = '/api/subscriptions/refresh/'


def subscribe(slug, user_id=1, enabled=True):
    provider, _ = Provider.objects.update_or_create(
        slug=slug, defaults={'name': slug.upper(), 'is_enabled': enabled},
    )
    Subscription.objects.create(user_id=user_id, provider=provider)


class SubscriptionRefreshTests(TestCase):
    def setUp(self):
        Subscription.objects.all().delete()

    def post(self, **body):
        response = self.client.post(URL, body, content_type='application/json')
        self.assertEqual(response.status_code, 202)
        return {row['slug']: row for row in response.json()['results']}

    def test_empty_and_name_only_do_not_select_providers(self):
        self.assertEqual(self.post(), {})
        Subscription.objects.create(name='raiplay')
        self.assertEqual(self.post(), {})
        self.assertFalse(CatalogueSourceWork.objects.exists())

    @override_settings(WTDW_LEGACY_OWNER_ID=2)
    def test_only_saved_viewer_providers_regardless_of_body(self):
        subscribe('raiplay', 2)
        subscribe('bbc_iplayer', 1)
        Provider.objects.get_or_create(slug='tubi', defaults={'name': 'Tubi'})
        before = list(Subscription.objects.order_by('pk').values())
        rows = self.post(slugs=['bbc_iplayer', 'tubi'], user_id=1)
        work = CatalogueSourceWork.objects.get()
        self.assertEqual(work.source, 'rai_play')
        self.assertEqual(rows, {'raiplay': {
            'slug': 'raiplay', 'name': 'RAIPLAY', 'result': 'queued', 'work_id': work.pk,
        }})
        self.assertEqual(list(Subscription.objects.order_by('pk').values()), before)

    def test_skips_disabled_missing_scraper_and_metered(self):
        subscribe('rai_play', enabled=False)
        for slug in ['missing', 'nhk_world', 'quota', 'scarce']:
            subscribe(slug)
        with patch.object(provider_status, 'catalogue_source_map', return_value={
            'rai_play': 'rai_play', 'quota': 'watchmode', 'scarce': 'streaming_availability',
        }):
            rows = self.post()
        for slug, reason in [('rai_play', 'disabled'), ('missing', 'collector'),
                             ('nhk_world', 'card'), ('quota', 'metered'), ('scarce', 'metered')]:
            self.assertEqual(rows[slug]['result'], 'skipped')
            self.assertIn(reason, rows[slug]['reason'].lower())
        self.assertFalse(CatalogueSourceWork.objects.exists())

    def test_shared_source_rejoins_pending_and_running(self):
        subscribe('first')
        subscribe('second')
        with patch.object(provider_status, 'catalogue_source_map', return_value={
            'first': 'rai_play', 'second': 'rai_play',
        }):
            rows = self.post()
            self.assertEqual(rows, self.post())
            work = CatalogueSourceWork.objects.get()
            CatalogueSourceWork.objects.update(status='running', claim_token=uuid4(),
                                               lease_expires_at=timezone.now() + timedelta(minutes=5))
            running = self.post()
        for slug in ['first', 'second']:
            self.assertEqual(rows[slug]['work_id'], work.pk)
            self.assertEqual(rows[slug]['result'], 'queued')
            self.assertEqual(running[slug]['work_id'], work.pk)
            self.assertEqual(running[slug]['result'], 'already_running')

    def test_second_insert_failure_rolls_back_first(self):
        subscribe('raiplay')
        subscribe('bbc_iplayer')
        inserts = []

        def fail_second(execute, sql, params, many, context):
            if 'INSERT INTO tracker_cataloguesourcework' in sql:
                inserts.append(params[0])
                if len(inserts) == 2:
                    raise DatabaseError('offline')
            return execute(sql, params, many, context)

        with connection.execute_wrapper(fail_second):
            response = self.client.post(URL)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(len(inserts), 2)
        self.assertFalse(CatalogueSourceWork.objects.exists())


class ConcurrentSubscriptionRefreshTests(TransactionTestCase):
    def test_concurrent_presses_share_each_source(self):
        Subscription.objects.all().delete()
        subscribe('raiplay')
        subscribe('bbc_iplayer')
        start = Barrier(2, timeout=10)
        responses = Queue()

        def press():
            try:
                client = Client()
                start.wait()
                responses.put(client.post(URL))
            finally:
                connections.close_all()

        threads = [Thread(target=press, daemon=True) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
            self.assertFalse(thread.is_alive())
        first, second = responses.get_nowait(), responses.get_nowait()
        self.assertEqual((first.status_code, second.status_code), (202, 202))
        self.assertEqual(first.json(), second.json())
        self.assertCountEqual(CatalogueSourceWork.objects.values_list('source', flat=True),
                              ['rai_play', 'bbc_iplayer'])
