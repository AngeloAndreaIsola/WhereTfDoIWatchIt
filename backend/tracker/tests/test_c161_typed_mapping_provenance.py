"""C161-B1a: actual typed mapping-provenance regression and reader controls.

Synthetic ORM fixtures; no new interface, setting or mock of product behavior.
The unified catalogue's existing public endpoint exercises T01–T07/T09.
T08 measures the existing scoped service using actual SQL, not the HTTP budget.
T10 pins default legacy service and v2/offer reads for valid mappings.
"""
from datetime import date

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from availability.domain.enums import MatchMethod, SourceType
from availability.models import ContentMapping, ProviderContent, Source
from availability.services.catalogue_query import ProviderCatalogueQueryService
from tracker.models import Movie, Provider, UserMovieData
from tracker.services.unified_catalogue import unofficial_catalogue_items


@override_settings(WTDW_LEGACY_OWNER_ID=1)
class C161TypedMappingProvenanceTests(TestCase):
    URL = "/api/catalog/unified/"
    PREFIX = "C161B1A"

    def setUp(self):
        self.provider = self.make_provider("c161b1a-a")
        self.source = Source.objects.create(
            slug="c161b1a-synthetic", name="Synthetic provenance",
            type=SourceType.API,
        )

    def make_provider(self, slug):
        provider = Provider.objects.create(
            slug=slug, name=f"Synthetic {slug}", category="scraper",
            is_enabled=True, country_code="US",
        )
        return provider

    def movie(self, tid, kind, label, *, year=2020, quarantined=False, cast=None, rating=None):
        return Movie.objects.create(
            tmdb_id=tid, content_type=kind, title=f"{self.PREFIX} Canonical {label}",
            year=year, poster_path=f"/canonical-{label}.jpg", is_quarantined=quarantined,
            cast=cast or [], tmdb_rating=rating,
        )

    def observation(self, native_id, kind, *, label=None, provider=None, year=1990,
                    available=True, excluded=False, audio=None, subtitles=None):
        label = label or native_id
        return ProviderContent.objects.create(
            provider=provider or self.provider, source=self.source,
            provider_content_id=native_id, content_type=kind,
            title=f"{'OUTSIDE' if excluded else self.PREFIX} Native {label}",
            release_date=date(year, 1, 1),
            provider_url=f"https://c161b1a.invalid/{native_id}",
            metadata={"poster": f"/native-{label}.jpg", "country_code": "US",
                      "audio_languages": audio or [], "subtitle_languages": subtitles or []},
            currently_available=available,
        )

    def mapping(self, obs, target_id, mapping_kind, *, method=MatchMethod.MANUAL,
                confidence=0.73, nullable=False):
        return ContentMapping.objects.create(
            provider=obs.provider, source=self.source,
            provider_content_id=obs.provider_content_id, content_type=mapping_kind,
            tmdb_id=target_id, confidence=confidence, match_method=method,
            content=None if nullable else obs,
        )

    def response(self, *, native_only=True, **filters):
        params = {"q": self.PREFIX, "current_country": "US", "page_size": 100}
        if native_only:
            params["providers"] = self.provider.slug
        params.update(filters)
        response = self.client.get(self.URL, params)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    @staticmethod
    def native_id(obs):
        return f"scraper_{obs.pk}"

    @staticmethod
    def official_id(movie):
        return f"official_{movie.pk}"

    def by_id(self, data):
        rows = {r["id"]: r for r in data["results"]}
        self.assertEqual(len(rows), len(data["results"]))
        return rows

    def assert_native_unresolved(self, row, obs, *, watched=None):
        expected = {
            "id": self.native_id(obs), "tmdb_id": None, "source": "scraper",
            "source_indicator": obs.provider.source_indicator or "Scraper",
            "title": obs.title, "year": obs.release_date.year,
            "poster_path": obs.metadata["poster"], "content_type": obs.content_type,
            "provider": {"slug": obs.provider.slug, "name": obs.provider.name, "category": obs.provider.category},
            "watchability": None,
            "unofficial_details": {
                "scraped_url": obs.provider_url, "confidence_score": 0.0,
                "is_confirmed": False, "audio_languages": obs.metadata["audio_languages"],
                "subtitle_languages": obs.metadata["subtitle_languages"],
            },
            "watch_url": obs.provider_url,
        }
        if watched is not None:
            expected["is_watched"] = watched
        self.assertEqual(row, expected)

    def test_t01_movie_observation_series_mapping_does_not_borrow_movie(self):
        remote = 9618101
        self.movie(remote, "movie", "WrongMovie", year=2022)
        self.movie(remote, "series", "MappedSeries", year=2024)
        obs = self.observation("movie-mismatch", "movie", year=1984)
        self.mapping(obs, remote, "series")
        data = self.response()
        self.assertEqual(data["count"], 1)
        self.assert_native_unresolved(self.by_id(data)[self.native_id(obs)], obs)

    def test_t02_series_observation_movie_mapping_does_not_borrow_series(self):
        remote = 9618201
        self.movie(remote, "movie", "MappedMovie", year=2022)
        self.movie(remote, "series", "WrongSeries", year=2024)
        obs = self.observation("series-mismatch", "series", year=1985)
        self.mapping(obs, remote, "movie")
        data = self.response()
        self.assertEqual(data["count"], 1)
        self.assert_native_unresolved(self.by_id(data)[self.native_id(obs)], obs)

    def test_t03a_wrong_namespace_cannot_be_removed_by_official_dedupe(self):
        remote = 9618301
        film = self.movie(remote, "movie", "OfficialFilm")
        show = self.movie(remote, "series", "OfficialShow")
        obs = self.observation("dedupe-mismatch", "movie")
        self.mapping(obs, remote, "series")
        result = self.response(native_only=False)
        self.assertEqual(result["count"], 3)
        rows = self.by_id(result)
        self.assertEqual(set(rows), {self.official_id(film), self.official_id(show), self.native_id(obs)})
        self.assert_native_unresolved(rows[self.native_id(obs)], obs)

    def test_t03b_wrong_namespace_cannot_be_removed_by_quarantine(self):
        remote = 9618302
        self.movie(remote, "movie", "QuarantinedWrongMovie", quarantined=True)
        self.movie(remote, "series", "MappedShow")
        obs = self.observation("quarantine-mismatch", "movie")
        self.mapping(obs, remote, "series")
        # No official half: the quarantine check is the only potential loss.
        data = self.response(native_only=True)
        self.assertEqual(data["count"], 1)
        self.assert_native_unresolved(self.by_id(data)[self.native_id(obs)], obs)

    def test_t04a_wrong_namespace_cannot_satisfy_actor_filter(self):
        remote = 9618401
        actor_id = 961849
        self.movie(remote, "movie", "WrongActorFilm", cast=[{"id": actor_id, "name": "Synthetic Actor"}])
        self.movie(remote, "series", "MappedShow")
        obs = self.observation("actor-mismatch", "movie")
        self.mapping(obs, remote, "series")
        self.assertEqual(self.response()["count"], 1)
        result = self.response(actor_id=str(actor_id))
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["results"], [])

    def test_t04b_wrong_namespace_cannot_inherit_watched_state(self):
        remote = 9618402
        false_movie = self.movie(remote, "movie", "WrongWatchedFilm")
        self.movie(remote, "series", "MappedShow")
        UserMovieData.objects.create(user_id=1, movie=false_movie, is_watched=True)
        obs = self.observation("watched-mismatch", "movie")
        self.mapping(obs, remote, "series")
        # Execute all three real watched-state paths even on the RED baseline.
        for mode, count in (("all", 1), ("watched", 0), ("unwatched", 1)):
            with self.subTest(watched=mode):
                rows = self.response(watched=mode)
                self.assertEqual(rows["count"], count)
                if count:
                    self.assert_native_unresolved(
                        self.by_id(rows)[self.native_id(obs)], obs, watched=False,
                    )

    def test_t05_correct_mappings_keep_independent_same_number_movie_series(self):
        remote = 9618501
        film = self.movie(remote, "movie", "Film", year=2001)
        show = self.movie(remote, "series", "Show", year=2017)
        movie_content = self.observation("correct-film", "movie")
        show_content = self.observation("correct-show", "series")
        self.mapping(movie_content, remote, "movie", confidence=0.2)
        self.mapping(show_content, remote, "series", confidence=0.8)
        UserMovieData.objects.create(user_id=1, movie=film, is_watched=True)
        rows = self.by_id(self.response(watched="all"))
        self.assertEqual(set(rows), {self.native_id(movie_content), self.native_id(show_content)})
        for movie, obs, watched, confidence in ((film, movie_content, True, 0.2), (show, show_content, False, 0.8)):
            row = rows[self.native_id(obs)]
            self.assertEqual((row["tmdb_id"], row["content_type"], row["title"], row["year"], row["poster_path"]),
                             (remote, movie.content_type, movie.title, movie.year, movie.poster_path))
            self.assertEqual(row["is_watched"], watched)
            self.assertTrue(row["unofficial_details"]["is_confirmed"])
            self.assertEqual(row["unofficial_details"]["confidence_score"], confidence)

    def test_t06a_unmapped_untrusted_and_valid_dangling_stay_distinct(self):
        unmapped = self.observation("unmapped", "movie")
        dangling = self.observation("dangling", "series")
        self.mapping(dangling, 9618601, "series", confidence=0.42)
        self.movie(9618601, "movie", "OnlyOtherNamespace")
        rows = self.by_id(self.response())
        self.assert_native_unresolved(rows[self.native_id(unmapped)], unmapped)
        row = rows[self.native_id(dangling)]
        self.assertEqual((row["tmdb_id"], row["title"], row["content_type"], row["year"], row["poster_path"]),
                         (9618601, dangling.title, "series", dangling.release_date.year, dangling.metadata["poster"]))
        self.assertTrue(row["unofficial_details"]["is_confirmed"])
        self.assertEqual(row["unofficial_details"]["confidence_score"], 0.42)
        # Existing YouTube trust policy rejects a title-search assertion;
        # use its explicit slug but synthetic provider contents/source only.
        yt, _ = Provider.objects.get_or_create(
            slug="youtube", defaults={"name": "Synthetic YouTube", "category": "scraper", "is_enabled": True}
        )
        Provider.objects.filter(pk=yt.pk).update(category="scraper", is_enabled=True)
        yt.refresh_from_db()
        movie = self.movie(9618602, "movie", "UntrustedCandidate")
        obs = self.observation("untrusted", "movie", provider=yt)
        self.mapping(obs, movie.tmdb_id, "movie", method=MatchMethod.TITLE_YEAR, confidence=1.0)
        result = self.response(providers=yt.slug)
        self.assertEqual(result["count"], 1)
        self.assert_native_unresolved(self.by_id(result)[self.native_id(obs)], obs)

    def test_t06b_known_aliases_resolve_only_the_matching_top_level_type(self):
        film = self.movie(9618611, "movie", "AliasFilm")
        show = self.movie(9618612, "series", "AliasShow")
        cases = [(film, "film", " MOVIE "), (show, "TV", "show"), (show, "series", " tv ")]
        for index, (movie, observation_type, mapping_type) in enumerate(cases):
            obs = self.observation(f"alias-{index}", observation_type)
            self.mapping(obs, movie.tmdb_id, mapping_type)
            item = self.by_id(self.response())[self.native_id(obs)]
            with self.subTest(observation=observation_type, mapping=mapping_type):
                self.assertEqual((item["tmdb_id"], item["content_type"], item["title"], item["poster_path"]),
                                 (movie.tmdb_id, movie.content_type, movie.title, movie.poster_path))

    def test_t06c_unknown_child_types_never_resolve_even_when_equal(self):
        self.movie(9618621, "series", "RealSeries")
        cases = [("season", "season"), ("episode", "episode"), ("unknown", "unknown"),
                 ("movie", "episode"), ("unknown", "movie"), ("", "")]
        observations = []
        for index, (observation_type, mapping_type) in enumerate(cases):
            obs = self.observation(f"invalid-{index}", observation_type)
            self.mapping(obs, 9618621, mapping_type)
            observations.append((obs, observation_type, mapping_type))
        rows = self.by_id(self.response())
        self.assertEqual(len(rows), len(cases))
        for obs, observation_type, mapping_type in observations:
            with self.subTest(observation=observation_type, mapping=mapping_type):
                self.assert_native_unresolved(rows[self.native_id(obs)], obs)

    def test_t07_exact_provider_native_key_and_nullable_mapping_link(self):
        other = self.make_provider("c161b1a-b")
        film = self.movie(9618701, "movie", "PairFilm")
        show = self.movie(9618702, "series", "PairShow")
        ax = self.observation("x", "movie")
        by = self.observation("y", "series", provider=other)
        # Decoy cross-product mappings are present in the DB but are not
        # themselves selected observations (different title prefix).
        ay = self.observation("y", "movie", excluded=True)
        bx = self.observation("x", "series", provider=other, excluded=True)
        self.mapping(ax, film.tmdb_id, "movie", nullable=True)
        self.mapping(by, show.tmdb_id, "series")
        self.mapping(ay, 9618791, "movie")
        self.mapping(bx, 9618792, "series")
        data = self.response(providers=f"{self.provider.slug},{other.slug}")
        self.assertEqual(data["count"], 2)
        rows = self.by_id(data)
        self.assertEqual(set(rows), {self.native_id(ax), self.native_id(by)})
        self.assertEqual(rows[self.native_id(ax)]["tmdb_id"], film.tmdb_id)
        self.assertEqual(rows[self.native_id(by)]["tmdb_id"], show.tmdb_id)

    def test_t08_real_scoped_query_budget_and_mismatch_only_no_lookup(self):
        def measured(provider):
            with CaptureQueriesContext(connection) as queries:
                rows = unofficial_catalogue_items(
                    {"q": self.PREFIX}, allowed_provider_slugs={provider.slug},
                )
            # Count primary FROM tables, not joined tables or full endpoint SQL.
            counts = {table: sum(f'FROM "{table}"' in q["sql"] for q in queries) for table in (
                "availability_providercontent", "availability_contentmapping", "tracker_movie",
            )}
            for index, query in enumerate(queries, start=1):
                sql = query["sql"]
                role = next(
                    (table for table in counts if f'FROM "{table}"' in sql),
                    "other",
                )
                print("C161_B1A_QUERY_SQL", f"provider={provider.slug}",
                      f"rows={len(rows)}", f"index={index}", f"role={role}",
                      sql, flush=True)
            return rows, counts, len(queries)
        one = self.observation("bulk-0", "movie")
        movie = self.movie(9618800, "movie", "Bulk0")
        self.mapping(one, movie.tmdb_id, "movie")
        for size in (1, 12):
            if size > 1:
                for index in range(1, size):
                    obs = self.observation(f"bulk-{index}", "movie")
                    movie = self.movie(9618800+index, "movie", f"Bulk{index}")
                    self.mapping(obs, movie.tmdb_id, "movie")
            rows, counts, total = measured(self.provider)
            print("C161_B1A_QUERY_RECEIPT", "mapped", size, counts, total, flush=True)
            self.assertEqual(len(rows), size)
            self.assertEqual((counts, total), ({"availability_providercontent": 1, "availability_contentmapping": 1, "tracker_movie": 1}, 3))
        empty = self.make_provider("c161b1a-empty")
        rows, counts, total = measured(empty)
        print("C161_B1A_QUERY_RECEIPT", "empty", counts, total, flush=True)
        self.assertEqual(rows, [])
        self.assertEqual((counts, total), ({"availability_providercontent": 1, "availability_contentmapping": 0, "tracker_movie": 0}, 1))
        unresolved = self.make_provider("c161b1a-unresolved")
        self.observation("unmapped", "movie", provider=unresolved)
        rows, counts, total = measured(unresolved)
        print("C161_B1A_QUERY_RECEIPT", "unmapped", counts, total, flush=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual((counts, total), ({"availability_providercontent": 1, "availability_contentmapping": 1, "tracker_movie": 0}, 2))
        mismatch = self.make_provider("c161b1a-mismatch")
        wrong = self.observation("mismatch", "movie", provider=mismatch)
        self.movie(9618891, "movie", "WrongBulk")
        self.movie(9618891, "series", "MappedBulk")
        self.mapping(wrong, 9618891, "series")
        rows, counts, total = measured(mismatch)
        print("C161_B1A_QUERY_RECEIPT", "mismatch", counts, total, flush=True)
        self.assertEqual(len(rows), 1)
        with self.subTest(mismatch="query_budget"):
            self.assertEqual((counts, total), ({"availability_providercontent": 1, "availability_contentmapping": 1, "tracker_movie": 0}, 2))
        with self.subTest(mismatch="unresolved_payload"):
            self.assert_native_unresolved(rows[0], wrong)

    def test_t09_valid_official_mixed_filters_sort_and_pagination_preserved(self):
        film = self.movie(9618901, "movie", "Alpha", year=2001, rating=8)
        show = self.movie(9618902, "series", "Charlie", year=2015, rating=5)
        mapped = self.observation("mapped", "movie", year=1999)
        self.mapping(mapped, film.tmdb_id, "movie")
        native = self.observation("Bravo", "movie", year=2010, audio=["EN"], subtitles=["IT"])
        f, s, n = self.official_id(film), self.official_id(show), self.native_id(native)
        baseline = self.response(native_only=False)
        self.assertEqual(baseline["count"], 3)
        by_id = self.by_id(baseline)
        self.assertEqual(set(by_id), {f, s, n})
        self.assert_native_unresolved(by_id[n], native)
        official_keys = {"id", "tmdb_id", "title", "source", "source_indicator", "year",
                         "poster_path", "content_type", "provider", "watchability",
                         "unofficial_details", "watch_url", "is_watched"}
        for row_id in (f, s):
            self.assertEqual(set(by_id[row_id]), official_keys)
        for option, expected in (("year_asc", [f, n, s]), ("year_desc", [s, n, f]),
                                 ("rating_desc", [f, s, n]), ("rating_asc", [s, f, n]),
                                 ("rating_high", [f, s, n]), ("rating_low", [s, f, n]),
                                 ("title_asc", [f, s, n]), ("title_desc", [n, s, f])):
            with self.subTest(sort=option):
                result = self.response(native_only=False, sort_by=option)
                self.assertEqual([r["id"] for r in result["results"]], expected)
                self.assertEqual(self.by_id(result), by_id)
                first = self.response(native_only=False, sort_by=option, page_size=2, page=1)
                second = self.response(native_only=False, sort_by=option, page_size=2, page=2)
                self.assertEqual(first["count"], 3)
                self.assertEqual(second["count"], 3)
                self.assertEqual([r["id"] for r in first["results"] + second["results"]], expected)
        language = self.response(audio_languages="EN", subtitle_languages="IT", country="US", content_type="movie")
        self.assertEqual(set(self.by_id(language)), {n})

    def test_t10_default_legacy_service_v2_listing_and_per_title_valid_reads(self):
        movie = self.movie(9619001, "movie", "LegacyFilm")
        obs = self.observation("legacy-valid", "movie", audio=["EN"], subtitles=["IT"])
        self.mapping(obs, movie.tmdb_id, "movie", confidence=0.67)
        service = ProviderCatalogueQueryService()
        [listed] = service.list_unofficial(providers={self.provider.slug})
        [per_title] = service.list_for_tmdb(movie.tmdb_id, provider_categories={"scraper"})
        for entry in (listed, per_title):
            self.assertEqual((entry.content_id, entry.tmdb_id, entry.content_type, entry.confidence, entry.match_method),
                             (obs.pk, movie.tmdb_id, "movie", 0.67, MatchMethod.MANUAL))
        response = self.client.get("/api/v2/unofficial/", {"provider": self.provider.slug, "q": self.PREFIX})
        self.assertEqual(response.status_code, 200, response.content)
        [row] = response.json()["results"]
        self.assertEqual(row["id"], obs.pk)
        self.assertEqual(row["movie"]["id"], movie.pk)
        self.assertEqual(row["confidence_score"], 0.67)
        self.assertTrue(row["is_confirmed"])
        self.assertEqual(row["scraped_url"], obs.provider_url)
        response = self.client.get(f"/api/v2/unofficial/movie/{movie.tmdb_id}/offers/", {"content_type": "movie", "current_country": "US"})
        self.assertEqual(response.status_code, 200, response.content)
        result = response.json()
        self.assertEqual(result["movie"]["tmdb_id"], movie.tmdb_id)
        self.assertTrue(any(offer.get("url") == obs.provider_url for offer in result["offers"]))
