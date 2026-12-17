from unittest.mock import patch

from django.test import TestCase, override_settings

from tracker.models import Movie, RefreshRequest
from tracker.services import posters
from tracker.tests.test_posters import response


@override_settings(TMDB_API_KEY="test-only-fixture")
class ScraperPosterCardTests(TestCase):
    def test_exact_typed_match_returns_poster_without_resolving_or_writing_catalogue(self):
        results = [{
            "tmdb_id": 3176, "title": "Battle Royale", "original_title": "Battle Royale",
            "year": 2000, "content_type": "movie", "poster_path": "/battle.jpg",
        }]
        with patch.object(posters, "_PosterDetailsGateway") as gateway, \
                patch.object(posters, "try_source_lock", return_value=True), \
                patch.object(posters, "release_source_lock"):
            gateway.return_value.search.return_value = results
            response = self.client.post("/api/scrapers/poster/", {
                "source": "scraper", "title": "Battle Royale", "year": 2000,
                "content_type": "movie",
            }, content_type="application/json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"poster_path": "/battle.jpg"})
        gateway.return_value.search.assert_called_once()
        self.assertEqual(gateway.return_value.search.call_args.kwargs["content_type"], "movie")
        self.assertEqual(Movie.objects.count(), 0)
        self.assertEqual(RefreshRequest.objects.count(), 0)

    def test_ambiguous_mismatched_truncated_or_empty_results_keep_fallback(self):
        exact = {
            "tmdb_id": 1, "title": "Battle Royale", "original_title": "Battle Royale",
            "year": 2000, "content_type": "movie", "poster_path": "/one.jpg",
        }
        cases = [
            [exact, {**exact, "tmdb_id": 2, "poster_path": "/two.jpg"}],
            [exact, {**exact, "tmdb_id": 2, "poster_path": None}],
            [exact, {**exact, "tmdb_id": 2, "poster_path": "https://untrusted.example/image.jpg"}],
            [{**exact, "year": 2001}],
            [{**exact, "content_type": "series"}],
            [{**exact, "poster_path": "https://untrusted.example/image.jpg"}],
            [],
        ]
        for results in cases:
            with self.subTest(results=results), \
                    patch.object(posters, "_PosterDetailsGateway") as gateway, \
                    patch.object(posters, "try_source_lock", return_value=True), \
                    patch.object(posters, "release_source_lock"):
                gateway.return_value.search.return_value = results
                poster, status, retry = posters.hydrate_scraper_card_poster(
                    "Battle Royale", 2000, "movie")
                self.assertIsNone(poster)
                self.assertEqual((status, retry), (200, 0))

    @patch("requests.sessions.Session.get")
    def test_truncated_first_page_keeps_fallback_even_with_one_exact_match(self, send):
        send.return_value = response(total_pages=2, results=[{
            "id": 1, "title": "Battle Royale", "release_date": "2000-01-01",
            "poster_path": "/one.jpg",
        }])
        self.assertEqual(posters.hydrate_scraper_card_poster("Battle Royale", 2000, "movie"),
                         (None, 200, 0))
        send.assert_called_once()

    @patch("requests.sessions.Session.get")
    def test_duplicate_search_results_with_the_same_typed_id_count_once(self, send):
        match = {
            "id": 1, "title": "Battle Royale", "release_date": "2000-01-01",
            "poster_path": "/one.jpg",
        }
        send.return_value = response(total_pages=1, results=[{**match, "poster_path": None}, match, match])
        for _ in range(2):
            self.assertEqual(posters.hydrate_scraper_card_poster("Battle Royale", 2000, "movie"),
                             ("/one.jpg", 200, 0))
        send.assert_called_once()

    def test_scraper_card_requires_explicit_typed_year_and_kind(self):
        for title, year, kind in (("", 2000, "movie"), ("Movie", None, "movie"),
                                  ("Movie", 2000, "all")):
            with self.subTest(title=title, year=year, kind=kind):
                self.assertEqual(
                    self.client.post("/api/scrapers/poster/", {
                        "source": "scraper", "title": title, "year": year,
                        "content_type": kind,
                    }, content_type="application/json").status_code,
                    400,
                )

    def test_route_rejects_non_scraper_identity(self):
        response = self.client.post("/api/scrapers/poster/", {
            "source": "official", "title": "Battle Royale", "year": 2000,
            "content_type": "movie",
        }, content_type="application/json")
        self.assertEqual(response.status_code, 400)
