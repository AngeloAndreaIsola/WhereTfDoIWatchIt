"""Moving a title stored under the wrong media type. TMDb is always mocked."""
import json
from io import StringIO
from unittest.mock import patch

import requests
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from tracker.models import (
    Movie, MovieIdentityAudit, MovieIdentityRevision, MovieWatchEvent, RefreshRequest,
    RefreshRequestStatus, UserMovieData, WatchlistItem,
)
from tracker.services.identity_revisions import current_revision, current_revision_id
from tracker.services.tmdb import TMDbItem
from tracker.tests.availability_factories import local_offer
from tracker.tests.test_repair_command import _target_token

CLIENT = "tracker.management.commands.repair_content_type.TMDbClient"


def sopranos(**overrides):
    return TMDbItem(**{
        "tmdb_id": 1398, "title": "The Sopranos", "year": 1999, "content_type": "series",
        "overview": "A mob boss.", "genres": [{"id": 18, "name": "Drama"}], "genre_ids": [18],
        "director": ["David Chase"], "rating": 8.6, "original_title": "The Sopranos",
        "seasons_data": [{"season_number": 1, "episode_count": 13, "name": "Season 1"}],
        "original_language": "en", "english_title": "The Sopranos",
        "translated_titles": {"it-IT": "I Soprano"}, **overrides,
    })


class RepairContentTypeTests(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(
            tmdb_id=1398, title="I Soprano", year=1979, overview="Three men enter the Zone.",
            director=["Andrei Tarkovsky"], cast=[{"id": 1, "name": "Alexander Kaidanovsky"}],
            genres=[{"id": 878, "name": "Science Fiction"}], genre_ids=[878], poster_path="/zone.jpg", runtime_minutes=162,
            canonical_title="Stalker", english_title="Stalker", titles_fetched_at=timezone.now(),
        )
        self.old_revision = current_revision(self.movie, lock=True)

    def run_command(self, *extra, details=None, error=None, ids=None):
        out = StringIO()
        with patch(CLIENT) as client:
            client.return_value.details.side_effect = [sopranos() if details is None else details] * 3
            args = ("repair_content_type", "--to", "series", "--movie-id", *map(str, ids or [self.movie.pk]), *extra)
            if error:
                with self.assertRaisesMessage(CommandError, error):
                    call_command(*args, stdout=out)
            else:
                call_command(*args, stdout=out)
        self.client_mock = client
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def apply(self, **kwargs):
        return self.run_command("--apply", "--confirm-target", _target_token(), **kwargs)

    def assertUntouched(self, before):
        self.assertEqual(Movie.objects.values().get(pk=self.movie.pk), before)
        self.assertFalse(MovieIdentityAudit.objects.exists())
        self.assertEqual(current_revision_id(self.movie.pk), self.old_revision.pk)

    def stored(self):
        return Movie.objects.values().get(pk=self.movie.pk)

    def test_preview_writes_nothing(self):
        before = self.stored()
        [line] = self.run_command()
        self.assertEqual((line["status"], line["tmdb_title"]), ("would_change", "The Sopranos"))
        self.assertUntouched(before)

    def test_preview_does_not_create_a_missing_revision(self):
        MovieIdentityRevision.objects.all().delete()
        self.run_command()
        self.assertFalse(MovieIdentityRevision.objects.exists())

    def test_apply_needs_the_exact_target(self):
        before = self.stored()
        self.run_command("--apply", "--confirm-target", "other@host", error="exact target token")
        self.client_mock.return_value.details.assert_not_called()
        self.assertUntouched(before)

    def test_apply_replaces_the_type_and_all_metadata_and_keeps_user_state(self):
        WatchlistItem.objects.create(movie=self.movie, user_id=1)
        UserMovieData.objects.create(movie=self.movie, user_id=1, rating=9)
        MovieWatchEvent.objects.create(movie=self.movie, user_id=1, watched_date="2026-01-02")
        pending = RefreshRequest.objects.create(movie=self.movie, identity_revision=self.old_revision)
        [line] = self.apply()
        self.assertEqual(line["status"], "changed")
        self.client_mock.return_value.details.assert_called_once_with(1398, content_type="series")
        self.movie.refresh_from_db()
        self.assertEqual(
            (self.movie.tmdb_id, self.movie.content_type, self.movie.title, self.movie.title_is_override),
            (1398, "series", "I Soprano", False),
        )
        self.assertEqual(
            (self.movie.canonical_title, self.movie.year, self.movie.overview, self.movie.director,
             self.movie.tmdb_rating, self.movie.runtime_minutes, self.movie.poster_path),
            ("The Sopranos", 1999, "A mob boss.", ["David Chase"], 8.6, None, ""),
        )
        self.assertEqual(len(self.movie.seasons_data), 1)
        self.assertEqual((self.movie.cast, self.movie.genre_ids, self.movie.genres),
                         ([], [18], [{"id": 18, "name": "Drama"}]))
        self.assertEqual(MovieWatchEvent.objects.get().movie_id, self.movie.pk)
        self.assertEqual((self.movie.english_title, self.movie.translated_titles["it-IT"]), ("The Sopranos", "I Soprano"))
        self.assertIsNotNone(self.movie.titles_fetched_at)
        self.assertEqual(WatchlistItem.objects.get().movie_id, self.movie.pk)
        self.assertEqual(UserMovieData.objects.get().rating, 9)
        self.old_revision.refresh_from_db()
        self.assertIsNotNone(self.old_revision.retired_at)
        self.assertEqual(MovieIdentityRevision.objects.get(retired_at=None).content_type, "series")
        pending.refresh_from_db()
        self.assertEqual(pending.status, RefreshRequestStatus.BLOCKED)
        audit = MovieIdentityAudit.objects.get()
        self.assertEqual((audit.operation, audit.provenance), ("repair", "content_type_repair"))
        self.assertEqual(audit.changes["content_type"], {"old": "movie", "new": "series"})
        self.assertEqual(
            [audit.changes[field]["old"] for field in ("overview", "runtime_minutes", "english_title")],
            ["Three men enter the Zone.", 162, "Stalker"],
        )

        [again] = self.apply()
        self.assertEqual(again["status"], "already_correct")
        self.assertEqual(MovieIdentityAudit.objects.count(), 1)

    def test_a_different_title_is_refused(self):
        before = self.stored()
        [line] = self.apply(details=sopranos(translated_titles={}), error="1 refused")
        self.assertIn("not a TMDb title", line["reason"])
        self.assertUntouched(before)

    def test_unusable_answers_are_refused(self):
        before = self.stored()
        for answer in (
            requests.HTTPError("https://example.test/?api_key=secret"), sopranos(content_type="movie"),
            sopranos(tmdb_id=1399), sopranos(title=" "), sopranos(title="x" * 256),
        ):
            with self.subTest(answer=str(answer)[:80]):
                [line] = self.apply(details=answer, error="1 refused")
                self.assertNotIn("secret", line["reason"])
                self.assertUntouched(before)

    def test_override_existing_target_and_availability_are_refused(self):
        def override():
            Movie.objects.filter(pk=self.movie.pk).update(title_is_override=True)

        def twin():
            Movie.objects.create(tmdb_id=1398, title="The Sopranos", content_type="series")

        for prepare, reason in (
            (override, "user override"), (twin, "already exists"),
            (lambda: local_offer(self.movie, country="NL"), "offers"),
        ):
            with self.subTest(reason=reason):
                with transaction.atomic():
                    prepare()
                    before = self.stored()
                    [line] = self.apply(error="1 refused")
                    self.assertIn(reason, line["reason"])
                    self.client_mock.return_value.details.assert_not_called()
                    self.assertUntouched(before)
                    transaction.set_rollback(True)

    def test_an_edit_during_the_check_is_refused(self):
        def answer(*args, **kwargs):
            Movie.objects.filter(pk=self.movie.pk).update(title="Edited")
            return sopranos()

        with patch(CLIENT) as client, self.assertRaisesMessage(CommandError, "1 refused"):
            client.return_value.details.side_effect = answer
            call_command("repair_content_type", "--to", "series", "--movie-id", str(self.movie.pk),
                         "--apply", "--confirm-target", _target_token(), stdout=StringIO())
        self.assertEqual((self.stored()["title"], self.stored()["content_type"]), ("Edited", "movie"))
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_a_simultaneous_insert_of_the_target_is_a_refusal(self):
        before = self.stored()
        with patch.object(Movie, "save", side_effect=IntegrityError("duplicate key")):
            [line] = self.apply(error="1 refused")
        self.assertIn("another writer", line["reason"])
        self.assertUntouched(before)

    def test_a_film_stored_as_a_series_loses_its_seasons(self):
        film = Movie.objects.create(tmdb_id=77, title="Stalker", content_type="series",
                                    seasons_data=[{"season_number": 1}])
        with patch(CLIENT) as client:
            client.return_value.details.return_value = TMDbItem(
                tmdb_id=77, title="Stalker", year=1979, translated_titles={})
            call_command("repair_content_type", "--to", "movie", "--movie-id", str(film.pk),
                         "--apply", "--confirm-target", _target_token(), stdout=StringIO())
        film.refresh_from_db()
        self.assertEqual((film.content_type, film.year, film.seasons_data), ("movie", 1979, []))

    def test_one_refusal_does_not_stop_the_others(self):
        lines = self.apply(ids=[999999, self.movie.pk], error="1 refused")
        self.assertEqual([line["status"] for line in lines], ["refused", "changed"])
