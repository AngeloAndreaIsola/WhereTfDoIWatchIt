from datetime import date
from uuid import uuid4

from django.test import Client, TestCase

from tracker.models import (
    Movie,
    MovieWatchEvent,
    RefreshRequest,
    UserMovieData,
    WatchlistItem,
)


class TrackerInputValidationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.movie = Movie.objects.create(tmdb_id=550, title="Fixture")
        WatchlistItem.objects.create(movie=cls.movie, user_id=1)

    def test_refresh_status_rejects_unrepresentable_epochs(self):
        client = Client(raise_request_exception=False)
        for since in ("1e20", "NaN", "inf"):
            with self.subTest(since=since):
                response = client.get("/api/watchlist/refresh-status/", {"since": since})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {"error": "since must be an epoch timestamp"})

    def test_refresh_status_accepts_a_fractional_epoch(self):
        response = self.client.get("/api/watchlist/refresh-status/", {"since": "1797292800.25"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["since"], 1797292800.25)

    def test_availability_report_rejects_a_malformed_batch(self):
        response = Client(raise_request_exception=False).get(
            "/api/availability/report/", {"batch": "invalid"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"error": "batch must be a UUID"})

    def test_availability_report_filters_by_a_valid_batch(self):
        batch = uuid4()
        RefreshRequest.objects.create(movie=self.movie, source="watchmode", country="NL", batch=batch)
        for run_batch, expected_checks in ((batch, 1), (uuid4(), 0)):
            with self.subTest(expected_checks=expected_checks):
                response = self.client.get(
                    "/api/availability/report/", {"batch": str(run_batch), "current_country": "NL"}
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.json()["totals"],
                    {"titles": 1, "available": 0, "unavailable": 0, "unknown": 1, "checks": expected_checks},
                )

    def test_mark_watched_rejects_a_malformed_date_without_writing(self):
        response = Client(raise_request_exception=False).post(
            "/api/watched/550/", {"watched_date": "invalid"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"error": "watched_date must be an ISO date"})
        self.assertFalse(UserMovieData.objects.filter(movie=self.movie).exists())
        self.assertFalse(MovieWatchEvent.objects.filter(movie=self.movie).exists())
        self.assertFalse(RefreshRequest.objects.filter(movie=self.movie).exists())

    def test_mark_watched_persists_a_valid_date(self):
        response = self.client.post(
            "/api/watched/550/", {"watched_date": "2026-12-15"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["message"], "Movie marked as watched")
        user_data = UserMovieData.objects.get(movie=self.movie, user_id=1)
        self.assertTrue(user_data.is_watched)
        self.assertEqual(user_data.watched_date, date(2026, 12, 15))
        event = MovieWatchEvent.objects.get(movie=self.movie, user_id=1)
        self.assertEqual(event.watched_date, date(2026, 12, 15))
