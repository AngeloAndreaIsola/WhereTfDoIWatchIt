"""C161-SORT1: actual unified catalogue rating-sort regression.

Synthetic local data only. The endpoint, filters, provider-catalogue read,
watchability evaluator and rating sort all run unmocked. Mock seams only guard
against outbound work or spy on the numeric-only legacy lookup.
"""
from contextlib import ExitStack
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from availability.domain.enums import MatchMethod, SourceType
from availability.models import ContentMapping, Offer, ProviderContent, Source
from tracker import views
from tracker.models import Movie, Provider, RefreshRequest, UserMovieData, WatchlistItem
from tracker.tests.availability_factories import local_offer


class C161RatingSortTests(TestCase):
    URL = "/api/catalog/unified/"
    PREFIX = "C161Sort"
    DESC = ("rating_desc", "rating_high")
    ASC = ("rating_asc", "rating_low")

    def movie(self, tmdb_id, title, rating, year=2020, kind="movie", **extra):
        return Movie.objects.create(
            tmdb_id=tmdb_id, content_type=kind, title=f"{self.PREFIX} {title}",
            tmdb_rating=rating, year=year, **extra,
        )

    def native(self, title, year=2020, movie=None, kind="movie"):
        provider, _ = Provider.objects.get_or_create(
            slug="c161sortnative",
            defaults={"name": "C161Sort Native", "category": "scraper", "is_enabled": True},
        )
        source, _ = Source.objects.get_or_create(
            slug="c161sortnative-fixture",
            defaults={"name": "Synthetic C161", "type": SourceType.API},
        )
        content = ProviderContent.objects.create(
            provider=provider, source=source,
            provider_content_id=f"c161sort-{title.lower().replace(' ', '-')}",
            title=f"{self.PREFIX} {title}", content_type=kind,
            release_date=date(year, 1, 1) if year is not None else None,
            provider_url=f"https://c161sort.invalid/{title.lower().replace(' ', '-')}",
            currently_available=True,
        )
        if movie is not None:
            ContentMapping.objects.create(
                provider=provider, source=source, content=content,
                provider_content_id=content.provider_content_id,
                tmdb_id=movie.tmdb_id, content_type=movie.content_type,
                match_method=MatchMethod.MANUAL,
            )
        return content

    @staticmethod
    def official_id(movie):
        return f"official_{movie.pk}"

    @staticmethod
    def native_id(content):
        return f"scraper_{content.pk}"

    def response(self, **params):
        query = {"q": self.PREFIX, "current_country": "US", "page_size": 100, **params}
        response = self.client.get(self.URL, query)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def ids(self, **params):
        return [r["id"] for r in self.response(**params)["results"]]

    def by_id(self, payload):
        result = {r["id"]: r for r in payload["results"]}
        self.assertEqual(len(result), len(payload["results"]))
        return result

    def assert_ids(self, expected, **params):
        response = self.response(**params)
        self.assertEqual(response["count"], len(expected))
        self.assertEqual([r["id"] for r in response["results"]], expected)
        return response

    def test_typed_collision_ratings_both_directions_and_aliases(self):
        film = self.movie(9616101, "Film", 8)
        series = self.movie(9616101, "Series", 2, kind="series")
        middle = self.movie(9616102, "Middle", 5)
        for option in ("sort_by", "sort"):
            for alias in self.DESC + self.ASC:
                with self.subTest(option=option, alias=alias):
                    order = (film, middle, series) if alias in self.DESC else (series, middle, film)
                    result = self.assert_ids([self.official_id(m) for m in order], **{option: alias})
                    self.assertEqual(
                        [(r["tmdb_id"], r["content_type"]) for r in result["results"]],
                        [(m.tmdb_id, m.content_type) for m in order],
                    )

    def test_zero_is_known_and_unknown_last_in_both_directions(self):
        zero = self.movie(9616201, "Zero", 0, year=1990)
        high = self.movie(9616202, "High", 9, year=2000)
        unknown = self.movie(9616203, "Unknown", None, year=2025)
        native = self.native("Native Unknown", year=2024)
        desc = [self.official_id(high), self.official_id(zero),
                self.official_id(unknown), self.native_id(native)]
        asc = [self.official_id(zero), self.official_id(high),
               self.native_id(native), self.official_id(unknown)]
        for alias in self.DESC + self.ASC:
            with self.subTest(alias=alias):
                self.assert_ids(desc if alias in self.DESC else asc, sort_by=alias)

    def test_rating_secondary_year_direction_and_nulls(self):
        old = self.movie(9616301, "Old", 7, year=2000)
        new = self.movie(9616302, "New", 7, year=2020)
        unknown_year = self.movie(9616303, "Unknown Year", 7, year=None)
        unknown_rating_old = self.movie(9616304, "Unknown Rating Old", None, year=1990)
        unknown_rating_new = self.movie(9616305, "Unknown Rating New", None, year=2025)
        unknown_both = self.movie(9616306, "Unknown Both", None, year=None)
        for alias in self.DESC + self.ASC:
            with self.subTest(alias=alias):
                order = (new, old, unknown_year, unknown_rating_new, unknown_rating_old, unknown_both) if alias in self.DESC else (
                    old, new, unknown_year, unknown_rating_old, unknown_rating_new, unknown_both)
                self.assert_ids([self.official_id(m) for m in order], sort_by=alias)

    def test_equal_rating_year_ties_stable_across_pages_and_aliases(self):
        ties = [self.movie(9616400+i, f"Tie {i}", 7) for i in range(5)]
        for alias in self.DESC + self.ASC:
            expected = [self.official_id(m) for m in (reversed(ties) if alias in self.DESC else ties)]
            for repeat in range(2):
                pages = []
                for number in range(1, 4):
                    with self.subTest(alias=alias, repeat=repeat, page=number):
                        result = self.response(sort_by=alias, page=number, page_size=2)
                        self.assertEqual(result["count"], 5)
                        self.assertEqual(result["total_pages"], 3)
                        self.assertEqual(result["page"], number)
                        self.assertEqual(result["has_next"], number < 3)
                        self.assertEqual(result["has_previous"], number > 1)
                        self.assertEqual(
                            [r["id"] for r in result["results"]],
                            expected[(number-1)*2:number*2],
                        )
                        pages.extend(r["id"] for r in result["results"])
                self.assertEqual(pages, expected)
                self.assertEqual(len(set(pages)), 5)

    def test_native_ties_keep_observation_order_without_inferred_rating(self):
        # A scraper-only request leaves mapped native rows in their native
        # response shape. Their public TMDb metadata is not a native sort score.
        high_old = self.movie(9616501, "Native High Old", 10, year=1990)
        low_new = self.movie(9616502, "Native Low New", 1, year=2020)
        high_native = self.native("Native High Old", year=1990, movie=high_old)
        low_native = self.native("Native Low New", year=2020, movie=low_new)
        tied_a = self.native("Native Tie A", year=2020)
        tied_b = self.native("Native Tie B", year=2020)
        params = {"providers": "c161sortnative"}
        baseline = self.response(**params)
        baseline_ids = [r["id"] for r in baseline["results"]]
        self.assertEqual(set(baseline_ids), {self.native_id(x) for x in (high_native, low_native, tied_a, tied_b)})
        # Reuse actual pre-sort order within equal year. This pins the existing
        # deterministic recency/identity ordering of the native repository.
        same_year = [i for i in baseline_ids if i != self.native_id(high_native)]
        for alias in self.DESC + self.ASC:
            with self.subTest(alias=alias):
                expected = same_year + [self.native_id(high_native)] if alias in self.DESC else [self.native_id(high_native)] + same_year
                first = self.assert_ids(expected, sort_by=alias, **params)
                self.assertEqual(self.by_id(first), self.by_id(baseline))
                combined = []
                for page in (1, 2):
                    paged = self.response(sort_by=alias, page=page, page_size=2, **params)
                    self.assertEqual(paged["count"], 4)
                    combined.extend(row["id"] for row in paged["results"])
                self.assertEqual(combined, expected)

    def test_mixed_native_rating_unknown_and_public_dto_parity(self):
        official = self.movie(9616601, "Official", 3, year=2000)
        unknown = self.movie(9616602, "Official Unknown", None, year=2022)
        native = self.native("Native", year=2025)
        baseline = self.response()
        expected_official_keys = {
            "id", "tmdb_id", "source", "source_indicator", "title", "year",
            "poster_path", "content_type", "provider", "watchability",
            "unofficial_details", "watch_url", "is_watched",
        }
        for row in baseline["results"]:
            self.assertEqual(set(row), expected_official_keys if row["source"] == "official" else expected_official_keys - {"is_watched"})
        for alias in self.DESC + self.ASC:
            with self.subTest(alias=alias):
                expected = [self.official_id(official)]
                expected += [self.native_id(native), self.official_id(unknown)] if alias in self.DESC else [self.official_id(unknown), self.native_id(native)]
                result = self.assert_ids(expected, sort_by=alias)
                self.assertEqual(self.by_id(result), self.by_id(baseline))

    def test_rating_sort_has_zero_per_row_lookup_and_no_query_delta(self):
        original_lookup = views._unique_movie_for_tmdb
        for cardinality in (3, 30):
            existing = 0 if cardinality == 3 else 3
            for i in range(existing, cardinality):
                self.movie(9616700+i, f"Query {i}", i % 10, year=2000+i)
            # Same inputs, auth and pagination for baseline/sorted calls.
            with CaptureQueriesContext(connection) as base_queries:
                baseline = self.response()
            self.assertEqual(baseline["count"], cardinality)
            for alias in self.DESC + self.ASC:
                with self.subTest(cardinality=cardinality, alias=alias):
                    with patch.object(views, "_unique_movie_for_tmdb", wraps=original_lookup) as lookup:
                        with CaptureQueriesContext(connection) as sorted_queries:
                            sorted_result = self.response(sort_by=alias)
                    self.assertEqual(sorted_result["count"], cardinality)
                    self.assertEqual(self.by_id(sorted_result), self.by_id(baseline))
                    legacy_sql = [q["sql"] for q in sorted_queries if "tracker_movie" in q["sql"] and "LIMIT 2" in q["sql"]]
                    print(
                        "C161_SORT_QUERY_RECEIPT",
                        f"rows={cardinality} alias={alias} baseline={len(base_queries)}",
                        f"sorted={len(sorted_queries)} delta={len(sorted_queries)-len(base_queries)}",
                        f"legacy_lookup_calls={lookup.call_count} limit2_movie_queries={len(legacy_sql)}",
                        flush=True,
                    )
                    self.assertEqual(
                        (len(sorted_queries)-len(base_queries), lookup.call_count),
                        (0, 0), f"extra rating sort queries: {legacy_sql}",
                    )

    def test_rating_sort_viewer_membership_and_other_filter_payload_parity(self):
        User = get_user_model()
        a = User.objects.create_user(username="c161sort-a")
        b = User.objects.create_user(username="c161sort-b")
        film = self.movie(9616801, "Owner Film", 8, year=2020,
                          cast=[{"id": 96168, "name": "Synthetic Actor"}])
        series = self.movie(9616801, "Owner Series", 2, year=2021, kind="series",
                            cast=[{"id": 96168, "name": "Synthetic Actor"}])
        other = self.movie(9616802, "Other", 5, year=2019)
        UserMovieData.objects.create(user_id=a.pk, movie=film, is_watched=True)
        UserMovieData.objects.create(user_id=b.pk, movie=series, is_watched=True)
        # Exact scoped local observations, no refresh or source transport.
        local_offer(film, country="US", service="netflix", audio_languages=["EN"], subtitle_languages=["IT"])
        local_offer(series, country="GB", service="netflix", audio_languages=["EN"], subtitle_languages=["IT"])
        for viewer, watched in ((a, film), (b, series)):
            self.client.force_login(viewer)
            try:
                for filters in (
                    {"watched": "all"},
                    {"watched": "watched"},
                    {"watched": "unwatched"},
                    {"content_type": "movie"},
                    {"year_min": 2020, "actor_id": 96168},
                    {"q": "C161Sort Owner"},
                    {"providers": "netflix", "country": "US", "audio_languages": "EN", "subtitle_languages": "IT"},
                ):
                    with self.subTest(viewer=viewer.pk, filters=filters):
                        baseline = self.response(**filters)
                        for alias in ("rating_desc", "rating_asc"):
                            result = self.response(sort_by=alias, **filters)
                            self.assertEqual(result["count"], baseline["count"])
                            self.assertEqual(self.by_id(result), self.by_id(baseline))
                        if filters == {"watched": "watched"}:
                            self.assertEqual([r["id"] for r in baseline["results"]], [self.official_id(watched)])
                        if filters == {"watched": "unwatched"}:
                            self.assertEqual(set(self.by_id(baseline)), {self.official_id(m) for m in (film, series, other) if m != watched})
            finally:
                self.client.logout()

    def test_non_rating_sort_contract_unchanged_and_local_read_only(self):
        film = self.movie(9616901, "Alpha", 2, year=2001)
        series = self.movie(9616902, "Charlie", 8, year=2010, kind="series")
        native = self.native("Bravo", year=2005)
        local_offer(film, service="netflix", country="US", audio_languages=["EN"], subtitle_languages=["IT"])
        f, s, n = self.official_id(film), self.official_id(series), self.native_id(native)
        expected = {
            None: [s, f, n],
            "year_asc": [f, n, s], "year_oldest": [f, n, s],
            "year_desc": [s, n, f], "year_newest": [s, n, f],
            "title_asc": [f, n, s], "title": [f, n, s],
            "title_desc": [s, n, f], "-title": [s, n, f],
        }
        models = (Movie, ProviderContent, ContentMapping, Offer, UserMovieData, WatchlistItem, RefreshRequest)
        def snapshot():
            return [list(model.objects.order_by("pk").values()) for model in models]
        before = snapshot()
        seams = [
            "tracker.services.streaming_api.StreamingAvailabilityClient.get_availability",
            "availability.services.refresh.AvailabilityRefreshService.refresh_content",
            "availability.services.refresh.AvailabilityRefreshService.refresh_catalogue",
            "tracker.services.tmdb.TMDbClient.search",
            "tracker.services.tmdb.TMDbClient.details",
            "availability.sources.streaming_availability.StreamingAvailabilitySource.fetch",
        ]
        with ExitStack() as stack:
            guards = [stack.enter_context(patch(seam, side_effect=AssertionError(f"unexpected call: {seam}"))) for seam in seams]
            baseline = self.response()
            for alias, order in expected.items():
                with self.subTest(alias=alias):
                    data = self.assert_ids(order, **({"sort_by": alias} if alias else {}))
                    self.assertEqual(self.by_id(data), self.by_id(baseline))
            for alias in ("rating_desc", "rating_asc"):
                self.response(sort_by=alias)
        for guard in guards:
            guard.assert_not_called()
        self.assertEqual(snapshot(), before)
