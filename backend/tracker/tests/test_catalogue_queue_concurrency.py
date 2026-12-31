"""Issue #290: real PostgreSQL row and session lock boundaries."""
import threading
import time
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError, connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from tracker.models import AvailabilityRefresh, CatalogueSourceWork, RefreshRun
from tracker.services import bulk_refresh, catalogue_work as queue


class _Task(threading.Thread):
    def __init__(self, fn, *args, **kwargs):
        super().__init__(daemon=True)
        self.call = fn, args, kwargs
        self.ready = threading.Event()
        self.error = None

    def run(self):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                cursor.execute('SELECT pg_backend_pid()')
                self.pid, = cursor.fetchone()
            self.ready.set()
            fn, args, kwargs = self.call
            self.result = fn(*args, **kwargs)
        except BaseException as exc:
            self.error = exc
        finally:
            connections.close_all()

    def start(self):
        super().start()
        return self

    def finish(self):
        self.join(20)
        if self.is_alive():
            raise AssertionError('thread timed out')
        if self.error:
            raise self.error
        return self.result

    def wait_until_blocked_or_done(self):
        if not self.ready.wait(10):
            raise AssertionError('thread failed to connect')
        deadline = time.monotonic() + 8
        with connection.cursor() as cursor:
            while self.is_alive() and time.monotonic() < deadline:
                cursor.execute('SELECT cardinality(pg_blocking_pids(%s))', [self.pid])
                if cursor.fetchone()[0]:
                    return True
        return False


def succeeded(source, *_):
    return {'results': [{'source': source, 'status': 'succeeded'}]}


def probe():
    with queue.SourceGuard('pbs') as guard:
        return guard.acquired


class QueueRaceTests(TransactionTestCase):
    def setUp(self):
        self.work = CatalogueSourceWork.objects
        self.row, = queue.enqueue(['pbs'])

    def test_busy_costs_nothing(self):
        with queue.SourceGuard('pbs'):
            self.assertEqual(_Task(queue.tick, succeeded).start().finish(), [])
            self.assertEqual(self.work.get().attempts, 0)

    def test_same_scan_only_one_fetch_per_source(self):
        queue.enqueue(['tubi'])
        barrier = threading.Barrier(2, timeout=8)
        calls = []
        take = bulk_refresh._try_source_lock

        def race(source):
            if source == 'pbs':
                barrier.wait()
            return take(source)

        def fetch(source, *_):
            calls.append(source)
            return succeeded(source) if source == 'pbs' else {}

        with patch.object(bulk_refresh, '_try_source_lock', race):
            tasks = [_Task(queue.tick, fetch).start() for _ in range(2)]
            outcomes = tasks[0].finish() + tasks[1].finish()
        self.assertCountEqual(calls, ['pbs', 'tubi'])
        self.assertCountEqual(outcomes, [('pbs', 'done'), ('tubi', 'failed')])

    def test_session_without_lock_cannot_settle(self):
        def release(source, *_):
            bulk_refresh.release_source_lock(source)
            return succeeded(source)

        with self.assertRaises(RuntimeError):
            queue.tick(release)
        self.assertEqual(self.work.get().status, 'running')

    def test_failed_claim_commit_does_not_consume_attempt(self):
        with patch.object(connection, 'commit', side_effect=DatabaseError('before commit')):
            self.assertEqual(queue.tick(succeeded), [('pbs', 'unknown')])
        self.assertEqual(self.work.get().attempts, 0)
        self.assertTrue(_Task(probe).start().finish())

    def test_heartbeat_shutdown_and_takeover(self):
        beats = []
        renew = queue.owned

        def fail_renewal(*args):
            if beats and threading.current_thread() is beats[0]:
                raise DatabaseError('heartbeat disconnected')
            return renew(*args)

        def lose_sessions(source, guard, *_):
            beats.append(guard.heartbeat)
            if not guard.heartbeat.failed.wait(5):
                raise AssertionError('missing failure signal')
            connection.close()
            return succeeded(source)

        with patch.object(queue, 'owned', fail_renewal), \
             patch.object(queue.Heartbeat, 'interval', 0.05), self.assertRaises(RuntimeError):
            queue.tick(lose_sessions)
        self.assertFalse(beats[0].is_alive())
        self.assertTrue(beats[0].failed.is_set())
        old = self.work.get()
        self.work.update(lease_expires_at=timezone.now())
        self.assertEqual(queue.tick(succeeded), [('pbs', 'done')])
        with queue.SourceGuard('pbs') as guard:
            self.assertEqual(queue.settle(old.id, old.claim_token, guard, ''), 'lost')

    def test_card_during_settlement(self):
        from tracker.services.provider_status import _catalogue_run_status

        def read():
            return _catalogue_run_status({'pbs'})['pbs']

        with queue.SourceGuard('pbs') as guard:
            token, _ = queue.claim(self.row.id, guard)
            with transaction.atomic():
                queue.settle(self.row.id, token, guard, 'pre-audit failure')
                before = _Task(read).start().finish()
        self.assertTrue(before['running'])
        self.assertFalse(before['error'])
        self.assertEqual(read(), {'running': False, 'error': 'pre-audit failure', 'last_run': None})

    def test_expired_unknown_is_unsafe(self):
        self.work.update(source='unknown', status='running', claim_token=uuid4(),
                         attempts=1, lease_expires_at=timezone.now())
        self.assertEqual(queue.tick(succeeded), [('unknown', 'unsafe')])
        self.assertFalse(queue.safe_recovery('watchmode'))

    def test_settlement_and_admission_both_orders(self):
        requester = AvailabilityRefresh.objects.create()
        with queue.SourceGuard('pbs') as guard:
            token, _ = queue.claim(self.row.id, guard)
            with transaction.atomic():
                queue.enqueue(['tubi', 'pbs'], requester)

                def join():
                    with transaction.atomic():
                        return queue.enqueue(['pbs', 'tubi'], requester)

                task = _Task(join).start()
                self.assertTrue(task.wait_until_blocked_or_done())
            self.assertEqual(task.finish()[0].status, 'running')
            with transaction.atomic():
                queue.settle(self.row.id, token, guard, '')
                task = _Task(queue.enqueue, ['pbs']).start()
                self.assertTrue(task.wait_until_blocked_or_done())
            self.assertNotEqual(task.finish()[0].id, self.row.id)
            self.assertEqual(queue.requesters(self.work.get(pk=self.row.id)), [requester])

    def test_renewal_and_exhaustion_both_orders(self):
        token = uuid4()
        self.work.update(status='running', claim_token=token, attempts=3, lease_expires_at=timezone.now())

        def renew():
            return queue.owned(self.row.id, token).update(lease_expires_at=timezone.now() + queue.LEASE)

        with transaction.atomic():
            renew()
            task = _Task(queue.tick, succeeded).start()
            self.assertTrue(task.wait_until_blocked_or_done())
        self.assertEqual(task.finish(), [])
        self.work.update(lease_expires_at=timezone.now())
        with queue.SourceGuard('pbs') as guard, transaction.atomic():
            self.assertEqual(queue.claim(self.row.id, guard)[0], 'exhausted')
            task = _Task(renew).start()
            self.assertTrue(task.wait_until_blocked_or_done())
        self.assertEqual(task.finish(), 0)
        self.assertEqual(self.work.get().attempts, 3)

    def test_false_unlock_discards_session(self):
        with patch.object(bulk_refresh, '_release_source_lock', return_value=False):
            with self.assertRaises(RuntimeError):
                queue.tick(succeeded)
        self.assertTrue(_Task(probe).start().finish())
        self.assertFalse(queue.tick(succeeded))

    def test_commit_reply_lost(self):
        commit = connection.commit

        def fail():
            commit()
            raise DatabaseError('commit reply lost')

        with patch.object(connection, 'commit', fail):
            self.assertEqual(queue.tick(succeeded), [('pbs', 'unknown')])
        self.assertTrue(_Task(probe).start().finish())
        self.assertEqual(self.work.get().status, 'running')

    def test_independent_failure_and_restart(self):
        queue.enqueue(['tubi'])
        calls = []

        def crash(source, *_):
            calls.append(source)
            if source == 'tubi':
                queue.enqueue(['pbs', 'cbc_gem'])
                RefreshRun.objects.create(service=source, finished_at=timezone.now())
                raise KeyboardInterrupt
            return succeeded(source)

        with self.assertRaises(KeyboardInterrupt):
            queue.tick(crash)
        self.assertEqual(calls, ['pbs', 'tubi'])
        self.work.filter(status='running').update(lease_expires_at=timezone.now())
        self.assertEqual(queue.tick(lambda *_: {}), [('tubi', 'failed'), ('cbc_gem', 'failed'), ('pbs', 'failed')])
        self.assertEqual(self.work.get(pk=self.row.id).status, 'done')
        self.assertEqual(self.work.get(source='tubi').attempts, 2)

    def test_link_failure_rolls_back_settlement(self):
        refresh = AvailabilityRefresh.objects.create()
        queue.enqueue(['pbs'], refresh)

        def fail(run, people):
            from tracker.services.refresh_attribution import attribute_refresh_run
            attribute_refresh_run(run, people)
            raise DatabaseError('link failed')

        def collect(source, guard, *_):
            guard.audit_id = RefreshRun.objects.create(service=source).pk
            return succeeded(source)

        with patch.object(queue, 'attribute_refresh_run', fail):
            self.assertEqual(queue.tick(collect), [('pbs', 'unknown')])
        self.assertFalse(RefreshRun.objects.get().availability_refresh_links.exists())
        self.assertEqual(self.work.get().status, 'running')
        self.assertTrue(_Task(probe).start().finish())

    def test_justwatch_contention_after_audit(self):
        from tracker.services import justwatch_sync
        self.work.update(source='justwatch')
        with patch.object(bulk_refresh, 'resolve_source_country', return_value='NL'), \
             patch.object(justwatch_sync, 'available_partitions', return_value=[('NL', 'nflx')]), \
             patch.object(justwatch_sync, 'refresh_justwatch_partitions',
                          return_value={'locked': True, 'attempted': 0, 'results': []}):
            self.assertEqual(bulk_refresh.process_pending_catalogue_refresh(), [('justwatch', 'refunded')])
        self.assertTrue(RefreshRun.objects.get().error)
        self.assertEqual(self.work.get().attempts, 0)
        self.assertEqual(queue.tick(succeeded), [('justwatch', 'done')])
