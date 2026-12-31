from io import StringIO
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import TransactionTestCase

from tracker.models import AvailabilityRefresh, CatalogueRefreshRequest, CatalogueSourceWork
from tracker.services.catalogue_work import enqueue, requesters
from tracker.services.refresh_attribution import attribute_catalogue_marker, refreshes_for_marker
from tracker.tests.test_catalogue_queue_concurrency import _Task


class HandoffTests(TransactionTestCase):
    def setUp(self):
        self.marker = CatalogueRefreshRequest.objects.create(sources=['pbs', 'pbs'])
        self.first = AvailabilityRefresh.objects.create()
        attribute_catalogue_marker(self.marker, [self.first])

    def move(self, *args):
        call_command('catalogue_queue_handoff', *args, stdout=StringIO())

    def test_preview_and_round_trip(self):
        self.move('--to-work')
        self.assertFalse(CatalogueSourceWork.objects.exists())
        second = AvailabilityRefresh.objects.create()
        enqueue(['tubi'], second)
        self.move('--to-legacy')
        self.assertEqual(self.marker.sources, ['pbs', 'pbs'])
        self.move('--to-legacy', '--apply')
        self.marker.refresh_from_db()
        self.assertEqual(self.marker.sources, ['pbs', 'tubi'])
        self.assertCountEqual(refreshes_for_marker(self.marker), [self.first, second])
        self.move('--to-work', '--apply')
        self.move('--to-work', '--apply')
        self.marker.refresh_from_db()
        self.assertEqual(self.marker.status, 'moved')
        self.assertEqual(CatalogueSourceWork.objects.filter(status='pending').count(), 2)
        for row in CatalogueSourceWork.objects.filter(status='pending'):
            self.assertCountEqual(requesters(row), [self.first, second])

    def test_verification_failure_rolls_back(self):
        with patch('tracker.management.commands.catalogue_queue_handoff.verify', side_effect=CommandError):
            with self.assertRaises(CommandError):
                self.move('--to-work', '--apply')
        self.marker.refresh_from_db()
        self.assertEqual(self.marker.status, 'pending')
        self.assertFalse(CatalogueSourceWork.objects.exists())

    def test_old_writer_behind_move(self):
        from tracker.management.commands import catalogue_queue_handoff as handoff
        original = handoff.enqueue
        writers = []

        def legacy_writer():
            from django.db import transaction
            with transaction.atomic():
                pending = CatalogueRefreshRequest.objects.select_for_update().filter(status='pending')
                return pending.first() or CatalogueRefreshRequest.objects.create(sources=['tubi'])

        def enqueue_while_locked(sources):
            writer = _Task(legacy_writer).start()
            writers.append(writer)
            self.assertTrue(writer.wait_until_blocked_or_done())
            return original(sources)

        with patch.object(handoff, 'enqueue', enqueue_while_locked):
            try:
                self.move('--to-work', '--apply')
            except CommandError as exc:
                self.assertIn('after commit', str(exc))
        self.assertEqual(writers[0].finish().status, 'pending')
        self.assertTrue(CatalogueRefreshRequest.objects.filter(status='pending').exists())
