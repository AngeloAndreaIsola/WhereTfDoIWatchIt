"""Matched official-service titles without a ``Movie`` record (issue #161)."""
from __future__ import annotations

from contextlib import ExitStack
from datetime import date, timedelta
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils.dateparse import parse_datetime

from availability.domain.enums import ContentType, MatchMethod, OfferType
from availability.models import ContentMapping, Offer, ProviderContent, Source
from tracker.models import Movie, Provider, RefreshRequest

from .test_c161_catalogue_coverage import CatalogueCoverageTestCase


class MatchedTitleTestCase(CatalogueCoverageTestCase):
    URL = "/api/catalog/unified/"

    def results(self, **params):
        response = self.client.get(self.URL, {"page_size": 100, **params})
        self.assertEqual(response.status_code, 200)
        return response.json()["results"]

    def matched(self, **params):
        return [item for item in self.results(**params) if item["source"] == "matched"]

    def titles(self, **params):
        return [item["title"] for item in self.matched(**params)]

    def title(self, name, tmdb_id, *, year=None, last_seen=None, poster="", **kwargs):
        entry = self.entry(name, **kwargs)
        ProviderContent.objects.filter(pk=entry.pk).update(
            release_date=date(year, 1, 1) if year else None,
            last_seen=last_seen or self.now, metadata={"poster": poster} if poster else {},
        )
        self.mapping(entry, tmdb_id)
        return entry

    def not_listed(self, provider=None):
        return self.coverage(provider=provider)["service_wide"]["entries_not_listed"]


class MatchedTitleListingTests(MatchedTitleTestCase):
    def test_title_without_movie_is_listed_with_last_seen(self):
        seen = self.now - timedelta(days=9)
        self.title("Stored", 10, year=2020, last_seen=seen, poster="/stored.jpg")
        [item] = self.matched()
        self.assertEqual(parse_datetime(item.pop("last_seen")), seen)
        self.assertEqual(item, {
            "id": "matched_movie_10", "tmdb_id": 10, "source": "matched",
            "source_indicator": "Official", "title": "Stored", "year": 2020,
            "poster_path": "/stored.jpg", "content_type": "movie",
            "provider": {"slug": "recon-netflix", "name": "Netflix", "category": "official"},
            "watchability": None, "unofficial_details": None, "watch_url": None,
            "is_watched": None,
        })

    def test_opening_a_matched_title_shows_its_stored_details(self):
        entry = self.title("Stored", 10, year=2020)
        self.title("Stored show", 10, content_type=ContentType.SERIES)
        ProviderContent.objects.filter(pk=entry.pk).update(
            metadata={"poster": "/stored.jpg", "description": "A story."})
        movies = Movie.objects.count()
        response = self.client.get("/api/prime/movie/10/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["movie"], {
            "id": None, "tmdb_id": 10, "content_type": "movie", "title": "Stored",
            "year": 2020, "poster_path": "/stored.jpg", "overview": "A story.",
        })
        self.assertEqual(response.json()["availability"]["reason"], "not_checked")
        self.assertEqual(self.client.get("/api/prime/series/10/").json()["series"]["title"], "Stored show")
        self.assertEqual(self.client.get("/api/prime/movie/11/").status_code, 404)
        self.assertEqual(Movie.objects.count(), movies)

        Movie.objects.create(tmdb_id=10, title="Hidden", content_type="movie", is_quarantined=True)
        self.assertEqual(self.client.get("/api/prime/movie/10/").status_code, 404)

    def test_opening_a_matched_title_shows_its_stored_offers(self):
        self.title("Stored", 10)
        self.offer(tmdb_id=10)
        with patch("tracker.views.request_title_refresh") as refresh:
            fresh = self.client.get("/api/prime/movie/10/", {"current_country": "US"}).json()
            Offer.objects.update(last_seen=self.now - timedelta(days=40))
            old = self.client.get("/api/prime/movie/10/", {"current_country": "US"}).json()
        refresh.assert_not_called()
        self.assertFalse(RefreshRequest.objects.exists())
        self.assertFalse(Movie.objects.exists())
        self.assertEqual((len(fresh["offers"]), fresh["last_known_offers"]), (1, []))
        self.assertEqual((old["offers"], len(old["last_known_offers"])), ([], 1))

    def test_one_result_per_title_uses_the_latest_service(self):
        self.title("Older", 10, last_seen=self.now - timedelta(days=2), poster="/old.jpg")
        self.title("Newer", 10, provider=self.prime)
        self.title("Series", 10, content_type=ContentType.SERIES)
        items = self.matched(sort_by="title_asc")
        self.assertEqual([item["title"] for item in items], ["Newer", "Series"])
        self.assertEqual(items[0]["provider"]["slug"], "recon-prime")
        self.assertEqual(items[0]["poster_path"], "/old.jpg")
        self.assertEqual(self.titles(providers="recon-netflix", content_type="movie"), ["Older"])

    def test_season_and_episode_mappings_list_their_series(self):
        for number, kind in ((10, ContentType.SEASON), (11, ContentType.EPISODE)):
            entry = self.title(f"Show {number}", number, content_type=ContentType.SERIES)
            ContentMapping.objects.filter(
                provider_content_id=entry.provider_content_id,
            ).update(content_type=kind, content=None)
        self.assertEqual(self.titles(sort_by="title_asc"), ["Show 10", "Show 11"])

    def test_title_with_movie_is_never_listed_again(self):
        Movie.objects.create(tmdb_id=10, title="Tracked", content_type="movie", year=1990)
        Movie.objects.create(tmdb_id=11, title="Hidden", content_type="movie",
                             is_quarantined=True)
        self.title("Tracked entry", 10, year=2020)
        self.title("Hidden entry", 11, year=2020)
        self.assertEqual(self.matched(), [])
        # The Movie is filtered out here, and the entry must not replace it.
        self.assertEqual(self.results(year_min="2015"), [])

    def test_title_in_the_scraper_half_is_not_repeated(self):
        legacy, _ = Source.objects.get_or_create(
            slug="legacy_scraper", defaults={"name": "Legacy"},
        )
        self.title("From scraper", 10, provider=self.prime, source=legacy)
        self.title("From service", 10)
        items = [item for item in self.results() if item["tmdb_id"] == 10]
        self.assertEqual([item["source"] for item in items], ["scraper"])
        self.assertEqual(self.not_listed(), 0)

        # A scraper service is out of scope here, so the official entry is shown.
        self.prime.category = "scraper"
        self.prime.save()
        self.assertEqual(self.matched(), [])
        self.assertEqual(self.titles(providers="recon-netflix"), ["From service"])

    def test_untrusted_unmatched_disabled_and_unavailable_entries_stay_out(self):
        youtube, _ = Provider.objects.get_or_create(slug="youtube", defaults={"name": "YouTube"})
        self.title("Automatic", 10, provider=youtube)
        self.mapping(self.entry("Reviewed", provider=youtube), 11, method=MatchMethod.MANUAL)
        self.entry("Unmatched")
        self.title("Disabled", 12, provider=self.prime)
        Provider.objects.filter(pk=self.prime.pk).update(is_enabled=False)
        gone = self.title("Gone", 13)
        ProviderContent.objects.filter(pk=gone.pk).update(currently_available=False)
        self.assertEqual(self.titles(), ["Reviewed"])


class MatchedTitleFilterTests(MatchedTitleTestCase):
    def setUp(self):
        super().setUp()
        self.title("Alpha", 10, year=2020)
        self.title("Beta", 11, provider=self.prime, content_type=ContentType.SERIES)

    def test_supported_filters(self):
        Provider.objects.filter(pk=self.prime.pk).update(category="bvod")
        for params, expected in (
            ({}, ["Alpha", "Beta"]),
            ({"providers": "recon-prime"}, ["Beta"]),
            ({"service": "recon-prime"}, ["Beta"]),
            ({"provider_categories": "bvod"}, ["Beta"]),
            ({"provider_categories": "scraper"}, []),
            ({"content_type": "movie"}, ["Alpha"]),
            ({"type": "tv"}, ["Beta"]),
            ({"q": "alp"}, ["Alpha"]),
            ({"year": "2020"}, ["Alpha"]),
            ({"year_min": "2019", "year_max": "2021"}, ["Alpha"]),
            ({"year_min": "2021"}, []),
            ({"access": "all"}, ["Alpha", "Beta"]),
            ({"watched": "all"}, ["Alpha", "Beta"]),
            ({"watched": "unwatched"}, ["Alpha", "Beta"]),
        ):
            with self.subTest(params=params):
                self.assertEqual(self.titles(sort_by="title_asc", **params), expected)
        self.assertIs(self.matched(watched="unwatched")[0]["is_watched"], False)

    def test_country_needs_a_stored_offer_for_that_title_and_service(self):
        Provider.objects.filter(pk=self.netflix.pk).update(country_code="NL")
        self.assertEqual(self.titles(country="NL"), [])
        self.offer(tmdb_id=10, provider=self.prime, country=self.nl)
        self.offer(tmdb_id=11, country=self.nl)
        self.offer(tmdb_id=10, country=self.nl, offer_type=OfferType.RENT)
        self.offer(tmdb_id=10, country=self.nl, provider_content_id="ended",
                   available_until=self.now - timedelta(days=1))
        self.offer(tmdb_id=10, country=self.nl, provider_content_id="removed",
                   currently_available=False)
        self.assertEqual(self.titles(country="NL"), [])
        self.offer(tmdb_id=10, country=self.us)
        self.offer(tmdb_id=11, provider=self.prime, country=self.us,
                   content_type=ContentType.SEASON, season_number=1)
        self.assertEqual(self.titles(country="us", sort_by="title_asc"), ["Alpha", "Beta"])

    def test_filters_the_stored_entry_cannot_answer_leave_it_out(self):
        for params in (
            {"genre": "18"}, {"genre_id": "18"}, {"score_min": "0"}, {"min_score": "1"},
            {"rating_min": "1"}, {"duration_min": "10"}, {"duration_max": "90"},
            {"actor_id": "5"}, {"actor": "Someone"}, {"audio_languages": "en"},
            {"subtitle_languages": "en"}, {"quality": "4k"}, {"access": "subscription"},
            {"access_type": "free"}, {"status": "unknown"},
            {"availability_status": "watchable"}, {"watchable": "true"},
            {"watchable_only": "1"}, {"included": "1"}, {"included_in_my_plan": "true"},
            {"watched": "watched"}, {"watched_status": "watched"},
        ):
            with self.subTest(params=params):
                self.assertEqual(self.matched(**params), [])

    def test_missing_year_and_rating_trail(self):
        Movie.objects.create(tmdb_id=1, title="Rated", content_type="movie",
                             year=1990, tmdb_rating=5)
        for sort_by, expected in (
            ("rating_desc", ["Rated", "Alpha", "Beta"]),
            ("rating_asc", ["Rated", "Alpha", "Beta"]),
            ("year_desc", ["Alpha", "Rated", "Beta"]),
            ("year_asc", ["Rated", "Alpha", "Beta"]),
        ):
            with self.subTest(sort_by=sort_by):
                self.assertEqual(
                    [item["title"] for item in self.results(sort_by=sort_by)], expected,
                )


class MatchedTitleReadOnlyTests(MatchedTitleTestCase):
    def test_browsing_never_writes_fetches_or_queues(self):
        self.title("Stored", 10)
        seams = [
            "tracker.services.streaming_api.StreamingAvailabilityClient.get_availability",
            "availability.services.refresh.AvailabilityRefreshService.refresh_content",
            "availability.services.refresh.AvailabilityRefreshService.refresh_catalogue",
            "tracker.services.tmdb.TMDbClient.search",
            "tracker.services.tmdb.TMDbClient.details",
        ]
        self.results()  # The first visit may create the viewer's preferences.
        with ExitStack() as stack:
            spies = [
                stack.enter_context(patch(seam, side_effect=AssertionError(f"called {seam}")))
                for seam in seams
            ]
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.titles(), ["Stored"])
        for spy in spies:
            spy.assert_not_called()
        for query in queries.captured_queries:
            self.assertNotRegex(query["sql"], r"^\s*(INSERT|UPDATE|DELETE)\b")
        self.assertFalse(Movie.objects.filter(tmdb_id=10).exists())

    def test_query_count_does_not_grow_with_titles(self):
        def add(numbers):
            for number in numbers:
                self.title(f"Title {number}", number)
                self.offer(tmdb_id=number, provider_content_id=f"Title {number}")

        def query_count():
            with CaptureQueriesContext(connection) as queries:
                self.titles(country="US")
            return len(queries)

        add(range(1, 3))
        self.results()
        two_titles = query_count()
        add(range(3, 31))
        self.assertEqual(len(self.titles(country="US")), 30)
        self.assertEqual(query_count(), two_titles)


class EntriesNotListedTests(MatchedTitleTestCase):
    def test_counter_leaves_out_what_the_catalogue_now_shows(self):
        Movie.objects.create(tmdb_id=1, title="Listed", content_type="movie")
        Movie.objects.create(tmdb_id=3, title="Hidden", content_type="movie",
                             is_quarantined=True)
        self.title("listed", 1)
        self.title("no-movie", 2)
        self.title("quarantined", 3)
        self.title("other-type", 1, content_type=ContentType.SERIES)
        self.entry("unmatched")
        self.assertEqual(self.titles(sort_by="title_asc"), ["no-movie", "other-type"])
        self.assertEqual(self.not_listed(), 2)

    def test_disabled_service_entries_stay_counted(self):
        self.title("no-movie", 2)
        self.netflix.is_enabled = False
        self.netflix.save()
        self.assertEqual(self.titles(), [])
        self.assertEqual(self.not_listed(), 1)
