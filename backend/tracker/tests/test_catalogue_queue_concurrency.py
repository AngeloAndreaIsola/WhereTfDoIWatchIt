"""Issue #290 part 1: the catalogue refresh queue must not lose work.

Real commits on PostgreSQL (``TransactionTestCase``), real threads with their
own connections, collectors stubbed. Ordering comes from events and from
observing a backend blocked on a lock in PostgreSQL, never from sleeping, and
every wait has a timeout.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from django.db import IntegrityError, connection, connections, transaction
from django.db.models.signals import pre_save
from django.test import TransactionTestCase
from django.utils import timezone

from tracker.models import (
    AvailabilityRefresh,
    CatalogueRefreshRequest,
    CatalogueRefreshStatus,
)
from tracker.services.bulk_refresh import process_pending_catalogue_refresh
from tracker.services.refresh_attribution import refreshes_for_marker
from tracker.services.refresh_requests import request_catalogue_refresh

CATALOGUE_RUN = "tracker.services.bulk_refresh.process_catalogue_refresh"
TIMEOUT = 20


class _Task:
    """One callable on its own thread and connection, with its outcome kept."""

    def __init__(self, fn, *args, **kwargs):
        self.pid = None
        self.result = None
        self.error = None
        self.ready = threading.Event()
        self.done = threading.Event()
        self._call = (fn, args, kwargs)
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        fn, args, kwargs = self._call
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                self.pid = cursor.fetchone()[0]
            self.ready.set()
            self.result = fn(*args, **kwargs)
        except BaseException as exc:  # noqa: BLE001 - re-raised by finish()
            self.error = exc
        finally:
            connections.close_all()
            self.ready.set()
            self.done.set()

    def start(self):
        self._thread.start()
        return self

    def finish(self):
        if not self.done.wait(TIMEOUT):
            raise AssertionError("task did not finish in time")
        self._thread.join(TIMEOUT)
        if self.error is not None:
            raise self.error
        return self.result

    def wait_until_blocked_or_done(self):
        """Return True once PostgreSQL reports this backend waiting on a lock."""
        if not self.ready.wait(TIMEOUT):
            raise AssertionError("task did not start in time")
        deadline = time.monotonic() + TIMEOUT
        while not self.done.wait(0.02):
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT cardinality(pg_blocking_pids(%s)) > 0", [self.pid]
                )
                if cursor.fetchone()[0]:
                    return True
            if time.monotonic() > deadline:
                raise AssertionError("task neither blocked nor finished in time")
        return False


def _wait(event):
    if not event.wait(TIMEOUT):
        raise AssertionError("event was not set in time")


class CatalogueQueueTestCase(TransactionTestCase):
    def _request(self, sources, refresh=None):
        """A request from another process: own connection, committed on return."""
        return _Task(
            request_catalogue_refresh, sources, availability_refresh=refresh
        ).start().finish()

    def _pending(self):
        return CatalogueRefreshRequest.objects.get(
            status=CatalogueRefreshStatus.PENDING
        )

    @contextmanager
    def _collector(self, run):
        """Stub the collector with ``run(slug)``.

        The worker swallows any ``Exception`` from a source, so problems are
        collected here and asserted once the worker has returned or died.
        """
        problems = []

        def guarded(*, source_slug, **kwargs):
            # No transaction, so no row lock, may be held across a fetch.
            if connection.in_atomic_block:
                problems.append(f"{source_slug} fetched inside a transaction")
            try:
                return run(source_slug)
            except Exception as exc:
                problems.append(repr(exc))
                raise

        with patch(CATALOGUE_RUN, side_effect=guarded):
            try:
                yield
            finally:
                self.assertEqual(problems, [])

    def assertNoPending(self):
        self.assertFalse(
            CatalogueRefreshRequest.objects.filter(
                status=CatalogueRefreshStatus.PENDING
            ).exists()
        )

    def assertRequesters(self, marker, refreshes):
        self.assertCountEqual(
            [r.pk for r in refreshes_for_marker(marker)], [r.pk for r in refreshes]
        )


class ConcurrentRequestTests(CatalogueQueueTestCase):
    """Defect A: additions to the pending marker."""

    @contextmanager
    def _before_first_marker_update(self, hook):
        """Run ``hook`` once, just before the first merged marker is written."""
        fired = threading.Event()

        def receiver(sender, instance, **kwargs):
            if instance._state.adding or fired.is_set():
                return
            fired.set()
            hook()

        pre_save.connect(receiver, sender=CatalogueRefreshRequest, weak=False)
        try:
            yield fired
        finally:
            pre_save.disconnect(receiver, sender=CatalogueRefreshRequest)

    def test_concurrent_additions_keep_every_source_and_requester(self):
        first, second = (AvailabilityRefresh.objects.create() for _ in range(2))
        marker = request_catalogue_refresh(["src_a"])
        other = _Task(
            request_catalogue_refresh, ["src_c"], availability_refresh=second
        )

        # The first writer has merged but not saved when the second one runs.
        def overlap():
            other.start().wait_until_blocked_or_done()

        with self._before_first_marker_update(overlap) as fired:
            _Task(
                request_catalogue_refresh, ["src_b"], availability_refresh=first
            ).start().finish()
            other.finish()

        self.assertTrue(fired.is_set())
        marker.refresh_from_db()
        self.assertEqual(marker.sources, ["src_a", "src_b", "src_c"])
        self.assertEqual(CatalogueRefreshRequest.objects.count(), 1)
        self.assertRequesters(marker, [first, second])

    def _request_while_settling(self, *, successor):
        """Request while another transaction settles the marker it found."""
        refresh = AvailabilityRefresh.objects.create()
        marker = request_catalogue_refresh(["src_a"])
        task = _Task(
            request_catalogue_refresh, ["src_b"], availability_refresh=refresh
        )
        with transaction.atomic():
            CatalogueRefreshRequest.objects.select_for_update().get(pk=marker.pk)
            task.start()
            self.assertTrue(task.wait_until_blocked_or_done())
            CatalogueRefreshRequest.objects.filter(pk=marker.pk).update(
                status=CatalogueRefreshStatus.DONE, completed_at=timezone.now()
            )
            if successor:
                CatalogueRefreshRequest.objects.create(sources=successor)
        returned = task.finish()

        marker.refresh_from_db()
        self.assertEqual(marker.status, CatalogueRefreshStatus.DONE)
        self.assertEqual(marker.sources, ["src_a"])
        self.assertRequesters(marker, [])
        pending = self._pending()
        self.assertEqual(returned.pk, pending.pk)
        self.assertRequesters(pending, [refresh])
        return pending

    def test_marker_settled_before_the_lock_is_never_added_to(self):
        pending = self._request_while_settling(successor=None)
        self.assertEqual(pending.sources, ["src_b"])

    def test_request_joins_the_successor_of_a_marker_settled_before_the_lock(self):
        pending = self._request_while_settling(successor=["src_z"])
        self.assertEqual(pending.sources, ["src_b", "src_z"])

    @contextmanager
    def _losing_inserts(self, times):
        """Make this connection's next ``times`` marker inserts conflict.

        A rival marker is committed just before each insert and settled right
        after the conflict, before the caller can look for it.
        """
        rivals = []
        insert = f'INSERT INTO "{CatalogueRefreshRequest._meta.db_table}"'

        def create_rival():
            return CatalogueRefreshRequest.objects.create(sources=["src_rival"])

        def settle(rival):
            CatalogueRefreshRequest.objects.filter(pk=rival.pk).update(
                status=CatalogueRefreshStatus.DONE, completed_at=timezone.now()
            )

        def wrapper(execute, sql, params, many, context):
            if not sql.startswith(insert) or len(rivals) >= times:
                return execute(sql, params, many, context)
            rivals.append(_Task(create_rival).start().finish())
            try:
                return execute(sql, params, many, context)
            finally:
                _Task(settle, rivals[-1]).start().finish()

        with connection.execute_wrapper(wrapper):
            yield rivals

    def test_marker_settled_between_the_conflict_and_the_retry(self):
        refresh = AvailabilityRefresh.objects.create()

        with self._losing_inserts(1) as rivals:
            marker = request_catalogue_refresh(
                ["src_a"], availability_refresh=refresh
            )

        self.assertEqual(len(rivals), 1)
        pending = self._pending()
        self.assertEqual(pending.pk, marker.pk)
        self.assertEqual(pending.sources, ["src_a"])
        self.assertRequesters(pending, [refresh])
        rivals[0].refresh_from_db()
        self.assertEqual(rivals[0].sources, ["src_rival"])
        self.assertRequesters(rivals[0], [])

    def test_exhausted_retries_raise_instead_of_dropping_the_request(self):
        # Far more conflicts than any sensible bound, so a missing bound fails
        # the test instead of hanging it.
        with self._losing_inserts(50) as rivals:
            with self.assertRaisesRegex(RuntimeError, "not queued"):
                request_catalogue_refresh(["src_a"])

        self.assertGreater(len(rivals), 1)
        self.assertLess(len(rivals), 50)
        self.assertNoPending()

    def test_other_integrity_errors_are_not_retried(self):
        with patch.object(
            CatalogueRefreshRequest.objects, "create",
            side_effect=IntegrityError("another constraint"),
        ) as create:
            with self.assertRaisesRegex(IntegrityError, "another constraint"):
                request_catalogue_refresh(["src_a"])

        create.assert_called_once()

    def test_a_different_named_constraint_is_not_retried(self):
        cause = Exception("driver error")
        cause.diag = SimpleNamespace(constraint_name="another_constraint")
        error = IntegrityError("another constraint")
        error.__cause__ = cause
        with patch.object(
            CatalogueRefreshRequest.objects, "create", side_effect=error
        ) as create:
            with self.assertRaises(IntegrityError) as caught:
                request_catalogue_refresh(["src_a"])

        self.assertIs(caught.exception, error)
        create.assert_called_once()


class LateWorkTests(CatalogueQueueTestCase):
    """Defect B: requests that arrive while the marker is running."""

    def _process(self, during, *, failing=()):
        """Process one marker; ``during`` maps a source to a mid-run callable."""
        ran = []

        def run(slug):
            ran.append(slug)
            if slug in during:
                during[slug]()
            return {"errors": int(slug in failing)}

        with self._collector(run):
            result = process_pending_catalogue_refresh()
        return result, ran

    def test_simple_path_is_unchanged(self):
        refresh = AvailabilityRefresh.objects.create()
        marker = request_catalogue_refresh(
            ["src_a", "src_b"], availability_refresh=refresh
        )

        result, ran = self._process({})

        self.assertEqual(ran, ["src_a", "src_b"])
        self.assertEqual(result, {
            "sources": ["src_a", "src_b"],
            "failed_sources": [],
            "status": CatalogueRefreshStatus.DONE,
            "settled": True,
        })
        marker.refresh_from_db()
        self.assertEqual(marker.status, CatalogueRefreshStatus.DONE)
        self.assertEqual(marker.sources, ["src_a", "src_b"])
        self.assertIsNotNone(marker.completed_at)
        self.assertEqual(marker.last_error, "")
        self.assertRequesters(marker, [refresh])
        self.assertEqual(CatalogueRefreshRequest.objects.count(), 1)

    def test_late_source_is_handed_to_a_new_pending_marker(self):
        early, late = (AvailabilityRefresh.objects.create() for _ in range(2))
        marker = request_catalogue_refresh(["src_a"], availability_refresh=early)

        result, ran = self._process(
            {"src_a": lambda: self._request(["src_b"], late)}
        )

        self.assertEqual(ran, ["src_a"])
        self.assertEqual(result["sources"], ["src_a"])
        marker.refresh_from_db()
        self.assertEqual(marker.status, CatalogueRefreshStatus.DONE)
        self.assertEqual(marker.sources, ["src_a"])
        self.assertRequesters(marker, [early, late])
        pending = self._pending()
        self.assertEqual(pending.sources, ["src_b"])
        self.assertIsNone(pending.completed_at)
        self.assertRequesters(pending, [late])

        _, ran = self._process({})
        self.assertEqual(ran, ["src_b"])
        self.assertNoPending()

    def test_request_during_the_snapshot_keeps_its_requester(self):
        early, late = (AvailabilityRefresh.objects.create() for _ in range(2))
        marker = request_catalogue_refresh(["src_a"], availability_refresh=early)
        task = _Task(
            request_catalogue_refresh, ["src_b"], availability_refresh=late
        )

        # The worker has read the marker's sources but not yet its requesters.
        def read_requesters(claimed):
            task.start().wait_until_blocked_or_done()
            return refreshes_for_marker(claimed)

        with patch(
            "tracker.services.bulk_refresh.refreshes_for_marker",
            side_effect=read_requesters,
        ):
            _, ran = self._process({"src_a": task.finish})

        self.assertEqual(ran, ["src_a"])
        marker.refresh_from_db()
        self.assertEqual(marker.sources, ["src_a"])
        self.assertRequesters(marker, [early, late])
        pending = self._pending()
        self.assertEqual(pending.sources, ["src_b"])
        self.assertRequesters(pending, [late])

    def test_late_unattributed_source_is_handed_over(self):
        early = AvailabilityRefresh.objects.create()
        marker = request_catalogue_refresh(["src_a"], availability_refresh=early)

        self._process({"src_a": lambda: self._request(["src_b"])})

        marker.refresh_from_db()
        self.assertEqual(marker.sources, ["src_a"])
        self.assertRequesters(marker, [early])
        pending = self._pending()
        self.assertEqual(pending.sources, ["src_b"])
        self.assertRequesters(pending, [])

    def test_late_requester_for_a_snapshot_source_stays_on_the_marker(self):
        """Known limit until part 2: covered even if the source just finished."""
        early, late = (AvailabilityRefresh.objects.create() for _ in range(2))
        marker = request_catalogue_refresh(
            ["src_a", "src_b"], availability_refresh=early
        )

        self._process({"src_b": lambda: self._request(["src_a"], late)})

        marker.refresh_from_db()
        self.assertEqual(marker.status, CatalogueRefreshStatus.DONE)
        self.assertEqual(marker.sources, ["src_a", "src_b"])
        self.assertRequesters(marker, [early, late])
        self.assertNoPending()

    def test_late_requester_is_kept_when_someone_else_adds_a_late_source(self):
        early, late = (AvailabilityRefresh.objects.create() for _ in range(2))
        marker = request_catalogue_refresh(["src_a"], availability_refresh=early)

        def during():
            self._request(["src_a"], late)
            self._request(["src_b"])

        self._process({"src_a": during})

        self.assertRequesters(marker, [early, late])
        pending = self._pending()
        self.assertEqual(pending.sources, ["src_b"])
        self.assertRequesters(pending, [late])

    def test_failed_source_does_not_swallow_late_work(self):
        early, late = (AvailabilityRefresh.objects.create() for _ in range(2))
        marker = request_catalogue_refresh(
            ["src_a", "src_b"], availability_refresh=early
        )

        result, ran = self._process(
            {"src_a": lambda: self._request(["src_c"], late)}, failing={"src_a"}
        )

        self.assertEqual(ran, ["src_a", "src_b"])
        self.assertEqual(result["failed_sources"], ["src_a"])
        marker.refresh_from_db()
        self.assertEqual(marker.status, CatalogueRefreshStatus.FAILED)
        self.assertEqual(marker.last_error, "src_a")
        self.assertEqual(marker.sources, ["src_a", "src_b"])
        self.assertRequesters(marker, [early, late])
        pending = self._pending()
        self.assertEqual(pending.sources, ["src_c"])
        self.assertEqual(pending.last_error, "")
        self.assertRequesters(pending, [late])

    def test_restart_after_a_crash_repeats_everything_and_keeps_late_work(self):
        early, late = (AvailabilityRefresh.objects.create() for _ in range(2))
        marker = request_catalogue_refresh(
            ["src_a", "src_b"], availability_refresh=early
        )

        def die():
            self._request(["src_c"], late)
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self._process({"src_b": die}, failing={"src_a"})

        pending = self._pending()
        self.assertEqual(pending.pk, marker.pk)
        self.assertEqual(pending.sources, ["src_a", "src_b", "src_c"])
        self.assertEqual(pending.last_error, "")
        self.assertRequesters(pending, [early, late])

        _, ran = self._process({})

        self.assertEqual(ran, ["src_a", "src_b", "src_c"])
        marker.refresh_from_db()
        self.assertEqual(marker.status, CatalogueRefreshStatus.DONE)
        self.assertEqual(marker.sources, ["src_a", "src_b", "src_c"])
        self.assertRequesters(marker, [early, late])
        self.assertNoPending()


class DoubleSettleTests(CatalogueQueueTestCase):
    """Two workers on one marker (claiming is part 2): nothing lost, no crash."""

    def _run_two_workers(self, *, first_to_settle):
        """The old worker snapshots before the late request, the new one after.

        The late source fails in the new worker, so the outcomes differ.
        """
        early, late = (AvailabilityRefresh.objects.create() for _ in range(2))
        marker = request_catalogue_refresh(["src_a"], availability_refresh=early)
        workers = {}
        started = {name: threading.Event() for name in ("old", "new")}
        release = {name: threading.Event() for name in ("old", "new")}
        local = threading.local()

        def run(slug):
            started[local.name].set()
            _wait(release[local.name])
            return {"errors": int(slug == "src_b")}

        def work(name):
            local.name = name
            return process_pending_catalogue_refresh()

        with self._collector(run):
            try:
                workers["old"] = _Task(work, "old").start()
                _wait(started["old"])
                self._request(["src_b"], late)
                workers["new"] = _Task(work, "new").start()
                _wait(started["new"])

                second = "new" if first_to_settle == "old" else "old"
                release[first_to_settle].set()
                self.assertTrue(workers[first_to_settle].finish()["settled"])
                before = self._state()
                with self.assertLogs("tracker.services.bulk_refresh", "INFO") as logs:
                    release[second].set()
                    result = workers[second].finish()
            finally:
                for event in release.values():
                    event.set()

        self.assertEqual(self._state(), before)
        self.assertFalse(result["settled"])
        self.assertIsNone(result["status"])
        self.assertIn("status=settled_by_another_worker", "\n".join(logs.output))
        marker.refresh_from_db()
        return marker, early, late

    def _state(self):
        return [
            (row, sorted(r.pk for r in refreshes_for_marker(row["id"])))
            for row in CatalogueRefreshRequest.objects.order_by("pk").values()
        ]

    def test_late_work_survives_when_the_older_snapshot_settles_first(self):
        marker, early, late = self._run_two_workers(first_to_settle="old")

        self.assertEqual(marker.status, CatalogueRefreshStatus.DONE)
        self.assertEqual(marker.sources, ["src_a"])
        self.assertRequesters(marker, [early, late])
        pending = self._pending()
        self.assertEqual(pending.sources, ["src_b"])
        self.assertRequesters(pending, [late])

    def test_second_settle_is_a_no_op_when_the_newer_snapshot_settles_first(self):
        marker, early, late = self._run_two_workers(first_to_settle="new")

        self.assertEqual(marker.status, CatalogueRefreshStatus.FAILED)
        self.assertEqual(marker.last_error, "src_b")
        self.assertEqual(marker.sources, ["src_a", "src_b"])
        self.assertRequesters(marker, [early, late])
        self.assertNoPending()
