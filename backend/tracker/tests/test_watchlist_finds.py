from datetime import timedelta
from io import StringIO
from threading import Barrier, Thread
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from availability.domain.enums import OfferType, SyncMode, SyncStatus
from availability.models import Source, SyncRun
from availability.tests.reconciliation_fixtures import ReconciliationFixtureMixin
from tracker.models import (
    Movie, Preference, Subscription, TitleAvailabilityCheck, WatchlistFind, WatchlistItem,
)
from tracker.services.filtering import apply_composable_filters
from tracker.services.identity_revisions import current_revision
from tracker.services.membership import get_or_create_watchlist_membership
from tracker.services.watchlist_finds import check_all_watchlists, check_watchlist
from tracker.tests.reviewed_entitlement import record_reviewed_offer


class FindStorageTests(TestCase):
    def test_unique_per_viewer_and_title(self):
        fields = dict(content_type="movie", tmdb_id=1, first_checked_at=timezone.now())
        WatchlistFind.objects.create(user_id=1, **fields)
        WatchlistFind.objects.create(user_id=2, **fields)
        with self.assertRaises(IntegrityError), transaction.atomic():
            WatchlistFind.objects.create(user_id=1, **fields)


class FindFixtures(ReconciliationFixtureMixin):
    def setUp(self):
        super().setUp()
        self.source_a.configuration = {"expected_refresh_interval_seconds": 86400}
        self.source_a.save()
        Preference.objects.update_or_create(user_id=1, defaults={
            "current_country": "NL", "candidate_countries": ["US", "NL"], "vpn_enabled": False,
            "audio_languages": ["EN"], "subtitle_languages": ["EN"],
        })
        Subscription.objects.create(user_id=1, provider=self.netflix)

    def add(self, number, *, days=20, source="manual", **kwargs):
        movie = Movie.objects.create(tmdb_id=number, title="Film", poster_path="/film.jpg", **kwargs)
        item = WatchlistItem.objects.create(movie=movie, source=source)
        WatchlistItem.objects.filter(pk=item.pk).update(added_at=self.now - timedelta(days=days))
        return movie

    def available(self, number, *, country=None, viewer=1, **kwargs):
        row = self.offer(tmdb_id=number, country=country or self.nl, provider_content_id=str(number),
                         audio_languages=["EN"], subtitle_languages=["EN"], **kwargs)
        record_reviewed_offer(row, viewer=viewer, billing_country="NL")
        return row


class WatchlistFindTests(FindFixtures, TestCase):
    def test_first_check_is_silent(self):
        self.add(1)
        self.available(1)
        self.assertEqual(check_watchlist(1, now=self.now), 0)
        row = WatchlistFind.objects.get()
        self.assertEqual(row.first_checked_at, self.now)
        self.assertEqual(row.found_at, self.now)
        self.assertFalse(row.notify)

    def test_a_later_find_gives_one_message(self):
        self.add(1, english_title="English", titles_fetched_at=self.now)
        self.assertEqual(check_watchlist(1), 0)
        self.available(1)
        self.assertEqual(check_watchlist(1), 1)
        row = WatchlistFind.objects.get(notify=True)
        self.assertEqual((row.title, row.poster_path), ("English", "/film.jpg"))
        self.assertEqual((row.provider_slug, row.provider_name), (self.netflix.slug, self.netflix.name))
        self.assertEqual(row.country, "NL")
        self.assertFalse(row.needs_vpn)
        self.assertTrue(row.access_type)

    def test_repeated_checks_change_nothing(self):
        self.add(1)
        check_watchlist(1)
        offer = self.available(1)
        self.assertEqual(check_watchlist(1), 1)
        original = WatchlistFind.objects.values().get()
        offer.delete()
        self.assertEqual(check_watchlist(1), 0)
        self.available(1, offer_type=OfferType.FREE)
        self.assertEqual(check_watchlist(1), 0)
        self.assertEqual(WatchlistFind.objects.values().get(), original)

    def test_quiet_period_for_manual_and_imported_titles(self):
        for number, (source, age) in enumerate([
            ("manual", 0), ("manual", 1), ("letterboxd_resolved", 13),
            ("personal_import", 14), ("future", 2),
        ], 1):
            self.add(number, days=age, source=source)
        check_watchlist(1, now=self.now)
        for number in range(1, 6):
            self.available(number)
        self.assertEqual(check_watchlist(1, now=self.now), 2)
        self.assertEqual(check_watchlist(1, now=self.now + timedelta(days=30)), 0)
        self.assertEqual(WatchlistFind.objects.filter(found_at__isnull=False).count(), 5)
        self.assertCountEqual(WatchlistFind.objects.filter(notify=True).values_list("tmdb_id", flat=True), [2, 4])

    def test_adding_an_imported_title_by_hand_keeps_the_import_rule(self):
        movie = self.add(1, source="letterboxd", days=10)
        item, created = get_or_create_watchlist_membership(movie, source="manual", user_id=1)
        self.assertEqual((item.source, created), ("letterboxd", False))
        check_watchlist(1)
        self.available(1)
        self.assertEqual(check_watchlist(1), 0)
        self.assertIsNotNone(WatchlistFind.objects.get().found_at)

    def test_removed_and_added_again_gives_no_second_message(self):
        movie = self.add(1)
        check_watchlist(1)
        self.available(1)
        self.assertEqual(check_watchlist(1), 1)
        WatchlistItem.objects.all().delete()
        check_watchlist(1)
        WatchlistItem.objects.create(movie=movie, source="manual")
        self.assertEqual(check_watchlist(1, now=self.now + timedelta(days=3)), 0)
        self.assertTrue(WatchlistFind.objects.get().notify)


WORKER = "tracker.management.commands.refresh_worker"


class WorkerFindTests(TestCase):
    def setUp(self):
        super().setUp()
        self.claim = self.enterContext(patch(f"{WORKER}.claim_active_run", return_value=None))
        self.enterContext(patch(f"{WORKER}.reconcile_stale_runs", return_value=[]))
        self.lifecycle = self.enterContext(patch(f"{WORKER}.AvailabilityRefreshLifecycle"))
        self.summary = {"requests_drained": 0, "errors": 0, "rate_limited": False}
        self.enterContext(patch(f"{WORKER}.process_refresh_queue", return_value=self.summary))
        self.catalogue = self.enterContext(patch(f"{WORKER}.process_pending_catalogue_refresh", return_value=[]))
        self.enterContext(patch(f"{WORKER}.process_due_discovery_schedules", return_value={"status": "DISABLED"}))
        self.check = self.enterContext(patch(f"{WORKER}.check_all_watchlists"))

    def tick(self, lane="both"):
        call_command("refresh_worker", "--once", "--lane", lane, stdout=StringIO())

    def test_idle_round_does_not_check(self):
        # The hourly source clean-up has its own test and its own queries.
        with patch(WORKER + ".delete_expired_source_data"), self.assertNumQueries(0):
            self.tick()
            self.summary["rate_limited"] = True
            self.catalogue.return_value = [("source", status) for status in ("lost", "refunded", "unknown")]
            self.tick()
        self.check.assert_not_called()

    def test_catalogue_and_combined_rounds_check_once(self):
        for outcome in ("done", "failed", "unsafe", "exhausted"):
            self.catalogue.return_value = [("source", outcome)]
            self.tick("catalogue")
            self.check.assert_called_once_with()
            self.check.reset_mock()
        self.summary["requests_drained"] = 2
        self.tick()
        self.check.assert_called_once_with()

    def test_failed_check_does_not_stop_the_worker(self):
        run = self.claim.return_value = object()
        self.summary["requests_drained"] = 1
        self.check.side_effect = RuntimeError("failed check")
        with self.assertLogs(WORKER, level="ERROR"):
            self.tick("title")
        self.check.assert_called_once_with()
        self.lifecycle.finalise.assert_called_once_with(run)
        self.lifecycle.fail.assert_not_called()


class WatchlistVerdictTests(FindFixtures, TestCase):
    def test_vpn_find_names_the_country(self):
        self.add(1)
        self.available(1, country=self.us)
        check_watchlist(1)
        self.assertIsNone(WatchlistFind.objects.get().found_at)
        Preference.objects.filter(user_id=1).update(vpn_enabled=True)
        self.assertEqual(check_watchlist(1), 1)
        self.assertEqual(WatchlistFind.objects.get(needs_vpn=True).country, "US")

    def test_old_reported_rent_and_unowned_offers_give_nothing(self):
        movies = [self.add(i) for i in range(1, 5)]
        check_watchlist(1)
        self.available(1, last_seen=self.now - timedelta(days=9))
        source, _ = Source.objects.get_or_create(slug="justwatch", defaults={"name": "JustWatch"})
        run = SyncRun.objects.create(
            provider=self.netflix, source=source, country=self.nl, mode=SyncMode.TARGETED,
            status=SyncStatus.SUCCEEDED, completed_at=self.now,
        )
        self.available(2, source=source, sync_run=run, last_seen=self.now)
        TitleAvailabilityCheck.objects.create(
            movie=movies[1], identity_revision=current_revision(movies[1]), tmdb_id=2,
            content_type="movie", country="NL", source=source.slug, last_attempted_at=self.now,
            last_succeeded_at=self.now, successful_run_ids=[run.pk],
        )
        self.available(3, offer_type=OfferType.RENT)
        self.available(4, provider=self.prime, viewer=None)
        self.assertEqual(check_watchlist(1), 0)
        self.assertEqual(WatchlistFind.objects.filter(found_at=None).count(), 4)

    def test_film_and_series_with_one_number_stay_apart(self):
        self.add(1)
        self.add(1, content_type="series")
        check_watchlist(1)
        self.available(1)
        self.assertEqual(check_watchlist(1), 1)
        self.assertTrue(WatchlistFind.objects.get(content_type="movie").notify)
        self.assertIsNone(WatchlistFind.objects.get(content_type="series").found_at)

    def test_quarantined_title_gives_nothing(self):
        self.add(1, is_quarantined=True)
        self.available(1)
        check_watchlist(1)
        self.assertFalse(WatchlistFind.objects.exists())

    def test_query_count_does_not_grow_with_titles(self):
        def count(size):
            for i in range(size):
                self.add(i + size)
            check_watchlist(1)
            for i in range(size):
                self.available(i + size)
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(check_watchlist(1), size)
            for query in queries:
                if "FOR UPDATE" in query["sql"]:
                    self.assertIn("tracker_watchlistfind", query["sql"])
            return len(queries)

        self.assertEqual(count(1), count(20))

    def test_check_all_distinct_viewers(self):
        self.add(1)
        WatchlistItem.objects.create(user_id=2, movie=self.add(2), source="future")
        with patch("tracker.services.watchlist_finds.check_watchlist", return_value=0) as check:
            check_all_watchlists()
        self.assertCountEqual([c.args[0] for c in check.call_args_list], [1, 2])


class ConcurrentFindTests(FindFixtures, TransactionTestCase):
    def test_two_checks_at_once_give_one_message(self):
        self.add(1)
        check_watchlist(1)
        self.available(1)
        ready = Barrier(2, timeout=10)
        results, errors, sessions = [], [], []

        def evaluate(*args, **kwargs):
            result = apply_composable_filters(*args, **kwargs)
            ready.wait()
            return result

        def run():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '10s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    sessions.append(cursor.fetchone()[0])
                results.append(check_watchlist(1))
            except Exception as exc:
                errors.append(exc)
            finally:
                connections.close_all()

        with patch("tracker.services.watchlist_finds.apply_composable_filters", side_effect=evaluate):
            threads = [Thread(target=run, daemon=True) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=25)
                self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(set(sessions)), 2)
        self.assertCountEqual(results, [0, 1])
        self.assertTrue(WatchlistFind.objects.get().notify)
