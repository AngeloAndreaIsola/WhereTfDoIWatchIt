from unittest.mock import patch

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from tracker.models import WatchlistFind, WatchlistItem
from tracker.services.filtering import apply_composable_filters
from tracker.tests.test_watchlist_finds import FindFixtures


@override_settings(WTDW_LEGACY_OWNER_ID=1)
class WatchlistUpdateTests(FindFixtures, TestCase):
    url = '/api/watchlist/updates/'

    def message(self, number, viewer=1, **fields):
        return WatchlistFind.objects.create(
            user_id=viewer, content_type='movie', tmdb_id=number, first_checked_at=self.now,
            found_at=self.now, notify=True, title='Snapshot', provider_name='Service', **fields,
        )

    def change(self, row, **fields):
        return self.client.patch(f'{self.url}{row.pk}/', fields, content_type='application/json')

    def test_list_shows_only_messages(self):
        silent = self.message(1)
        WatchlistFind.objects.filter(pk=silent.pk).update(notify=False)
        self.message(2, dismissed_at=self.now)
        row = self.message(3, read_at=self.now)
        data = self.client.get(self.url).json()
        self.assertEqual((data['count'], data['unread_count']), (1, 0))
        self.assertEqual([r['id'] for r in data['results']], [row.pk])
        self.assertEqual(self.change(silent, read=True).status_code, 404)

    @override_settings(WTDW_LEGACY_OWNER_ID=2)
    def test_other_viewers_are_not_found(self):
        other = self.message(1)
        self.message(1, viewer=2)
        self.assertEqual(self.client.get(self.url).json()['count'], 1)
        self.assertEqual(self.change(other, dismissed=True).status_code, 404)
        self.assertEqual(self.client.post(self.url + 'read-all/').status_code, 200)
        other.refresh_from_db()
        self.assertIsNone(other.read_at)
        self.assertIsNone(other.dismissed_at)

    def test_read_dismiss_and_read_all(self):
        row = self.message(1)
        self.message(2)
        self.assertEqual(self.change(row, read=1).status_code, 400)
        data = self.change(row, read=True).json()
        self.assertTrue(data['entry']['is_read'])
        self.assertEqual(data['unread_count'], 1)
        self.assertEqual(self.change(row, read=False).json()['unread_count'], 2)
        self.assertEqual(self.change(row, dismissed=True).json()['unread_count'], 1)
        self.assertEqual(self.change(row, read=True).status_code, 404)
        self.assertEqual(self.client.post(self.url + 'read-all/').json()['unread_count'], 0)
        data = self.client.get(self.url).json()
        self.assertEqual(data['count'], 1)
        self.assertTrue(data['results'][0]['is_read'])

    def test_message_survives_removal_from_watchlist(self):
        movie = self.add(1)
        self.available(1)
        self.message(1)
        WatchlistItem.objects.filter(movie=movie).delete()
        entry = self.client.get(self.url).json()['results'][0]
        self.assertEqual((entry['title'], entry['provider_name']), ('Snapshot', 'Service'))
        self.assertTrue(entry['watchable_now'])
        movie.delete()
        self.assertFalse(self.client.get(self.url).json()['results'][0]['watchable_now'])

    @patch('requests.sessions.Session.request', side_effect=AssertionError('network'))
    @patch('tracker.services.refresh_requests.request_availability_refresh')
    def test_reading_never_fetches_or_queues(self, queue, network):
        self.add(1)
        self.message(1)
        with CaptureQueriesContext(connection) as queries:
            data = self.client.get(self.url).json()
        self.assertEqual(data['unread_count'], 1)
        queue.assert_not_called()
        network.assert_not_called()
        for query in queries:
            self.assertNotRegex(query['sql'], r'\b(UPDATE|DELETE|INSERT)\b')

    def test_only_page_titles_are_evaluated_in_constant_queries(self):
        for number in range(1, 22):
            self.add(number)
            self.message(number)
            self.available(number)
        with patch('tracker.views_watchlist_updates.apply_composable_filters',
                   wraps=apply_composable_filters) as evaluate:
            with CaptureQueriesContext(connection) as many:
                first = self.client.get(self.url).json()
            self.assertTrue(first['has_next'])
            self.assertEqual(first['unread_count'], 21)
            self.assertEqual(len(first['results']), 20)
            self.assertEqual({m.tmdb_id for m in evaluate.call_args.args[0]}, set(range(2, 22)))
            with CaptureQueriesContext(connection) as one:
                last = self.client.get(self.url, {'page': 2}).json()
            self.assertFalse(last['has_next'])
            self.assertEqual([m.tmdb_id for m in evaluate.call_args.args[0]], [1])
            self.assertEqual(evaluate.call_count, 2)
            self.assertEqual(len(many), len(one))
