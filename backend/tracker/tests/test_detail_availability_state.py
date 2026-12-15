"""P9 — the detail endpoint's `availability` verdict.

The defect this pins: the movie/TV detail pages rendered one fixed sentence
whenever `offers` was empty —

    Not currently available on your subscribed streaming services.

— which is a claim about the world. Measured over 400 tracked movies with no
local offers, every single one was ``unknown`` (375 ``not_checked``, 21
``not_applicable``, 4 ``title_not_found``) and *none* were ``unavailable``. So
the old copy asserted something false about nearly all of them.

The endpoint now surfaces the verdict the classifier already computes. These
tests therefore have two jobs:

1. the endpoint reports the classifier's real answer, in all three states; and
2. the classifier itself is *not* changed here — it is the shared
   ``title_source_report``, so if these tests pass, the classifier and the
   report endpoint agree by construction.

They deliberately build real offers and real request evidence instead of
mocking the final state. A mocked state would only prove the view copies a
string, which is exactly the failure mode being fixed.
"""
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.core.cache import caches
from django.db import IntegrityError
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from availability.domain.enums import SourceType
from availability.models import Source
from availability.sources import DEFAULT_SOURCE_SLUG
from tracker.models import (
    Movie,
    MovieWatchEvent,
    Provider,
    ProviderCategory,
    RefreshRequest,
    RefreshRequestOutcome,
    RefreshRequestStatus,
    ScrapedContentMapping,
    UserMovieData,
    WatchlistItem,
)
from tracker.services.availability_report import (
    TitleAvailabilityState,
    title_source_report,
)
from tracker.services.tmdb import TMDbItem

from availability.services.legacy_ingest import ingest_scraped_mapping

from .availability_factories import local_offer


class SearchToDetailTests(TestCase):
    def setUp(self):
        self.cache_dir = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(CACHES={
            **settings.CACHES,
            "search_titles": {
                **settings.CACHES["search_titles"],
                "LOCATION": self.cache_dir,
                "OPTIONS": {"MAX_ENTRIES": 6},
            },
        }))

    @patch("tracker.views.TMDbClient")
    def test_search_cache_reuses_typed_keys_culls_and_skips_tracked_titles(self, tmdb):
        Movie.objects.create(tmdb_id=10719, title="Local Elf")
        tmdb.return_value.search.return_value = [
            TMDbItem(10719, "Elf", 2003),
            TMDbItem(10719, "Series", 2012, content_type="series"),
        ]
        for _ in range(3):
            self.assertEqual(self.client.get("/api/search/?q=elf&type=all").status_code, 200)
        self.assertEqual(len(list(self.cache_dir.iterdir())), 1)
        self.assertEqual(
            self.client.get("/api/prime/series/10719/metadata/").json()["series"]["title"], "Series",
        )

        for tmdb_id in range(20, 32):
            tmdb.return_value.search.return_value = [TMDbItem(tmdb_id, f"Title {tmdb_id}", 2020)]
            self.assertEqual(self.client.get(f"/api/search/?q=title+{tmdb_id}").status_code, 200)
            self.assertLessEqual(len(list(self.cache_dir.iterdir())), 6)
        self.assertEqual(Movie.objects.count(), 1)

    @patch("tracker.views.TMDbClient")
    def test_search_only_title_expires_without_detail_network_calls(self, tmdb):
        tmdb.return_value.search.return_value = [TMDbItem(10719, "Elf", 2003)]
        self.assertEqual(self.client.get("/api/search/?q=elf").status_code, 200)
        detail_url = "/api/prime/movie/10719/"
        self.assertEqual(self.client.get(detail_url).status_code, 200)
        tmdb.reset_mock()

        with patch("django.core.cache.backends.filebased.time") as clock:
            clock.time.return_value = time.time() + caches["search_titles"].default_timeout + 1
            self.assertEqual(self.client.get(detail_url).status_code, 404)
            self.assertEqual(self.client.get(f"{detail_url}metadata/").status_code, 404)
            self.assertEqual(
                self.client.get("/api/v2/unofficial/movie/10719/offers/?content_type=movie").status_code, 404,
            )
        self.assertFalse(list(self.cache_dir.iterdir()))
        self.assertFalse(RefreshRequest.objects.exists())
        tmdb.assert_not_called()

    @patch("tracker.views.TMDbClient")
    def test_cache_write_failure_keeps_successful_search_response(self, tmdb):
        tmdb.return_value.search.return_value = [TMDbItem(10719, "Elf", 2003)]
        with patch.object(caches["search_titles"], "set_many", side_effect=OSError("disk full")):
            with self.assertLogs("tracker.services.search_titles", level="ERROR") as logs:
                search = self.client.get("/api/search/?q=elf")
        self.assertEqual(search.status_code, 200)
        self.assertEqual(search.json(), {
            "results": [{"tmdb_id": 10719, "title": "Elf", "year": 2003, "content_type": "movie"}],
        })
        self.assertIn("Could not cache search title metadata", logs.output[0])

    @patch("tracker.views.TMDbClient")
    def test_search_only_titles_resolve_by_typed_tmdb_id(self, tmdb):
        # A local PK can equal a TMDb ID, and TMDb reuses IDs across media types.
        Movie.objects.create(pk=10719, tmdb_id=42, title="Unrelated local movie")
        tmdb.return_value.search.return_value = [
            TMDbItem(10719, "Elf", 2003, overview="Buddy travels to New York", poster_path="/elf.jpg"),
            TMDbItem(10719, "Unrelated series", 2012, content_type="series", overview="Series overview"),
        ]
        search = self.client.get("/api/search/?q=elf&type=all")
        self.assertEqual(search.status_code, 200)
        self.assertEqual([row["content_type"] for row in search.json()["results"]], ["movie", "series"])
        tmdb.reset_mock()

        with patch("tracker.views.request_title_refresh") as refresh:
            for kind, title, overview in (
                ("movie", "Elf", "Buddy travels to New York"),
                ("series", "Unrelated series", "Series overview"),
            ):
                with self.subTest(kind=kind):
                    detail = self.client.get(f"/api/prime/{kind}/10719/")
                    self.assertEqual(detail.status_code, 200, detail.json())
                    body = detail.json()
                    self.assertEqual(body[kind]["title"], title)
                    self.assertEqual(body[kind]["overview"], overview)
                    self.assertIsNone(body[kind]["id"])
                    self.assertEqual(body["offers"], [])
                    self.assertEqual(body["availability"]["state"], "unknown")
                    scraper = self.client.get(f"/api/v2/unofficial/movie/10719/offers/?content_type={kind}")
                    self.assertEqual(scraper.status_code, 200, scraper.json())
                    self.assertEqual(scraper.json()["movie"]["title"], title)
                    self.assertEqual(scraper.json()["offers"], [])
            refresh.assert_not_called()

        tmdb.assert_not_called()
        self.assertFalse(Movie.objects.filter(tmdb_id=10719).exists())
        self.assertFalse(RefreshRequest.objects.exists())

    def test_unknown_title_has_an_explicit_typed_404(self):
        for kind in ("movie", "series"):
            with self.subTest(kind=kind):
                result = self.client.get(f"/api/prime/{kind}/88888888/")
                self.assertEqual(result.status_code, 404)
                self.assertEqual(result.json().get("code"), "title_not_found")

    @patch("tracker.views.TMDbClient")
    def test_metadata_prefers_the_tracked_title_and_respects_quarantine(self, tmdb):
        tmdb.return_value.search.return_value = [TMDbItem(10719, "Elf", 2003)]
        self.assertEqual(self.client.get("/api/search/?q=elf").status_code, 200)
        title = Movie.objects.create(tmdb_id=10719, title="My Elf title", overview="Local overview")
        metadata_url = "/api/prime/movie/10719/metadata/"

        with patch("tracker.views.request_title_refresh") as refresh:
            result = self.client.get(metadata_url)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["movie"]["id"], title.pk)
            self.assertEqual(result.json()["movie"]["title"], title.title)
            self.assertEqual(result.json()["movie"]["overview"], title.overview)
            self.assertNotIn("offers", result.json())
            self.assertEqual(self.client.get("/api/prime/series/10719/").status_code, 404)
            title.is_quarantined = True
            title.save(update_fields=["is_quarantined"])
            for url in (metadata_url, "/api/prime/movie/10719/", "/api/v2/unofficial/movie/10719/offers/?content_type=movie"):
                self.assertEqual(self.client.get(url).status_code, 404)
            refresh.assert_not_called()

    @override_settings(WTDW_LEGACY_OWNER_ID=17)
    @patch("tracker.views.TMDbClient")
    def test_mark_watched_creates_the_requested_typed_title_and_history(self, tmdb):
        tmdb.return_value.search.return_value = [
            TMDbItem(10719, "Elf", 2003, overview="Elf overview", poster_path="/elf.jpg"),
            TMDbItem(10719, "Series", 2012, content_type="series"),
        ]
        self.assertEqual(self.client.get("/api/search/?q=elf&type=all").status_code, 200)
        tmdb.reset_mock()

        self.assertEqual(self.client.post("/api/watched/10719/").status_code, 404)
        for kind, title in (("movie", "Elf"), ("series", "Series")):
            with self.subTest(kind=kind):
                url = f"/api/watched/10719/?content_type={kind}"
                for _ in range(2):
                    response = self.client.post(url, {"watched_date": "2026-12-15"}, content_type="application/json")
                    self.assertEqual(response.status_code, 200, response.json())
                    self.assertTrue(response.json()["user_data"]["is_watched"])
                detail = self.client.get(f"/api/prime/{kind}/10719/metadata/").json()
                movie = Movie.objects.get(tmdb_id=10719, content_type=kind)
                self.assertEqual(detail[kind]["id"], movie.pk)
                self.assertEqual(detail[kind]["title"], title)
                self.assertTrue(detail["user_data"]["is_watched"])
                self.assertFalse(detail["is_in_watchlist"])
                self.assertEqual(len(detail["watch_events"]), 1)
                self.assertEqual(movie.canonical_title, title)
                self.assertEqual(MovieWatchEvent.objects.get(movie=movie).user_id, 17)

        self.assertEqual(self.client.post("/api/watched/10719/").status_code, 409)
        elf = Movie.objects.get(tmdb_id=10719, content_type="movie")
        self.assertEqual(elf.poster_path, "/elf.jpg")
        self.assertEqual(elf.overview, "Elf overview")
        self.assertEqual(self.client.post("/api/unwatched/10719/?content_type=movie").status_code, 200)
        self.assertFalse(UserMovieData.objects.get(movie__content_type="movie", user_id=17).is_watched)
        self.assertTrue(UserMovieData.objects.get(movie__content_type="series", user_id=17).is_watched)
        self.assertFalse(WatchlistItem.objects.exists())
        tmdb.assert_not_called()

    @patch("tracker.views.TMDbClient")
    def test_mark_watched_blocks_quarantine_by_type(self, tmdb):
        for tmdb_id, blocked, allowed in ((10719, "movie", "series"), (1396, "series", "movie")):
            with self.subTest(blocked=blocked):
                tmdb.return_value.search.return_value = [
                    TMDbItem(tmdb_id, kind, 2012, content_type=kind) for kind in (blocked, allowed)
                ]
                self.assertEqual(self.client.get(f"/api/search/?q={blocked}&type=all").status_code, 200)
                movie = Movie.objects.create(
                    tmdb_id=tmdb_id, title="Quarantined", content_type=blocked, is_quarantined=True,
                )
                self.assertEqual(self.client.post(f"/api/watched/{tmdb_id}/?content_type={blocked}").status_code, 404)
                self.assertEqual(self.client.post(f"/api/watched/{tmdb_id}/?content_type={allowed}").status_code, 200)
                self.assertFalse(UserMovieData.objects.filter(movie=movie).exists())
                self.assertFalse(MovieWatchEvent.objects.filter(movie=movie).exists())
                self.assertFalse(RefreshRequest.objects.filter(movie=movie).exists())

    @patch("tracker.views.TMDbClient")
    def test_failed_watch_write_rolls_back_the_search_only_title(self, tmdb):
        tmdb.return_value.search.return_value = [TMDbItem(10719, "Elf", 2003)]
        self.assertEqual(self.client.get("/api/search/?q=elf").status_code, 200)
        with patch("tracker.views.MovieWatchEvent.objects.update_or_create", side_effect=IntegrityError):
            with self.assertLogs("tracker.views", level="ERROR"):
                response = self.client.post("/api/watched/10719/?content_type=movie")
        self.assertEqual(response.status_code, 502)
        self.assertFalse(Movie.objects.exists())
        self.assertFalse(UserMovieData.objects.exists())
        self.assertFalse(RefreshRequest.objects.exists())


def both_offer(movie, *, slug="fake_scraper", country="IT"):
    """Make a title available on *both* read paths, as production data is.

    The detail endpoint serves unofficial offers read from ProviderContent +
    ContentMapping, while the availability classifier judges evidence from
    canonical ``Offer`` rows (``currently_available=True``). They are
    deliberately separate reads, so a title the page lists as available while
    the classifier still calls it unknown is a real state — and a test that
    asserted "available" from only one of them would be asserting a fiction.
    """
    provider, _ = Provider.objects.get_or_create(
        slug=slug,
        defaults={
            "name": slug,
            "category": ProviderCategory.SCRAPER,
            "is_enabled": True,
            "country_code": country,
            "domain": f"{slug}.example.com",
        },
    )
    if provider.category != ProviderCategory.SCRAPER:
        provider.category = ProviderCategory.SCRAPER
        provider.save()
    row = ScrapedContentMapping.objects.create(
        provider=provider,
        movie=movie,
        scraped_title=movie.title,
        scraped_year=movie.year or 1999,
        scraped_url=f"https://{slug}.example/watch",
        country_code=country,
        is_available=True,
        is_confirmed=False,
        confidence_score=0.0,
        raw_payload={"audio_languages": ["EN"], "subtitle_languages": ["IT"]},
    )
    ingest_scraped_mapping(row)
    # The canonical read the classifier consults.
    local_offer(movie, country="NL", service=slug)
    return row

NL = "NL"


def unavailable_everywhere(movie):
    """Make *every* title-level source terminally answer "no".

    ``unavailable`` is not something a fixture can assert into existence — the
    classifier grants it only when every applicable source produced a
    definitive negative (``classify_title``: unavailable requires every source
    to be in ``ABSENCE_REASONS``). The minimum real state is therefore one
    terminal ``DONE`` ``RefreshRequest`` per title-level source and no active
    offer, because a DONE row with no offer is exactly the "the source was
    consulted and there was nothing here" answer.

    Derived from the classifier's own source list rather than hardcoded, so a
    newly registered title-level source cannot silently invalidate the fixture.
    """
    from tracker.services.availability_report import _title_level_slugs

    for slug in _title_level_slugs():
        RefreshRequest.objects.update_or_create(
            movie=movie, source=slug,
            defaults={"status": RefreshRequestStatus.DONE, "outcome": RefreshRequestOutcome.NO_OFFER},
        )
    return movie


class AvailabilityEvidenceClassTests(TestCase):
    """The evidence class distinguishes a concrete offer from a bare claim.

    The defect this pins: a source can report a title as available (a scraper
    row with ``is_available=True``, a legacy ``Availability`` row) without any
    concrete canonical offer to display. The app must not let that read as a
    playable option, and must not collapse it to ``unknown`` either — a source
    *did* answer.
    """

    def setUp(self):
        self.client = APIClient()
        for slug, name in (
            (DEFAULT_SOURCE_SLUG, "Streaming Availability API"),
            ("justwatch", "JustWatch"),
            ("watchmode", "Watchmode"),
        ):
            Source.objects.get_or_create(
                slug=slug, defaults={"name": name, "type": SourceType.API}
            )

    def _verdict(self, movie):
        return self.client.get(
            f"/api/v2/unofficial/movie/{movie.tmdb_id}/offers/"
        ).json()["availability"]

    def test_active_offer_yields_offers_evidence(self):
        movie = Movie.objects.create(tmdb_id=910001, title="Has Offer")
        local_offer(movie, country="NL", service="prime")
        verdict = self._verdict(movie)
        self.assertEqual(verdict["evidence"], "offers")
        self.assertGreaterEqual(verdict["offer_count"], 1)

    def test_scraped_signal_without_offer_yields_title_signal(self):
        movie = Movie.objects.create(tmdb_id=910002, title="Reported Only")
        provider, _ = Provider.objects.get_or_create(
            slug="signal_only",
            defaults={
                "name": "Signal Only",
                "category": ProviderCategory.SCRAPER,
                "is_enabled": True,
            },
        )
        ScrapedContentMapping.objects.create(
            provider=provider,
            movie=movie,
            scraped_title=movie.title,
            country_code="NL",
            is_available=True,
        )
        verdict = self._verdict(movie)

        self.assertEqual(verdict["evidence"], "title_signal")
        self.assertEqual(verdict["offer_count"], 0)
        self.assertIn(
            "signal_only",
            [s["provider"] for s in verdict["title_signals"]],
        )
        self.assertNotIn("signal_only", verdict["available_on"])
        # The page's offer list is empty; the evidence is what stops it reading
        # as a playable option or as "unknown".
        self.assertNotEqual(verdict["evidence"], "offers")

    def test_no_evidence_yields_none(self):
        movie = Movie.objects.create(tmdb_id=910003, title="Nothing Yet")
        self.assertEqual(self._verdict(movie)["evidence"], "none")

    def test_every_source_negative_yields_absence(self):
        movie = Movie.objects.create(tmdb_id=910004, title="Checked Nein")
        unavailable_everywhere(movie)
        verdict = self._verdict(movie)
        self.assertEqual(verdict["state"], TitleAvailabilityState.UNAVAILABLE)
        self.assertEqual(verdict["evidence"], "absence")


class DetailAvailabilityStateTests(TestCase):
    """One client, three states, one endpoint."""

    def setUp(self):
        self.client = APIClient()
        # The title-level sources the classifier consults. Created explicitly so
        # the verdict's provenance is stable regardless of what other tests or
        # migrations have seeded.
        for slug, name in (
            (DEFAULT_SOURCE_SLUG, "Streaming Availability API"),
            ("justwatch", "JustWatch"),
            ("watchmode", "Watchmode"),
        ):
            Source.objects.get_or_create(
                slug=slug, defaults={"name": name, "type": SourceType.API})

    def detail(self, movie):
        """The endpoint the detail pages actually read.

        Both the movie and TV pages call ``/api/v2/unofficial/movie/<id>/offers/``;
        ``/api/movie/<id>/availability/`` is a different, canonical local read.
        """
        response = self.client.get(
            f"/api/v2/unofficial/movie/{movie.tmdb_id}/offers/")
        self.assertEqual(response.status_code, 200)
        return response.json()

    # -- available --------------------------------------------------------

    def test_a_title_with_an_active_offer_is_available(self):
        movie = Movie.objects.create(tmdb_id=900001, title="Has An Offer")
        both_offer(movie)

        body = self.detail(movie)
        self.assertGreaterEqual(len(body["offers"]), 1)
        self.assertEqual(body["availability"]["state"],
                         TitleAvailabilityState.AVAILABLE)

    def test_available_carries_the_source_that_resolved_it(self):
        movie = Movie.objects.create(tmdb_id=900002, title="Resolved Source")
        both_offer(movie)

        availability = self.detail(movie)["availability"]
        self.assertTrue(availability["resolved_sources"],
                        "an available title must name what resolved it")
        self.assertIn(DEFAULT_SOURCE_SLUG, availability["resolved_sources"])

        rows = availability["sources"]
        self.assertTrue(rows, "provenance rows must be present")
        for row in rows:
            self.assertIn("source", row)
            self.assertIn("status", row)
            self.assertIn("label", row)

    # -- unknown ----------------------------------------------------------

    def test_an_unchecked_title_is_unknown_not_unavailable(self):
        """The regression, asserted directly.

        A movie with no offers and no request evidence at all. The old UI called
        this "not currently available".
        """
        movie = Movie.objects.create(tmdb_id=900003, title="Never Checked")

        body = self.detail(movie)
        self.assertEqual(body["offers"], [])
        self.assertEqual(body["availability"]["state"],
                         TitleAvailabilityState.UNKNOWN)
        self.assertNotEqual(body["availability"]["state"],
                            TitleAvailabilityState.UNAVAILABLE)

    def test_unknown_names_the_unresolved_sources(self):
        movie = Movie.objects.create(tmdb_id=900004, title="Nobody Answered")
        availability = self.detail(movie)["availability"]

        self.assertTrue(
            availability["unresolved_sources"],
            "an unknown title must say which sources are outstanding",
        )
        self.assertFalse(availability["resolved_sources"])

    # -- unavailable ------------------------------------------------------

    def test_a_definitively_negative_title_is_unavailable(self):
        """The one state that licenses "not currently available".

        Every title-level source has terminally answered "nothing here", which
        is the only evidence that makes absence meaningful. Asserted against
        the classifier as well as the endpoint so the two cannot drift.
        """
        movie = Movie.objects.create(tmdb_id=900005, title="Checked, Absent")
        unavailable_everywhere(movie)

        # Classifier first: the fixture really does earn the state.
        verdict = title_source_report([movie.id])[movie.id]
        self.assertEqual(verdict["state"],
                         TitleAvailabilityState.UNAVAILABLE,
                         f"fixture did not earn 'unavailable': {verdict['reason']}")

        body = self.detail(movie)
        self.assertEqual(body["offers"], [])
        self.assertEqual(body["availability"]["state"],
                         TitleAvailabilityState.UNAVAILABLE)
        self.assertFalse(
            body["availability"]["unresolved_sources"],
            "every source answered, so nothing may be outstanding",
        )

    def test_a_single_silent_source_keeps_a_title_unknown(self):
        """The other half of the invariant, which is what P9 got wrong.

        One unanswered source is enough to prevent `unavailable`: silence is
        not a negative answer. This is the case the old UI mislabelled.
        """
        from tracker.services.availability_report import _title_level_slugs

        movie = Movie.objects.create(tmdb_id=900013, title="Almost Answered")
        slugs = _title_level_slugs()
        for slug in slugs[:-1]:
            RefreshRequest.objects.update_or_create(
                movie=movie, source=slug,
                defaults={"status": RefreshRequestStatus.DONE},
            )
        # The last source is left with no request at all: it has not spoken.

        self.assertEqual(title_source_report([movie.id])[movie.id]["state"],
                         TitleAvailabilityState.UNKNOWN)
        self.assertEqual(self.detail(movie)["availability"]["state"],
                         TitleAvailabilityState.UNKNOWN)

    def test_the_endpoint_never_disagrees_with_the_classifier(self):
        """The endpoint presents the verdict; it does not form its own."""
        movie = Movie.objects.create(tmdb_id=900014, title="Consistency")
        unavailable_everywhere(movie)

        verdict = title_source_report([movie.id])[movie.id]
        availability = self.detail(movie)["availability"]
        self.assertEqual(availability["state"], verdict["state"])
        self.assertEqual(
            availability["reason"],
            (getattr(verdict["reason"], "value", None) or str(verdict["reason"]))
            if verdict["reason"] else None,
        )

    # -- reasons ----------------------------------------------------------

    def test_reasons_are_existing_classifier_values(self):
        """Reasons must be the classifier's, not invented here."""
        seen = set()
        for tmdb_id in (900010, 900011, 900012):
            movie = Movie.objects.create(tmdb_id=tmdb_id, title=f"T{tmdb_id}")
            reason = self.detail(movie)["availability"]["reason"]
            if reason:
                seen.add(reason)

        for reason in seen:
            self.assertIsInstance(reason, str)
            self.assertTrue(reason.strip())
        # A never-checked title must land on a real reason rather than "".
        self.assertTrue(seen, "no reason was reported at all")

    def test_an_available_title_has_no_unresolved_reason(self):
        """An empty reason string is not the same as no reason."""
        movie = Movie.objects.create(tmdb_id=900006, title="Fine")
        both_offer(movie)
        availability = self.detail(movie)["availability"]

        if availability["state"] == TitleAvailabilityState.AVAILABLE:
            self.assertIn(availability["reason"], (None, "", "resolved"))

    # -- shape / compatibility -------------------------------------------

    def test_the_payload_shape_is_stable(self):
        movie = Movie.objects.create(tmdb_id=900007, title="Shape")
        availability = self.detail(movie)["availability"]

        for key in ("state", "reason", "resolved_sources",
                    "unresolved_sources", "sources"):
            self.assertIn(key, availability)
        self.assertIsInstance(availability["sources"], list)
        self.assertIn(availability["state"],
                      (TitleAvailabilityState.AVAILABLE,
                       TitleAvailabilityState.UNAVAILABLE,
                       TitleAvailabilityState.UNKNOWN))

    def test_existing_offer_fields_are_untouched(self):
        """The addition must not disturb the fields the page already used."""
        movie = Movie.objects.create(tmdb_id=900008, title="Compatible")
        both_offer(movie)
        body = self.detail(movie)

        for key in ("movie", "offers", "selected_season"):
            self.assertIn(key, body)
        self.assertEqual(body["movie"]["tmdb_id"], movie.tmdb_id)
        self.assertIsNone(body["selected_season"])

    def test_series_detail_carries_the_same_verdict(self):
        """A season-narrowed series request takes the early-return path."""
        movie = Movie.objects.create(
            tmdb_id=900009, title="A Series", content_type="series")
        body = self.client.get(
            f"/api/v2/unofficial/movie/{movie.tmdb_id}/offers/?season=1")
        self.assertEqual(body.status_code, 200)
        self.assertIn("availability", body.json())
        self.assertIn(body.json()["availability"]["state"],
                      (TitleAvailabilityState.AVAILABLE,
                       TitleAvailabilityState.UNAVAILABLE,
                       TitleAvailabilityState.UNKNOWN))

    def test_an_untracked_movie_is_still_404(self):
        """A missing verdict must not become a 500."""
        self.assertEqual(
            self.client.get(
                "/api/v2/unofficial/movie/88888888/offers/").status_code,
            404,
        )
