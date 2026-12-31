from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from tracker.models import AvailabilityRefresh
from tracker.tests.test_catalogue_queue_concurrency import _Task


class AdmissionTests(TransactionTestCase):
    def setUp(self):
        from tracker.models import CatalogueSourceWork, CatalogueWorkRequester
        from tracker.services.catalogue_work import enqueue

        self.enqueue = enqueue
        self.work = CatalogueSourceWork.objects
        self.links = CatalogueWorkRequester.objects

    def test_index_and_claim_constraints(self):
        with connection.cursor() as c:
            c.execute("SELECT indexdef FROM pg_indexes WHERE indexname='uniq_catalogue_work_active_source'")
            definition, = c.fetchone()
            for text in ('UNIQUE', '(source)', 'WHERE', 'pending', 'running'):
                self.assertIn(text, definition)
        row, = self.enqueue(['a'])
        with self.assertRaises(IntegrityError):
            self.work.create(source='a')
        for change in (dict(status='running'), dict(claim_token=uuid4()),
                       dict(lease_expires_at=timezone.now()), dict(status='done')):
            with self.assertRaises(IntegrityError):
                self.work.filter(pk=row.id).update(**change)

    def test_membership_and_repeat(self):
        first, second = [AvailabilityRefresh.objects.create() for _ in range(2)]
        with patch('django.utils.timezone.now', return_value=timezone.now()):
            a, b = self.enqueue(['b', 'a', 'a'], first)
            self.assertEqual(self.enqueue(['a'], first), [a])
            self.work.update(status='running', claim_token=uuid4(), lease_expires_at=timezone.now())
            joined, = self.enqueue(['a'], second)
            self.assertEqual((joined.id, joined.status), (a.id, 'running'))
            self.work.filter(pk=a.id).update(status='done', completed_at=timezone.now(),
                                              claim_token=None, lease_expires_at=None)
            self.assertNotEqual(self.enqueue(['a'])[0].id, a.id)
        self.assertCountEqual(self.links.values_list('work_id', 'availability_refresh_id'),
                              [(a.id, first.pk), (b.id, first.pk), (a.id, second.pk)])

    def test_reverse_overlap(self):
        barrier = Barrier(2, timeout=10)

        def admit(order):
            barrier.wait()
            return self.enqueue(order)

        tasks = [_Task(admit, order).start() for order in ('ab', 'ba')]
        self.assertEqual(tasks[0].finish(), tasks[1].finish())

    def test_final_link_failure(self):
        with patch.object(self.links, 'get_or_create', side_effect=[None, IntegrityError]):
            with self.assertRaises(IntegrityError):
                self.enqueue('ab', AvailabilityRefresh.objects.create())
        self.assertFalse(self.work.exists())
