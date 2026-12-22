"""Season-aware availability for series (Phase 3).

Three layers:
- upstream payload parsing + season-number resolution (no network, no DB);
- the legacy ``_write_result`` helper persisting ``seasons_available``;
- the series detail endpoint end-to-end: ``?season=N`` in, canonical
  season-filtered offers out.
"""
from datetime import timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from tracker.models import (
    Availability,
    Movie,
    Provider,
    Subscription,
)
from tracker.services.cache import AvailabilityCache
from tracker.services.offers import Offer
from tracker.services.streaming_api import (
    StreamingAvailabilityClient,
    StreamingOffer,
    StreamingResult,
    StreamingSeason,
    resolve_season_number,
)
from tracker.tests.availability_factories import local_offer

SEASONS_DATA = [
    {"season_number": 1, "name": "Season 1", "episode_count": 10, "poster_path": "/s1.jpg"},
    {"season_number": 2, "name": "Season 2", "episode_count": 8, "poster_path": "/s2.jpg"},
    {"season_number": 3, "name": "Season 3", "episode_count": 6, "poster_path": "/s3.jpg"},
]


def _option(offer_type="subscription", service_id="prime", service_name="Prime Video"):
    """A v4 season/show streaming option (same shape at both levels)."""
    return {
        "type": offer_type,
        "quality": "hd",
        "link": "https://example.com/watch",
        "service": {"id": service_id, "name": service_name},
        "audios": [{"language": "eng", "region": "USA"}],
        "subtitles": [{"closedCaptions": False, "locale": {"language": "eng", "region": "USA"}}],
    }


def _offer(country="US", service_id="prime", service_name="Prime Video", offer_type="subscription"):
    return StreamingOffer(
        country=country,
        service_id=service_id,
        service_name=service_name,
        offer_type=offer_type,
        quality="hd",
        audio_languages=["EN"],
        subtitle_languages=["EN"],
    )


class SeasonPayloadParsingTests(SimpleTestCase):
    """``seasons[]`` parsing — movie payloads, option shape, malformed input."""

    def test_movie_payload_has_no_seasons(self):
        self.assertEqual(StreamingAvailabilityClient._parse_seasons({}), [])
        self.assertEqual(StreamingAvailabilityClient._parse_seasons({"title": "Film"}), [])
        self.assertEqual(StreamingAvailabilityClient._parse_seasons({"seasons": None}), [])

    def test_series_seasons_keep_titles_and_parsed_options(self):
        payload = {
            "seasons": [
                {
                    "itemType": "season",
                    "title": "Season 1",
                    "streamingOptions": {
                        "us": [
                            _option(),
                            _option(offer_type="rent"),
                            _option(offer_type="buy"),
                        ],
                        "it": [_option(service_id="netflix", service_name="Netflix")],
                    },
                },
                {"title": "Series 2", "streamingOptions": {"us": [_option()]}},
            ]
        }
        seasons = StreamingAvailabilityClient._parse_seasons(payload)

        self.assertEqual([s.title for s in seasons], ["Season 1", "Series 2"])
        # No upstream season number in v4; callers resolve it from the title.
        self.assertEqual([s.number for s in seasons], [None, None])

        first = seasons[0]
        self.assertEqual(
            [(o.country, o.service_id, o.offer_type) for o in first.offers],
            # rent/buy filtered out at parse time, exactly like show-level offers.
            [("US", "prime", "subscription"), ("IT", "netflix", "subscription")],
        )
        self.assertEqual(first.offers[0].audio_languages, ["EN"])
        self.assertEqual(first.offers[0].subtitle_languages, ["EN"])
        self.assertEqual(first.offers[0].link, "https://example.com/watch")

    def test_explicit_season_number_is_taken_from_the_payload(self):
        seasons = StreamingAvailabilityClient._parse_seasons(
            {"seasons": [{"number": 4}, {"seasonNumber": 5}]}
        )
        self.assertEqual([s.number for s in seasons], [4, 5])

    def test_malformed_season_entries_never_raise(self):
        seasons = StreamingAvailabilityClient._parse_seasons(
            {"seasons": [None, 7, [], {"streamingOptions": None}, {"title": 123}]}
        )
        # Non-dicts are dropped; the option-less and numeric-title entries stay
        # harmless instead of raising.
        self.assertEqual(len(seasons), 2)
        self.assertEqual(seasons[0].title, "")
        self.assertEqual(seasons[0].offers, [])
        self.assertEqual(seasons[1].title, "123")


class ResolveSeasonNumberTests(SimpleTestCase):
    """Title → TMDb ``season_number`` mapping."""

    @staticmethod
    def _season(title, number=None):
        return StreamingSeason(title=title, number=number)

    def test_trailing_number_of_the_title(self):
        self.assertEqual(resolve_season_number(self._season("Season 2"), []), 2)
        self.assertEqual(resolve_season_number(self._season("Series 10"), []), 10)
        self.assertEqual(resolve_season_number(self._season("Season 2"), SEASONS_DATA), 2)

    def test_exact_match_against_tmdb_season_names(self):
        data = [{"season_number": 13, "name": "Flux"}]
        self.assertEqual(resolve_season_number(self._season("Flux"), data), 13)
        self.assertEqual(resolve_season_number(self._season("flux"), data), 13)

    def test_specials_title_maps_to_season_zero(self):
        self.assertEqual(resolve_season_number(self._season("Specials"), []), 0)
        # TMDb does not list a specials season here, so it is not a match.
        self.assertIsNone(
            resolve_season_number(self._season("Specials"), SEASONS_DATA)
        )

    def test_explicit_number_wins(self):
        self.assertEqual(resolve_season_number(self._season("Season 9", number=7), SEASONS_DATA), 7)

    def test_title_without_signal_returns_none(self):
        self.assertIsNone(resolve_season_number(self._season("The Beginning"), []))
        self.assertIsNone(resolve_season_number(self._season(""), SEASONS_DATA))

    def test_number_absent_from_tmdb_season_list_is_rejected(self):
        self.assertIsNone(resolve_season_number(self._season("Season 9"), SEASONS_DATA))
        # Without TMDb metadata there is nothing to contradict the title.
        self.assertEqual(resolve_season_number(self._season("Season 9"), []), 9)


class SeasonCacheTests(TestCase):
    """``seasons_available`` write semantics of the legacy ``_write_result`` helper.

    Season-filtered *reads* live on the canonical read path
    (``SeasonEndToEndEndpointTests`` below and the availability query tests);
    this class only guards the legacy write helper that ``seed_prime_fixture``
    still uses.
    """

    @staticmethod
    def _result(with_seasons=True):
        show_offers = [
            _offer(service_id="prime", service_name="Prime Video"),
            _offer(service_id="hulu", service_name="Hulu"),
        ]
        seasons = []
        if with_seasons:
            seasons = [
                StreamingSeason(
                    title="Season 1",
                    offers=[
                        _offer(service_id="prime", service_name="Prime Video"),
                        _offer(service_id="netflix", service_name="Netflix"),
                    ],
                ),
                StreamingSeason(
                    title="Season 2",
                    offers=[_offer(service_id="netflix", service_name="Netflix")],
                ),
                # Not a season TMDb knows about — must never be persisted.
                StreamingSeason(title="Season 9", offers=[_offer(service_id="prime")]),
            ]
        return StreamingResult(tmdb_id=1396, offers=show_offers, seasons=seasons)

    def setUp(self):
        self.series = Movie.objects.create(
            tmdb_id=1396,
            title="Game of Thrones",
            year=2011,
            content_type="series",
            seasons_data=SEASONS_DATA,
        )
        self.cache = AvailabilityCache()

    def test_write_persists_seasons_per_region(self):
        written = self.cache._write_result(self.series, self._result())
        self.assertEqual(written, 3)

        prime = Availability.objects.get(
            movie=self.series, region__provider="prime", region__country="US"
        )
        # Season 9 was dropped: it is not in Movie.seasons_data.
        self.assertEqual(prime.seasons_available, [1])

        netflix = Availability.objects.get(
            movie=self.series, region__provider="netflix", region__country="US"
        )
        # Season-only region: Netflix has no show-level option but streams both.
        self.assertEqual(netflix.seasons_available, [1, 2])

        hulu = Availability.objects.get(
            movie=self.series, region__provider="hulu", region__country="US"
        )
        self.assertEqual(hulu.seasons_available, [])

    def test_write_without_seasons_clears_stale_values(self):
        self.cache._write_result(self.series, self._result())
        self.assertTrue(
            Availability.objects.get(
                movie=self.series, region__provider="prime"
            ).seasons_available
        )

        self.cache._write_result(self.series, self._result(with_seasons=False))

        prime = Availability.objects.get(
            movie=self.series, region__provider="prime"
        )
        self.assertEqual(prime.seasons_available, [])


from tracker.services.availability_reads import TitleOfferEvidence

class SeasonDetailEndpointTests(TestCase):
    """``/api/prime/series/<id>/?season=N`` payload shape and season plumbing."""

    def setUp(self):
        reads_patcher = patch("tracker.views.get_title_offer_evidence")
        enrich_patcher = patch("tracker.services.enrichment.enrich_movie_from_tmdb")
        self.addCleanup(reads_patcher.stop)
        self.addCleanup(enrich_patcher.stop)
        mock_reads = reads_patcher.start()
        enrich_patcher.start()
        self.read_offers = mock_reads

        self.series = Movie.objects.create(
            tmdb_id=1396,
            title="Game of Thrones",
            year=2011,
            content_type="series",
            seasons_data=SEASONS_DATA + ["not-a-dict", {"name": "No number"}],
        )
        Subscription.objects.create(
            user_id=1, provider=Provider.objects.get(slug="prime"), name="Prime Video"
        )
        self.offer = Offer(
            country="US",
            service="prime",
            offer_type="subscription",
            quality="hd",
            audio_languages=["EN"],
            subtitle_languages=["EN"],
        )
        self.read_offers.return_value = TitleOfferEvidence([self.offer], [], [])

    def test_no_season_param_reads_show_level_offers(self):
        response = self.client.get("/api/prime/series/1396/")
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.read_offers.assert_called_once_with(self.series, season=None)
        self.assertEqual(len(data["offers"]), 1)
        self.assertIsNone(data["selected_season"])
        self.assertNotIn("episode_offers", data)
        self.assertEqual([row["season"] for row in data["seasons"]], [1, 2, 3])
        self.assertEqual(data["seasons"][0]["name"], "Season 1")
        self.assertEqual(data["seasons"][0]["episode_count"], 10)
        self.assertEqual(data["seasons"][0]["poster_path"], "/s1.jpg")

    def test_season_param_narrows_the_offers_read(self):
        response = self.client.get("/api/prime/series/1396/?season=2")
        self.assertEqual(response.status_code, 200)
        self.read_offers.assert_called_once_with(self.series, season=2)
        self.assertEqual(response.json()["selected_season"], 2)

    def test_invalid_season_value_is_ignored(self):
        self.client.get("/api/prime/series/1396/?season=abc")
        self.client.get("/api/prime/series/1396/?season=")
        recorded = self.read_offers.call_args_list
        self.assertEqual([c.kwargs for c in recorded], [{"season": None}, {"season": None}])
        for one_call in recorded:
            self.assertEqual(one_call.args, (self.series,))

    def test_unknown_season_returns_empty_offers_but_echoes_selection(self):
        self.read_offers.return_value = TitleOfferEvidence([], [], [])
        response = self.client.get("/api/prime/series/1396/?season=99")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.read_offers.assert_called_once_with(self.series, season=99)
        self.assertEqual(data["offers"], [])
        self.assertEqual(data["selected_season"], 99)

    def test_movie_endpoint_ignores_season_param_and_keeps_its_shape(self):
        movie = Movie.objects.create(tmdb_id=550, title="Fight Club", year=1999)

        response = self.client.get("/api/prime/movie/550/?season=2")

        self.assertEqual(response.status_code, 200)
        self.read_offers.assert_called_once_with(movie, season=None)
        data = response.json()
        self.assertNotIn("seasons", data)
        self.assertNotIn("selected_season", data)
        self.assertNotIn("episode_offers", data)
        self.assertEqual(len(data["offers"]), 1)


class SeasonEndToEndEndpointTests(TestCase):
    """Request → pipeline → canonical offer reads → ranking and season filtering."""

    @patch("tracker.services.streaming_api.StreamingAvailabilityClient.get_availability")
    @patch("tracker.services.enrichment.enrich_movie_from_tmdb")
    def test_season_requests_filter_canonical_offers_without_upstream_calls(
        self, mock_enrich, mock_get
    ):
        series = Movie.objects.create(
            tmdb_id=1396,
            title="Game of Thrones",
            year=2011,
            content_type="series",
            seasons_data=SEASONS_DATA,
        )
        Subscription.objects.create(
            user_id=1, provider=Provider.objects.get(slug="prime"), name="Prime Video"
        )
        Subscription.objects.create(
            user_id=1, provider=Provider.objects.get(slug="netflix"), name="Netflix"
        )
        Subscription.objects.create(
            user_id=1, provider=Provider.objects.get(slug="hulu"), name="Hulu"
        )
        # Canonical rows: Prime streams season 1, Netflix streams seasons 1-2,
        # Hulu streams season 3 only (mirrors the upstream payload shape).
        for service, season in (("prime", 1), ("netflix", 1), ("netflix", 2), ("hulu", 3)):
            local_offer(
                series,
                country="US",
                service=service,
                season_number=season,
                audio_languages=["EN"],
                subtitle_languages=["EN"],
            )

        def services_for(url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            return {offer["service"] for offer in response.json()["offers"]}

        unfiltered = services_for("/api/prime/series/1396/")
        season_one = services_for("/api/prime/series/1396/?season=1")
        season_two = services_for("/api/prime/series/1396/?season=2")
        season_nine = services_for("/api/prime/series/1396/?season=9")

        # Show-level (unfiltered) reads see every canonical series row.
        self.assertEqual(unfiltered, {"Prime Video", "Netflix", "Hulu"})
        self.assertEqual(season_one, {"Prime Video", "Netflix"})
        # Season 2 is Netflix-only: Prime and Hulu drop out.
        self.assertEqual(season_two, {"Netflix"})
        self.assertEqual(season_nine, set())

        # Reads never fall through to the upstream API.
        mock_get.assert_not_called()

        payload = self.client.get("/api/prime/series/1396/?season=2").json()
        self.assertEqual(payload["selected_season"], 2)
        self.assertEqual([row["season"] for row in payload["seasons"]], [1, 2, 3])
        self.assertEqual(payload["series"]["tmdb_id"], 1396)

    @patch("tracker.services.streaming_api.StreamingAvailabilityClient.get_availability")
    @patch("tracker.services.enrichment.enrich_movie_from_tmdb")
    def test_selected_season_returns_only_current_episode_offers_without_upstream_calls(
        self, mock_enrich, mock_get
    ):
        series = Movie.objects.create(
            tmdb_id=1396,
            title="Game of Thrones",
            year=2011,
            content_type="series",
            seasons_data=SEASONS_DATA,
        )
        Movie.objects.create(
            tmdb_id=1396,
            title="Colliding Movie",
            year=2011,
            content_type="movie",
        )
        Subscription.objects.create(
            user_id=1, provider=Provider.objects.get(slug="prime"), name="Prime Video"
        )
        Subscription.objects.create(
            user_id=1, provider=Provider.objects.get(slug="netflix"), name="Netflix"
        )
        Subscription.objects.create(
            user_id=1, provider=Provider.objects.get(slug="hulu"), name="Hulu"
        )

        def episode_offer(country, service, season, episode, url, *, offer_type=None):
            row = local_offer(
                series,
                country=country,
                service=service,
                season_number=season,
                episode_number=episode,
                url=url,
                offer_type=offer_type or "subscription",
                audio_languages=["EN"],
                subtitle_languages=["EN"],
            )
            row.content_type = "episode"
            row.save()
            return row

        episode_offer("US", "prime", 1, 2, "https://example.com/s1e2")
        episode_offer("US", "netflix", 2, 2, "https://example.com/s2e2")
        episode_offer("GB", "hulu", 1, 2, "https://example.com/gb-s1e2")
        expired = episode_offer("US", "hulu", 1, 3, "https://example.com/s1e3-expired")
        expired.available_until = timezone.now() - timedelta(days=1)
        expired.save(update_fields=["available_until"])
        paid_rent_url = "https://example.com/s1e4-rent"
        paid_buy_url = "https://example.com/s1e4-buy"
        episode_offer("US", "hulu", 1, 4, paid_rent_url, offer_type="rent")
        episode_offer("US", "hulu", 1, 4, paid_buy_url, offer_type="buy")

        movie = Movie.objects.get(tmdb_id=1396, content_type="movie")
        collision = local_offer(
            movie,
            country="US",
            service="hulu",
            url="https://example.com/movie-collision",
            audio_languages=["EN"],
            subtitle_languages=["EN"],
        )
        collision.season_number = 1
        collision.episode_number = 2
        collision.save(update_fields=["season_number", "episode_number"])

        response = self.client.get(
            "/api/prime/series/1396/?season=1&current_country=US"
        )

        self.assertEqual(response.status_code, 200)
        mock_get.assert_not_called()
        payload = response.json()
        self.assertEqual(payload["series"]["title"], "Game of Thrones")
        self.assertEqual(payload["offers"], [])
        self.assertEqual(payload["purchase_offers"], [])
        self.assertEqual(len(payload["episode_offers"]), 3)
        episodes_by_url = {row["url"]: row for row in payload["episode_offers"]}
        self.assertNotIn("https://example.com/s1e3-expired", episodes_by_url)
        self.assertNotIn("https://example.com/gb-s1e2", episodes_by_url)
        self.assertTrue(all(row["country"] == "US" for row in payload["episode_offers"]))
        episode = episodes_by_url["https://example.com/s1e2"]
        self.assertEqual(episode["service"], "Prime Video")
        self.assertEqual(episode["country"], "US")
        self.assertEqual(episode["season_number"], 1)
        self.assertEqual(episode["episode_number"], 2)
        self.assertEqual(episodes_by_url[paid_rent_url]["offer_type"], "rent")
        self.assertEqual(episodes_by_url[paid_buy_url]["offer_type"], "buy")
        for row in payload["offers"] + payload["purchase_offers"]:
            self.assertNotIn(row.get("url"), {paid_rent_url, paid_buy_url})

        gb_response = self.client.get(
            "/api/prime/series/1396/?season=1&current_country=GB"
        )
        self.assertEqual(gb_response.status_code, 200)
        gb_payload = gb_response.json()
        self.assertEqual(
            [row["url"] for row in gb_payload["episode_offers"]],
            ["https://example.com/gb-s1e2"],
        )
        self.assertTrue(
            all(row["country"] == "GB" for row in gb_payload["episode_offers"])
        )


class SeriesSubscriptionFilterTests(TestCase):
    """Canonical rows for a series whose services the user does not subscribe to.

    Regression guard for the reported "not available" outcome *and* for movie
    194: an empty ``offers`` list must come from the source never having
    answered — never from the offer list silently discarding rows it did find.
    Offers on unowned services stay in the list (muted, not accessible) so the
    page can show *what* exists elsewhere, the series payload stays complete so
    the page can render, and only the un-catalogued slug (no ``Provider`` row)
    is dropped. One subscribed row in the same set is still surfaced *and*
    marked accessible.
    """

    def setUp(self):
        reads_patcher = patch("tracker.views.get_title_offer_evidence")
        enrich_patcher = patch("tracker.services.enrichment.enrich_movie_from_tmdb")
        self.addCleanup(reads_patcher.stop)
        self.addCleanup(enrich_patcher.stop)
        mock_reads = reads_patcher.start()
        enrich_patcher.start()
        self.read_offers = mock_reads

        self.series = Movie.objects.create(
            tmdb_id=90001,
            title="Some Series",
            year=2005,
            content_type="series",
            seasons_data=SEASONS_DATA,
        )
        Subscription.objects.create(
            user_id=1, provider=Provider.objects.get(slug="prime"), name="Prime Video"
        )
        # The shape the cache really holds for a series the user has no
        # subscription for: services outside the subscription list, one of
        # them (skyshowtime) with no Provider row at all.
        self.unsubscribed = [
            Offer(country=country, service=service, offer_type="subscription",
                  quality="hd", audio_languages=["EN"], subtitle_languages=["EN"])
            for country, service in (("NL", "netflix"), ("NL", "disney"), ("NL", "skyshowtime"))
        ]

    def test_unsubscribed_rows_are_surfaced_muted_and_payload_stays_full(self):
        self.read_offers.return_value = TitleOfferEvidence(self.unsubscribed, [], [])

        response = self.client.get("/api/prime/series/90001/")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.read_offers.assert_called_once_with(self.series, season=None)
        # Unowned services are still listed (muted + not accessible) so the
        # page shows what is available elsewhere instead of a bare empty list.
        # The un-catalogued slug (skyshowtime) has no Provider row and drops.
        services = {offer["service"] for offer in data["offers"]}
        self.assertEqual(services, {"Netflix", "Disney+"})
        for offer in data["offers"]:
            self.assertFalse(offer["is_entitled"])
            self.assertFalse(offer["is_accessible"])
        # The series payload stays complete regardless of the offer filter.
        self.assertIsNone(data["selected_season"])
        self.assertEqual(data["series"]["tmdb_id"], 90001)
        self.assertEqual(data["series"]["title"], "Some Series")
        self.assertEqual([row["season"] for row in data["seasons"]], [1, 2, 3])

    def test_a_legacy_subscribed_prime_row_is_returned_unconfirmed(self):
        self.read_offers.return_value = TitleOfferEvidence(self.unsubscribed + [
            Offer(country="AT", service="prime", offer_type="subscription",
                  quality="hd", audio_languages=["EN"], subtitle_languages=["EN"]),
        ], [], [])

        response = self.client.get("/api/prime/series/90001/?current_country=AT")

        self.assertEqual(response.status_code, 200)
        data = response.json()
        services = {offer["service"] for offer in data["offers"]}
        self.assertEqual(services, {"Netflix", "Disney+", "Prime Video"})
        prime = next(o for o in data["offers"] if o["service"] == "Prime Video")
        self.assertFalse(prime["is_entitled"])
        self.assertFalse(prime["is_accessible"])
        self.assertEqual(prime["entitlement"]["reason"], "PACKAGE_UNRESOLVED")
        # Its unowned peers stay listed but must never be claimed accessible.
        peers = [o for o in data["offers"] if o["service"] != "Prime Video"]
        self.assertTrue(peers)
        self.assertTrue(all(not o["is_accessible"] for o in peers))
