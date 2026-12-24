"""C290-W2: an unfinished collector run is not a successful one.

``catalogue_progress()`` reads "no error on the newest run" as success, so a
``RefreshRun`` that was opened and never closed reports ``completed``. The
contract pinned here:

- the *definitive outcome* is the newest (``-started_at``, ``-pk``)
  non-abandoned run that either finished or carries an explicit error; health
  (status, reason, error) comes from it and from nothing newer;
- with no definitive outcome, an ordinary open run is ``not_checked`` and an
  abandoned-only or empty history stays ``not_run``;
- only a definitively successful collector counts its contents as
  ``completed``/``successful``;
- ``last_observed_attempt``, ``last_observed_attempt_state`` and
  ``last_outcome_started_at`` are diagnostics beside that health;
- nothing is inferred from age, and no row reports ``running``/``queued``.

Health assertions and diagnostic assertions are deliberately separate tests, so
behaviour that already holds stays visibly green while the new fields are absent.

Sources are in-process stubs and ``socket.connect`` is blocked.
"""
from __future__ import annotations

import datetime as dt
import uuid
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils.dateparse import parse_datetime

from availability.models import ContentType, ProviderContent, Source
from availability.sources import SourceRegistry
from availability.tests.source_stubs import StubSource
from config.test_database import TEST_NAME, require_disposable_database
from tracker.models import (
    AvailabilityRefresh,
    AvailabilityRefreshStatus,
    AvailabilityRefreshType,
    AvailabilityResolutionReason,
    Movie,
    Provider,
    RefreshRequest,
    RefreshRequestOutcome,
    RefreshRequestStatus,
    RefreshRun,
    WatchlistItem,
)
from tracker.services import availability_report as ar
from tracker.services import provider_status
from tracker.services.bulk_refresh import process_catalogue_refresh
from tracker.services.refresh_lifecycle import finalise_run

R = AvailabilityResolutionReason

# Catalogue-only, so no title-level row shares its persisted source row.
SLUG = "abc_iview"
OTHER_SLUG = "tubi"
ERROR = "SourceFetchError: HTTP 502"
BASE = dt.datetime(2026, 1, 1, 12, 0, tzinfo=dt.timezone.utc)
DIAGNOSTIC_KEYS = (
    "last_observed_attempt",
    "last_observed_attempt_state",
    "last_outcome_started_at",
)


def at(minutes: int) -> dt.datetime:
    return BASE + dt.timedelta(minutes=minutes)


def collector_row(slug: str = SLUG) -> dict:
    return next(r for r in ar.catalogue_progress() if r["source"] == slug)


class _CollectorCase(TestCase):
    @classmethod
    def setUpClass(cls):
        require_disposable_database(connection)
        if not str(connection.settings_dict["NAME"]).startswith(TEST_NAME):
            raise RuntimeError("Run only in the runner-created disposable test database")
        super().setUpClass()

    def setUp(self):
        super().setUp()
        blocker = patch("socket.socket.connect", side_effect=AssertionError("network blocked"))
        blocker.start()
        self.addCleanup(blocker.stop)

    # -- fixtures ---------------------------------------------------------

    def _run(self, started, *, finished=None, error="", abandoned=None, slug=SLUG):
        """One audit row; times are minutes after ``BASE``."""
        return RefreshRun.objects.create(
            service=slug,
            started_at=at(started),
            finished_at=None if finished is None else at(finished),
            error=error,
            abandoned_at=None if abandoned is None else at(abandoned),
        )

    def _provider(self):
        provider, _ = Provider.objects.get_or_create(
            slug=SLUG, defaults={"name": "ABC iview", "category": "stream"}
        )
        return provider

    def _contents(self, count=3, *, start=0):
        provider = self._provider()
        source, _ = Source.objects.get_or_create(slug=SLUG, defaults={"name": "ABC iview"})
        for index in range(start, start + count):
            ProviderContent.objects.create(
                provider=provider,
                source=source,
                provider_content_id=f"c290-{index}",
                content_type=ContentType.MOVIE,
                title=f"Item {index}",
            )

    # -- assertions -------------------------------------------------------

    def assertHealth(self, row, status, reason, *, error="", contents=3):
        successful = contents if status == "completed" else 0
        expected = {
            "status": status,
            "reason": reason,
            "error": error,
            "total": contents,
            "completed": successful,
            "successful": successful,
            "failed": 0,
            "unknown": 0,
            "queued": 0,
        }
        self.assertEqual({key: row[key] for key in expected}, expected)

    def assertAttempts(self, row, *, last_attempt, last_success):
        self.assertEqual(
            (row["last_attempt"], row["last_success"]), (last_attempt, last_success)
        )

    def assertDiagnostics(self, row, *, observed, state, outcome):
        self.assertEqual(
            [key for key in DIAGNOSTIC_KEYS if key not in row], [],
            "collector row is missing diagnostic fields",
        )
        self.assertEqual(
            tuple(row[key] for key in DIAGNOSTIC_KEYS), (observed, state, outcome)
        )


class NoHistoryAndUnfinishedOnlyTests(_CollectorCase):
    def setUp(self):
        super().setUp()
        self._contents()

    def test_no_history_is_not_run(self):
        row = collector_row()
        self.assertHealth(row, "not_run", R.COLLECTOR_NOT_RUN)
        self.assertAttempts(row, last_attempt=None, last_success=None)

    def test_no_history_reports_never_started_diagnostics(self):
        self.assertDiagnostics(
            collector_row(), observed=None, state="never_started", outcome=None
        )

    def test_open_run_without_outcome_is_not_checked_and_counts_nothing(self):
        self._run(0)
        row = collector_row()
        self.assertHealth(row, "not_checked", R.NOT_CHECKED)
        self.assertAttempts(row, last_attempt=at(0), last_success=None)

    def test_open_run_without_outcome_reports_unfinished_diagnostics(self):
        self._run(0)
        self.assertDiagnostics(
            collector_row(), observed=at(0), state="unfinished", outcome=None
        )

    def test_a_year_old_open_run_is_not_reclassified_by_age(self):
        self._run(-525_600)
        self.assertHealth(collector_row(), "not_checked", R.NOT_CHECKED)


class NewerOpenRunTests(_CollectorCase):
    def setUp(self):
        super().setUp()
        self._contents()

    def _failure_then_open(self):
        self._run(0, finished=1)
        self._run(10, finished=11, error=ERROR)
        self._run(20)

    def _success_then_open(self):
        self._run(0, finished=1)
        self._run(10)

    def _open_then_success(self):
        self._run(0)
        self._run(10, finished=11)

    def test_prior_failure_survives_a_newer_open_run(self):
        self._failure_then_open()
        row = collector_row()
        self.assertHealth(row, "failed", R.SOURCE_UNAVAILABLE, error=ERROR)
        self.assertAttempts(row, last_attempt=at(20), last_success=at(1))

    def test_prior_failure_behind_open_run_reports_both_attempts(self):
        self._failure_then_open()
        self.assertDiagnostics(
            collector_row(), observed=at(20), state="unfinished", outcome=at(10)
        )

    def test_prior_success_survives_a_newer_open_run(self):
        self._success_then_open()
        row = collector_row()
        self.assertHealth(row, "completed", "")
        self.assertAttempts(row, last_attempt=at(10), last_success=at(1))

    def test_prior_success_behind_open_run_reports_unfinished_diagnostics(self):
        self._success_then_open()
        self.assertDiagnostics(
            collector_row(), observed=at(10), state="unfinished", outcome=at(0)
        )

    def test_newer_success_supersedes_an_older_open_run(self):
        self._open_then_success()
        row = collector_row()
        self.assertHealth(row, "completed", "")
        self.assertAttempts(row, last_attempt=at(10), last_success=at(11))

    def test_newer_success_over_older_open_run_reports_completed_state(self):
        self._open_then_success()
        self.assertDiagnostics(
            collector_row(), observed=at(10), state="completed", outcome=at(10)
        )


class FinishedAndExplicitErrorTests(_CollectorCase):
    def setUp(self):
        super().setUp()
        self._contents()

    def test_finished_failure_is_failed(self):
        self._run(0, finished=1, error=ERROR)
        row = collector_row()
        self.assertHealth(row, "failed", R.SOURCE_UNAVAILABLE, error=ERROR)
        self.assertAttempts(row, last_attempt=at(0), last_success=None)

    def test_finished_success_is_completed(self):
        self._run(0, finished=1)
        row = collector_row()
        self.assertHealth(row, "completed", "")
        self.assertAttempts(row, last_attempt=at(0), last_success=at(1))

    def test_finished_outcomes_report_their_state(self):
        self._run(0, finished=1, error=ERROR)
        self._run(0, finished=1, slug=OTHER_SLUG)
        self.assertDiagnostics(
            collector_row(), observed=at(0), state="failed", outcome=at(0)
        )
        self.assertDiagnostics(
            collector_row(OTHER_SLUG), observed=at(0), state="completed", outcome=at(0)
        )

    def test_explicit_error_without_finish_time_is_a_failure(self):
        self._run(0, error=ERROR)
        row = collector_row()
        self.assertHealth(row, "failed", R.SOURCE_UNAVAILABLE, error=ERROR)
        self.assertAttempts(row, last_attempt=at(0), last_success=None)

    def test_explicit_error_without_finish_time_reports_failed_unfinished(self):
        self._run(0, error=ERROR)
        self.assertDiagnostics(
            collector_row(), observed=at(0), state="failed_unfinished", outcome=at(0)
        )

    def test_explicit_error_without_finish_time_supersedes_older_success(self):
        self._run(0, finished=1)
        self._run(10, error=ERROR)
        row = collector_row()
        self.assertHealth(row, "failed", R.SOURCE_UNAVAILABLE, error=ERROR)
        self.assertAttempts(row, last_attempt=at(10), last_success=at(1))

    def test_explicit_error_without_finish_time_survives_a_newer_open_run(self):
        self._run(0, error=ERROR)
        self._run(10)
        row = collector_row()
        self.assertHealth(row, "failed", R.SOURCE_UNAVAILABLE, error=ERROR)
        self.assertAttempts(row, last_attempt=at(10), last_success=None)


class AbandonedRunTests(_CollectorCase):
    NOTE = "abandoned: worker exited (reconciled)"

    def setUp(self):
        super().setUp()
        self._contents()

    def _abandoned(self, started):
        self._run(started, finished=started + 1, abandoned=started + 1, error=self.NOTE)

    def test_newer_abandoned_run_preserves_prior_success(self):
        self._run(0, finished=1)
        self._abandoned(10)
        row = collector_row()
        self.assertHealth(row, "completed", "")
        self.assertAttempts(row, last_attempt=at(0), last_success=at(1))

    def test_newer_abandoned_run_preserves_prior_failure(self):
        self._run(0, finished=1, error=ERROR)
        self._abandoned(10)
        row = collector_row()
        self.assertHealth(row, "failed", R.SOURCE_UNAVAILABLE, error=ERROR)
        self.assertAttempts(row, last_attempt=at(0), last_success=None)

    def test_newer_abandoned_run_is_observed_but_is_not_the_outcome(self):
        self._run(0, finished=1)
        self._abandoned(10)
        self.assertDiagnostics(
            collector_row(), observed=at(10), state="abandoned", outcome=at(0)
        )

    def test_newer_abandoned_run_over_an_open_run_is_not_checked(self):
        self._run(0)
        self._abandoned(10)
        row = collector_row()
        self.assertHealth(row, "not_checked", R.NOT_CHECKED)
        self.assertAttempts(row, last_attempt=at(0), last_success=None)
        self.assertDiagnostics(row, observed=at(10), state="abandoned", outcome=None)

    def test_abandoned_only_history_is_not_run(self):
        self._abandoned(0)
        row = collector_row()
        self.assertHealth(row, "not_run", R.COLLECTOR_NOT_RUN)
        self.assertAttempts(row, last_attempt=None, last_success=None)

    def test_abandoned_only_history_reports_abandoned_state(self):
        self._abandoned(0)
        self.assertDiagnostics(
            collector_row(), observed=at(0), state="abandoned", outcome=None
        )


class OrderingTests(_CollectorCase):
    def setUp(self):
        super().setUp()
        self._contents()

    def test_equal_start_times_let_the_higher_pk_failure_win(self):
        first = self._run(0, finished=1)
        second = self._run(0, finished=1, error=ERROR)
        self.assertGreater(second.pk, first.pk)
        self.assertHealth(
            collector_row(), "failed", R.SOURCE_UNAVAILABLE, error=ERROR
        )

    def test_equal_start_times_let_the_higher_pk_success_win(self):
        first = self._run(0, finished=1, error=ERROR)
        second = self._run(0, finished=1)
        self.assertGreater(second.pk, first.pk)
        self.assertHealth(collector_row(), "completed", "")

    def test_equal_start_times_report_the_higher_pk_as_latest_observed(self):
        self._run(0, finished=1)
        self._run(0, finished=1, abandoned=1)
        self.assertDiagnostics(
            collector_row(), observed=at(0), state="abandoned", outcome=at(0)
        )

    def test_last_attempt_follows_start_order_and_last_success_finish_order(self):
        self._run(0, finished=100)
        self._run(10, finished=20)
        row = collector_row()
        self.assertHealth(row, "completed", "")
        self.assertAttempts(row, last_attempt=at(10), last_success=at(100))

    def test_later_started_success_beats_a_failure_that_finished_after_it(self):
        self._run(0, finished=100, error=ERROR)
        self._run(10, finished=20)
        row = collector_row()
        self.assertHealth(row, "completed", "")
        self.assertAttempts(row, last_attempt=at(10), last_success=at(20))

    def test_outcome_start_time_follows_start_order_not_finish_order(self):
        self._run(0, finished=100, error=ERROR)
        self._run(10, finished=20)
        self.assertDiagnostics(
            collector_row(), observed=at(10), state="completed", outcome=at(10)
        )


class CollectorEndpointTests(_CollectorCase):
    TMDB_ID = 990290

    def setUp(self):
        super().setUp()
        self._contents()
        movie = Movie.objects.create(tmdb_id=self.TMDB_ID, title="C290", year=2020)
        WatchlistItem.objects.create(user_id=1, movie=movie, source="letterboxd")

    def _endpoint_rows(self):
        for url in (
            "/api/availability/report/",
            f"/api/availability/report/{self.TMDB_ID}/",
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            yield url, next(
                r for r in response.json()["collectors"] if r["source"] == SLUG
            )

    def _assert_serialized(self, row, *, times, state):
        """``times`` maps each timestamp field to its expected value."""
        self.assertEqual(
            [key for key in DIAGNOSTIC_KEYS if key not in row], [],
            "response is missing diagnostic fields",
        )
        self.assertEqual(row["last_observed_attempt_state"], state)
        for key, expected in times.items():
            actual = None if row[key] is None else parse_datetime(row[key])
            self.assertEqual(actual, expected, key)

    def test_global_and_title_reports_show_unfinished_only_as_not_checked(self):
        self._run(0)
        for url, row in self._endpoint_rows():
            with self.subTest(url=url):
                self.assertHealth(row, "not_checked", R.NOT_CHECKED)
                self._assert_serialized(
                    row,
                    state="unfinished",
                    times={
                        "last_attempt": at(0),
                        "last_success": None,
                        "last_observed_attempt": at(0),
                        "last_outcome_started_at": None,
                    },
                )

    def test_global_and_title_reports_keep_a_failure_behind_an_open_run(self):
        self._run(0, finished=1, error=ERROR)
        self._run(10)
        for url, row in self._endpoint_rows():
            with self.subTest(url=url):
                self.assertHealth(row, "failed", R.SOURCE_UNAVAILABLE, error=ERROR)
                self._assert_serialized(
                    row,
                    state="unfinished",
                    times={
                        "last_attempt": at(10),
                        "last_success": None,
                        "last_observed_attempt": at(10),
                        "last_outcome_started_at": at(0),
                    },
                )

    def test_global_and_title_reports_carry_diagnostics_for_a_success(self):
        self._run(0, finished=1)
        self._run(10)
        for url, row in self._endpoint_rows():
            with self.subTest(url=url):
                self.assertHealth(row, "completed", "")
                self._assert_serialized(
                    row,
                    state="unfinished",
                    times={
                        "last_attempt": at(10),
                        "last_success": at(1),
                        "last_observed_attempt": at(10),
                        "last_outcome_started_at": at(0),
                    },
                )


class PersistedProgressTests(_CollectorCase):
    def setUp(self):
        super().setUp()
        self._contents()
        self.movie = Movie.objects.create(tmdb_id=990291, title="Settled", year=2020)
        WatchlistItem.objects.create(user_id=1, movie=self.movie, source="letterboxd")
        self.batch = uuid.uuid4()
        # Every title-level source answered, so only collector rows can hold
        # this refresh back.
        for slug in ar._title_level_slugs():
            RefreshRequest.objects.create(
                movie=self.movie,
                source=slug,
                status=RefreshRequestStatus.DONE,
                outcome=RefreshRequestOutcome.NO_OFFER,
                batch=self.batch,
            )
        self.refresh = AvailabilityRefresh.objects.create(
            run_type=AvailabilityRefreshType.WATCHLIST,
            status=AvailabilityRefreshStatus.RUNNING,
            batch=self.batch,
            title_filter=[self.movie.pk],
        )

    def _assert_persisted_not_checked(self):
        row = self.refresh.sources.get(source=SLUG)
        self.assertEqual(
            (row.status, row.reason, row.error), ("not_checked", R.NOT_CHECKED, "")
        )
        self.assertIn(row.status, ar.TERMINAL_SOURCE_STATUSES)
        self.assertIsNotNone(row.finished_at)
        self.assertEqual(
            (row.total, row.completed, row.successful, row.failed, row.queued),
            (3, 0, 0, 0, 0),
        )
        self.assertFalse(
            self.refresh.sources.filter(
                status__in=ar.NON_TERMINAL_SOURCE_STATUSES
            ).exists()
        )

    def test_sync_persists_an_unfinished_collector_as_terminal_not_checked(self):
        self._run(0)
        ar.sync_run_progress(self.refresh, [self.movie.pk])
        self._assert_persisted_not_checked()

    def test_refresh_detail_poll_persists_and_serves_not_checked(self):
        self._run(0)
        response = self.client.get(f"/api/availability/refreshes/{self.refresh.pk}/")
        self.assertEqual(response.status_code, 200)
        served = next(r for r in response.json()["sources"] if r["source"] == SLUG)
        self.assertEqual(
            (served["status"], served["reason"]), ("not_checked", R.NOT_CHECKED)
        )
        self._assert_persisted_not_checked()

    def test_open_collector_run_does_not_block_an_unrelated_refresh(self):
        self._run(0)
        finalise_run(self.refresh)
        self.refresh.refresh_from_db()
        self.assertEqual(self.refresh.status, AvailabilityRefreshStatus.COMPLETED)
        self.assertIsNotNone(self.refresh.finished_at)

    def test_finished_collector_failure_still_makes_the_refresh_partial(self):
        self._run(0, finished=1, error=ERROR)
        finalise_run(self.refresh)
        self.refresh.refresh_from_db()
        self.assertEqual(self.refresh.status, AvailabilityRefreshStatus.PARTIAL)
        row = self.refresh.sources.get(source=SLUG)
        self.assertEqual((row.status, row.error), ("failed", ERROR))

    def test_failure_behind_an_open_run_still_makes_the_refresh_partial(self):
        self._run(0, finished=1, error=ERROR)
        self._run(10)
        finalise_run(self.refresh)
        self.refresh.refresh_from_db()
        self.assertEqual(self.refresh.status, AvailabilityRefreshStatus.PARTIAL)
        row = self.refresh.sources.get(source=SLUG)
        self.assertEqual((row.status, row.error), ("failed", ERROR))


class _ObservingSource(StubSource):
    """A synthetic collector that reads the report while its run is open."""

    def __init__(self, *, on_fetch=None, **kwargs):
        super().__init__(slug=SLUG, **kwargs)
        self.on_fetch = on_fetch

    def fetch(self, content=None, **kwargs):
        if self.on_fetch is not None:
            self.on_fetch()
        return super().fetch(content, **kwargs)


class RealCollectorPathTests(_CollectorCase):
    """The audit rows here are written by ``process_catalogue_refresh`` itself."""

    def setUp(self):
        super().setUp()
        self._contents()

    def _execute(self, source):
        registry = SourceRegistry()
        registry.register(SLUG, lambda: source)
        with patch("tracker.services.bulk_refresh.source_registry", registry):
            return process_catalogue_refresh(source_slug=SLUG)

    def _observe_mid_fetch(self):
        observed = []
        summary = self._execute(
            _ObservingSource(on_fetch=lambda: observed.append(collector_row()))
        )
        self.assertEqual((summary["errors"], len(observed)), (0, 1))
        return observed[0]

    def test_report_read_during_a_first_run_is_not_checked(self):
        self.assertHealth(self._observe_mid_fetch(), "not_checked", R.NOT_CHECKED)

    def test_report_read_during_a_retry_keeps_the_previous_failure(self):
        self._execute(_ObservingSource(error=RuntimeError("synthetic outage")))
        self.assertHealth(
            self._observe_mid_fetch(),
            "failed",
            R.SOURCE_UNAVAILABLE,
            error="RuntimeError: synthetic outage",
        )

    def test_a_real_fetch_failure_still_reports_failed(self):
        summary = self._execute(
            _ObservingSource(error=RuntimeError("synthetic outage"))
        )
        self.assertEqual(summary["errors"], 1)
        self.assertHealth(
            collector_row(),
            "failed",
            R.SOURCE_UNAVAILABLE,
            error="RuntimeError: synthetic outage",
        )


class ProviderCardUnchangedTests(_CollectorCase):
    """The provider card has its own reducer, which this change leaves alone."""

    def _card(self):
        provider = self._provider()
        card = provider_status.provider_card_status([provider])[provider.pk]
        return card["refreshing"], card["last_run_error"], card["last_run"]

    def test_card_during_an_open_run_after_a_failure(self):
        self._run(0, finished=1)
        self._run(10, finished=11, error=ERROR)
        self._run(20)
        self.assertEqual(self._card(), (True, ERROR, at(1)))

    def test_card_keeps_its_error_without_finish_time_discrepancy(self):
        """Known difference: the report calls this failed, while the card reads
        it as still running and shows no error."""
        self._run(0, finished=1)
        self._run(10, error=ERROR)
        self.assertEqual(self._card(), (True, "", at(1)))
        self.assertEqual(collector_row()["status"], "failed")


class CollectorQueryBoundTests(_CollectorCase):
    def _measure(self):
        with CaptureQueriesContext(connection) as queries:
            rows = ar.catalogue_progress()
        return len(queries), len(rows)

    def test_query_count_does_not_grow_with_history_or_contents(self):
        self._contents(1)
        self._run(0, finished=1)
        self._run(1)
        small, collectors = self._measure()

        self._contents(150, start=1)
        for minute in range(2, 122, 2):
            self._run(minute, finished=minute + 1)
            self._run(minute + 1)
        large, _ = self._measure()

        self.assertEqual(large, small)
        self.assertLessEqual(large, 8 * collectors)
