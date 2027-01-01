"""Streaming Availability's prices, channels and end dates, from answer to page (#165)."""
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from availability.domain.enums import ConflictKind
from availability.models import Country, Offer, OfferPrice, Source
from availability.services.query import AvailabilityQueryService
from availability.services.refresh import AvailabilityRefreshService
from availability.sources.streaming_availability import StreamingAvailabilitySource
from tracker.models import ExternalProviderMapping, Movie, Preference, Provider, Subscription, WatchlistItem
from tracker.services.streaming_api import StreamingAvailabilityClient, StreamingResult


def option(kind, service="prime", **extra):
    """One entry shaped like the official ``streamingOption`` schema."""
    return {
        "type": kind, "service": {"id": service, "name": service.title()}, "quality": "hd",
        "link": f"https://example.invalid/{service}/{kind}", "expiresSoon": False, "availableSince": 1,
        "audios": [{"language": "eng"}], "subtitles": [], **extra,
    }


def price(amount, currency="EUR"):
    return {"amount": amount, "currency": currency, "formatted": f"{amount} {currency}"}


class Answer:
    """Stands in for the network; everything after it is the real code."""

    def __init__(self, **countries):
        self.payload = {"streamingOptions": countries}

    def get_availability(self, tmdb_id, content_type="movie"):
        return StreamingResult(
            tmdb_id=tmdb_id, offers=StreamingAvailabilityClient._parse_offers(self.payload),
        )


class StreamingOfferDetailsTests(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=98001, title="Detail", year=2020)
        WatchlistItem.objects.create(user_id=1, movie=self.movie)
        for code in ("NL", "JP"):
            Country.objects.update_or_create(code=code, defaults={"name": code, "enabled": True})
        self.providers = {}
        for slug, name, enabled in (
            ("prime", "Prime Video", True), ("apple", "Apple TV+", True), ("apple_tv_store", "Apple TV Store", True),
        ):
            self.providers[slug], _ = Provider.objects.update_or_create(
                slug=slug, defaults={"name": name, "is_enabled": enabled, "category": "official"},
            )
        ExternalProviderMapping.objects.update_or_create(
            provider=self.providers["apple"], integration_name="streaming_availability", country="",
            defaults={"external_id": "apple"},
        )
        Preference.objects.update_or_create(user_id=1, defaults={
            "current_country": "NL", "candidate_countries": ["NL"], "vpn_enabled": False,
            "audio_languages": ["EN"], "subtitle_languages": [], "language_rule": None,
        })

    def refresh(self, **countries):
        source = StreamingAvailabilitySource(client=Answer(**countries))
        AvailabilityRefreshService(source=source).refresh_content(self.movie)

    def detail(self):
        with patch("tracker.views.request_title_refresh"):
            response = APIClient().get(f"/api/prime/movie/{self.movie.tmdb_id}/")
        self.assertEqual(response.status_code, 200, response.content)
        return response.data

    def prime(self, kind):
        return Offer.objects.get(provider__slug="prime", country__code="NL", offer_type=kind)

    def test_rental_keeps_every_price_and_shows_the_lowest(self):
        self.refresh(nl=[
            option("rent", quality="uhd", price=price("5.99")), option("rent", price=price("3.99")),
        ])
        row = OfferPrice.objects.get(offer_identity=self.prime("rent").identity)
        self.assertEqual((row.amount, row.currency, len(row.variants)), (Decimal("3.99"), "EUR", 2))
        [offer] = self.detail()["purchase_offers"]
        self.assertEqual((offer["service"], offer["price"]["amount"]), ("prime", "3.9900"))

    def test_rental_is_never_included(self):
        Subscription.objects.create(user_id=1, provider=self.providers["prime"], name="Prime Video")
        self.refresh(nl=[option("rent", price=price("3.99"))])
        data = self.detail()
        self.assertEqual(data["offers"], [])
        self.assertNotIn(data["watchability"]["verdict"], ("available_here", "available_vpn"))

    def test_apple_rental_belongs_to_the_store(self):
        self.refresh(nl=[option("subscription", "apple"), option("buy", "apple", price=price("9.99"))])
        self.assertEqual(
            set(Offer.objects.values_list("provider__slug", "offer_type")),
            {("apple", "subscription"), ("apple_tv_store", "buy")},
        )

    def test_rentals_are_kept_only_for_selected_countries(self):
        answer = {code: [option("rent", price=price("3.99")), option("subscription")] for code in ("nl", "jp")}
        self.refresh(**answer)
        rentals = Offer.objects.filter(offer_type="rent").values_list("country__code", flat=True)
        self.assertEqual(set(rentals), {"NL"})
        self.assertEqual(Offer.objects.filter(offer_type="subscription").count(), 2)
        Preference.objects.create(user_id=97, current_country="JP")
        self.refresh(**answer)
        self.assertEqual(set(rentals.all()), {"NL", "JP"})
        self.assertEqual([o["country"] for o in self.detail()["purchase_offers"]], ["NL"])

    def test_a_rental_does_not_hide_that_a_title_needs_a_new_check(self):
        self.refresh(nl=[option("subscription")])
        Offer.objects.update(last_seen=timezone.now() - timedelta(days=60))
        report = lambda: APIClient().get("/api/watchlist/report/").data["report"][0]["watchability"]["status"]
        self.assertEqual((self.detail()["watchability"]["verdict"], report()), ("needs_recheck",) * 2)
        self.refresh(nl=[option("rent", price=price("3.99"))])
        data = self.detail()
        self.assertEqual((data["watchability"]["verdict"], report()), ("needs_recheck",) * 2)
        self.assertEqual(len(data["purchase_offers"]), 1)

    def test_local_rental_does_not_hide_a_known_streaming_answer(self):
        self.refresh(jp=[option("subscription")])
        before = self.detail()["watchability"]["verdict"]
        self.refresh(jp=[option("subscription")], nl=[option("rent", price=price("3.99"))])
        self.assertEqual(self.detail()["watchability"]["verdict"], before)

    def test_channels_are_named_and_kept_apart(self):
        self.refresh(nl=[
            option("addon", addon={"id": "hbo", "name": "HBO Max"}),
            option("addon", addon={"id": "mgm", "name": "MGM+"}),
        ])
        self.assertEqual(Offer.objects.count(), 1)
        data = self.detail()
        self.assertEqual(
            {(o["service"], o["channel_name"]) for o in data["offers"]},
            {("Prime Video (HBO Max channel)", "HBO Max"), ("Prime Video (MGM+ channel)", "MGM+")},
        )
        self.assertFalse(any(o["is_entitled"] for o in data["offers"]))

    def test_end_date_is_stored_and_cleared(self):
        end = datetime(2030, 1, 31, 23, 0, tzinfo=dt_timezone.utc)
        self.refresh(nl=[option("subscription", expiresOn=int(end.timestamp()))])
        self.assertEqual(self.prime("subscription").available_until, end)
        self.refresh(nl=[option("subscription")])
        self.assertIsNone(self.prime("subscription").available_until)

    def test_an_offer_ends_with_its_last_option(self):
        ends = [int(datetime(2030, 1, day, tzinfo=dt_timezone.utc).timestamp()) for day in (5, 20)]
        self.refresh(nl=[option("subscription", expiresOn=end) for end in ends])
        self.assertEqual(self.prime("subscription").available_until.day, 20)
        self.refresh(nl=[option("subscription", expiresOn=ends[0]), option("subscription", quality="uhd")])
        self.assertIsNone(self.prime("subscription").available_until)

    def test_leaving_soon_lists_the_title(self):
        Subscription.objects.create(user_id=1, provider=self.providers["prime"], name="Prime Video")
        end = timezone.now().replace(microsecond=0) + timedelta(days=5)
        self.refresh(nl=[option("subscription", expiresOn=int(end.timestamp()))])
        with self.settings(TRUST_DECLARED_SUBSCRIPTIONS=True):
            [item] = APIClient().get("/api/leaving-soon/?country=NL").data["items"]
        self.assertEqual(item["movie"]["tmdb_id"], self.movie.tmdb_id)
        self.assertEqual(item["leaving_offers"][0]["sources"], ["streaming_availability"])

    def test_justwatch_may_stop_a_departure_but_not_an_open_offer(self):
        Subscription.objects.create(user_id=1, provider=self.providers["prime"], name="Prime Video")
        end = timezone.now().replace(microsecond=0) + timedelta(days=5)
        self.refresh(nl=[option("subscription", expiresOn=int(end.timestamp())), option("rent", price=price("3.99"))])
        ours = self.prime("subscription")
        justwatch, _ = Source.objects.get_or_create(slug="justwatch", defaults={"name": "JustWatch"})
        now = timezone.now()
        Offer.objects.create(
            provider=ours.provider, country=ours.country, source=justwatch, content_type="movie",
            tmdb_id=self.movie.tmdb_id, offer_type="subscription", provider_content_id="tm1",
            available_until=end + timedelta(hours=7), first_seen=now, last_seen=now,
            currently_available=True, identity="fixture-justwatch",
        )
        key = (self.movie.tmdb_id, "movie")
        offers = AvailabilityQueryService().get_reconciled_for_contents([key])[key]
        [included] = [offer for offer in offers if offer.offer_type == "subscription"]
        self.assertIsNone(included.available_until)
        kinds = {conflict.kind for offer in offers for conflict in offer.conflicts}
        self.assertIn(ConflictKind.WINDOW, kinds)
        self.assertNotIn(ConflictKind.OFFER_TYPE, kinds)
        with self.settings(TRUST_DECLARED_SUBSCRIPTIONS=True):
            self.assertEqual(APIClient().get("/api/leaving-soon/?country=NL").data["items"], [])
            self.assertEqual(self.detail()["watchability"]["verdict"], "available_here")
