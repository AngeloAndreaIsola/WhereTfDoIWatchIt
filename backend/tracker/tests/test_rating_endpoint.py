from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

from django.db import connections
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from tracker.models import (
    Movie, MovieIdentityRevision, MovieWatchEvent, RefreshRequest, UserMovieData, WatchlistItem,
)
from tracker.services.identity_revisions import capture_current_revision, retire_current_revision


URL = "/api/rating/999/"


class RatingEndpointTests(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=999, title="Example", year=2020, tmdb_rating=6)
        self.client = APIClient()

    def rate(self, rating, query="", **extra):
        response = self.client.post(URL + query, {"rating": rating, **extra}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["user_data"]

    @patch("tracker.views._queue_watched_refresh")
    def test_set_change_repeat_clear_without_watching_or_refresh(self, refresh):
        for value in (1, 10, "7.25", 7.25, None, None):
            data = self.rate(value)
            row = UserMovieData.objects.get()
            self.assertEqual(row.rating, None if value is None else float(value))
            self.assertEqual(data["rating"], row.rating)
            self.assertFalse(row.is_watched)
            self.assertIsNone(row.watched_date)
            self.assertFalse(MovieWatchEvent.objects.exists())
            self.assertFalse(WatchlistItem.objects.exists())
            watched = self.client.get("/api/watched/").json()
            self.assertEqual(watched["results"], [])
            self.assertEqual(watched["pagination"]["count"], 0)
            export = self.client.get("/api/export/watched/")
            self.assertEqual(export.status_code, 200)
            self.assertNotIn(b"Example", export.content)
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.tmdb_rating, 6)
        refresh.assert_not_called()
        self.assertFalse(RefreshRequest.objects.exists())

    def test_clear_absent(self):
        revisions = self.movie.identity_revisions.count()
        self.assertIsNone(self.rate(None))
        self.assertFalse(UserMovieData.objects.exists())
        self.assertEqual(self.movie.identity_revisions.count(), revisions)

    def test_preserves_history_and_watchlist(self):
        fields = dict(movie=self.movie, watched_date=date(2020, 1, 2), review="Example", letterboxd_uri="film/example/")
        UserMovieData.objects.create(**fields, is_watched=True, rating=4)
        MovieWatchEvent.objects.create(**fields, rating=4)
        WatchlistItem.objects.create(movie=self.movie)
        events = list(MovieWatchEvent.objects.values())
        items = list(WatchlistItem.objects.values())
        for value in (8, None):
            self.rate(value, is_watched=False, review="", watched_date=None, letterboxd_uri="")
            row = UserMovieData.objects.get()
            self.assertTrue(row.is_watched)
            self.assertEqual(row.rating, value)
            for key, expected in fields.items():
                self.assertEqual(getattr(row, key), expected)
            self.assertEqual(list(MovieWatchEvent.objects.values()), events)
            self.assertEqual(list(WatchlistItem.objects.values()), items)

    @override_settings(WTDW_LEGACY_OWNER_ID=42)
    def test_owner_is_viewer(self):
        self.rate(3, user_id=73)
        self.client.force_authenticate(SimpleNamespace(pk=73, is_authenticated=True))
        self.rate(9, user_id=42)
        self.assertEqual(UserMovieData.objects.get(user_id=73).rating, 9)
        self.rate(None, user_id=42)
        self.assertIsNone(UserMovieData.objects.get(user_id=73).rating)
        self.assertEqual(UserMovieData.objects.get(user_id=42).rating, 3)

    def test_types_and_unknown_title(self):
        series = Movie.objects.create(tmdb_id=999, title="Series", year=2020, content_type="series")
        for path, status in ((URL, 409), (URL + "?content_type=tv", 400),
                             ("/api/rating/123/?content_type=movie", 404)):
            response = self.client.post(path, {"rating": 5}, format="json")
            self.assertEqual(response.status_code, status)
        self.assertFalse(UserMovieData.objects.exists())
        self.assertEqual(Movie.objects.count(), 2)
        self.rate(8, "?content_type=series")
        self.rate(5, "?content_type=movie")
        self.assertEqual(UserMovieData.objects.get(movie=series).rating, 8)
        self.assertEqual(UserMovieData.objects.get(movie=self.movie).rating, 5)

    def test_unmark_does_not_restore_an_old_rating(self):
        row = UserMovieData.objects.create(movie=self.movie, is_watched=True, rating=4)
        real_save = UserMovieData.save

        def rate_first(instance, *args, **kwargs):
            # Another request saves a rating after unmark has read the row.
            UserMovieData.objects.filter(pk=instance.pk).update(rating=9)
            return real_save(instance, *args, **kwargs)

        with patch.object(UserMovieData, "save", rate_first):
            response = self.client.post("/api/unwatched/999/")
        self.assertEqual(response.status_code, 200, response.content)
        row.refresh_from_db()
        self.assertEqual(row.rating, 9)
        self.assertFalse(row.is_watched)

    def test_unknown_history_does_not_block_a_rating(self):
        MovieIdentityRevision.objects.create(movie=self.movie, origin="unknown")
        self.rate(8)
        self.assertEqual(UserMovieData.objects.get().rating, 8)

    def test_unverified_or_hidden_title_is_refused(self):
        capture_current_revision(self.movie)
        retire_current_revision(self.movie)
        response = self.client.post(URL, {"rating": 8}, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "TITLE_IDENTITY_UNVERIFIED")
        Movie.objects.filter(pk=self.movie.pk).update(is_quarantined=True)
        self.assertEqual(self.client.post(URL, {"rating": 8}, format="json").status_code, 404)
        self.assertFalse(UserMovieData.objects.exists())

    def test_invalid_or_missing_writes_nothing(self):
        invalid = (0, -1, 0.99, 10.01, True, False, "NaN", "inf", "-Infinity", "bad", "", [], {}, 10**400)
        for body in [{}, [], *({"rating": value} for value in invalid)]:
            with self.subTest(body=body):
                self.assertEqual(self.client.post(URL, body, format="json").status_code, 400)
                self.assertFalse(UserMovieData.objects.exists())
        self.assertFalse(MovieWatchEvent.objects.exists())
        self.assertFalse(RefreshRequest.objects.exists())


class ConcurrentRatingTests(TransactionTestCase):
    def race(self, path, body):
        Movie.objects.create(tmdb_id=999, title="Example", year=2020)
        start = Barrier(2, timeout=10)

        def post(url, payload):
            try:
                client = APIClient()
                start.wait()
                return client.post(url, payload, format="json")
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(post, URL, {"rating": 7})
            second = pool.submit(post, path, body)
            for future in (first, second):
                response = future.result(timeout=20)
                self.assertEqual(response.status_code, 200, response.content)
        return UserMovieData.objects.get()

    def test_two_first_ratings(self):
        row = self.race(URL, {"rating": 9})
        self.assertIn(row.rating, (7, 9))
        self.assertFalse(row.is_watched)

    @patch("tracker.views._queue_watched_refresh")
    def test_rating_and_mark_watched(self, refresh):
        row = self.race("/api/watched/999/", {"review": "Example"})
        self.assertEqual(row.rating, 7)
        self.assertTrue(row.is_watched)
        self.assertEqual(row.review, "Example")
        self.assertEqual(MovieWatchEvent.objects.count(), 1)
