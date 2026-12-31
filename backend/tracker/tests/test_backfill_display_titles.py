"""The backfill_display_titles command (#156). Offline only."""

from io import StringIO
from unittest.mock import MagicMock, patch

import requests
from django.core.management import call_command
from django.core.management.base import CommandError
from django.forms.models import model_to_dict
from django.test import TestCase, override_settings
from django.utils import timezone

from tracker.models import Movie, MovieIdentityRevision

KEY = "0123456789abcdef0123456789abcdef"


def _answer(tmdb_id, **fields):
    response = MagicMock(status_code=200)
    response.json.return_value = {
        "id": tmdb_id, "title": f"English {tmdb_id}", "name": f"English {tmdb_id}",
        "original_title": f"Originale {tmdb_id}", "original_name": f"Originale {tmdb_id}",
        "original_language": "it", "overview": "From TMDb", "poster_path": "/new.jpg",
        "translations": {"translations": [
            {"iso_639_1": "nl", "iso_3166_1": "NL",
             "data": {"title": f"Titel {tmdb_id}", "name": f"Titel {tmdb_id}"}},
        ]},
        **fields,
    }
    return response


def _error(status, **headers):
    response = MagicMock(status_code=status, headers=headers)
    response.raise_for_status.side_effect = requests.HTTPError(
        f"{status} for url: https://api.themoviedb.org/3/movie/1?api_key={KEY}", response=response,
    )
    return response


@override_settings(TMDB_API_KEY=KEY)
class BackfillDisplayTitlesTests(TestCase):
    def setUp(self):
        self.get = self._patch("tracker.services.tmdb.requests.get")
        self.get.side_effect = lambda url, **kwargs: _answer(int(url.rsplit("/", 1)[1]))
        self.sleep = self._patch("tracker.management.commands.backfill_display_titles.time.sleep")

    def _patch(self, target):
        patcher = patch(target)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def _movies(self, count, **fields):
        return [
            Movie.objects.create(tmdb_id=number, title=f"Stored {number}", **fields)
            for number in range(1, count + 1)
        ]

    def _run(self, *args, stops=False):
        output = StringIO()
        if stops:
            with self.assertRaises(CommandError) as caught:
                call_command("backfill_display_titles", *args, stdout=output, stderr=output)
            output.write(str(caught.exception))
        else:
            call_command("backfill_display_titles", *args, stdout=output, stderr=output)
        self.assertNotIn(KEY, output.getvalue())
        return output.getvalue()

    def _fetched(self):
        return list(
            Movie.objects.filter(titles_fetched_at__isnull=False)
            .order_by("tmdb_id").values_list("tmdb_id", flat=True)
        )

    def test_preview_makes_no_request_and_writes_nothing(self):
        self._movies(3)

        output = self._run()

        self.assertIn("pending=3", output)
        self.get.assert_not_called()
        self.assertEqual(self._fetched(), [])
        self.assertFalse(MovieIdentityRevision.objects.exists())

    def test_apply_writes_only_the_display_titles(self):
        film = self._movies(1, overview="Mine")[0]
        series = Movie.objects.create(tmdb_id=2, title="Stored 2", content_type="series")
        before = [model_to_dict(film), model_to_dict(series)]

        output = self._run("--apply")

        film.refresh_from_db()
        series.refresh_from_db()
        self.assertIn("updated=2", output)
        self.assertEqual([model_to_dict(film), model_to_dict(series)], before)
        self.assertEqual(film.original_title, "Originale 1")
        self.assertEqual(film.english_title, "English 1")
        self.assertEqual(series.translated_titles, {"nl-NL": "Titel 2"})
        self.assertEqual(
            [call.args[0].rsplit("/", 2)[1] for call in self.get.call_args_list], ["movie", "tv"],
        )

    def test_limited_runs_resume_where_the_last_one_ended(self):
        self._movies(3)

        self._run("--apply", "--limit", "2")
        self.assertEqual(self._fetched(), [1, 2])
        self._run("--apply", "--limit", "2")

        self.assertEqual(self._fetched(), [1, 2, 3])
        self.assertEqual(self.get.call_count, 3)

    def test_quarantined_and_non_tmdb_titles_are_never_requested(self):
        Movie.objects.create(tmdb_id=5, title="Quarantined", is_quarantined=True)
        Movie.objects.create(tmdb_id=-7, title="Local only")
        Movie.objects.create(tmdb_id=0, title="No identity")

        self.assertIn("pending=0", self._run("--apply"))

        self.get.assert_not_called()

    def test_every_request_waits_for_the_rate_limit(self):
        self._movies(3)

        self._run("--apply")

        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [0.25] * 3)

    def test_rate_limit_waits_as_told_and_retries_the_title(self):
        self._movies(1)
        self.get.side_effect = [_error(429, **{"Retry-After": "7"}), _answer(1)]

        output = self._run("--apply")

        self.assertIn(7, [call.args[0] for call in self.sleep.call_args_list])
        self.assertIn("updated=1", output)
        self.assertEqual(self._fetched(), [1])

    def test_long_or_repeated_rate_limits_stop_the_run(self):
        self._movies(2)
        for headers, requests_made in (({"Retry-After": "7200"}, 1), ({"Retry-After": "1"}, 3)):
            with self.subTest(headers=headers):
                self.get.reset_mock()
                self.get.side_effect = lambda url, **kwargs: _error(429, **headers)

                self.assertIn("rate limit", self._run("--apply", stops=True))

                self.assertEqual(self.get.call_count, requests_made)
                self.assertNotIn(7200, [call.args[0] for call in self.sleep.call_args_list])

    def test_single_failure_is_reported_and_the_run_continues(self):
        self._movies(3)
        self.get.side_effect = [_answer(1), _error(500), _answer(3)]

        output = self._run("--apply")

        self.assertIn("tmdb_id=2", output)
        self.assertIn("HTTP 500", output)
        self.assertIn("updated=2 unchanged=0 skipped=0 failed=1", output)
        self.assertEqual(self._fetched(), [1, 3])

    def test_answer_without_translations_stays_pending(self):
        self._movies(1)
        self.get.side_effect = [_answer(1, translations=None)]

        self.assertIn("failed=1", self._run("--apply"))

        self.assertEqual(self._fetched(), [])

    def test_repeated_failures_stop_the_run_with_its_counts(self):
        self._movies(8)
        self.get.side_effect = requests.ConnectionError(f"api_key={KEY}")

        output = self._run("--apply", stops=True)

        self.assertEqual(self.get.call_count, 5)
        self.assertIn("failed=5", output)

    def test_titles_missing_at_tmdb_do_not_stop_the_run(self):
        self._movies(7)
        self.get.side_effect = [_error(404) for _ in range(6)] + [_answer(7)]

        self.assertIn("updated=1 unchanged=0 skipped=0 failed=6", self._run("--apply"))

    def test_title_quarantined_during_the_fetch_is_not_written(self):
        movie = self._movies(1)[0]

        def quarantine(url, **kwargs):
            Movie.objects.filter(pk=movie.pk).update(is_quarantined=True)
            return _answer(1)

        self.get.side_effect = quarantine

        self.assertIn("skipped=1", self._run("--apply"))

        self.assertEqual(self._fetched(), [])

    def test_title_filled_by_the_app_during_the_run_is_not_requested(self):
        second = self._movies(2)[1]

        def fill_second(url, **kwargs):
            Movie.objects.filter(pk=second.pk).update(titles_fetched_at=timezone.now())
            return _answer(1)

        self.get.side_effect = fill_second

        self.assertIn("updated=1 unchanged=0 skipped=1", self._run("--apply"))

        self.assertEqual(self.get.call_count, 1)

    def test_invalid_limit_and_missing_key_are_refused(self):
        self._movies(1)
        self._run("--limit", "0", stops=True)
        with override_settings(TMDB_API_KEY=""):
            self._run("--apply", stops=True)
        self.get.assert_not_called()
