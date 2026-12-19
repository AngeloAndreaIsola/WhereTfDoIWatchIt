import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import patch

from django.test import TestCase, override_settings
import requests

from availability.domain.enums import MatchMethod
from availability.models import ContentMapping, ProviderContent, TmdbDetailsCache
from availability.services.legacy_ingest import legacy_scraper_source
from tracker.models import ApiCallCounter, Movie, Provider, RefreshRequest, UserMovieData
from tracker.services import posters


def response(status=200, **details):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(details).encode()
    return result


@override_settings(TMDB_API_KEY="test-only-fixture")
class PosterHydrationTests(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=3176, title="Battle Royale", year=2000)
        self.image = "/fixture-poster.jpg"
        transport = patch("requests.sessions.Session.get")
        self.send = transport.start()
        self.addCleanup(transport.stop)
        self.send.return_value = response(id=3176, title="Battle Royale", release_date="2000-01-01",
                                          poster_path=self.image)

    def hydrate(self, path="", *, kind="movie", tmdb_id=3176):
        return self.client.post(f"/api/movie/{tmdb_id}/poster/",
                                {"content_type": kind, "poster_path": path}, content_type="application/json")

    def search_poster(self, title="Scraper Film"):
        return self.client.post("/api/scrapers/poster/", {
            "source": "scraper", "title": title, "year": 2000, "content_type": "movie",
        }, content_type="application/json")

    def test_missing_poster_persists_without_changing_personal_or_refresh_state(self):
        UserMovieData.objects.create(movie=self.movie, is_watched=True, rating=4.0)
        for _ in range(2):
            result = self.hydrate()
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["poster_path"], self.image)
        self.send.assert_called_once()
        self.assertTrue(self.send.call_args.args[0].endswith("/movie/3176"))
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.poster_path, self.image)
        self.assertTrue(UserMovieData.objects.filter(movie=self.movie, is_watched=True, rating=4.0).exists())
        self.assertFalse(RefreshRequest.objects.exists())

    def test_catalogue_reads_hydrated_posters_and_preserves_a_saved_poster(self):
        Movie.objects.create(tmdb_id=11013, title="Secretary", year=2002)
        Movie.objects.create(tmdb_id=25538, title="Yi Yi", year=2000, poster_path="/yi-yi.jpg")
        self.assertEqual(self.hydrate().json()["poster_path"], self.image)
        self.send.return_value = response(id=11013, release_date="2002-01-01", poster_path="/secretary.jpg")
        self.assertEqual(self.hydrate(tmdb_id=11013).json()["poster_path"], "/secretary.jpg")
        self.assertEqual(self.hydrate(tmdb_id=25538).json()["poster_path"], "/yi-yi.jpg")

        result = self.client.get("/api/catalog/unified/?page=1&page_size=24")
        self.assertEqual(result.status_code, 200)
        paths = {title["tmdb_id"]: title["poster_path"] for title in result.json()["results"]}
        self.assertEqual(paths, {3176: self.image, 11013: "/secretary.jpg", 25538: "/yi-yi.jpg"})
        self.assertEqual(self.send.call_count, 2)
        self.assertFalse(RefreshRequest.objects.exists())

    def test_existing_and_concurrently_edited_paths_take_precedence(self):
        def edit(*args, **kwargs):
            Movie.objects.filter(pk=self.movie.pk).update(poster_path="/manual-poster.jpg")
            return response(id=3176, release_date="2000-01-01", poster_path=self.image)

        self.send.side_effect = edit
        self.assertEqual(self.hydrate().json()["poster_path"], "/manual-poster.jpg")
        self.assertEqual(self.hydrate().json()["poster_path"], "/manual-poster.jpg")
        self.send.assert_called_once()

    def test_broken_saved_path_can_display_a_cached_alternate(self):
        path = "https://images.example.invalid/custom.jpg"
        self.movie.poster_path = path
        self.movie.save(update_fields=["poster_path"])
        for _ in range(2):
            self.assertEqual(self.hydrate(path).json()["poster_path"], self.image)
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.poster_path, path)
        self.send.assert_called_once()

    def test_missing_image_is_cached(self):
        self.send.return_value = response(id=3176, release_date="2000-01-01", poster_path=None)
        for _ in range(2):
            self.assertIsNone(self.hydrate().json()["poster_path"])
        self.send.assert_called_once()

    def test_lookup_never_returns_the_same_failed_path(self):
        self.movie.poster_path = self.image
        self.movie.save(update_fields=["poster_path"])
        for _ in range(2):
            self.assertIsNone(self.hydrate(self.image).json()["poster_path"])
        self.send.assert_called_once()
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.poster_path, self.image)

    def test_wrong_year_or_identity_is_rejected(self):
        self.send.return_value = response(id=3177, release_date="2000-01-01", poster_path=self.image)
        self.assertIsNone(self.hydrate().json()["poster_path"])
        self.movie.year = 2001
        self.movie.save(update_fields=["year"])
        self.send.return_value = response(id=3176, release_date="2000-01-01", poster_path=self.image)
        self.assertIsNone(self.hydrate().json()["poster_path"])

    def test_tv_collision_uses_the_series_namespace(self):
        series = Movie.objects.create(tmdb_id=3176, content_type="series", title="Series", year=2001)
        self.send.return_value = response(id=3176, first_air_date="2001-01-01", poster_path=self.image)
        self.assertEqual(self.hydrate(kind="series").json()["poster_path"], self.image)
        self.assertTrue(self.send.call_args.args[0].endswith("/tv/3176"))
        series.refresh_from_db()
        self.movie.refresh_from_db()
        self.assertEqual(series.poster_path, self.image)
        self.assertEqual(self.movie.poster_path, "")

    def test_unknown_or_quarantined_records_never_dispatch(self):
        self.movie.is_quarantined = True
        self.movie.save(update_fields=["is_quarantined"])
        self.assertEqual(self.hydrate().status_code, 404)
        self.assertEqual(self.hydrate(tmdb_id=111).status_code, 404)
        self.assertEqual(self.hydrate(kind="all").status_code, 400)
        self.send.assert_not_called()

    def test_rate_limit_uses_retry_after_without_repeating_http(self):
        self.send.return_value = response(429)
        self.send.return_value.headers["Retry-After"] = "90"
        for _ in range(2):
            result = self.hydrate()
            self.assertEqual(result.status_code, 429)
            self.assertGreaterEqual(int(result.headers["Retry-After"]), 89)
        self.send.assert_called_once()

    def test_http_date_backoff_blocks_other_titles_until_it_expires(self):
        Movie.objects.create(tmdb_id=11013, title="Secretary", year=2002)
        self.send.return_value = response(429)
        now = datetime.now(timezone.utc).replace(microsecond=0)
        self.send.return_value.headers["Retry-After"] = format_datetime(now + timedelta(seconds=90), usegmt=True)
        first = self.hydrate()
        next_title = self.hydrate(tmdb_id=11013)
        for result in (first, next_title):
            self.assertEqual(result.status_code, 429)
            self.assertGreaterEqual(int(result.headers["Retry-After"]), 87)
            self.assertLessEqual(int(result.headers["Retry-After"]), 90)
        self.send.assert_called_once()
        TmdbDetailsCache.objects.filter(endpoint_version=posters.POSTER_CACHE).update(expires_at=now)
        self.send.return_value = response(id=11013, release_date="2002-01-01", poster_path="/secretary.jpg")
        self.assertEqual(self.hydrate(tmdb_id=11013).json()["poster_path"], "/secretary.jpg")
        self.assertEqual(self.send.call_count, 2)
        self.assertFalse(RefreshRequest.objects.exists())

    def test_shared_daily_cap_and_in_flight_guard(self):
        with patch.object(posters, "try_source_lock", return_value=False):
            self.assertEqual(self.hydrate().status_code, 503)
        Movie.objects.create(tmdb_id=11013, title="Secretary")
        with patch.object(posters, "POSTER_DAILY_LIMIT", 1):
            self.assertEqual(self.hydrate().status_code, 200)
            self.assertEqual(self.hydrate(tmdb_id=11013).status_code, 429)
            self.assertEqual(self.search_poster().status_code, 429)
        self.send.assert_called_once()

    def assert_shared_rate_limit(self, first_request, expected_endpoint):
        next_movie = Movie.objects.create(tmdb_id=11013, title="Secretary", year=2002)
        now = datetime.now(timezone.utc)
        self.send.return_value = response(429)
        self.send.return_value.headers["Retry-After"] = "90"
        with patch.object(posters.timezone, "now", return_value=now):
            first = first_request()
            deferred = (self.hydrate(tmdb_id=next_movie.tmdb_id), self.search_poster("Other Film"))
        for result in (first, *deferred):
            self.assertEqual(result.status_code, 429)
            self.assertEqual(result.headers["Retry-After"], "90")
            self.assertIsNone(result.json()["poster_path"])
        self.send.assert_called_once()
        self.assertTrue(self.send.call_args.args[0].endswith(expected_endpoint))
        self.assertEqual(ApiCallCounter.objects.get(service=posters.POSTER_LOCK).count, 1)

        self.send.side_effect = [
            response(id=11013, release_date="2002-01-01", poster_path="/secretary.jpg"),
            response(results=[
                {"id": 7, "title": "Other Film", "release_date": "2000-01-01", "poster_path": "/other.jpg"},
            ]),
        ]
        with patch.object(posters.timezone, "now", return_value=now + timedelta(seconds=91)):
            self.assertEqual(self.hydrate(tmdb_id=11013).json()["poster_path"], "/secretary.jpg")
            self.assertEqual(self.search_poster("Other Film").json()["poster_path"], "/other.jpg")
        self.assertEqual(self.send.call_count, 3)
        self.assertEqual(ApiCallCounter.objects.get(service=posters.POSTER_LOCK).count, 3)

    def test_details_429_defers_both_uncached_poster_routes_until_expiry(self):
        self.assert_shared_rate_limit(self.hydrate, "/movie/3176")

    def test_search_429_defers_both_uncached_poster_routes_until_expiry(self):
        self.assert_shared_rate_limit(self.search_poster, "/search/movie")

    def test_mapped_scraper_card_hydrates_from_real_catalogue_without_creating_movie(self):
        provider = Provider.objects.create(slug="hydra", name="Hydra", category="scraper")
        content = ProviderContent.objects.create(
            provider=provider, provider_content_id="mapped-series", content_type="series",
            title="Mapped Series",
        )
        ContentMapping.objects.create(
            provider=provider, source=legacy_scraper_source(),
            provider_content_id=content.provider_content_id, content_type="series",
            tmdb_id=8123, match_method=MatchMethod.MANUAL,
        )
        url = "/api/catalog/unified/?providers=hydra"
        catalogue = self.client.get(url)
        self.assertEqual(catalogue.status_code, 200)
        [card] = catalogue.json()["results"]
        self.assertEqual(
            (card["source"], card["tmdb_id"], card["content_type"], card["poster_path"]),
            ("scraper", 8123, "series", ""),
        )
        before = Movie.objects.count()
        self.assertEqual(self.hydrate(tmdb_id=card["tmdb_id"], kind="movie").status_code, 404)
        self.send.return_value = response(id=8123, first_air_date="2000-01-01", poster_path="/series.jpg")
        for _ in range(2):
            result = self.hydrate(card["poster_path"], tmdb_id=card["tmdb_id"], kind=card["content_type"])
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["poster_path"], "/series.jpg")
        self.assertEqual(Movie.objects.count(), before)
        self.assertFalse(RefreshRequest.objects.exists())
        self.send.assert_called_once()
        self.assertTrue(self.send.call_args.args[0].endswith("/tv/8123"))

        Movie.objects.create(tmdb_id=8123, content_type="series", title="Quarantined", is_quarantined=True)
        self.assertEqual(self.client.get(url).json()["results"], [])
        result = self.hydrate(card["poster_path"], tmdb_id=card["tmdb_id"], kind=card["content_type"])
        self.assertEqual(result.status_code, 404)
        self.assertIsNone(result.json()["poster_path"])
        self.send.assert_called_once()
