from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase

from availability.domain.enums import ContentType
from availability.tests.freshness_helpers import declare_freshness
from availability.tests.reconciliation_fixtures import ReconciliationFixtureMixin
from tracker.models import Movie


class SeasonAvailabilityTests(ReconciliationFixtureMixin, TestCase):
    def setUp(self):
        super().setUp()
        declare_freshness(self, "recon-source-a")
        Movie.objects.create(tmdb_id=550, title="Series", year=2020, content_type="series")

    def detail(self, season=None):
        params = {"country": "US"}
        if season is not None:
            params["season"] = season
        with patch("tracker.services.enrichment.enrich_movie_from_tmdb"):
            response = self.client.get("/api/prime/series/550/", params)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_all_seasons_keep_their_own_links_and_languages(self):
        for number, language in [(1, "EN"), (2, "IT")]:
            self.offer(content_type=ContentType.SEASON, season_number=number,
                       provider_content_id=str(number), audio_languages=[language],
                       provider_url=f"https://example.test/{number}")
        for number, language in [(1, "EN"), (2, "IT")]:
            [row] = self.detail(number)["offers"]
            self.assertEqual(row["url"], f"https://example.test/{number}")
            self.assertEqual(row["audio_languages"], [language])

    def test_partial_series_preserves_scope(self):
        self.offer(content_type=ContentType.SERIES, season_number=1)
        [row] = self.detail()["offers"]
        self.assertEqual(row["season_number"], 1)
        self.assertEqual(self.detail(2)["offers"], [])

    def test_only_one_episode(self):
        self.offer(content_type=ContentType.EPISODE, season_number=1, episode_number=3,
                   provider_url="https://example.test/episode")
        data = self.detail(1)
        self.assertEqual(data["offers"], [])
        [row] = data["episode_offers"]
        self.assertEqual((row["season_number"], row["episode_number"]), (1, 3))
        self.assertEqual(self.detail(2)["episode_offers"], [])

    def test_unknown_seasons_do_not_expand(self):
        self.offer(content_type=ContentType.SERIES)
        [row] = self.detail()["offers"]
        self.assertIsNone(row.get("season_number"))
        self.assertEqual(self.detail(1)["offers"], [])

    def test_foreign_episode_is_not_local(self):
        self.offer(content_type=ContentType.EPISODE, season_number=1, episode_number=3,
                   country=self.nl, provider_url="https://example.test/nl")
        self.assertEqual(self.detail(1)["episode_offers"], [])

    def test_same_number_film_is_excluded(self):
        self.offer(content_type=ContentType.MOVIE, provider_url="https://example.test/film")
        self.assertEqual(self.detail()["offers"], [])
        self.assertEqual(self.detail(1)["offers"], [])

    def test_ended_rights_remove_current_link(self):
        self.offer(content_type=ContentType.SEASON, season_number=1,
                   available_until=self.now - timedelta(days=1))
        self.assertEqual(self.detail(1)["offers"], [])
