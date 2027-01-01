from unittest.mock import Mock, patch

from django.test import TestCase
from rest_framework.test import APIClient

from tracker.models import Movie, MovieWatchEvent, UserMovieData
from tracker.services.letterboxd import import_rows, parse_csv


class RatingScaleTests(TestCase):
    def setUp(self):
        Movie.objects.create(tmdb_id=999, title="Example", year=2020)

    def diary(self, value):
        csv = f"Name,Year,Rating,Watched Date\nExample,2020,{value},2024-01-15\n"
        return parse_csv(csv.encode(), filename="diary.csv")

    def test_diary_reimport_converts_once(self):
        for value in (0.5, 5, 3.5, 3.5):
            import_rows(self.diary(value), client=Mock(search=Mock(return_value=[])), user_id=1)
            self.assertEqual(UserMovieData.objects.get().rating, value * 2)
            self.assertEqual(MovieWatchEvent.objects.get().rating, value * 2)

    def test_bad_csv_rating_is_missing(self):
        for value in ("", "text", "NaN", "inf", "-Infinity", -1, 0, 0.49, 4.25, 5.01):
            with self.subTest(value=value):
                self.assertIsNone(self.diary(value)[0].rating)

    @patch("tracker.views._queue_watched_refresh")
    def test_watched_accepts_limits_strings_halves_and_null(self, refresh):
        for value in (None, 1, 10, 7.5, "8.5"):
            UserMovieData.objects.all().delete()
            MovieWatchEvent.objects.all().delete()
            response = APIClient().post("/api/watched/999/", {"rating": value}, format="json")
            self.assertEqual(response.status_code, 200, response.content)
            expected = None if value is None else float(value)
            self.assertEqual(UserMovieData.objects.get().rating, expected)
            self.assertEqual(MovieWatchEvent.objects.get().rating, expected)

    @patch("tracker.views._queue_watched_refresh")
    def test_invalid_watched_rating_writes_nothing(self, refresh):
        for value in (0, 0.99, 10.01, True, False, "NaN", "inf", "-Infinity", "bad", "", [], {}, 10**400):
            with self.subTest(value=value):
                response = APIClient().post("/api/watched/999/", {"rating": value}, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertFalse(UserMovieData.objects.exists())
                self.assertFalse(MovieWatchEvent.objects.exists())
                refresh.assert_not_called()
