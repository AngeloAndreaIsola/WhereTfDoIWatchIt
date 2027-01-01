import datetime as dt
from io import StringIO
from threading import Event, Thread
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.db import connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from config.settings import _daily_refresh_titles
from tracker.models import Movie, RefreshPriority, RefreshRequest, RefreshRun, WatchlistItem
from tracker.services import bulk_refresh as bulk
from tracker.services.rate_limit import RateLimiter

WORKER = "tracker.management.commands.refresh_worker"
SA = "streaming_availability"
NOW = dt.datetime(2027, 1, 4, 4, tzinfo=dt.timezone.utc)


def tick(lane="title"):
    call_command("refresh_worker", "--once", "--lane", lane, stdout=StringIO())


class DailyWatchlistTests(TransactionTestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=101, title="Test movie")
        WatchlistItem.objects.create(user_id=2, movie=self.movie)
        self.clock = self.start_patch(patch.object(timezone, "now", return_value=NOW))
        self.check = self.start_patch(patch(WORKER + ".check_all_watchlists"))
        self.provider = self.start_patch(patch.object(bulk, "AvailabilityRefreshService"))
        self.start_patch(patch.object(bulk, "resolve_source_country", return_value="NL"))
        self.start_patch(patch.object(bulk, "stale_refresh_scopes", return_value=["watchmode", SA]))

    def start_patch(self, mocker):
        self.addCleanup(mocker.stop)
        return mocker.start()

    def test_default_off_has_no_extra_queries(self):
        self.assertEqual(settings.WATCHLIST_DAILY_REFRESH_TITLES, 0)
        with patch(WORKER + ".claim_active_run", return_value=None), patch(
            WORKER + ".process_refresh_queue", return_value=None
        ), patch(WORKER + ".delete_expired_source_data"), self.assertNumQueries(0):
            tick()

    def test_setting_bounds(self):
        self.assertEqual(_daily_refresh_titles("90"), 90)
        for value in ("", "91", "-1", "1.5", "bad"):
            with self.assertLogs("config.settings", level="WARNING") as logs:
                self.assertEqual(_daily_refresh_titles(value), 0)
            self.assertEqual(len(logs.records), 1)

    @override_settings(WATCHLIST_DAILY_REFRESH_TITLES=1)
    def test_request_arriving_after_idle_poll_defers_sweep(self):
        def enqueue(**kwargs):
            RefreshRequest.objects.create(
                movie=self.movie, source="watchmode", country="NL", priority=RefreshPriority.EXPLICIT,
            )

        with patch(WORKER + ".process_refresh_queue", side_effect=enqueue):
            tick()
        self.provider.assert_not_called()
        self.assertFalse(RefreshRun.objects.exists())

    @override_settings(WATCHLIST_DAILY_REFRESH_TITLES=3, TIME_ZONE="Europe/Paris")
    def test_empty_round_local_four_restart_and_missed_days(self):
        self.clock.return_value = NOW.replace(hour=2, minute=59)
        tick()
        self.clock.return_value = NOW.replace(hour=3)
        busy = {"requests_drained": 0, "rate_limited": False, "errors": 0}
        with patch(WORKER + ".process_refresh_queue", return_value=busy):
            tick()
        self.provider.assert_not_called()
        tick()
        tick()
        self.provider.assert_called_once_with()
        self.provider.return_value.refresh_content.assert_called_once()
        self.check.assert_called_once_with()
        self.clock.return_value = NOW + dt.timedelta(days=3, hours=9)
        tick()
        self.assertEqual(self.check.call_count, 2)

    @override_settings(WATCHLIST_DAILY_REFRESH_TITLES=2)
    def test_shared_budget_across_watchlists(self):
        for user in (3, 4):
            movie = Movie.objects.create(tmdb_id=user, title="Another movie")
            WatchlistItem.objects.create(user_id=user, movie=movie)
        tick()
        self.assertEqual(self.provider.return_value.refresh_content.call_count, 2)

    @override_settings(WATCHLIST_DAILY_REFRESH_TITLES=1)
    def test_daily_and_monthly_limits_consume_day(self):
        for day, cap in enumerate(("daily_limit", "monthly_limit")):
            self.clock.return_value = NOW + dt.timedelta(days=day)
            with patch.object(bulk, "rate_limiter_for", return_value=RateLimiter(SA, **{cap: 0})):
                tick()
            tick()
        self.provider.return_value.refresh_content.assert_not_called()
        self.assertTrue(RefreshRun.objects.filter(rate_limited=True).exists())

    @override_settings(WATCHLIST_DAILY_REFRESH_TITLES=1)
    def test_gate(self):
        with patch("tracker.services.refresh_requests._metered_source_is_unnecessary", return_value=True):
            tick()
        self.provider.return_value.refresh_content.assert_not_called()
        self.check.assert_called_once()

    @override_settings(WATCHLIST_DAILY_REFRESH_TITLES=1)
    def test_catalogue_only(self):
        with patch(WORKER + ".process_pending_catalogue_refresh", return_value=None), patch(
            WORKER + ".process_due_discovery_schedules", return_value=None
        ):
            tick("catalogue")
        self.provider.assert_not_called()
        self.assertFalse(RefreshRun.objects.exists())

    @override_settings(WATCHLIST_DAILY_REFRESH_TITLES=1)
    def test_failure_logged_once_and_worker_continues(self):
        with patch.object(bulk, "_candidate_movies", side_effect=RuntimeError) as fail, self.assertLogs(level="ERROR"):
            tick()
            tick()
            fail.assert_called_once()
        self.clock.return_value = NOW + dt.timedelta(days=1)
        tick()
        self.provider.return_value.refresh_content.assert_called_once()

    @override_settings(WATCHLIST_DAILY_REFRESH_TITLES=1)
    def test_concurrent_workers(self):
        started, release = Event(), Event()

        def block(*args, **kwargs):
            started.set()
            if not release.wait(10):
                raise TimeoutError

        def worker():
            try:
                tick()
            finally:
                connections.close_all()

        self.provider.return_value.refresh_content.side_effect = block
        thread = Thread(target=worker)
        thread.start()
        try:
            self.assertTrue(started.wait(10))
            tick()
        finally:
            release.set()
            thread.join(10)
        self.assertFalse(thread.is_alive())
        self.provider.return_value.refresh_content.assert_called_once()
