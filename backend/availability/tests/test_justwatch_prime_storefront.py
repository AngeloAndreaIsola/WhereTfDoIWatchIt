from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from availability.models import OfferPrice
from availability.services.issue97_collection import replay_scope
from availability.services.refresh import AvailabilityRefreshService
from availability.sources.base import ContentRequest
from availability.sources.justwatch import JustWatchSource
from availability.sources.justwatch_client import JustWatchClient
from tracker.services.title_availability_cache import record_title_attempt, record_title_completion
from tracker.models import Movie, Provider, Subscription

from . import aggregator_fixtures as fx


def _store_offer(monetization, presentation, price):
    offer = fx.offer(monetization, "amazon", "Amazon Video", "amz", monetization, presentation)
    return {**offer, "retailPriceValue": price}


def _search(node):
    return fx.envelope({"popularTitles": {"edges": fx.edges(node)}})


class PrimeStorefrontReplayTests(SimpleTestCase):
    def test_collection_replay_resolves_nl_storefront_rental(self):
        scope = {
            "scope_id": "movie-98100-nl", "tmdb_id": 98100, "title": "Fixture Movie",
            "year": 2025, "media_type": "movie", "country": "NL",
        }
        node = fx.title("tm98100", scope["title"], tmdb_id="98100", offers=[
            _store_offer("RENT", "_4K", 3.99),
            _store_offer("FLATRATE", "HD", None),
        ])

        report = replay_scope(scope, _search(node))

        self.assertEqual([(row["provider"], row["offer_class"]) for row in report["title_offers"]],
                         [("prime", "rent")])
        self.assertEqual([row["offer_class"] for row in report["unresolved"]], ["subscription"])

    def test_storefront_rental_outside_nl_remains_unmapped(self):
        node = fx.title("tm98100", "Fixture Movie", tmdb_id="98100",
                        offers=[_store_offer("RENT", "_4K", 3.99)])
        client = JustWatchClient(http_post=lambda *args, **kwargs: fx.FakeResponse(payload=_search(node)))
        request = ContentRequest(tmdb_id=98100, title="Fixture Movie", year=2025, content_type="movie")

        result = JustWatchSource(client=client).fetch(request, country="DE")

        self.assertEqual(result.offers, [])


class PrimeStorefrontDetailTests(TestCase):
    def setUp(self):
        self.enterContext(patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected HTTP")))
        Subscription.objects.create(user_id=1, provider=Provider.objects.get(slug="prime"),
                                    name="Fixture Prime subscription", access_mode="included")

    def _refresh(self, movie, node, *, seasons=None):
        payloads = {"GetSearchTitles": _search(node)}
        if seasons is not None:
            payloads["GetTitleNode"] = fx.envelope({"node": {"seasons": seasons}})

        def http_post(_url, *, json, headers, timeout):
            self.assertEqual(json["variables"]["country"], "NL")
            return fx.FakeResponse(payload=payloads[json["operationName"]])

        source = JustWatchSource(client=JustWatchClient(http_post=http_post))
        attempt = record_title_attempt(movie, "justwatch", "NL")
        result = AvailabilityRefreshService(source=source).refresh_content(movie, country="NL",
            identity_revision_id=attempt.identity_revision_id, attempt_token=attempt.pk)
        record_title_completion(attempt, result, succeeded=True)

    def _detail(self, movie, *, season=None):
        query = {"current_country": "NL"}
        if season is not None:
            query["season"] = season
        response = self.client.get(f"/api/prime/{movie.content_type}/{movie.tmdb_id}/", query)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def _assert_transaction(self, row, *, offer_type, presentation, quality, amount, content_type, season=None):
        self.assertEqual((row["country"], row["content_type"], row["season_number"], row["quality"]),
                         ("NL", content_type, season, quality))
        self.assertEqual((row["offer_type"], row["access_type"], row["requires_payment"], row["is_entitled"]),
                         (offer_type, offer_type, True, None))
        self.assertIsNone(row["is_accessible"])
        self.assertEqual((row["price"]["amount"], row["price"]["currency"]), (amount, "EUR"))
        price = OfferPrice.objects.get(
            tmdb_id=row["tmdb_id"], content_type=content_type, season_number=season,
            country_code="NL", provider_slug="prime", offer_type=offer_type, source__slug="justwatch",
        )
        self.assertEqual((price.amount, price.currency), (Decimal(amount), "EUR"))
        [variant] = price.variants
        self.assertEqual((variant["package"], variant["presentation_type"]), ("amazon", presentation))

    def test_movie_rental_coexists_with_subscription(self):
        movie = Movie.objects.create(tmdb_id=98100, title="Fixture Movie", year=2025, content_type="movie")
        node = fx.title("tm98100", movie.title, tmdb_id="98100", offers=[
            _store_offer("RENT", "_4K", 3.99),
            _store_offer("FLATRATE", "HD", None),
            fx.offer("subscription", "amazonprimevideo", "Prime Video", "prv"),
        ])

        self._refresh(movie, node)

        rows = self._detail(movie)["source_reported_offers"]
        self.assertCountEqual([row["offer_type"] for row in rows], ["rent", "subscription"])
        rent = next(row for row in rows if row["offer_type"] == "rent")
        self._assert_transaction(rent, offer_type="rent", presentation="_4K", quality="4k",
                                 amount="3.9900", content_type="movie")
        subscription = next(row for row in rows if row["offer_type"] == "subscription")
        self.assertEqual((subscription["quality"], subscription["access_type"]), ("hd", "subscription"))

    def test_series_and_season_purchases_remain_separate_and_payable(self):
        series = Movie.objects.create(tmdb_id=98101, title="Fixture Series", year=2025, content_type="series")
        node = fx.title("ts98101", series.title, object_type="SHOW", tmdb_id="98101",
                        offers=[_store_offer("BUY", "HD", 19.99)])
        season = fx.title("tss98101", "Season 1", object_type="SEASON", tmdb_id=None,
                          season_number=1, offers=[_store_offer("BUY", "HD", 9.99)])

        self._refresh(series, node, seasons=[season])

        for season_number, kind, amount in ((None, "series", "19.9900"), (1, "season", "9.9900")):
            with self.subTest(scope=kind):
                detail = self._detail(series, season=season_number)
                rows = detail["source_reported_offers"]
                self.assertEqual([row["offer_type"] for row in rows], ["buy"])
                self._assert_transaction(rows[0], offer_type="buy", presentation="HD", quality="hd",
                                         amount=amount, content_type=kind, season=season_number)
                self.assertEqual(detail["watchability"]["access_flags"]["available_access_types"], [])
