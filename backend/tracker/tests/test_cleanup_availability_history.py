"""Safety rules for ``cleanup_availability_history``.

The command's whole value is that it does not destroy history or close a run
that is still in progress. Both are easy to get subtly wrong, so they are pinned
here:

  * a dry run must write nothing;
  * a run younger than the threshold is retained - a slow catalogue walk is
    legitimate, so "unfinished" alone must never be enough;
  * while an advisory lock is held the command refuses entirely;
  * completed runs are never candidates, successful or failed;
  * unrelated historical evidence (AU JustWatch SyncRuns, YouTube parser
    failures, failed markers) is never touched;
  * applying twice changes nothing the second time.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError, connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from availability.models import Source, SyncRun
from config.test_database import BASE_NAME
from tracker.models import (
    CatalogueRefreshRequest,
    Provider,
    CatalogueRefreshStatus,
    RefreshRequest,
    RefreshRequestStatus,
    RefreshRun,
)
from tracker.services.refresh_requests import _TITLE_DRAIN_LOCK_KEY

import importlib
import time

MODULE = "tracker.management.commands.cleanup_availability_history"
command = importlib.import_module(MODULE)
ABANDONED_ERROR = command.ABANDONED_ERROR


@contextmanager
def no_locks():
    """Isolate the "no live work in progress" precondition.

    The command refuses to reconcile while any advisory lock is held, because a
    live catalogue walk may own an unfinished run. On the dev stack a stalled
    collector can hold one for many minutes, which would make these tests assert
    on ambient environment rather than on the command's logic. The guard itself is
    covered by ``test_active_lock_blocks_reconciliation``.
    """
    with patch(f"{MODULE}.held_advisory_locks", return_value=0):
        yield


def _run(service="abc_iview", *, age_minutes=600, finished=True, error=""):
    started = timezone.now() - timedelta(minutes=age_minutes)
    return RefreshRun.objects.create(
        service=service,
        started_at=started,
        finished_at=started + timedelta(minutes=1) if finished else None,
        error=error,
    )


def _sync_run(code="AU"):
    from availability.models import Country

    country, _ = Country.objects.get_or_create(code=code)
    source, _ = Source.objects.get_or_create(
        slug="justwatch", defaults={"name": "JW", "type": "aggregator"}
    )
    provider, _ = Provider.objects.get_or_create(
        slug="nflx", defaults={"name": "Netflix", "category": "stream"}
    )
    return SyncRun.objects.create(
        source=source, provider=provider, mode="full", status="succeeded",
        country=country,
    )


def _apply(*runs, args=()):
    output = StringIO()
    ids = [f"--confirm-abandoned-id={run.pk}" for run in runs]
    call_command("cleanup_availability_history", "--apply", *args, *ids, stdout=output)
    return output.getvalue()


class DryRunTests(TestCase):
    def test_dry_run_writes_nothing(self):
        stale = _run(age_minutes=600, finished=False)

        out = StringIO()
        call_command("cleanup_availability_history", stdout=out)

        stale.refresh_from_db()
        self.assertIsNone(stale.finished_at)
        self.assertEqual(stale.error, "")
        self.assertIn("Dry run", out.getvalue())

    def test_dry_run_is_the_default(self):
        stale = _run(age_minutes=600, finished=False)

        call_command("cleanup_availability_history", stdout=StringIO())

        stale.refresh_from_db()
        self.assertIsNone(stale.finished_at)

    def test_explicit_dry_run_flag_is_accepted(self):
        stale = _run(age_minutes=600, finished=False)

        call_command("cleanup_availability_history", "--dry-run", stdout=StringIO())

        stale.refresh_from_db()
        self.assertIsNone(stale.finished_at)


class SelectionTests(TestCase):
    def test_proven_stale_run_is_reconciled(self):
        stale = _run(age_minutes=600, finished=False)

        with no_locks():
            _apply(stale)

        stale.refresh_from_db()
        self.assertIsNotNone(stale.finished_at)
        self.assertEqual(stale.error, ABANDONED_ERROR)

    def test_recent_unfinished_run_is_retained(self):
        recent = _run(age_minutes=10, finished=False)

        _apply(recent)

        recent.refresh_from_db()
        self.assertIsNone(recent.finished_at)
        self.assertEqual(recent.error, "")

    def test_run_just_under_threshold_is_retained(self):
        # 119 minutes: below the 120-minute default, and well above the 30.9
        # minutes a legitimate walk has ever taken, so this is the case where a
        # too-short threshold would close a genuinely slow run.
        borderline = _run(age_minutes=119, finished=False)

        _apply(borderline)

        borderline.refresh_from_db()
        self.assertIsNone(borderline.finished_at)

    def test_exact_threshold_is_retained_and_older_is_eligible(self):
        now = timezone.now()
        with patch(f"{MODULE}.timezone.now", return_value=now), no_locks():
            exact = _run(age_minutes=120, finished=False)
            older = _run(age_minutes=120 + 1 / 60, finished=False)
            _apply(exact, older)
        exact.refresh_from_db()
        older.refresh_from_db()
        self.assertIsNone(exact.finished_at)
        self.assertEqual(older.abandoned_at, now)

    def test_nonpositive_threshold_is_rejected(self):
        for value in ("0", "-1"):
            with self.subTest(value=value), self.assertRaisesMessage(CommandError, "must be positive"):
                _apply(args=("--min-age-minutes", value))

    def test_completed_success_is_retained(self):
        good = _run(age_minutes=600, finished=True, error="")

        _apply(good)

        good.refresh_from_db()
        self.assertEqual(good.error, "")
        self.assertIsNotNone(good.finished_at)

    def test_completed_failure_is_retained(self):
        """A historical failure is evidence of how the system evolved."""
        bad = _run(age_minutes=600, finished=True, error="SourceFetchError: HTTP 502")

        _apply(bad)

        bad.refresh_from_db()
        self.assertEqual(bad.error, "SourceFetchError: HTTP 502")

    def test_active_lock_blocks_reconciliation(self):
        stale = _run(age_minutes=600, finished=False)

        with patch(f"{MODULE}.held_advisory_locks", return_value=1):
            output = _apply(stale)

        stale.refresh_from_db()
        self.assertIsNone(stale.finished_at)
        self.assertIn("outcome=deferred attempted=0 changed=0 skipped=1 reason=advisory_lock", output)
        self.assertNotIn("Nothing to reconcile", output)

    def test_custom_threshold_is_honoured(self):
        recent = _run(age_minutes=45, finished=False)

        with no_locks():
            _apply(recent, args=("--min-age-minutes", "30"))

        recent.refresh_from_db()
        self.assertIsNotNone(recent.finished_at)

    def test_existing_unfinished_error_is_preserved(self):
        run = _run(finished=False, error="existing evidence")
        _apply(run)
        run.refresh_from_db()
        self.assertIsNone(run.finished_at)
        self.assertEqual(run.error, "existing evidence")


class HistoricalEvidenceTests(TestCase):
    def test_au_justwatch_sync_runs_are_untouched(self):
        run = _sync_run("AU")

        call_command("cleanup_availability_history", "--apply", stdout=StringIO())

        run.refresh_from_db()
        self.assertEqual(run.country.code, "AU")
        self.assertEqual(SyncRun.objects.filter(country__code="AU").count(), 1)

    def test_youtube_parser_failures_are_untouched(self):
        from tracker.models import Movie

        movie = Movie.objects.create(tmdb_id=777001, title="Y")
        failed = RefreshRequest.objects.create(
            movie=movie, source="youtube",
            status=RefreshRequestStatus.FAILED,
            last_error="SourceFetchError: Unexpected YouTube search payload shape",
        )

        call_command("cleanup_availability_history", "--apply", stdout=StringIO())

        failed.refresh_from_db()
        self.assertEqual(
            failed.last_error,
            "SourceFetchError: Unexpected YouTube search payload shape",
        )

    def test_historical_failed_markers_are_untouched(self):
        marker = CatalogueRefreshRequest.objects.create(
            sources=["pbs"], status=CatalogueRefreshStatus.FAILED
        )

        call_command("cleanup_availability_history", "--apply", stdout=StringIO())

        marker.refresh_from_db()
        self.assertEqual(marker.status, CatalogueRefreshStatus.FAILED)
        self.assertEqual(marker.sources, ["pbs"])

    def test_standalone_sync_runs_are_untouched(self):
        run = _sync_run("NL")
        call_command("cleanup_availability_history", "--apply", stdout=StringIO())
        self.assertEqual(SyncRun.objects.filter(pk=run.pk).count(), 1)


class IdempotencyTests(TestCase):
    def test_second_apply_changes_nothing(self):
        stale = _run(age_minutes=600, finished=False)

        output = _apply(stale)
        first = stale.__class__.objects.get(pk=stale.pk).finished_at
        self.assertIn(f"at={first.isoformat()} ids={stale.pk}", output)
        self.assertIn("outcome=reconciled attempted=1 changed=1 skipped=0", output)

        output = _apply(stale)

        self.assertEqual(
            stale.__class__.objects.get(pk=stale.pk).finished_at, first,
            "a second apply must not re-touch an already-reconciled run",
        )
        self.assertIn("outcome=noop attempted=0 changed=0 skipped=0", output)

    def test_repeated_dry_runs_are_stable(self):
        _run(age_minutes=600, finished=False)
        for _ in range(3):
            call_command("cleanup_availability_history", stdout=StringIO())

        self.assertEqual(
            RefreshRun.objects.filter(finished_at__isnull=True).count(), 1
        )

class ScheduledCleanupConcurrencyTests(TransactionTestCase):
    def test_worker_finishing_after_preview_is_preserved(self):
        stale = _run(finished=False)
        try_cleanup_lock = command.try_cleanup_lock

        def finish_then_lock():
            RefreshRun.objects.filter(pk=stale.pk).update(
                finished_at=timezone.now(), error="genuine completion"
            )
            return try_cleanup_lock()

        with patch(f"{MODULE}.try_cleanup_lock", side_effect=finish_then_lock):
            output = _apply(stale)
        stale.refresh_from_db()
        self.assertEqual(stale.error, "genuine completion")
        self.assertIsNone(stale.abandoned_at)
        self.assertIn("outcome=noop attempted=1 changed=0 skipped=1", output)

    def test_worker_starting_after_preview_defers_apply(self):
        stale = _run(age_minutes=600, finished=False)
        other = connection.copy()
        try_cleanup_lock = command.try_cleanup_lock

        def start_then_lock():
            with other.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_lock(%s)", [_TITLE_DRAIN_LOCK_KEY])
            return try_cleanup_lock()

        try:
            with patch(f"{MODULE}.try_cleanup_lock", side_effect=start_then_lock):
                output = _apply(stale)
        finally:
            other.close()
        stale.refresh_from_db()
        self.assertIsNone(stale.finished_at)
        self.assertIn("reason=advisory_lock", output)

    def test_worker_start_after_final_check_cannot_insert_until_commit(self):
        confirmed = _run(finished=False)
        worker = connection.copy()
        check_locks = command.held_advisory_locks

        def worker_attempt():
            with worker.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO tracker_refreshrun
                        (service, started_at, rows_refreshed, rows_skipped, rate_limited, error)
                    VALUES ('abc_iview', now(), 0, 0, false, '')
                    """
                )

        def check_then_start():
            locks = check_locks()
            if connection.in_atomic_block:
                self.assertEqual(locks, 0)
                with worker.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_lock(%s)", [_TITLE_DRAIN_LOCK_KEY])
                    cursor.execute("SET lock_timeout = '50ms'")
                with self.assertRaises(OperationalError) as timeout:
                    worker_attempt()
                self.assertEqual(timeout.exception.__cause__.sqlstate, "55P03")
            return locks

        try:
            with patch(f"{MODULE}.held_advisory_locks", side_effect=check_then_start):
                output = _apply(confirmed)
            worker_attempt()
        finally:
            worker.close()

        confirmed.refresh_from_db()
        self.assertIsNotNone(confirmed.abandoned_at)
        self.assertEqual(RefreshRun.objects.filter(finished_at__isnull=True).count(), 1)
        self.assertIn("outcome=reconciled attempted=1 changed=1 skipped=0", output)

    def test_lost_worker_session_does_not_confirm_abandonment(self):
        live = _run(finished=False)
        confirmed = _run(finished=False)
        worker = connection.copy()
        try:
            with worker.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_lock(%s)", [_TITLE_DRAIN_LOCK_KEY])
            self.assertIn("reason=advisory_lock", _apply(confirmed))
        finally:
            worker.close()

        self.assertIn("reason=unconfirmed_workers", _apply())
        self.assertIn("outcome=reconciled attempted=1 changed=1 skipped=1", _apply(confirmed))
        live.refresh_from_db()
        self.assertIsNone(live.abandoned_at)
        self.assertIsNone(live.finished_at)

        worker = connection.copy()
        try:
            with worker.cursor() as cursor:
                cursor.execute(
                    "UPDATE tracker_refreshrun SET finished_at = now() WHERE id = %s",
                    [live.pk],
                )
        finally:
            worker.close()
        live.refresh_from_db()
        self.assertIsNotNone(live.finished_at)
        self.assertIsNone(live.abandoned_at)

    def test_advisory_lock_in_another_disposable_database_is_ignored(self):
        stale = _run(finished=False)
        other = connection.copy()
        other.settings_dict["NAME"] = BASE_NAME
        try:
            with other.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_lock(%s)", [_TITLE_DRAIN_LOCK_KEY])
            self.assertIn("outcome=reconciled", _apply(stale))
        finally:
            other.close()

    def test_in_progress_write_defers_without_waiting(self):
        stale = _run(finished=False)
        worker = connection.copy()
        try:
            worker.set_autocommit(False)
            with worker.cursor() as cursor:
                cursor.execute("UPDATE tracker_refreshrun SET rows_refreshed = 1 WHERE id = %s", [stale.pk])
            output = _apply(stale)
            worker.rollback()
        finally:
            worker.close()
        self.assertIn("reason=refresh_run_write_lock", output)
        stale.refresh_from_db()
        self.assertIsNone(stale.finished_at)

    def test_competing_connections_cannot_apply_the_schedule_twice(self):
        stale = _run(age_minutes=600, finished=False)
        other = connection.copy()
        try:
            with other.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_lock(%s)", [command._CLEANUP_LOCK_KEY])
            # Represent the race where both invocations passed preview before
            # one got the cleanup lock.
            with patch(f"{MODULE}.held_advisory_locks", return_value=0):
                output = _apply(stale)
            self.assertIn("reason=cleanup_lock", output)
            stale.refresh_from_db()
            self.assertIsNone(stale.finished_at)
        finally:
            other.close()

        # PostgreSQL frees the closed session's lock a moment later.
        deadline = time.monotonic() + 10
        while command.held_advisory_locks() and time.monotonic() < deadline:
            time.sleep(0.02)
        output = _apply(stale)
        self.assertIn("outcome=reconciled attempted=1 changed=1 skipped=0", output)
        stale.refresh_from_db()
        self.assertEqual(stale.error, ABANDONED_ERROR)
        self.assertIsNotNone(stale.abandoned_at)
