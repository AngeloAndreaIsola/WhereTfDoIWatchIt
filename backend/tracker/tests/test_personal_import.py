"""Importing a person's own list of titles. All titles are invented."""
from unittest.mock import Mock, patch

import requests
from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from tracker.models import ApiCallCounter, Movie, UserMovieData, WatchlistItem
from tracker.services import personal_import
from tracker.services.watch_intention_preview import MAX_BYTES

BASE = "/api/importers/personal/"


def film(tmdb_id, title, year=None):
    return {"id": tmdb_id, "title": title, "release_date": f"{year}-01-02" if year else ""}


def show(tmdb_id, title, year=None):
    return {"id": tmdb_id, "name": title, "first_air_date": f"{year}-01-02" if year else ""}


class PersonalImportCase(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.films, self.shows, self.details = [], [], {}
        self.get = self.enterContext(
            patch("tracker.services.tmdb.requests.get", side_effect=self.tmdb)
        )

    def tmdb(self, url, **_kwargs):
        path = url.split("/3/", 1)[1]
        body = {"search/movie": {"results": self.films}, "search/tv": {"results": self.shows}}
        return Mock(json=Mock(return_value=body.get(path) or self.details.get(path)))

    def preview(self, text, kind="list"):
        data = text if isinstance(text, bytes) else text.encode()
        upload = SimpleUploadedFile("list.txt", data, content_type="text/plain")
        return self.api.post(f"{BASE}preview/", {"file": upload, "kind": kind}, format="multipart")

    def match(self, *titles, content_type="movie"):
        rows = [{"row": i, "title": t, "year": y} for i, (t, y) in enumerate(titles, start=1)]
        return self.api.post(
            f"{BASE}match/", {"content_type": content_type, "rows": rows}, format="json",
        )

    def used(self):
        counter = ApiCallCounter.objects.filter(service=personal_import.TMDB_BUDGET).first()
        return counter.count if counter else 0


class PreviewAndMatchTests(PersonalImportCase):
    def test_preview_writes_nothing(self):
        models = [m for m in apps.get_models() if m._meta.managed and not m._meta.proxy]
        before = {m: m.objects.count() for m in models if hasattr(m, "objects")}
        response = self.preview("Paper Lantern\nPAPER  lantern\nhttps://example.test/a\n\nTin Harbour")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {
            "rows": [
                {"row": 1, "lines": [1, 2], "title": "Paper Lantern", "year": None},
                {"row": 2, "lines": [5], "title": "Tin Harbour", "year": None},
            ],
            "rejected": [{"line": 3, "reason": "url_only_unsupported"}],
            "duplicate_count": 1,
        })
        self.assertEqual(before, {m: m.objects.count() for m in before})
        self.get.assert_not_called()

    def test_year_and_list_number_are_read(self):
        rows = self.preview("1. Paper Lantern (1999)\n2) Tin (2001) Harbour\n").data["rows"]
        self.assertEqual(
            [(row["title"], row["year"]) for row in rows],
            [("Paper Lantern", 1999), ("Tin (2001) Harbour", None)],
        )
        # One line without a number means the numbers belong to the titles.
        rows = self.preview("7. Paper Lantern\nTin Harbour (0001)").data["rows"]
        self.assertEqual(
            [(row["title"], row["year"]) for row in rows],
            [("7. Paper Lantern", None), ("Tin Harbour (0001)", None)],
        )

    def test_missing_result_year_needs_choice(self):
        self.films = [film(11, "Paper Lantern")]
        result = self.match(("Paper Lantern", 1999)).data["results"][0]
        self.assertEqual((result["status"], result["reason"]), ("choose", "result_year_missing"))
        self.films = [film(11, "Paper Lantern", 2004)]
        self.assertEqual(self.match(("Paper Lantern", 1999)).data["results"][0]["status"], "choose")
        self.films = [film(11, "Páper  lantern", 1999), film(12, "Paper Lantern", 2004)]
        result = self.match(("Paper Lantern", 1999)).data["results"][0]
        self.assertEqual((result["status"], result["candidates"][0]["tmdb_id"]), ("found", 11))
        self.films = [film(12, "Paper Lantern Returns", 1999)]
        self.assertEqual(self.match(("Paper Lantern", 1999)).data["results"][0]["status"], "choose")
        self.films = []
        self.assertEqual(self.match(("Paper Lantern", 1999)).data["results"][0]["status"], "not_found")

    def test_film_and_series_never_mix(self):
        movie = Movie.objects.create(tmdb_id=11, content_type="movie", title="Paper Lantern")
        WatchlistItem.objects.create(user_id=1, movie=movie, source="manual")
        UserMovieData.objects.create(user_id=1, movie=movie, is_watched=True)
        self.films, self.shows = [film(11, "Paper Lantern", 1999)], [show(11, "Paper Lantern", 1999)]
        result = self.match(("Paper Lantern", 1999), content_type="all").data["results"][0]
        self.assertEqual((result["status"], result["reason"]), ("choose", "exact_title_type_collision"))
        self.assertEqual(
            [(c["content_type"], c["in_watchlist"], c["is_watched"]) for c in result["candidates"]],
            [("movie", True, True), ("series", False, False)],
        )
        result = self.match(("Paper Lantern", 1999), content_type="series").data["results"][0]
        self.assertEqual([c["content_type"] for c in result["candidates"]], ["series"])
        self.assertEqual(self.match(("Paper Lantern", None), content_type=None).status_code, 400)

    def test_limit_leaves_rows_not_looked_up(self):
        self.films = [film(11, "Paper Lantern", 1999)]
        with patch.object(personal_import, "TMDB_DAILY_LIMIT", 3):
            data = self.match(*[("Paper Lantern", 1999)] * 3, content_type="all").data
        self.assertEqual([r["status"] for r in data["results"]], ["found", "not_looked_up", "not_looked_up"])
        self.assertTrue(data["limit_reached"])
        self.assertEqual((self.get.call_count, self.used()), (3, 3))

    def test_every_request_is_counted_before_it_is_made(self):
        counted = []

        def refuse(*_args, **_kwargs):
            counted.append(self.used())
            raise requests.ConnectionError("refused")

        self.get.side_effect = refuse
        data = self.match(("Paper Lantern", None), ("Tin Harbour", None)).data
        self.assertEqual(counted, [1])  # Nothing retries after TMDb refuses.
        self.assertEqual([r["status"] for r in data["results"]], ["not_looked_up"] * 2)
        self.assertFalse(data["limit_reached"])

    def test_large_file_is_refused(self):
        response = self.preview(b"a" * (MAX_BYTES + 1))
        self.assertEqual((response.status_code, response.data), (413, {"error": "file_too_large"}))
        with patch("tracker.views_personal_import.personal_import.preview_list") as read:
            response = self.preview(b"a" * (MAX_BYTES * 2))
        self.assertEqual(response.status_code, 413)
        read.assert_not_called()

    def test_bad_requests_are_refused(self):
        self.assertEqual(self.preview("Paper Lantern", kind="history").data, {"error": "unsupported_kind"})
        self.assertEqual(self.preview(b"PK\x03\x04").status_code, 400)
        self.assertEqual(self.match(*[("Paper Lantern", None)] * 11).data, {"error": "invalid_group"})
        self.assertEqual(self.match(("Paper Lantern", "1999")).data, {"error": "invalid_row"})
        self.get.assert_not_called()
