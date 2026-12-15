from django.test import SimpleTestCase, TestCase

from availability.domain.enums import OfferType
from availability.models import Country, Offer
from availability.services.refresh import AvailabilityRefreshService
from availability.sources.base import ContentRequest
from availability.sources.justwatch import JustWatchSource
from availability.sources.justwatch_client import JustWatchClient
from tracker.models import Movie, Provider
from tracker.services.provider_catalogue import run_sync_provider_catalogue

from . import aggregator_fixtures as fx


PACKAGES = (
    ("amazonhbomax", "HBO Max Amazon Channel", "aho"),
    ("amazonskyshowtime", "SkyShowtime Amazon Channel", ""),
)
CHANNELS = {"max_amazon", "skyshowtime_amazon"}
TMDB_ID = 481992
TITLE = "Synthetic Channel Movie"


def _client():
    packages = [fx.package(*package) for package in PACKAGES]
    offers = [fx.offer(f"channel-{package[0]}", *package) for package in PACKAGES]
    offers.append(fx.offer("standalone-netflix", "netflix", "Netflix", "nfx"))
    node = fx.title("tm481992", TITLE, tmdb_id=str(TMDB_ID), offers=offers)
    payloads = {
        "GetProviders": fx.envelope({"packages": packages}),
        "GetSearchTitles": fx.envelope({"popularTitles": {"edges": fx.edges(node)}}),
    }

    def http_post(_url, *, json, headers, timeout):
        return fx.FakeResponse(payload=payloads[json["operationName"]])

    return JustWatchClient(http_post=http_post)


class JustWatchChannelTranslationTests(SimpleTestCase):
    def test_channel_flatrate_is_addon_and_standalone_is_subscription(self):
        source = JustWatchSource(client=_client())
        request = ContentRequest(tmdb_id=TMDB_ID, title=TITLE, year=2025, content_type="movie")

        result = source.fetch(request, country="NL")

        self.assertEqual(
            {offer.provider_id: offer.offer_type for offer in result.offers},
            {**dict.fromkeys(CHANNELS, OfferType.ADDON), "netflix": OfferType.SUBSCRIPTION},
        )


class JustWatchChannelBootstrapTests(TestCase):
    def test_default_catalogue_sync_allows_channel_offers_to_persist(self):
        Country.objects.get_or_create(code="NL", defaults={"name": "Netherlands"})
        movie = Movie.objects.create(tmdb_id=TMDB_ID, title=TITLE, year=2025, content_type="movie")
        client = _client()

        run_sync_provider_catalogue(["NL"], client=client)
        AvailabilityRefreshService(source=JustWatchSource(client=client)).refresh_content(
            movie, country="NL",
        )

        self.assertSetEqual(set(Offer.objects.filter(
            tmdb_id=TMDB_ID, country__code="NL", provider__slug__in=CHANNELS,
        ).values_list("provider__slug", flat=True)), CHANNELS)
        for provider in Provider.objects.filter(slug__in=CHANNELS):
            self.assertEqual(provider.addon_parent_slug, "prime")
            self.assertFalse(provider.is_enabled)
