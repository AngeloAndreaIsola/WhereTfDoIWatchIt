"""#96 — request code reads and writes personal data for ``viewer_id(request)``."""
import json
import uuid
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from tracker import api_v2, views
from tracker.models import (
    AvailabilityRefresh, AvailabilityRefreshStatus, AvailabilityRefreshType,
    Movie, MovieWatchEvent, Preference, RefreshRequest, RefreshRequestStatus,
    ScrapedContentMapping, Subscription, UserMovieData, WatchlistItem,
)
from tracker.serializers import MovieDetailSerializer, ProviderSerializer
from tracker.services.google_interests import GoogleInterestRow
from tracker.services.letterboxd import LetterboxdRow
from tracker.services.tmdb import TMDbItem

from .test_unofficial_api import _ingest, _make_provider

DEFAULT_OWNER, ALICE, BOB, LEGACY = 1, 9601, 9602, 9603
# Each owner's value differs, so a response names the owner it was read for.
MODES = {DEFAULT_OWNER: "included", ALICE: "addon", BOB: "free", LEGACY: "rent_buy"}
COUNTRIES = {DEFAULT_OWNER: "US", ALICE: "IT", BOB: "FR", LEGACY: "DE"}
RATINGS = {DEFAULT_OWNER: 1.0, ALICE: 2.0, BOB: 3.0, LEGACY: 4.0}


@override_settings(WTDW_LEGACY_OWNER_ID=LEGACY)
class RequestOwnerTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.alice = User.objects.create(id=ALICE, username="viewer-a")
        self.bob = User.objects.create(id=BOB, username="viewer-b")
        self.provider = _make_provider("owner-scraper")
        self.shared = Movie.objects.create(tmdb_id=960000, title="Shared", year=2020)
        self.own = {}
        for owner in MODES:
            movie = Movie.objects.create(
                tmdb_id=960000 + owner, title=f"Own {owner}", year=2020,
            )
            self.own[owner] = movie
            WatchlistItem.objects.create(user_id=owner, movie=movie)
            UserMovieData.objects.create(user_id=owner, movie=movie, is_watched=True)
            UserMovieData.objects.create(
                user_id=owner, movie=self.shared, rating=RATINGS[owner],
            )
            MovieWatchEvent.objects.create(
                user_id=owner, movie=self.shared, rating=RATINGS[owner],
            )
            Preference.objects.update_or_create(
                user_id=owner, defaults={"current_country": COUNTRIES[owner]},
            )
            Subscription.objects.create(
                user_id=owner, provider=self.provider, name=self.provider.name,
                access_mode=MODES[owner],
            )

    def viewers(self):
        """Yield (client, owner) for two accounts and the configured anonymous one."""
        for user, owner in ((self.alice, ALICE), (self.bob, BOB), (None, LEGACY)):
            client = APIClient()
            if user is not None:
                client.force_login(user)
            yield client, owner

    def new_movie(self, owner, offset):
        return Movie.objects.create(
            tmdb_id=970000 + offset + owner, title=f"New {offset} {owner}", year=2021,
        )

    def owners_of(self, movie):
        return list(
            WatchlistItem.objects.filter(movie=movie).values_list("user_id", flat=True)
        )


class WatchlistOwnerTests(RequestOwnerTestCase):
    def test_list_returns_only_the_viewers_titles(self):
        for client, owner in self.viewers():
            response = client.get("/api/watchlist/")
            self.assertEqual(
                [row["movie"]["title"] for row in response.data], [f"Own {owner}"],
            )

    def test_exports_contain_only_the_viewers_titles(self):
        for client, owner in self.viewers():
            for path, rows in (("watchlist/", 1), ("watched/", 1), ("", 2)):
                with self.subTest(path=path):
                    response = client.get(f"/api/export/{path}")
                    body = response.content.decode("utf-8-sig").strip().splitlines()[1:]
                    self.assertEqual(len(body), rows)
                    for line in body:
                        self.assertTrue(line.startswith(f"Own {owner},"), line)

    def test_csv_import_writes_for_the_viewer(self):
        for client, owner in self.viewers():
            movie = self.new_movie(owner, 10000)
            content = f"title,year,letterboxd_uri,status\n{movie.title},2021,,watchlist\n"
            response = client.post(
                "/api/watchlist/",
                {"file": SimpleUploadedFile("list.csv", content.encode()), "user_id": "1"},
                format="multipart",
            )
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(self.owners_of(movie), [owner])
            self.assertEqual(
                list(UserMovieData.objects.filter(movie=movie).values_list("user_id", flat=True)),
                [owner],
            )

    @patch("tracker.services.enrichment.TMDbClient")
    def test_manual_add_writes_membership_and_state_for_the_viewer(self, client_cls):
        client_cls.return_value.details.side_effect = lambda tmdb_id, **_: TMDbItem(
            tmdb_id=tmdb_id, title=f"Added {tmdb_id}", year=2001, content_type="movie",
        )
        for client, owner in self.viewers():
            tmdb_id = 990000 + owner
            response = client.post(
                "/api/watchlist/add/", {"tmdb_id": tmdb_id, "user_id": 1}, format="json",
            )
            self.assertEqual(response.status_code, 201, response.content)
            movie = Movie.objects.get(tmdb_id=tmdb_id)
            self.assertEqual(self.owners_of(movie), [owner])
            self.assertEqual(UserMovieData.objects.get(movie=movie).user_id, owner)

    def test_resolve_writes_for_the_viewer(self):
        for client, owner in self.viewers():
            movie = self.new_movie(owner, 20000)
            response = client.post(
                "/api/watchlist/resolve/",
                {"selections": [{"tmdb_id": movie.tmdb_id}], "user_id": 1}, format="json",
            )
            self.assertEqual(response.status_code, 201, response.content)
            self.assertEqual(self.owners_of(movie), [owner])

    def test_remove_deletes_only_the_viewers_membership(self):
        for owner in MODES:
            WatchlistItem.objects.create(
                user_id=owner, movie=self.shared, source=f"s{owner}",
            )
        remaining = set(MODES)
        for client, owner in self.viewers():
            response = client.delete(f"/api/watchlist/remove/{self.shared.tmdb_id}/")
            self.assertEqual(response.status_code, 200, response.content)
            remaining.discard(owner)
            self.assertEqual(set(self.owners_of(self.shared)), remaining)


class ImporterOwnerTests(RequestOwnerTestCase):
    """A body ``user_id`` is accepted for compatibility and never used."""

    SPOOFS = ({}, {"user_id": 1}, {"user_id": BOB + 100}, {"user_id": "junk"})

    def _check(self, post, offset):
        for client, owner in self.viewers():
            for index, spoof in enumerate(self.SPOOFS):
                with self.subTest(spoof=spoof):
                    movie = self.new_movie(owner, offset + index * 10000)
                    response = post(client, movie, spoof)
                    self.assertEqual(response.status_code, 200, response.content)
                    self.assertEqual(self.owners_of(movie), [owner])
                    self.assertEqual(
                        set(RefreshRequest.objects.filter(movie=movie).values_list("country", flat=True)),
                        {COUNTRIES[owner]},
                    )

    def test_google_interests(self):
        def post(client, movie, spoof):
            rows = [GoogleInterestRow(title=movie.title, year=movie.year)]
            with patch(
                "tracker.services.google_interests.fetch_list_pages", return_value=["page"],
            ), patch("tracker.services.google_interests.parse_page", return_value=rows):
                return client.post(
                    "/api/importers/google-interests/",
                    {"urls": ["https://www.google.com/interests/saved/list/x"], **spoof},
                    format="json",
                )

        self._check(post, 100000)

    def test_letterboxd_url(self):
        def post(client, movie, spoof):
            rows = [LetterboxdRow(title=movie.title, year=movie.year)]
            with patch("tracker.views.fetch_profile_rows", return_value=(rows, 1)):
                return client.post(
                    "/api/importers/letterboxd-url/",
                    {"url": "https://letterboxd.com/someone/watchlist/", **spoof},
                    format="json",
                )

        self._check(post, 200000)


class PreferenceOwnerTests(RequestOwnerTestCase):
    def test_read(self):
        for client, owner in self.viewers():
            response = client.get("/api/preferences/")
            self.assertEqual(response.data["current_country"], COUNTRIES[owner])

    def test_write(self):
        expected = dict(COUNTRIES)
        for client, owner in self.viewers():
            response = client.put(
                "/api/preferences/", {"current_country": "JP", "user_id": 1}, format="json",
            )
            self.assertEqual(response.status_code, 200, response.content)
            expected[owner] = "JP"
            self.assertEqual(
                dict(Preference.objects.values_list("user_id", "current_country")), expected,
            )


class RefreshOwnerTests(RequestOwnerTestCase):
    @patch("tracker.views.process_watchlist_refresh", return_value={"rate_limited": False})
    def test_budgeted_refresh(self, process):
        for client, owner in self.viewers():
            client.post("/api/watchlist/refresh/", {"budget": 1, "user_id": 1}, format="json")
            process.assert_called_with(budget=1, user_id=owner)

    def test_enqueue_covers_only_the_viewers_watchlist(self):
        for path in ("/api/watchlist/refresh-explicit/", "/api/availability/refresh/"):
            for client, owner in self.viewers():
                with self.subTest(path=path):
                    RefreshRequest.objects.all().delete()
                    response = client.post(path, {"user_id": 1}, format="json")
                    self.assertEqual(response.status_code, 202, response.content)
                    self.assertEqual(
                        set(RefreshRequest.objects.values_list("movie_id", "country")),
                        {(self.own[owner].pk, COUNTRIES[owner])},
                    )
                    self.assertEqual(
                        AvailabilityRefresh.objects.order_by("-pk").first().title_filter,
                        [self.own[owner].pk],
                    )

    def test_status_counts_only_the_viewers_titles(self):
        batch = uuid.uuid4()
        # One request for the default owner, two for A, three for B, four for legacy.
        for count, owner in enumerate(MODES, start=1):
            for index in range(count):
                RefreshRequest.objects.create(
                    movie=self.own[owner], source=f"source-{index}", batch=batch,
                    status=RefreshRequestStatus.PENDING, requested_at=timezone.now(),
                )
        counts = {owner: count for count, owner in enumerate(MODES, start=1)}
        for client, owner in self.viewers():
            response = client.get(
                "/api/watchlist/refresh-status/", {"since": "0", "batch": str(batch)},
            )
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.data["pending"], counts[owner])

    def test_reading_a_run_never_changes_its_scope(self):
        def run(**fields):
            return AvailabilityRefresh.objects.create(
                run_type=AvailabilityRefreshType.WATCHLIST,
                status=AvailabilityRefreshStatus.RUNNING, started_at=timezone.now(), **fields,
            )

        frozen = run(title_filter=[self.own[ALICE].pk, self.shared.pk], source_policy=["justwatch"])
        empty = run(title_filter=[], source_policy=["justwatch"], total_titles=5)
        unrecorded = run(total_titles=7)
        for client, _owner in self.viewers():
            for path in ("/api/availability/refreshes/", *(
                f"/api/availability/refreshes/{r.pk}/" for r in (frozen, empty, unrecorded)
            )):
                self.assertEqual(client.get(path).status_code, 200)
                # Checked after each GET, so one endpoint cannot repair another.
                if path.endswith("refreshes/"):
                    checked = (frozen, 2), (empty, 0), (unrecorded, 7)
                    for row, total in checked:
                        row.refresh_from_db()
                        self.assertEqual(row.total_titles, total)
            for row, total in ((frozen, 2), (empty, 0), (unrecorded, 7)):
                row.refresh_from_db()
                self.assertEqual(row.total_titles, total)
            self.assertFalse(unrecorded.sources.exists())

    def test_budgeted_refresh_uses_the_viewers_country(self):
        for client, owner in self.viewers():
            with patch(
                "tracker.services.bulk_refresh.eligible_aggregator_sources", return_value=[],
            ) as eligible, patch(
                "tracker.services.bulk_refresh._candidate_movies", return_value={},
            ):
                response = client.post("/api/watchlist/refresh/", {"budget": 1}, format="json")
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(eligible.call_args.args[1], COUNTRIES[owner])

    def test_availability_report(self):
        for client, owner in self.viewers():
            with patch(
                "tracker.views.build_run_summary", wraps=views.build_run_summary,
            ) as summary:
                response = client.get("/api/availability/report/")
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(summary.call_args.args[0], [self.own[owner].pk])
            self.assertEqual(summary.call_args.kwargs["country"], COUNTRIES[owner])

    def test_title_report_country(self):
        for client, owner in self.viewers():
            with patch(
                "tracker.views.title_source_report", wraps=views.title_source_report,
            ) as report:
                response = client.get(f"/api/availability/report/{self.shared.tmdb_id}/")
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(report.call_args.kwargs["country"], COUNTRIES[owner])


class TitleDetailOwnerTests(RequestOwnerTestCase):
    def _assert_personal(self, payload, owner):
        self.assertEqual(payload["user_data"]["rating"], RATINGS[owner])
        self.assertEqual(
            [event["rating"] for event in payload["watch_events"]], [RATINGS[owner]],
        )

    def test_movie_detail(self):
        for client, owner in self.viewers():
            response = client.get(f"/api/movie/{self.shared.pk}/")
            self._assert_personal(response.data, owner)
            self._assert_personal(response.data["movie"], owner)

    def test_prime_metadata(self):
        for _, owner in self.viewers():
            payload = views._prime_title_metadata(self.shared, owner)
            self._assert_personal(payload, owner)
            self._assert_personal(payload["movie"], owner)

    @patch("tracker.views.TMDbClient")
    def test_link_tmdb(self, client_cls):
        client_cls.return_value.details.return_value = TMDbItem(
            tmdb_id=self.shared.tmdb_id, title="Shared", year=2020, content_type="movie",
        )
        for client, owner in self.viewers():
            response = client.post(
                f"/api/movie/{self.shared.pk}/link-tmdb/",
                {"tmdb_id": self.shared.tmdb_id}, format="json",
            )
            self.assertEqual(response.status_code, 200, response.content)
            self._assert_personal(response.data["movie"], owner)


class ProviderOwnerTests(RequestOwnerTestCase):
    def test_subscription_responses(self):
        for client, owner in self.viewers():
            response = client.get("/api/subscriptions/")
            self.assertEqual(
                [row["provider"]["access_mode"] for row in response.data], [MODES[owner]],
            )
            response = client.post(
                "/api/subscriptions/",
                {"provider_slug": self.provider.slug, "access_mode": MODES[owner], "user_id": 1},
                format="json",
            )
            self.assertEqual(response.status_code, 201, response.content)
            self.assertEqual(response.data["provider"]["access_mode"], MODES[owner])

    @patch("tracker.views.select_provider_scraper")
    def test_import_url_subscribes_the_viewer(self, select):
        select.return_value.scraper.run.return_value = []
        for client, owner in self.viewers():
            Subscription.objects.filter(provider=self.provider).delete()
            with patch(
                "tracker.views.detect_provider_from_url", return_value=(self.provider, "q"),
            ):
                response = client.post(
                    "/api/scrapers/import-url/",
                    {"url": "https://owner-scraper.example.com/q", "user_id": 1}, format="json",
                )
            self.assertEqual(response.status_code, 201, response.content)
            self.assertEqual(
                Subscription.objects.get(provider=self.provider).user_id, owner,
            )
            self.assertTrue(response.data["provider"]["is_subscribed"])

    def test_scraper_review_responses(self):
        mapping = ScrapedContentMapping.objects.create(
            provider=self.provider, movie=self.shared, scraped_title="Shared",
            scraped_year=2020, scraped_url="https://owner-scraper.example/x",
            scraped_content_type="movie",
        )
        for client, owner in self.viewers():
            response = client.get("/api/scrapers/unresolved/")
            row = next(row for row in response.data if row["id"] == mapping.pk)
            self.assertEqual(row["provider"]["access_mode"], MODES[owner])
            with patch("tracker.views.confirm_mapping", return_value=mapping), patch(
                "tracker.views.verify_operator_mutation_guard", return_value=(True, None),
            ):
                response = client.post(
                    "/api/scrapers/confirm-match/",
                    {"mapping_id": mapping.pk, "tmdb_id": self.shared.tmdb_id,
                     "content_type": "movie"},
                    format="json",
                )
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.data["provider"]["access_mode"], MODES[owner])

    def test_unofficial_catalogue(self):
        _ingest(self.provider, self.shared, title="Shared", is_confirmed=True)
        for client, owner in self.viewers():
            response = client.get(f"/api/v2/unofficial/?provider={self.provider.slug}")
            self.assertEqual(
                [row["provider"]["access_mode"] for row in response.data["results"]],
                [MODES[owner]],
            )

    def test_unofficial_offers_country(self):
        for client, owner in self.viewers():
            with patch(
                "tracker.api_v2._title_availability", wraps=api_v2._title_availability,
            ) as availability:
                response = client.get(
                    f"/api/v2/unofficial/movie/{self.shared.tmdb_id}/offers/"
                )
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(availability.call_args.kwargs["country"], COUNTRIES[owner])


class NoViewerSerializerTests(RequestOwnerTestCase):
    def test_no_viewer_means_no_personal_data(self):
        movie = MovieDetailSerializer(self.shared).data
        self.assertIsNone(movie["user_data"])
        self.assertEqual(movie["watch_events"], [])
        provider = ProviderSerializer(self.provider).data
        self.assertFalse(provider["is_subscribed"])
        self.assertIsNone(provider["access_mode"])


@override_settings(WTDW_LEGACY_OWNER_ID=None)
class DefaultOwnerTests(RequestOwnerTestCase):
    """No login and no configured owner keeps the original owner 1."""

    def test_reads_and_writes_stay_with_owner_1(self):
        client = APIClient()
        self.assertEqual(
            [row["movie"]["title"] for row in client.get("/api/watchlist/").data], ["Own 1"],
        )
        self.assertEqual(client.get("/api/preferences/").data["current_country"], "US")
        detail = client.get(f"/api/movie/{self.shared.pk}/").data
        self.assertEqual(detail["user_data"]["rating"], RATINGS[DEFAULT_OWNER])
        self.assertEqual(detail["movie"]["user_data"]["rating"], RATINGS[DEFAULT_OWNER])
        subscriptions = client.get("/api/subscriptions/").data
        self.assertEqual(subscriptions[0]["provider"]["access_mode"], MODES[DEFAULT_OWNER])
        movie = self.new_movie(DEFAULT_OWNER, 30000)
        client.post(
            "/api/watchlist/resolve/", {"selections": [{"tmdb_id": movie.tmdb_id}]},
            format="json",
        )
        self.assertEqual(self.owners_of(movie), [DEFAULT_OWNER])


class SecondOwnerSameTitleTests(RequestOwnerTestCase):
    """Two owners can save the same title, each from the same source (#96)."""

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_login(self.bob)

    def assert_both_own_it_once(self, source):
        self.assertCountEqual(
            WatchlistItem.objects.filter(movie=self.shared).values_list("user_id", "source"),
            [(ALICE, source), (BOB, source)],
        )

    @patch("tracker.services.enrichment.TMDbClient")
    def test_manual_add(self, client_cls):
        client_cls.return_value.details.return_value = TMDbItem(
            tmdb_id=self.shared.tmdb_id, title="Shared", year=2020, content_type="movie",
        )
        WatchlistItem.objects.create(user_id=ALICE, movie=self.shared, source="manual")
        for expected in (201, 200):
            response = self.client.post(
                "/api/watchlist/add/", {"tmdb_id": self.shared.tmdb_id}, format="json",
            )
            self.assertEqual(response.status_code, expected, response.content)
            self.assert_both_own_it_once("manual")

    def test_resolve(self):
        WatchlistItem.objects.create(
            user_id=ALICE, movie=self.shared, source="letterboxd_resolved",
        )
        for expected in (201, 200):
            response = self.client.post(
                "/api/watchlist/resolve/",
                {"selections": [{"tmdb_id": self.shared.tmdb_id}]}, format="json",
            )
            self.assertEqual(response.status_code, expected, response.content)
            self.assert_both_own_it_once("letterboxd_resolved")

    def test_import(self):
        WatchlistItem.objects.create(user_id=ALICE, movie=self.shared, source="letterboxd")
        rows = [LetterboxdRow(title="Shared", year=2020)]
        for _ in range(2):
            with patch("tracker.views.fetch_profile_rows", return_value=(rows, 1)):
                response = self.client.post(
                    "/api/importers/letterboxd-url/",
                    {"url": "https://letterboxd.com/someone/watchlist/"}, format="json",
                )
            self.assertEqual(response.status_code, 200, response.content)
            self.assert_both_own_it_once("letterboxd")

    def test_removing_it_keeps_the_other_owners_entry(self):
        for owner in (ALICE, BOB):
            WatchlistItem.objects.create(user_id=owner, movie=self.shared, source="manual")
        response = self.client.delete(f"/api/watchlist/remove/{self.shared.tmdb_id}/")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.owners_of(self.shared), [ALICE])


@override_settings(WTDW_LEGACY_OWNER_ID=None)
class DefaultOwnerResponseTests(RequestOwnerTestCase):
    """Not logged in and nothing configured: owner 1, as before."""

    def test_reads_and_writes_stay_with_owner_1(self):
        client = APIClient()
        own = self.own[DEFAULT_OWNER]
        self.assertEqual(client.get("/api/preferences/").data["current_country"], "US")
        self.assertEqual([i["movie"]["id"] for i in client.get("/api/watchlist/").data], [own.pk])
        detail = client.get(f"/api/movie/{self.shared.pk}/").data
        for data in (detail, detail["movie"]):
            self.assertEqual(data["user_data"]["rating"], 1.0)
            self.assertEqual([e["rating"] for e in data["watch_events"]], [1.0])
        [provider] = [p for p in client.get("/api/providers/").data if p["slug"] == self.provider.slug]
        self.assertEqual((provider["is_subscribed"], provider["access_mode"]), (True, "included"))
        for kind in ("watchlist", "watched"):
            body = client.get(f"/api/export/{kind}/").content.decode()
            self.assertIn("Own 1", body)
            self.assertNotIn(f"Own {ALICE}", body)
        RefreshRequest.objects.all().delete()  # opening the detail page queued one
        response = client.post("/api/watchlist/refresh-explicit/", {}, format="json")
        self.assertEqual(response.status_code, 202, response.content)
        self.assertEqual(
            set(RefreshRequest.objects.values_list("movie_id", "country")), {(own.pk, "US")},
        )
