"""`GET /api/homepage/` against reconciled offers and reviewed entitlements.

Offline: outbound HTTP and sockets are replaced by mocks that must stay unused.
The read must not enqueue a refresh or change subscriptions.

The load probe is skipped unless requested:

    HOMEPAGE_PROFILE=1 python manage.py test \
        tracker.tests.test_homepage_feed.HomepageProfile

`HOMEPAGE_PROFILE_SIZES` (default "200,400,1000") and
`HOMEPAGE_PROFILE_REPEATS` (default 5) bound it.
"""
import os
import statistics
import sys
import time
import unittest
from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase

from availability.domain.enums import ContentType, OfferType
from availability.tests.freshness_helpers import declare_freshness
from availability.tests.reconciliation_fixtures import ReconciliationFixtureMixin
from tracker.models import (
    CatalogueRefreshRequest,
    Movie,
    Preference,
    RefreshRequest,
    Subscription,
)
from tracker.tests.reviewed_entitlement import record_reviewed_offer


class _Fixture(ReconciliationFixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        declare_freshness(self, "recon-source-a", "recon-source-b")
        # A migration may seed the viewer's row.
        Preference.objects.filter(user_id=1).delete()
        self.preference = Preference.objects.create(
            user_id=1, audio_languages=["EN"], subtitle_languages=["EN"],
            current_country="US", candidate_countries=["US", "NL"], vpn_enabled=False,
        )
        Subscription.objects.create(user_id=1, provider=self.netflix, name="Netflix")

    def title(self, tmdb_id, *, content_type="movie", runtime=None, **offer):
        """One tracked title; with offer keywords, also its single offer."""
        movie = Movie.objects.create(
            tmdb_id=tmdb_id, content_type=content_type, title=f"{content_type} {tmdb_id}",
            year=2000, runtime_minutes=runtime,
        )
        if offer:
            self.add_offer(movie, **offer)
        return movie

    def add_offer(self, movie, *, reviewed=True, viewer=1, language="EN", age=timedelta(hours=1),
                  offer_type=OfferType.SUBSCRIPTION, country=None, until=None):
        row = self.offer(
            tmdb_id=movie.tmdb_id,
            content_type=ContentType.SERIES if movie.content_type == "series" else ContentType.MOVIE,
            provider_content_id=f"{movie.content_type}-{movie.tmdb_id}",
            offer_type=offer_type, country=country, available_until=until,
            audio_languages=[language], subtitle_languages=[language],
            last_seen=self.now - age,
        )
        if reviewed:
            # A plan held in the US, with reviewed portability to the offer country.
            record_reviewed_offer(row, viewer=viewer, billing_country="US")


class HomepageFeedTests(_Fixture):
    def setUp(self):
        super().setUp()
        self.transports = []
        for target in (
            "requests.sessions.Session.request",
            "urllib.request.urlopen",
            "socket.socket.connect",
            "tracker.services.enrichment.enrich_movie_from_tmdb",
        ):
            patcher = patch(target, side_effect=AssertionError(f"offline test called {target}"))
            self.transports.append(patcher.start())
            self.addCleanup(patcher.stop)

    def feed(self, query=""):
        subscriptions = list(Subscription.objects.order_by("id").values())
        queued = (RefreshRequest.objects.count(), CatalogueRefreshRequest.objects.count())

        response = self.client.get(f"/api/homepage/{query}")

        self.assertEqual(response.status_code, 200)
        for transport in self.transports:
            transport.assert_not_called()
        self.assertEqual(list(Subscription.objects.order_by("id").values()), subscriptions)
        self.assertEqual(
            (RefreshRequest.objects.count(), CatalogueRefreshRequest.objects.count()), queued,
        )
        return response.json()

    def ids(self, query=""):
        return [item["tmdb_id"] for item in self.feed(query)["results"]]

    def test_local_subscription_is_watchable_here(self):
        self.title(1, reviewed=True)

        [item] = self.feed()["results"]

        self.assertEqual((item["tmdb_id"], item["content_type"]), (1, "movie"))
        self.assertEqual(item["watchability"]["status"], "watchable_here")

    def test_vpn_offer_needs_the_vpn_setting(self):
        self.title(2, country=self.nl)

        self.assertEqual(self.ids(), [])

        self.preference.vpn_enabled = True
        self.preference.save()
        [item] = self.feed()["results"]
        self.assertEqual((item["tmdb_id"], item["watchability"]["status"]), (2, "watchable_vpn"))

    def test_rental_stale_expired_unknown_and_other_language_are_excluded(self):
        self.title(3, offer_type=OfferType.RENT)
        self.title(4, age=timedelta(days=3))
        self.title(5, until=self.now - timedelta(hours=2))
        self.title(6, reviewed=False)
        self.title(7, language="JA")
        self.title(8, reviewed=True)  # control

        self.assertEqual(self.ids(), [8])

    def test_public_free_offer_needs_no_subscription(self):
        Subscription.objects.all().delete()
        self.title(9, offer_type=OfferType.FREE)
        self.title(10, viewer=None)  # subscription offer, nothing held

        self.assertEqual(self.ids(), [9])

    def test_country_scope(self):
        self.title(11, country=self.nl)

        self.assertEqual(self.ids("?current_country=US"), [])
        [item] = self.feed("?current_country=NL")["results"]
        self.assertEqual((item["tmdb_id"], item["watchability"]["status"]), (11, "watchable_here"))

    def test_movie_and_series_sharing_an_id_stay_separate(self):
        self.title(12)  # movie without offers
        self.title(12, content_type="series", reviewed=True)

        self.assertEqual(self.feed("?content_type=movie")["results"], [])
        [item] = self.feed("?content_type=series")["results"]
        self.assertEqual((item["tmdb_id"], item["content_type"]), (12, "series"))
        self.assertEqual(self.feed()["count"], 1)

    def test_pagination_counts_qualifying_titles_only(self):
        for tmdb_id in (21, 22, 23):
            self.title(tmdb_id, reviewed=True)
        self.title(24)  # no offers

        first = self.feed("?page_size=2")
        second = self.feed("?page_size=2&page=2")

        # Newest first.
        self.assertEqual([i["tmdb_id"] for i in first["results"]], [23, 22])
        self.assertEqual([i["tmdb_id"] for i in second["results"]], [21])
        self.assertEqual(
            (first["count"], first["total_pages"], first["has_next"], second["has_next"]),
            (3, 2, True, False),
        )
        self.assertEqual(self.feed("?page_size=500")["page_size"], 100)

    def test_duration_filter(self):
        self.title(31, runtime=25, reviewed=True)
        self.title(32, runtime=90, reviewed=True)

        self.assertEqual(self.ids("?duration_min=61&duration_max=120"), [32])

    def test_empty_catalogue(self):
        payload = self.feed()

        self.assertEqual((payload["results"], payload["count"], payload["total_pages"]), ([], 0, 1))


@unittest.skipUnless(os.environ.get("HOMEPAGE_PROFILE"), "set HOMEPAGE_PROFILE=1 to profile")
class HomepageProfile(_Fixture):
    """Prints one line per size and request. It measures; it sets no budget."""

    def build(self, size):
        kinds = (
            {"reviewed": True},
            {"country": self.nl},
            {"offer_type": OfferType.RENT},
            {"age": timedelta(days=3)},
            {"reviewed": False},
        )
        for index in range(size):
            # Each offer kind appears for both content types.
            content_type = "series" if (index // len(kinds)) % 2 else "movie"
            self.title(10_000 + index, content_type=content_type, **kinds[index % len(kinds)])

    def setUp(self):
        super().setUp()
        self.transports = []
        for target in (
            "requests.sessions.Session.request",
            "urllib.request.urlopen",
            "socket.socket.connect",
            "tracker.services.enrichment.enrich_movie_from_tmdb",
        ):
            patcher = patch(target, side_effect=AssertionError(f"offline profile called {target}"))
            self.transports.append(patcher.start())
            self.addCleanup(patcher.stop)

    def measure(self, url):
        count = [0]

        def counting(execute, *args):
            count[0] += 1
            return execute(*args)

        with connection.execute_wrapper(counting):
            started = time.perf_counter()
            response = self.client.get(url)
            latency = (time.perf_counter() - started) * 1000
        self.assertEqual(response.status_code, 200)
        return response.json(), count[0], latency

    def profile(self, size):
        sizes = os.environ.get("HOMEPAGE_PROFILE_SIZES", "200,400,1000").split(",")
        if str(size) not in [value.strip() for value in sizes]:
            self.skipTest(f"size {size} not requested")
        repeats = max(1, int(os.environ.get("HOMEPAGE_PROFILE_REPEATS", "5")))
        self.preference.vpn_enabled = True
        self.preference.save()
        self.build(size)
        subscriptions = list(Subscription.objects.order_by("id").values())
        queued = (RefreshRequest.objects.count(), CatalogueRefreshRequest.objects.count())
        lanes = {"movie": [], "series": []}
        paired = []
        # Sequential paired requests with the actual frontend limits. Report total
        # work and paired latency, not a claim about simultaneous HTTP wall time.
        for _ in range(repeats):
            pair_queries, pair_ms = 0, 0.0
            for content_type, limit in (("movie", 24), ("series", 48)):
                payload, queries, latency = self.measure(
                    f"/api/homepage/?content_type={content_type}&page_size={limit}&current_country=US",
                )
                self.assertLessEqual(len(payload["results"]), limit)
                lanes[content_type].append((payload["count"], len(payload["results"]), queries, latency))
                pair_queries += queries
                pair_ms += latency
            paired.append((pair_queries, pair_ms))
        for content_type, samples in lanes.items():
            first = samples[0]
            self.assertTrue(all(x[:2] == first[:2] for x in samples))
            print(
                f"titles={size} lane={content_type} candidates={Movie.objects.filter(content_type=content_type).count()} "
                f"qualifying={first[0]} returned={first[1]} queries={max(x[2] for x in samples)} "
                f"median_ms={statistics.median(x[3] for x in samples):.1f} repeats={repeats}",
                file=sys.stderr,
            )
        print(f"titles={size} combined_queries={max(x[0] for x in paired)} "
              f"combined_median_ms={statistics.median(x[1] for x in paired):.1f} {self.peak_rss()}", file=sys.stderr)
        for transport in self.transports:
            transport.assert_not_called()
        self.assertEqual(list(Subscription.objects.order_by("id").values()), subscriptions)
        self.assertEqual((RefreshRequest.objects.count(), CatalogueRefreshRequest.objects.count()), queued)

    @staticmethod
    def peak_rss():
        """High-water mark of the whole test process, fixture building included."""
        try:
            import resource
        except ImportError:
            return "peak_rss=unavailable"
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # Bytes on macOS, KiB elsewhere.
        return f"process_peak_rss_mib={peak / (1024 * 1024 if sys.platform == 'darwin' else 1024):.0f}"

    def test_200_titles(self):
        self.profile(200)

    def test_400_titles(self):
        self.profile(400)

    def test_1000_titles(self):
        self.profile(1000)
