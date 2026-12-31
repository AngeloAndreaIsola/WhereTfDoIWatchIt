"""The title each viewer is shown (#156). Offline only."""

from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from tracker import views
from tracker.models import Movie, MovieIdentityAudit, Preference, UserMovieData, WatchlistItem
from tracker.services.tmdb import TMDbItem
from tracker.tests import test_leaving_soon as leaving

ORIGINAL, ENGLISH, ITALIAN = "千と千尋の神隠し", "Spirited Away", "La città incantata"


def _titles(**fields):
    return {
        "tmdb_id": 129, "title": "Stored title", "year": 2001, "original_title": ORIGINAL,
        "original_language": "ja", "english_title": ENGLISH,
        "translated_titles": {"it-IT": ITALIAN, "nl-BE": "Reis BE"},
        "titles_fetched_at": timezone.now(), **fields,
    }


class DisplayTitlePickerTests(SimpleTestCase):
    def shown(self, mode="english", locale="en-US", **fields):
        from tracker.services.display_titles import display_title
        shown = {
            display_title(Movie(content_type=kind, **_titles(**fields)),
                          Preference(title_mode=mode, title_locale=locale))
            for kind in ("movie", "series")
        }
        self.assertEqual(len(shown), 1)
        return shown.pop()

    def test_each_mode(self):
        self.assertEqual(self.shown(), ENGLISH)
        self.assertEqual(self.shown("original"), ORIGINAL)
        self.assertEqual(self.shown("local", "it-IT"), ITALIAN)

    def test_local_falls_back_in_order(self):
        both = {"nl-SR": "Reis SR", "nl-BE": "Reis BE"}
        self.assertEqual(self.shown("local", "nl-NL", translated_titles=both), "Reis BE")
        self.assertEqual(self.shown("local", "ja-JP"), ORIGINAL)
        self.assertEqual(self.shown("local", "de-DE"), ENGLISH)
        self.assertEqual(self.shown("local", "de-DE", english_title=""), "Stored title")

    def test_local_english_is_the_en_us_title_not_another_region(self):
        self.assertEqual(self.shown("local", "en-US", translated_titles={"en-GB": "UK"}), ENGLISH)

    def test_missing_titles_end_at_the_stored_title(self):
        self.assertEqual(self.shown("english", english_title=""), "Stored title")
        self.assertEqual(self.shown("original", original_title=""), ENGLISH)
        self.assertEqual(
            self.shown("original", original_title="", english_title=""), "Stored title")

    def test_override_and_unfetched_titles_show_the_stored_title(self):
        for mode in ("english", "original", "local"):
            with self.subTest(mode=mode):
                self.assertEqual(self.shown(mode, "it-IT", title_is_override=True), "Stored title")
                self.assertEqual(self.shown(mode, "it-IT", titles_fetched_at=None), "Stored title")


class DisplayTitleApiTests(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(**_titles())
        self.series = Movie.objects.create(**_titles(tmdb_id=1396, content_type="series"))
        for title in (self.movie, self.series):
            WatchlistItem.objects.create(user_id=1, movie=title, source="manual")
            UserMovieData.objects.create(user_id=1, movie=title, is_watched=True)
        Preference.objects.update_or_create(
            user_id=1, defaults={"title_mode": "local", "title_locale": "it-IT"})
        views._POPULAR_SERIES_CACHE.clear()
        self.addCleanup(views._POPULAR_SERIES_CACHE.clear)

    def get(self, url, client=None):
        response = (client or self.client).get(url)
        self.assertEqual(response.status_code, 200, url)
        return response.json()

    def test_lists_and_reports_show_the_chosen_title(self):
        self.assertEqual({row["movie"]["title"] for row in self.get("/api/watchlist/")}, {ITALIAN})
        for url in ("/api/catalog/", "/api/catalog/unified/"):
            rows = self.get(url)["results"]
            self.assertEqual([row["title"] for row in rows], [ITALIAN] * 2, url)
        rows = self.get("/api/watched/")["results"]
        self.assertEqual([row["movie"]["title"] for row in rows], [ITALIAN] * 2)
        for url in ("/api/watchlist/report/", "/api/watched/report/"):
            self.assertContains(self.client.get(url), ITALIAN, count=2, msg_prefix=url)
        self.assertEqual(self.get("/api/availability/report/129/")["title"], ITALIAN)

    def test_home_shows_the_chosen_title(self):
        verdict = SimpleNamespace(status="watchable_here", to_dict=dict)
        with patch("tracker.views.apply_composable_filters",
                   return_value=([{"movie": self.movie, "watchability": verdict}], 1)):
            self.assertEqual(self.get("/api/homepage/")["results"][0]["title"], ITALIAN)

    def test_leaving_soon_shows_the_chosen_title(self):
        result = leaving.LeavingSoonTests._run(
            self, {(129, "movie"): [leaving.offer(self.movie)]})
        self.assertEqual([row["movie"]["title"] for row in result["items"]], [ITALIAN])

    def test_details_add_the_original_and_keep_the_stored_title(self):
        for url, key in (
            (f"/api/movie/{self.movie.pk}/", "movie"), ("/api/prime/movie/129/", "movie"),
            ("/api/prime/series/1396/", "series"),
        ):
            with self.subTest(url=url):
                title = self.get(url)[key]
                self.assertEqual(
                    (title["title"], title["original_title"], title["stored_title"]),
                    (ITALIAN, ORIGINAL, "Stored title"))
        for url in ("/api/movie/129/availability/", "/api/v2/unofficial/movie/129/offers/"):
            self.assertEqual(self.get(url)["movie"]["title"], ITALIAN, url)

    def test_two_viewers_see_their_own_choice_even_from_the_shared_cache(self):
        other = APIClient()
        other.force_authenticate(get_user_model().objects.create(pk=77, username="viewer-77"))
        Preference.objects.create(user_id=77, title_mode="original")
        with patch("tracker.views.TMDbClient") as client:
            client.return_value.popular_series.return_value = []
            for url in ("/api/catalog/", "/api/prime/popular-series/"):
                self.assertEqual(self.get(url)["results"][0]["title"], ITALIAN)
                self.assertEqual(self.get(url, other)["results"][0]["title"], ORIGINAL)
                self.assertEqual(self.get(url)["results"][0]["title"], ITALIAN)

    @patch("tracker.views.TMDbClient")
    def test_search_uses_the_choice_for_fetched_local_titles_only(self, client):
        Movie.objects.create(tmdb_id=2, title="Local unfetched")
        client.return_value.search.return_value = [
            TMDbItem(tmdb_id=129, title="TMDb A", year=2001),
            TMDbItem(tmdb_id=2, title="TMDb B", year=2001),
            TMDbItem(tmdb_id=1396, title="TMDb C", year=2001),
        ]
        rows = self.get("/api/search/?q=x")["results"]
        # 1396 is tracked as a series, so the film with that number is not it.
        self.assertEqual([row["title"] for row in rows], [ITALIAN, "TMDb B", "TMDb C"])

    def test_text_search_finds_every_stored_variant(self):
        for query in ("stored", "spirited", "神隠し", "CITTÀ", "reis"):
            for url in (f"/api/catalog/?q={query}", f"/api/watched/?search={query}"):
                self.assertEqual(len(self.get(url)["results"]), 2, url)
            self.assertContains(self.client.get(f"/api/watched/report/?q={query}"), ITALIAN, count=2)
        for query in ("it-IT", "100%"):
            self.assertEqual(self.get("/api/catalog/", None)["count"], 2)
            response = self.client.get("/api/catalog/", {"q": query})
            self.assertEqual(response.json()["results"], [], query)

    def test_catalogue_title_sort_follows_the_shown_title(self):
        Movie.objects.create(tmdb_id=3, title="Middle")
        Movie.objects.filter(pk=self.series.pk).update(
            title="Aaa", translated_titles={"it-IT": "Zeta"})
        for url in ("/api/catalog/?sort_by=title_asc", "/api/catalog/unified/?sort_by=title_asc"):
            self.assertEqual(
                [row["title"] for row in self.get(url)["results"]], [ITALIAN, "Middle", "Zeta"])

    def test_no_extra_queries_per_row(self):
        urls = ("/api/watchlist/", "/api/catalog/", "/api/catalog/unified/", "/api/watched/",
                "/api/watchlist/report/", "/api/watched/report/")

        def counts():
            result = {}
            for url in urls:
                with CaptureQueriesContext(connection) as queries:
                    self.get(url)
                result[url] = len(queries)
            return result

        before = counts()
        for number in range(500, 512):
            movie = Movie.objects.create(**_titles(tmdb_id=number))
            WatchlistItem.objects.create(user_id=1, movie=movie, source="manual")
            UserMovieData.objects.create(user_id=1, movie=movie, is_watched=True)
        self.assertEqual(counts(), before)

    def test_exports_and_stored_titles_do_not_change(self):
        for url in ("/api/export/watchlist/", "/api/export/watched/"):
            response = self.client.get(url)
            self.assertContains(response, "Stored title", count=2)
            self.assertNotContains(response, ITALIAN)
        self.get("/api/catalog/")
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Stored title")

    def test_manual_edit_works_on_the_stored_title_and_then_wins(self):
        response = self.client.patch(
            "/api/movie/129/", {"title": "Mine"}, content_type="application/json")
        self.assertEqual(response.json()["title"], "Mine")
        audit = MovieIdentityAudit.objects.get(movie=self.movie, operation="update")
        self.assertEqual(audit.changes["title"], {"old": "Stored title", "new": "Mine"})
        self.assertEqual(self.get("/api/prime/movie/129/")["movie"]["title"], "Mine")


class TitlePreferenceApiTests(TestCase):
    def put(self, **data):
        return self.client.put("/api/preferences/", data, content_type="application/json")

    def test_defaults_save_and_other_settings_stay(self):
        body = self.client.get("/api/preferences/").json()
        self.assertEqual((body["title_mode"], body["title_locale"]), ("english", "en-US"))

        response = self.put(title_mode="local", title_locale="nl-NL")
        self.assertEqual(response.status_code, 200)
        self.put(vpn_enabled=True)
        body = self.client.get("/api/preferences/").json()
        self.assertEqual((body["title_mode"], body["title_locale"]), ("local", "nl-NL"))
        self.assertTrue(body["vpn_enabled"])

    def test_invalid_values_are_refused(self):
        for data in ({"title_mode": "klingon"}, {"title_locale": "nl"}, {"title_locale": "NL-nl"},
                     {"title_locale": ""}, {"title_locale": None}, {"title_mode": None}):
            with self.subTest(data=data):
                self.assertEqual(self.put(**data).status_code, 400)
