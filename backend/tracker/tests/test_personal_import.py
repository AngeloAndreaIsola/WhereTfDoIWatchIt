"""Importing a person's own list of titles. All titles are invented."""
import time
from datetime import date
from unittest.mock import Mock, patch

import requests
from django.apps import apps
from django.core import signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from tracker.models import ApiCallCounter, Movie, MovieWatchEvent, RefreshRequest, UserMovieData, WatchlistItem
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

    def confirm(self, *items, kind="list"):
        body = [
            {"row": i, "tmdb_id": tmdb_id, "content_type": content_type}
            for i, (tmdb_id, content_type) in enumerate(items, start=1)
        ]
        return self.api.post(f"{BASE}confirm/", {"kind": kind, "items": body}, format="json")

    def undo(self, receipt):
        return self.api.post(f"{BASE}undo/", {"undo_receipt": receipt}, format="json")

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
        self.shows = [show(12, "Paper Lantern", 2004)]
        result = self.match(("Paper Lantern", 1999), content_type="all").data["results"][0]
        self.assertEqual((result["status"], result["candidates"][0]["content_type"]), ("found", "movie"))
        self.shows = [show(12, "Paper Lantern")]
        result = self.match(("Paper Lantern", 1999), content_type="all").data["results"][0]
        self.assertEqual(result["status"], "choose")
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
        self.assertEqual(self.preview("Paper Lantern", kind="other").data, {"error": "unsupported_kind"})
        self.assertEqual(self.preview(b"PK\x03\x04").status_code, 400)
        self.assertEqual(self.match(*[("Paper Lantern", None)] * 11).data, {"error": "invalid_group"})
        self.assertEqual(self.match(("Paper Lantern", "1999")).data, {"error": "invalid_row"})
        self.get.assert_not_called()


class ConfirmAndUndoTests(PersonalImportCase):
    def setUp(self):
        super().setUp()
        self.details = {
            "movie/11": film(11, "Paper Lantern", 1999), "tv/11": show(11, "Tin Harbour", 2001),
            "movie/12": film(12, "Glass Orchard", 2004),
        }

    def statuses(self, response):
        return [result["status"] for result in response.data["results"]]

    def test_confirm_adds_the_chosen_type_only(self):
        response = self.confirm((11, "series"))
        self.assertEqual(self.statuses(response), ["added"])
        entry = WatchlistItem.objects.select_related("movie").get()
        self.assertEqual(
            (entry.source, entry.user_id, entry.movie.content_type, entry.movie.title),
            ("personal_import", 1, "series", "Tin Harbour"),
        )
        self.assertEqual(RefreshRequest.objects.filter(movie=entry.movie).count(), 1)
        self.assertFalse(UserMovieData.objects.exists())
        self.assertEqual((self.get.call_count, self.used()), (1, 1))
        body = {"kind": "list", "items": [{"row": 1, "tmdb_id": 12}]}
        response = self.api.post(f"{BASE}confirm/", body, format="json")
        self.assertEqual((response.status_code, response.data), (400, {"error": "invalid_content_type"}))

    def test_second_import_changes_nothing(self):
        self.confirm((11, "movie"), (11, "series"))
        before = list(WatchlistItem.objects.order_by("pk").values())
        response = self.confirm((11, "movie"), (11, "series"))
        self.assertEqual(self.statuses(response), ["already_there"] * 2)
        self.assertIsNone(response.data["undo_receipt"])
        self.assertEqual(before, list(WatchlistItem.objects.order_by("pk").values()))
        self.assertEqual(self.used(), 2)  # Known titles cost no request.

    def test_existing_entry_is_kept(self):
        movie = Movie.objects.create(tmdb_id=11, content_type="movie", title="My own name")
        WatchlistItem.objects.create(user_id=1, movie=movie, source="manual")
        UserMovieData.objects.create(user_id=1, movie=movie, rating=8, review="Mine")
        tables = (WatchlistItem, UserMovieData, Movie)
        before = [list(model.objects.values()) for model in tables]
        self.assertEqual(self.statuses(self.confirm((11, "movie"))), ["already_there"])
        self.assertEqual(before, [list(model.objects.values()) for model in tables])
        self.get.assert_not_called()

    def test_one_failure_or_limit_keeps_the_others(self):
        self.details["movie/12"] = film(99, "Another Title")
        response = self.confirm((12, "movie"), (11, "movie"))
        self.assertEqual(self.statuses(response), ["failed", "added"])
        with patch.object(personal_import, "TMDB_DAILY_LIMIT", 2):
            response = self.confirm((11, "series"), (11, "movie"))
        self.assertEqual(self.statuses(response), ["limit_reached", "already_there"])
        self.assertEqual((self.get.call_count, self.used()), (2, 2))

    def test_undo_removes_only_this_import(self):
        old = Movie.objects.create(tmdb_id=12, content_type="movie", title="Glass Orchard")
        kept = WatchlistItem.objects.create(user_id=1, movie=old, source="manual")
        receipt = self.confirm((11, "movie"), (12, "movie"), (11, "series")).data["undo_receipt"]
        # Removed and added again by hand: no longer this import's entry.
        WatchlistItem.objects.get(movie__content_type="series").delete()
        series = Movie.objects.get(content_type="series")
        again = WatchlistItem.objects.create(user_id=1, movie=series, source="manual")
        self.assertEqual(self.undo(receipt).data, {"removed_count": 1, "kept_count": 1})
        self.assertEqual(set(WatchlistItem.objects.values_list("pk", flat=True)), {kept.pk, again.pk})
        self.assertEqual(self.undo(receipt).data, {"removed_count": 0, "kept_count": 1})
        self.assertEqual(Movie.objects.count(), 3)

    def test_altered_receipt_is_refused(self):
        receipt = self.confirm((11, "movie")).data["undo_receipt"]
        entry = WatchlistItem.objects.get()
        forged = signing.dumps({"user": 1, "watchlist": [[entry.pk, entry.movie_id]]}, salt="other")
        other = signing.dumps(
            {"user": 2, "watchlist": [[entry.pk, entry.movie_id]]}, salt=personal_import.RECEIPT_SALT,
        )
        for bad in ("x" + receipt, receipt[:-1], forged, other, "", None, 5, ["a"]):
            with self.subTest(receipt=bad):
                response = self.undo(bad)
                self.assertEqual((response.status_code, response.data), (400, {"error": "invalid_receipt"}))
        with patch("django.core.signing.time.time", return_value=time.time() + 8 * 86_400):
            self.assertEqual(self.undo(receipt).data, {"error": "receipt_expired"})
        self.assertEqual(WatchlistItem.objects.count(), 1)

    def test_titles_never_logged(self):
        error = requests.HTTPError("refused: https://example.test/?query=Paper+Lantern&api_key=hidden")
        self.get.side_effect = error
        with self.assertLogs(level="DEBUG") as logs:
            self.preview("Paper Lantern")
            self.match(("Paper Lantern", 1999))
            self.confirm((11, "movie"))
        output = "\n".join(logs.output)
        self.assertIn("personal_import_lookup_failed error=HTTPError", output)
        self.assertIn("personal_import_confirm_failed error=HTTPError", output)
        for secret in ("Lantern", "hidden", "example.test"):
            self.assertNotIn(secret, output)


class HistoryTests(PersonalImportCase):
    def setUp(self):
        super().setUp()
        self.movie = Movie.objects.create(tmdb_id=11, content_type="movie", title="Tin Orchard")

    def history(self, dates):
        item = {"row": 1, "tmdb_id": 11, "content_type": "movie", "dates": dates}
        return self.api.post(f"{BASE}confirm/", {"kind": "history", "items": [item]}, format="json").data

    def test_history_keeps_file_dates(self):
        csv = "Title,Date\nTin Orchard,2010-03-04\nTIN orchard,2009-01-02\n"
        data = self.preview(csv, "history").data
        self.assertEqual(data["duplicate_count"], 1)
        row, = data["rows"]
        self.assertEqual(row["lines"], [1, 2])
        self.assertCountEqual(row["dates"], ["2010-03-04", "2009-01-02"])
        self.assertFalse(UserMovieData.objects.exists())
        self.get.assert_not_called()
        receipt = self.history(row["dates"])["undo_receipt"]
        personal = UserMovieData.objects.get()
        self.assertTrue(personal.is_watched)
        self.assertEqual(personal.watched_date, date(2010, 3, 4))
        events = MovieWatchEvent.objects.all()
        self.assertCountEqual([e.watched_date.isoformat() for e in events], row["dates"])
        self.assertTrue(all(e.rating is None and not e.review for e in events))
        self.assertFalse(WatchlistItem.objects.exists())
        self.assertEqual(RefreshRequest.objects.count(), 1)
        self.undo(receipt)
        self.assertFalse(MovieWatchEvent.objects.exists())
        self.assertFalse(UserMovieData.objects.filter(is_watched=True).exists())

    def test_unclear_date_is_not_imported(self):
        csv = "Title,Date\nTin Orchard,03/04/10\nTin Orchard,\nTin Orchard,2010-02-29"
        data = self.preview(csv, "history").data
        self.assertEqual(data["rows"], [])
        self.assertEqual([r["line"] for r in data["rejected"]], [1, 2, 3])
        for dates in (None, [], [None], ["20100304"], ["2010-02-29"], ["03/04/10"], ["2010-03-04"] * 401):
            self.assertEqual(self.history(dates), {"error": "invalid_dates"})
        self.assertFalse(MovieWatchEvent.objects.exists())
        self.assertFalse(UserMovieData.objects.exists())

    def test_existing_rating_and_date_are_kept(self):
        WatchlistItem.objects.create(movie=self.movie, source="manual")
        before = WatchlistItem.objects.values().get()
        personal = UserMovieData.objects.create(
            movie=self.movie, rating=7, review="Mine", watched_date=date(2001, 4, 5), letterboxd_uri="old",
        )
        receipt = self.history(["2010-03-04"])["undo_receipt"]
        personal.refresh_from_db()
        self.assertTrue(personal.is_watched)
        self.assertEqual((personal.rating, personal.review, personal.letterboxd_uri), (7, "Mine", "old"))
        self.assertEqual(personal.watched_date, date(2001, 4, 5))
        self.undo(receipt)
        personal.refresh_from_db()
        self.assertFalse(personal.is_watched)
        self.assertEqual(personal.watched_date, date(2001, 4, 5))
        self.assertEqual(before, WatchlistItem.objects.values().get())

    def test_same_day_is_not_added_twice(self):
        event = MovieWatchEvent.objects.create(movie=self.movie, watched_date=date(2011, 1, 1),
                                               rating=6, review="Mine", letterboxd_uri="old")
        before = MovieWatchEvent.objects.values().get()
        dates = ["2010-03-04", "2010-03-04", "2011-01-01"]
        self.history(dates)
        self.assertEqual(MovieWatchEvent.objects.count(), 2)
        self.assertEqual(MovieWatchEvent.objects.values().get(pk=event.pk), before)
        personal = UserMovieData.objects.values().get()
        self.assertEqual(personal["watched_date"], date(2010, 3, 4))
        self.assertIsNone(self.history(dates)["undo_receipt"])
        self.assertEqual(personal, UserMovieData.objects.values().get())

    def test_unmarked_title_stays_unmarked(self):
        self.history(["2010-03-04"])
        UserMovieData.objects.update(is_watched=False)
        self.assertIsNone(self.history(["2010-03-04"])["undo_receipt"])
        self.assertFalse(UserMovieData.objects.get().is_watched)

    def test_undo_keeps_later_rating(self):
        receipt = self.history(["2010-03-04", "2010-03-05"])["undo_receipt"]
        UserMovieData.objects.update(rating=8)
        MovieWatchEvent.objects.filter(watched_date="2010-03-04").update(review="Mine")
        self.assertEqual(self.undo(receipt).data, {"removed_count": 1, "kept_count": 2})
        self.assertEqual(MovieWatchEvent.objects.get().review, "Mine")
        personal = UserMovieData.objects.get()
        self.assertEqual((personal.rating, personal.is_watched, personal.watched_date), (8, True, date(2010, 3, 5)))

    def test_history_size_and_privacy(self):
        self.assertEqual(self.preview(b"x" * (2 * 1024 * 1024 + 1), "history").status_code, 413)
        with self.assertLogs("tracker", level="WARNING") as logs:
            self.preview("Title,Date\nTin Orchard,2010-03-04", "history")
            with patch.object(personal_import, "_own_title", side_effect=ValueError("Tin Orchard 2010-03-04")):
                self.assertEqual(self.history(["2010-03-04"])["results"][0]["status"], "failed")
        self.assertNotIn("Orchard", str(logs.output))
        self.assertNotIn("2010", str(logs.output))
