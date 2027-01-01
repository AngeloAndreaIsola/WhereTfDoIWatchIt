"""Queue consumer for event-driven refresh requests (Phase B worker).

Long-running loop that drains pending ``RefreshRequest`` rows created by
detail views, watchlist adds, imports and scraper confirmations. The enqueue
side never performs network I/O (see ``request_availability_refresh``); this
command is the missing consumer that turns queued intent into canonical
``Offer`` rows.

Each title tick calls ``process_refresh_queue`` in strict priority order.
Only idle ticks can start the optional daily watchlist sweep. Quota is
resolved **per source** inside the drain (each request carries its own source
slug), not from one limiter held here — a source that has spent its budget
defers only its own requests. After the title queue drains, the tick also runs
any queued ``CatalogueSourceWork``: whole-catalogue syncs
pressed by the watchlist's "Refresh all" (no API budget of their own).

Typical deployment: the ``worker`` service in docker-compose.

Two lanes, and why
------------------
This command does two structurally different kinds of work in one tick:

* **title lane** — settle ``RefreshRequest`` rows, one bounded network call each;
* **catalogue lane** — walk one source's *entire* catalogue.

The catalogue lane is unbounded by nature: ABC iview fetches ~1613 series detail
pages with a politeness delay, measured at 29-30 minutes per run, and CBC Gem
walks up to 500 pages per category. When both ran in the same tick on one thread,
a single slow catalogue source blocked every already-queued ``RefreshRequest``
for half an hour — observed as 601 pending requests that never executed.

``--lane`` makes the split explicit so the two can run in separate processes:

    python manage.py refresh_worker --lane title       # title requests only
    python manage.py refresh_worker --lane catalogue   # catalogue markers only

The default ``--lane both`` preserves the original single-process behaviour
exactly, so an existing deployment is unaffected until it opts in.

Concurrency safety
------------------
* **Title lane**: safe to run in several processes once claiming is atomic. A
  request is claimed with a conditional ``UPDATE ... WHERE status = PENDING``
  so two workers can never settle the same row; that single change is the only
  lifecycle edit this work requires.
* **Catalogue lane**: the pre-existing per-source Postgres session advisory lock
  already guarantees only one catalogue walk per source, so several catalogue
  workers are safe, and a catalogue worker cannot collide with the JustWatch P8
  coordinator's lock (it is the same lock, taken by the same code path).
* **Terminalisation** reads only persisted rows (``sync_run_progress`` is
  read-only and idempotent, ``finalise`` derives from settled evidence), so it is
  identical no matter which process did the work.
"""
from __future__ import annotations

import json
import logging
import time

from django.core.management.base import BaseCommand
from django.db import connections

from availability.services.retention import delete_expired_source_data

from ...services.bulk_refresh import process_daily_watchlist_refresh, process_pending_catalogue_refresh
from ...services.refresh_lifecycle import (
    AvailabilityRefreshLifecycle,
    UnsettledWorkError,
    claim_active_run,
    reconcile_stale_runs,
)
from ...services.refresh_requests import process_refresh_queue
from ...services.watchlist_finds import check_all_watchlists
from ...services.catalogue_discovery_scheduler import process_due_discovery_schedules

logger = logging.getLogger(__name__)

# When the daily quota is exhausted there is nothing to do until it resets —
# back off instead of re-checking the queue every normal tick.
RATE_LIMITED_SLEEP = 60.0

#: Execution lanes. ``BOTH`` is the historical single-process behaviour.
LANE_TITLE = "title"
LANE_CATALOGUE = "catalogue"
LANE_BOTH = "both"
LANE_CHOICES = (LANE_BOTH, LANE_TITLE, LANE_CATALOGUE)


#: How often the title worker deletes data kept past its source's limit.
RETENTION_INTERVAL = 3600


class Command(BaseCommand):
    help = "Continuously drain pending RefreshRequest rows (refresh worker)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--interval",
            type=float,
            default=5.0,
            help="Seconds between ticks (default 5).",
        )
        parser.add_argument(
            "--budget",
            type=int,
            default=10,
            help="Maximum refreshes per tick (default 10).",
        )
        parser.add_argument(
            "--lane",
            choices=LANE_CHOICES,
            default=LANE_BOTH,
            help=(
                "Which work this worker performs. 'both' (default) preserves the "
                "original single-process behaviour. 'title' drains RefreshRequest "
                "rows only; 'catalogue' processes CatalogueSourceWork rows "
                "only. Run them as separate processes so a slow catalogue "
                "source cannot block title-level refreshes."
            ),
        )
        parser.add_argument(
            "--once",
            action="store_true",
            help="Run a single tick and exit (tests / one-shot runs).",
        )

    def handle(self, *args, **options):
        interval = max(options["interval"], 0.1)
        budget = options["budget"]
        # ``both`` keeps the historical single-process behaviour; the two
        # explicit lanes exist so a deployment can run them as separate
        # processes. Nothing else about the tick changes.
        lane = options.get("lane", LANE_BOTH)
        runs_title = lane in (LANE_BOTH, LANE_TITLE)
        runs_catalogue = lane in (LANE_BOTH, LANE_CATALOGUE)
        logger.info(
            "refresh_worker_lane lane=%s interval=%s budget=%s",
            lane, interval, budget,
        )
        # No limiter is injected: each request carries its own source and the
        # drain resolves that source's budget from the registry, so a single
        # limiter here would re-impose one shared quota on all sources.

        next_retention = time.monotonic()
        while True:
            if runs_title and time.monotonic() >= next_retention:
                next_retention = time.monotonic() + RETENTION_INTERVAL
                try:
                    delete_expired_source_data()
                except Exception:  # must not stop the refresh worker
                    logger.exception("source_retention_failed")
            sleep_for = interval
            run = None
            try:
                # The worker is the authoritative actor for a run's
                # lifecycle: it claims the active run (QUEUED -> RUNNING)
                # before doing any work, and finalises it from persisted
                # state afterwards. A crash in between leaves a RUNNING run
                # whose request rows are still truthful, which is exactly what
                # makes the next process able to settle it correctly.
                run = claim_active_run()
                if run is not None:
                    # A run left RUNNING by a dead worker is settled here,
                    # before this tick adopts anything. Deferred when its
                    # queue is genuinely still in flight.
                    for recovered in reconcile_stale_runs():
                        self.stdout.write(
                            json.dumps(
                                {
                                    "reconciled": recovered.pk,
                                    "status": recovered.status,
                                }
                            )
                        )
                    run = claim_active_run()

                summary = process_refresh_queue(budget=budget) if runs_title else None
                swept = runs_title and summary is None and process_daily_watchlist_refresh()
                if summary:
                    # Rate-limited ticks are printed too: they are the
                    # *interesting* ones (queue stuck until the quota
                    # resets) and were previously silent, which made a
                    # quota-exhausted worker indistinguishable from a dead
                    # one. The 60s backoff keeps the line rate at ~1/min.
                    if (
                        summary["requests_drained"]
                        or summary["errors"]
                        or summary["rate_limited"]
                    ):
                        self.stdout.write(json.dumps(summary))
                    # Back off only when there is genuinely nothing to do.
                    #
                    # Quota is per source now, so "a source is exhausted" is
                    # not "the queue is stuck": other sources may still have
                    # pending requests this tick should pick up. Sleeping the
                    # whole worker on one source's budget is exactly what
                    # made an exhausted Streaming Availability look like a
                    # dead watchlist. Sleep only when nothing was drained, no
                    # error occurred, and every remaining request belongs to a
                    # blocked source — the true idle-until-reset case.
                    if (
                        summary["rate_limited"]
                        and not summary["requests_drained"]
                        and not summary["errors"]
                        # ``.get`` because a caller (or a test double) may hand
                        # back a summary predating this field; a minimal
                        # summary must not crash the tick.
                        and not summary.get("skipped_cached", 0)
                    ):
                        sleep_for = RATE_LIMITED_SLEEP
                # Catalogue work after the title queue: whole-catalogue
                # syncs spend no API budget, but the title queue always
                # gets its budgeted drain first.
                #
                # Gated by lane so a dedicated catalogue worker can own it.
                # In its own process this can no longer delay a title drain:
                # that is the entire point of the split.
                catalogue = (
                    process_pending_catalogue_refresh() if runs_catalogue else None
                )
                if catalogue:
                    self.stdout.write(json.dumps({"catalogue": catalogue}))
                if runs_catalogue:
                    try:
                        discovery_schedule = process_due_discovery_schedules()
                        if discovery_schedule["status"] != "DISABLED" or discovery_schedule.get("skipped"):
                            self.stdout.write(json.dumps({"unofficial_discovery": discovery_schedule}))
                    except Exception:  # malformed schedule config must not stop the existing refresh worker
                        logger.exception("unofficial_discovery_schedule_tick_failed")

                # Finalise from persisted state, never from `summary`: a
                # finalise that trusted the worker's own tally would report
                # progress the database never recorded if the tick died
                # between draining and writing.
                if run is not None:
                    AvailabilityRefreshLifecycle.finalise(run)

                # Catalogue claims can be refunded or lost without settling work.
                try:
                    if swept or (summary and summary["requests_drained"]) or any(
                        outcome in {"done", "failed", "unsafe", "exhausted"}
                        for _, outcome in catalogue or ()
                    ):
                        check_all_watchlists()
                except Exception:  # Findings must never change a refresh outcome.
                    logger.exception("watchlist_check_failed")
            except Exception:  # noqa: BLE001 - a transient DB error must not kill the worker
                logger.exception("refresh_worker_tick_failed")
                if run is not None:
                    # The tick failed as a whole. Mark the run failed rather
                    # than leaving it RUNNING to be mistaken for progress.
                    #
                    # `fail()` settles unexecutable work and then refuses to
                    # terminate a run that still owns *runnable* work, because
                    # the terminal invariant applies to FAILED too. So it can
                    # legitimately raise: that would mean the run genuinely has
                    # executable backlog, which is not "this refresh failed" —
                    # it is "this refresh is unfinished and should be resumed".
                    #
                    # In that case the run is deliberately left RUNNING for
                    # `reconcile_stale_runs` / the next tick, and the refusal is
                    # logged. Swallowing it here is correct: this handler exists
                    # so one bad tick cannot kill the worker, and letting the
                    # invariant's exception escape would do exactly that.
                    try:
                        AvailabilityRefreshLifecycle.fail(
                            run, error="worker tick raised"
                        )
                    except UnsettledWorkError:
                        logger.warning(
                            "refresh_tick_failure_deferred refresh_id=%s: run still "
                            "owns runnable work, leaving RUNNING for reconciliation",
                            run.pk,
                        )
                sleep_for = interval
            finally:
                # Drop the connection so a stale one (db restart, idle
                # timeout) is re-established next tick — but never
                # mid-transaction: a test (or any caller wrapping a tick
                # in an atomic block) would lose its open transaction,
                # and closing one is wrong regardless.
                if not any(
                    conn.in_atomic_block for conn in connections.all()
                ):
                    connections.close_all()

            if options["once"]:
                return
            time.sleep(sleep_for)
