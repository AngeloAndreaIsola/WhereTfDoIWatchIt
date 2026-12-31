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


def success(source):
    return {'results': [{'source': source, 'status': 'succeeded'}]}


class WorkerTests(TransactionTestCase):
    def setUp(self):
        from tracker.services import catalogue_work as queue
        self.q = queue
        self.tick = queue.tick
        self.work = queue.CatalogueSourceWork.objects
        queue.enqueue(['pbs'])

    def test_peer_and_late_join(self):
        def run(source, guard, requesters):
            self.assertEqual(_Task(self.tick, run).start().finish(), [])
            self.assertEqual(_Task(self.q.enqueue, [source]).start().finish()[0].status, 'running')
            return success(source)

        self.assertEqual(self.tick(run), [('pbs', 'done')])
        self.assertEqual(self.work.get().attempts, 1)

    def test_failed_collector_links_late_requester(self):
        from tracker.services import bulk_refresh
        from tracker.services.refresh_attribution import refreshes_for_refresh_run
        refresh = AvailabilityRefresh.objects.create()

        def fail(*args, **kwargs):
            _Task(self.q.enqueue, ['pbs'], refresh).start().finish()
            raise ValueError('collector failed')

        with patch.object(bulk_refresh, '_default_catalogue_runner', fail):
            self.assertEqual(bulk_refresh.process_pending_catalogue_refresh(), [('pbs', 'failed')])
        self.assertEqual(list(refreshes_for_refresh_run(self.q.RefreshRun.objects.get())), [refresh])

    def test_malformed_and_refund(self):
        for result in ([], [{}], [None], [{'source': 'other', 'status': 'succeeded'}],
                       [{'source': 'pbs', 'status': 'disabled'}], success('pbs')['results'] * 2):
            self.q.enqueue(['pbs'])
            self.assertEqual(self.tick(lambda *_: {'results': result}), [('pbs', 'failed')])
        self.q.enqueue(['pbs'])
        self.tick(lambda *_: {'results': [{'source': 'pbs', 'status': 'locked', 'no_fetch': True}]})
        self.assertEqual(self.work.get(status='pending').attempts, 0)

    def test_interrupt_and_exhaustion(self):
        for attempt in range(3):
            with self.assertRaises(KeyboardInterrupt):
                self.tick(lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
            self.assertEqual(self.work.get().attempts, attempt + 1)
            self.work.update(lease_expires_at=timezone.now())
        self.assertEqual(self.tick(None), [('pbs', 'exhausted')])
        self.assertEqual(self.work.get().attempts, 3)

    def test_atomic_and_session_loss(self):
        with transaction.atomic(), self.assertRaises(RuntimeError):
            self.tick(None)

        def replace(source, *_):
            connection.close()
            connection.ensure_connection()
            return success(source)

        with self.assertRaises(RuntimeError):
            self.tick(replace)
        self.assertEqual(self.work.get().status, 'running')

    def test_heartbeat_rejects_replaced_token(self):
        def run(source, guard, snapshot):
            self.work.update(claim_token=uuid4())
            self.assertTrue(guard.heartbeat.failed.wait(5))
            return success(source)

        with patch.object(self.q.Heartbeat, 'interval', 0.02):
            self.assertEqual(self.tick(run), [('pbs', 'lost')])
        self.assertEqual(self.work.get().status, 'running')

    def test_heartbeat_blocked(self):
        def run(source, guard, snapshot):
            with transaction.atomic():
                self.work.select_for_update().get()
                self.assertTrue(guard.heartbeat.failed.wait(6))
            return success(source)

        with patch.object(self.q.Heartbeat, 'interval', 0.1):
            self.assertEqual(self.tick(run), [('pbs', 'done')])
