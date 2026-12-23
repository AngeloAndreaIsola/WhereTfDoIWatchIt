"""#112 — the Movie admin is view-only; every write path is refused."""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from tracker.models import (
    Movie, MovieIdentityAudit, MovieIdentityRevision, UserMovieData, WatchlistItem,
)
from tracker.services.identity_revisions import (
    capture_current_revision, current_revision, retire_current_revision,
)


@override_settings(STORAGES={
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
})
class MovieAdminTests(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")
        self.hidden = Movie.objects.create(tmdb_id=555, title="Hidden", is_quarantined=True)
        current_revision(self.movie)
        WatchlistItem.objects.create(movie=self.movie, user_id=1, source="manual")
        UserMovieData.objects.create(movie=self.movie, user_id=1, rating=3.5)
        MovieIdentityAudit.objects.create(
            movie=self.movie, movie_pk=self.movie.pk, operation="update", changes={},
        )
        self.client.force_login(
            User.objects.create_superuser("admin", "admin@example.test", "password"),
        )
        for target in ("tracker.services.tmdb.TMDbClient.details",
                       "tracker.services.tmdb.TMDbClient.search"):
            patcher = patch(target)
            self.addCleanup(patcher.stop)
            mock = patcher.start()
            self.addCleanup(mock.assert_not_called)

    def stored(self):
        return [
            list(model.objects.order_by("pk").values())
            for model in (
                Movie, MovieIdentityRevision, MovieIdentityAudit,
                WatchlistItem, UserMovieData,
            )
        ]

    def form(self, **overrides):
        return {
            "tmdb_id": 999, "title": "Placeholder", "content_type": "movie", "year": "",
            "poster_path": "", "overview": "", "genres": "[]", "genre_ids": "[]",
            "cast": "[]", "seasons_data": "[]", "runtime_minutes": "", "tmdb_rating": "",
            "_save": "Save", **overrides,
        }

    def change_url(self, movie):
        return reverse("admin:tracker_movie_change", args=[movie.pk])

    def assert_refused(self, url, data):
        before = self.stored()
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.stored(), before)

    def test_records_can_be_viewed_but_offer_no_write_controls(self):
        response = self.client.get(self.change_url(self.movie))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Placeholder")
        for control in ('name="tmdb_id"', 'name="title"', 'name="_save"',
                        "deletelink", "link-tmdb"):
            self.assertNotContains(response, control)

        changelist = self.client.get(reverse("admin:tracker_movie_changelist"))
        self.assertEqual(changelist.status_code, 200)
        # The sidebar offers "add" for other models, so match the Movie add URL.
        for control in ('name="action"', reverse("admin:tracker_movie_add"), "link-tmdb"):
            self.assertNotContains(changelist, control)

    def test_tampered_change_submissions_are_refused(self):
        tampering = {
            "tmdb_id": {"tmdb_id": 164},
            "content_type": {"content_type": "series"},
            "title": {"title": "Mine"},
            "save_as_new": {"tmdb_id": 164, "_saveasnew": "1"},
        }
        for name, overrides in tampering.items():
            with self.subTest(tampered=name):
                self.assert_refused(self.change_url(self.movie), self.form(**overrides))

    def test_stale_submission_after_a_relink_is_refused(self):
        stale = self.form(title="Mine")
        retire_current_revision(self.movie)
        Movie.objects.filter(pk=self.movie.pk).update(tmdb_id=164)
        capture_current_revision(Movie.objects.get(pk=self.movie.pk))

        self.assert_refused(self.change_url(self.movie), stale)

    def test_quarantine_cannot_be_lifted(self):
        self.assert_refused(
            self.change_url(self.hidden),
            self.form(tmdb_id=555, title="Hidden", is_quarantined=""),
        )

    def test_add_is_refused(self):
        url = reverse("admin:tracker_movie_add")
        self.assertEqual(self.client.get(url).status_code, 403)
        for tmdb_id in (164, 999):
            with self.subTest(tmdb_id=tmdb_id):
                self.assert_refused(url, self.form(tmdb_id=tmdb_id))

    def test_delete_is_refused(self):
        url = reverse("admin:tracker_movie_delete", args=[self.movie.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assert_refused(url, {"post": "yes"})

    def test_bulk_delete_does_nothing(self):
        before = self.stored()

        response = self.client.post(reverse("admin:tracker_movie_changelist"), {
            "action": "delete_selected", "index": "0", "post": "yes",
            "_selected_action": [self.movie.pk, self.hidden.pk],
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.stored(), before)

    def test_link_tool_is_disabled(self):
        url = reverse("admin:movie-link-tmdb", args=[self.movie.pk])
        before = self.stored()
        requests = {
            "open": lambda: self.client.get(url),
            "link": lambda: self.client.post(
                url, {"movie_id": self.movie.pk, "tmdb_id": "164", "link_btn": "1"},
            ),
            "search": lambda: self.client.post(
                url, {"movie_id": self.movie.pk, "q": "Heat", "search_btn": "1"},
            ),
        }
        for name, send in requests.items():
            with self.subTest(request=name):
                response = send()

                self.assertContains(response, "is disabled", status_code=403)
                for control in ('name="link_btn"', 'name="search_btn"', 'name="tmdb_id"'):
                    self.assertNotContains(response, control, status_code=403)

        self.assertEqual(self.stored(), before)
