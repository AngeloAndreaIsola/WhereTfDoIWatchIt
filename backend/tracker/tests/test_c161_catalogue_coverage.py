"""Catalogue coverage counters for one service and one country (issue #161)."""
from __future__ import annotations

from contextlib import ExitStack
from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from availability.domain.enums import (
    ContentType, MatchMethod, OfferType, SyncMode, SyncStatus,
)
from availability.models import (
    ContentMapping, ProviderContent, Source, SyncRun,
)
from availability.services.coverage import TITLE_GROUPS
from availability.tests.reconciliation_fixtures import ReconciliationFixtureMixin
from tracker.models import Movie, Provider, TitleAvailabilityCheck
from tracker.services.catalogue_coverage import catalogue_coverage
from tracker.services.identity_revisions import current_revision


class CatalogueCoverageTestCase(ReconciliationFixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        for source in (self.source_a, self.source_b):
            source.configuration = {"expected_refresh_interval_seconds": 86400}
            source.save()

    def coverage(self, provider=None, country=None):
        return catalogue_coverage(
            provider or self.netflix, country or self.us, now=self.now,
        )

    def assertTitles(self, titles, **expected):
        self.assertEqual(
            titles,
            {"known": sum(expected.values()), **dict.fromkeys(TITLE_GROUPS, 0), **expected},
        )

    def entry(self, content_id, *, provider=None, content_type=ContentType.MOVIE,
              source=None):
        return ProviderContent.objects.create(
            provider=provider or self.netflix, source=source or self.source_a,
            provider_content_id=content_id, content_type=content_type, title=content_id,
        )

    def mapping(self, entry, tmdb_id, *, method=MatchMethod.TITLE_YEAR):
        return ContentMapping.objects.create(
            provider=entry.provider, source=self.source_a, content=entry,
            provider_content_id=entry.provider_content_id,
            content_type=entry.content_type, tmdb_id=tmdb_id, match_method=method,
        )

    def finished_run(self, status=SyncStatus.SUCCEEDED, *, mode=SyncMode.FULL, age_hours=1):
        return SyncRun.objects.create(
            provider=self.netflix, source=self.source_a, country=self.us,
            mode=mode, status=status, completed_at=self.now - timedelta(hours=age_hours),
        )


class TitleGroupTests(CatalogueCoverageTestCase):
    def source_reported_offer(self, *, tmdb_id):
        """An offer vouched for by a completed title check, not a catalogue read."""
        seen = self.now - timedelta(hours=1)
        source, _ = Source.objects.get_or_create(slug="justwatch", defaults={"name": "JustWatch"})
        run = SyncRun.objects.create(
            provider=self.netflix, source=source, country=self.us,
            mode=SyncMode.TARGETED, status=SyncStatus.SUCCEEDED, completed_at=seen,
        )
        self.offer(tmdb_id=tmdb_id, provider_content_id="reported", source=source,
                   sync_run=run, last_seen=seen)
        movie = Movie.objects.create(tmdb_id=tmdb_id, title="Reported", content_type="movie")
        TitleAvailabilityCheck.objects.create(
            movie=movie, identity_revision=current_revision(movie), tmdb_id=tmdb_id,
            content_type="movie", country="US", source=source.slug,
            last_attempted_at=seen, last_succeeded_at=seen, successful_run_ids=[run.pk],
        )

    def test_groups_add_up_to_known_titles(self):
        no_window = Source.objects.create(slug="recon-no-window", name="No window")
        self.offer(tmdb_id=1, provider_content_id="a")
        self.offer(tmdb_id=2, provider_content_id="b", offer_type=OfferType.BUY)
        self.offer(tmdb_id=3, provider_content_id="c",
                   last_seen=self.now - timedelta(days=9))
        self.offer(tmdb_id=4, provider_content_id="d", offer_type=OfferType.UNKNOWN)
        self.offer(tmdb_id=5, provider_content_id="e", currently_available=False)
        self.offer(tmdb_id=6, provider_content_id="f", source=no_window)
        self.source_reported_offer(tmdb_id=7)

        self.assertTitles(
            self.coverage()["titles"],
            confirmed_included_or_free=1, confirmed_extra_payment=1, source_reported=1,
            last_seen_earlier=1, uncertain=2, not_available_now=1,
        )

    def test_stale_offer_is_not_confirmed(self):
        self.offer(last_seen=self.now - timedelta(days=9))
        self.assertTitles(self.coverage()["titles"], last_seen_earlier=1)

    def test_rent_only_title_is_extra_payment(self):
        self.offer(offer_type=OfferType.RENT)
        self.assertTitles(self.coverage()["titles"], confirmed_extra_payment=1)

    def test_included_offer_wins_over_rent(self):
        self.offer(offer_type=OfferType.RENT)
        self.offer(offer_type=OfferType.SUBSCRIPTION)
        self.assertTitles(self.coverage()["titles"], confirmed_included_or_free=1)

    def test_season_offers_count_as_one_series(self):
        for season in (1, 2, 3):
            self.offer(content_type=ContentType.SEASON, season_number=season)
        self.assertTitles(self.coverage()["titles"], confirmed_included_or_free=1)

    def test_same_number_movie_and_series_are_two_titles(self):
        self.offer(provider_content_id="movie")
        self.offer(provider_content_id="series", content_type=ContentType.SERIES)
        self.assertTitles(self.coverage()["titles"], confirmed_included_or_free=2)

    def test_other_service_and_country_are_not_counted(self):
        self.offer(tmdb_id=1, provider_content_id="a")
        self.offer(tmdb_id=2, provider_content_id="b", provider=self.prime)
        self.offer(tmdb_id=3, provider_content_id="c", country=self.nl)
        self.assertTitles(self.coverage()["titles"], confirmed_included_or_free=1)


class ServiceWideTests(CatalogueCoverageTestCase):
    def test_unmatched_entries_are_service_wide(self):
        self.entry("unmatched")
        self.mapping(self.entry("matched"), 1)
        for country in (self.us, self.nl):
            service_wide = self.coverage(country=country)["service_wide"]
            self.assertEqual(service_wide["catalogue_entries"], 2)
            self.assertEqual(service_wide["unmatched_entries"], 1)

    def test_untrusted_mapping_counts_as_unmatched(self):
        for slug in ("mediaset_infinity", "youtube"):
            provider, _ = Provider.objects.get_or_create(slug=slug, defaults={"name": slug})
            self.mapping(self.entry("automatic", provider=provider), 1)
            self.mapping(
                self.entry("reviewed", provider=provider), 2, method=MatchMethod.MANUAL,
            )
            with self.subTest(slug=slug):
                service_wide = self.coverage(provider=provider)["service_wide"]
                self.assertEqual(service_wide["unmatched_entries"], 1)

    def test_official_entry_without_movie_is_not_listed(self):
        Movie.objects.create(tmdb_id=1, title="Listed", content_type="movie")
        Movie.objects.create(tmdb_id=3, title="Hidden", content_type="movie",
                             is_quarantined=True)
        self.mapping(self.entry("listed"), 1)
        self.mapping(self.entry("no-movie"), 2)
        self.mapping(self.entry("quarantined"), 3)
        self.mapping(self.entry("other-type", content_type=ContentType.SERIES), 1)
        self.entry("unmatched")
        legacy, _ = Source.objects.get_or_create(
            slug="legacy_scraper", defaults={"name": "Legacy"},
        )
        self.entry("legacy", source=legacy)
        self.assertEqual(self.coverage()["service_wide"]["entries_not_listed"], 4)

        self.netflix.category = "scraper"
        self.assertEqual(self.coverage()["service_wide"]["entries_not_listed"], 0)


class RecordedReadTests(CatalogueCoverageTestCase):
    def test_no_recorded_read_is_not_reported_as_complete(self):
        self.offer()
        data = self.coverage()
        self.assertEqual(data["titles"]["known"], 1)
        self.assertEqual(data["reads"], {
            "state": "no_recorded_read", "last_catalogue_read_at": None,
            "last_title_check_at": None, "latest_incomplete": False, "sources": [],
        })

    def test_title_checks_are_not_a_catalogue_read(self):
        check = self.finished_run(mode=SyncMode.TARGETED)
        reads = self.coverage()["reads"]
        self.assertEqual(reads["state"], "title_checks_only")
        self.assertIsNone(reads["last_catalogue_read_at"])
        self.assertEqual(reads["last_title_check_at"], check.completed_at)

    def test_latest_failed_read_is_flagged(self):
        success = self.finished_run(age_hours=5)
        self.finished_run(SyncStatus.FAILED, age_hours=1)
        reads = self.coverage()["reads"]
        self.assertEqual(reads["state"], "catalogue_read")
        self.assertEqual(reads["last_catalogue_read_at"], success.completed_at)
        self.assertTrue(reads["latest_incomplete"])
        self.assertEqual([source["slug"] for source in reads["sources"]], ["recon-source-a"])

        self.finished_run(age_hours=0)
        self.assertFalse(self.coverage()["reads"]["latest_incomplete"])


class CoverageEndpointTests(CatalogueCoverageTestCase):
    URL = "/api/catalog/coverage/"

    def test_requires_one_known_service_and_country(self):
        for query, expected in (
            ("", 400),
            ("?provider=recon-netflix", 400),
            ("?country=US", 400),
            ("?provider=recon-netflix,recon-prime&country=US", 400),
            ("?provider=recon-netflix&country=USA", 400),
            ("?provider=recon-netflix&country=1!", 400),
            ("?provider=no-such-service&country=US", 404),
            ("?provider=recon-netflix&country=ZZ", 404),
        ):
            with self.subTest(query=query):
                self.assertEqual(self.client.get(self.URL + query).status_code, expected)

        Provider.objects.filter(pk=self.netflix.pk).update(is_enabled=False)
        self.offer()
        response = self.client.get(self.URL + "?provider=Recon-NETFLIX&country=us")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(set(data), {
            "provider", "country", "generated_at", "titles", "service_wide", "reads",
        })
        self.assertEqual(data["provider"], {"slug": "recon-netflix", "name": "Netflix"})
        self.assertEqual(data["country"], "US")
        self.assertEqual(data["titles"]["confirmed_included_or_free"], 1)

    def test_coverage_never_fetches_or_refreshes(self):
        self.offer()
        self.entry("stored")
        seams = [
            "tracker.services.streaming_api.StreamingAvailabilityClient.get_availability",
            "availability.services.refresh.AvailabilityRefreshService.refresh_content",
            "availability.services.refresh.AvailabilityRefreshService.refresh_catalogue",
            "tracker.services.tmdb.TMDbClient.search",
            "tracker.services.tmdb.TMDbClient.details",
            "availability.sources.streaming_availability.StreamingAvailabilitySource.fetch",
        ]
        with ExitStack() as stack:
            spies = [
                stack.enter_context(
                    patch(seam, side_effect=AssertionError(f"called {seam}"))
                )
                for seam in seams
            ]
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(self.URL + "?provider=recon-netflix&country=US")
        self.assertEqual(response.status_code, 200)
        for spy in spies:
            spy.assert_not_called()
        for query in queries.captured_queries:
            self.assertNotRegex(query["sql"], r"^\s*(INSERT|UPDATE|DELETE)\b")


class CoverageQueryCountTests(CatalogueCoverageTestCase):
    def test_query_count_does_not_grow_with_titles(self):
        def add_titles(numbers):
            for number in numbers:
                self.offer(tmdb_id=number, provider_content_id=f"title-{number}")
                self.mapping(self.entry(f"title-{number}"), number)

        def query_count():
            with CaptureQueriesContext(connection) as queries:
                self.coverage()
            return len(queries)

        add_titles(range(1, 3))
        two_titles = query_count()
        add_titles(range(3, 21))
        self.assertEqual(self.coverage()["titles"]["known"], 20)
        self.assertEqual(query_count(), two_titles)
