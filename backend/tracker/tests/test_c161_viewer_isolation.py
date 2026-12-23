"""C161-D1-R1: native and official unified watched state follows the viewer."""
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from availability.domain.enums import MatchMethod, SourceType
from availability.models import ContentMapping, ProviderContent, Source
from tracker.models import Movie, Provider, UserMovieData


@override_settings(WTDW_LEGACY_OWNER_ID=None)
class UnifiedCatalogueViewerIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create(id=1, username="c161-legacy-owner")
        cls.other = User.objects.create(id=91610, username="c161-other-viewer")
        cls.film = Movie.objects.create(
            tmdb_id=9161601, content_type="movie", title="C161 Film", year=2020,
        )
        cls.show = Movie.objects.create(
            tmdb_id=9161601, content_type="series", title="C161 Series", year=2021,
        )
        cls.neutral = Movie.objects.create(
            tmdb_id=9161602, content_type="movie", title="C161 Neither", year=2022,
        )
        UserMovieData.objects.create(user_id=cls.owner.pk, movie=cls.film, is_watched=True)
        UserMovieData.objects.create(user_id=cls.other.pk, movie=cls.show, is_watched=True)
        provider = Provider.objects.create(slug="c161native", name="C161 Native", category="scraper")
        source = Source.objects.create(
            slug="c161manual", name="C161 Manual", type=SourceType.API,
        )
        for key, movie in (("film", cls.film), ("show", cls.show), ("neutral", cls.neutral)):
            row = ProviderContent.objects.create(
                provider=provider, provider_content_id=key, content_type=movie.content_type,
                title=movie.title, provider_url=f"https://c161native.invalid/{key}",
            )
            ContentMapping.objects.create(
                provider=provider, source=source, provider_content_id=key,
                content_type=movie.content_type, tmdb_id=movie.tmdb_id, content=row,
                match_method=MatchMethod.MANUAL,
            )
        ProviderContent.objects.create(
            provider=provider, provider_content_id="unresolved", content_type="movie",
            title="C161 Unresolved", provider_url="https://c161native.invalid/unresolved",
        )

    def assert_scope(self, watched_title, native_only, query):
        params = {"watched": query, "current_country": "US"}
        if native_only:
            params["providers"] = "c161native"
        response = self.client.get("/api/catalog/unified/", params)
        self.assertEqual(response.status_code, 200, response.content)
        rows = response.json()["results"]
        expected = {
            "C161 Film": watched_title == "C161 Film",
            "C161 Series": watched_title == "C161 Series",
            "C161 Neither": False,
            "C161 Unresolved": False,
        }
        if query != "all":
            expected = {title: flag for title, flag in expected.items() if flag == (query == "watched")}
        actual = {row["title"]: row["is_watched"] for row in rows}
        self.assertEqual(len(rows), len(expected), rows)
        self.assertEqual(actual, expected)
        for row in rows:
            expected_source = "scraper" if native_only or row["title"] == "C161 Unresolved" else "official"
            self.assertEqual(row["source"], expected_source)
            if row["title"] in ("C161 Film", "C161 Series"):
                self.assertEqual(row["tmdb_id"], 9161601)
                self.assertEqual(row["content_type"], "movie" if row["title"] == "C161 Film" else "series")

    def test_authenticated_owner_and_other_viewer_filters(self):
        for viewer, watched_title in ((self.owner, "C161 Film"), (self.other, "C161 Series")):
            self.client.force_login(viewer)
            for native_only in (False, True):
                for query in ("watched", "unwatched", "all"):
                    with self.subTest(viewer=viewer.pk, native_only=native_only, query=query):
                        self.assert_scope(watched_title, native_only, query)
            self.client.logout()

    def test_legacy_default_viewer_is_preserved(self):
        for native_only in (False, True):
            for query in ("watched", "unwatched", "all"):
                with self.subTest(native_only=native_only, query=query):
                    self.assert_scope("C161 Film", native_only, query)

    @override_settings(WTDW_LEGACY_OWNER_ID=91610)
    def test_configured_legacy_viewer_applies_to_both_halves(self):
        for native_only in (False, True):
            for query in ("watched", "unwatched", "all"):
                with self.subTest(native_only=native_only, query=query):
                    self.assert_scope("C161 Series", native_only, query)
