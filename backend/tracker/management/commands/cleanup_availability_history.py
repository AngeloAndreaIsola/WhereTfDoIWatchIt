"""Reconcile abandoned RefreshRun rows left by killed workers.

Background
----------

A worker that is killed mid-catalogue-walk (a container restart, a deploy, a
manual ``docker compose restart``) leaves its ``RefreshRun`` with
``finished_at = NULL`` forever. Nothing reaps it: the row is opened at the start
of a source execution and closed at the end, and a process that dies in between
never gets to close it. By 2026-10-06 fifteen such rows had accumulated, the
oldest three days stale.

They are not harmful to correctness — nothing reads an unfinished run except
this command and the operator looking at them — but they do make
``RefreshRun.objects.filter(finished_at__isnull=True)`` useless as an
operational signal, which is exactly what you need when diagnosing whether a
worker is currently busy.

What this does *not* do
-----------------------

* It never deletes a row. Deleting would erase the only evidence that a source
  was mid-walk when the worker died.
* It never marks a run ``COMPLETED``. There is no such field: ``RefreshRun`` has
  no status at all, only ``finished_at`` plus an ``error`` string whose meaning
  the model documents explicitly:

      "Non-empty only when the run failed. A finished run with an empty error
       is a genuine success (including a genuine empty result), so a failed
       catalogue fetch can never masquerade as a successful refresh."

  So the terminal state written here - ``finished_at`` set **and** ``error``
  non-empty - is precisely the encoding the application already uses for a run
  that did not succeed. An abandoned run genuinely did not succeed, so this is
  not a new semantic state; it is the existing one, applied honestly. A reader
  can therefore keep trusting the invariant that a finished run with an empty
  ``error`` really did complete its work.

* It never touches historical evidence: completed runs (successful or failed),
  AU JustWatch SyncRuns, YouTube parser failures, failed catalogue markers and
  standalone SyncRuns are all out of scope by construction - this command only
  ever selects rows with ``finished_at IS NULL``.

Staleness rule
--------------

A run is only a candidate when **all** of these hold:

1. ``finished_at IS NULL``;
2. ``started_at`` is older than ``--min-age-minutes`` (default 120, deliberately
   more than double the measured maximum legitimate runtime of 30.9 minutes);
3. its terminal fields still have their original empty values.

Apply additionally requires explicit IDs whose workers are known to have
exited. Loss of a PostgreSQL session releases its advisory locks while the
worker may still be running.

The threshold is a CLI option rather than a constant because the legitimate
envelope is an empirical property of the slowest collector, not a constant of
the model. Defaulting to 120 keeps a genuinely slow 40-minute walk safe while
still catching rows abandoned a day ago.
"""
from __future__ import annotations

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, connection, transaction
from django.utils import timezone

from tracker.models import RefreshRun

#: Two hours: comfortably above the measured 30.9-minute maximum legitimate
#: catalogue runtime, and far below the ages of genuinely abandoned rows.
DEFAULT_MIN_AGE_MINUTES = 120

# Single-bigint advisory key, shared by all cleanup invocations for this DB.
_CLEANUP_LOCK_KEY = 0x426A_C104
_LOCK_NOT_AVAILABLE = "55P03"

#: Written into ``error``. Records that the row was reconciled by an operator
#: command rather than completed by the worker, so the reason is never confused
#: with a source-level failure the worker actually observed.
ABANDONED_ERROR = (
    "abandoned: worker exited before finishing this run "
    "(reconciled by cleanup_availability_history)"
)


def held_advisory_locks() -> int:
    """Count granted advisory locks in this DB other than our cleanup lock."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT count(*) FROM pg_locks
            WHERE locktype = 'advisory' AND granted
              AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
              AND NOT (pid = pg_backend_pid() AND classid = 0 AND objid = %s AND objsubid = 1)
            """,
            [_CLEANUP_LOCK_KEY],
        )
        return cursor.fetchone()[0]


def try_cleanup_lock():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [_CLEANUP_LOCK_KEY])
        return cursor.fetchone()[0]


def lock_refresh_run_writes():
    """Exclude RefreshRun inserts and updates through the final check and commit."""
    table = connection.ops.quote_name(RefreshRun._meta.db_table)
    with connection.cursor() as cursor:
        cursor.execute(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE NOWAIT")


class Command(BaseCommand):
    help = (
        "Reconcile RefreshRun rows abandoned by killed workers. "
        "Defaults to a dry run; pass --apply with confirmed abandoned IDs to write."
    )

    def add_arguments(self, parser):
        # Dry run is the default, but the flag is also accepted explicitly so
        # the safe invocation can be spelled out in a script or a runbook
        # instead of relying on the absence of --apply.
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview only. This is the default; the flag is accepted for "
                 "explicit scripts and runbooks.",
        )
        mode.add_argument(
            "--apply",
            action="store_true",
            help="Perform the reconciliation. Without it nothing is written.",
        )
        parser.add_argument(
            "--confirm-abandoned-id",
            type=int,
            action="append",
            default=[],
            help="A RefreshRun ID whose worker is confirmed gone. Repeat per reviewed row.",
        )
        parser.add_argument(
            "--min-age-minutes",
            type=int,
            default=DEFAULT_MIN_AGE_MINUTES,
            help=(
                "Minimum age of an unfinished run before it can be reviewed "
                f"for abandonment (default {DEFAULT_MIN_AGE_MINUTES})."
            ),
        )

    def handle(self, *args, **options):
        apply = options["apply"]
        min_age = options["min_age_minutes"]
        confirmed_ids = set(options["confirm_abandoned_id"])
        if min_age < 1:
            raise CommandError("--min-age-minutes must be positive.")
        if confirmed_ids and (not apply or min(confirmed_ids) < 1):
            raise CommandError("--confirm-abandoned-id requires --apply and positive IDs.")
        try:
            cutoff = timezone.now() - timedelta(minutes=min_age)
        except OverflowError as exc:
            raise CommandError("--min-age-minutes is too large.") from exc

        locks = held_advisory_locks()
        unfinished = RefreshRun.objects.filter(finished_at__isnull=True)
        eligible = unfinished.filter(
            started_at__lt=cutoff, abandoned_at__isnull=True, error=""
        )
        candidates = list(
            eligible.values_list("id", "service", "started_at").order_by("started_at", "id")
        )
        retained_young = unfinished.filter(started_at__gte=cutoff).count()
        retained_evidence = (
            unfinished.filter(started_at__lt=cutoff)
            .exclude(abandoned_at__isnull=True, error="")
            .count()
        )

        self.stdout.write(
            f"mode                 : {'APPLY' if apply else 'DRY RUN'}"
        )
        self.stdout.write(f"min age (minutes)    : {min_age}")
        self.stdout.write(f"advisory locks held  : {locks}")
        self.stdout.write(f"unfinished RefreshRuns: {unfinished.count()}")
        self.stdout.write(f"candidates           : {len(candidates)}")
        self.stdout.write(f"retained (too young) : {retained_young}")
        self.stdout.write(f"retained (evidence)  : {retained_evidence}")

        if locks:
            self.stdout.write(
                self.style.WARNING(
                    "\nAn advisory lock is held. The unfinished rows may "
                    "belong to the live worker."
                )
            )

        preview_time = timezone.now()
        self.stdout.write(
            f"{'id':<8}{'service':<26}{'age(min)':>10}  started_at"
        )
        for run_id, service, started_at in candidates:
            age = (preview_time - started_at).total_seconds() / 60
            self.stdout.write(
                f"{run_id:<8}{service[:23]!r:<26}{age:>10.0f}  {started_at.isoformat()}"
            )

        total = len(candidates)
        if not apply:
            self.stdout.write(
                "\nDry run: no rows were modified. Verify worker exit before applying."
            )
            self.write_outcome("preview", skipped=total)
            return

        if locks:
            self.write_outcome("deferred", reason="advisory_lock", skipped=total)
            return
        if not total:
            self.stdout.write("\nNothing to reconcile.")
            self.write_outcome("noop")
            return

        reviewed_ids = [run_id for run_id, _, _ in candidates if run_id in confirmed_ids]
        if not reviewed_ids:
            self.write_outcome("deferred", reason="unconfirmed_workers", skipped=total)
            return

        try:
            changed, reason = self.reconcile(eligible, reviewed_ids)
        except OperationalError as exc:
            if getattr(exc.__cause__, "sqlstate", None) != _LOCK_NOT_AVAILABLE:
                raise
            changed, reason = 0, "refresh_run_write_lock"
        if reason:
            self.write_outcome("deferred", reason=reason, skipped=total)
        elif changed:
            self.stdout.write(self.style.SUCCESS(f"\nReconciled {changed} abandoned RefreshRun(s)."))
            self.write_outcome("reconciled", len(reviewed_ids), changed, total - changed)
        elif len(reviewed_ids) < total:
            self.write_outcome("deferred", attempted=len(reviewed_ids), skipped=total,
                               reason="unconfirmed_workers")
        else:
            self.stdout.write("\nNothing to reconcile.")
            self.write_outcome("noop", attempted=len(reviewed_ids), skipped=total)

    def reconcile(self, eligible, reviewed_ids):
        with transaction.atomic():
            if not try_cleanup_lock():
                return 0, "cleanup_lock"
            lock_refresh_run_writes()
            if held_advisory_locks():
                return 0, "advisory_lock"
            # Recheck the exact previewed IDs and their original field values.
            runs = eligible.filter(pk__in=reviewed_ids)
            write_ids = list(
                runs.select_for_update(nowait=True).order_by("pk").values_list("pk", flat=True)
            )
            if not write_ids:
                return 0, None
            now = timezone.now()
            self.stdout.write(
                f"refresh_history_write_set at={now.isoformat()} "
                f"ids={','.join(str(run_id) for run_id in write_ids)}"
            )
            self.stdout.flush()
            changed = runs.filter(pk__in=write_ids).update(
                finished_at=now, error=ABANDONED_ERROR, abandoned_at=now
            )
        return changed, None

    def write_outcome(self, outcome, attempted=0, changed=0, skipped=0, *, reason="none"):
        self.stdout.write(
            f"refresh_history_cleanup outcome={outcome} attempted={attempted} "
            f"changed={changed} skipped={skipped} reason={reason} "
            f"candidates={changed + skipped} exit_code=0"
        )
