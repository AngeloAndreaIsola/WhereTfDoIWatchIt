from unittest.mock import patch

from django.test import TestCase

from availability.models import ContentMapping, Country, Offer
from availability.services.refresh import AvailabilityRefreshService
from availability.sources.justwatch import JustWatchSource
from availability.sources.justwatch_client import JustWatchClient
from tracker.services.title_availability_cache import record_title_attempt, record_title_completion
from tracker.models import ExternalProviderMapping, Movie, Provider, Subscription
from tracker.services.provider_catalogue import run_sync_provider_catalogue

from . import aggregator_fixtures as fx


PACKAGES = {
    "itunes": ("apple_tv_store", "Apple TV Store", "itu", "RENT", "rent"),
    "pathe": ("pathe_thuis", "Pathé Thuis", "pth", "RENT", "rent"),
    "npoplus": ("npo_plus", "NPO Plus", "npp", "FLATRATE", "subscription"),
    "npostart": ("npo_start", "NPO Start", "npo", "ADS", "free_with_ads"),
}

# OM1 §4 record numbers and retained movie, package and rendition identities.
RECORDS = (
    (1, 27205, "tm92641", "Inception", 2010, "itunes", "_4K", "4k"),
    (5, 438631, "tm305113", "Dune", 2021, "pathe", "HD", "hd"),
    (6, 438631, "tm305113", "Dune", 2021, "itunes", "_4K", "4k"),
    (16, 840430, "tm1261131", "The Holdovers", 2023, "pathe", "SD", "sd"),
    (17, 840430, "tm1261131", "The Holdovers", 2023, "itunes", "_4K", "4k"),
    (19, 238, "tm155580", "The Godfather", 1972, "itunes", "_4K", "4k"),
    (22, 496243, "tm414170", "Parasite", 2019, "itunes", "HD", "hd"),
    (24, 603, "tm10", "The Matrix", 1999, "pathe", "HD", "hd"),
    (25, 603, "tm10", "The Matrix", 1999, "itunes", "_4K", "4k"),
    (28, 565310, "tm445971", "The Farewell", 2019, "itunes", "HD", "hd"),
    (30, 116149, "tm140389", "Paddington", 2014, "npoplus", "HD", "hd"),
)


def _offer(package, presentation="HD"):
    _, name, short_name, monetization, _ = PACKAGES[package]
    return fx.offer(f"offer-{package}", package, name, short_name, monetization, presentation)


class JustWatchProviderResolutionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Country.objects.get_or_create(code="NL", defaults={"name": "Netherlands"})
        packages = [
            fx.package(technical, name, short_name, mtypes=[monetization])
            for technical, (_, name, short_name, monetization, _) in PACKAGES.items()
        ]
        client = JustWatchClient(http_post=lambda *args, **kwargs: fx.FakeResponse(
            payload=fx.envelope({"packages": packages}),
        ))
        run_sync_provider_catalogue(["NL"], client=client)

    def setUp(self):
        self.enterContext(patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected HTTP")))

    def _refresh(self, movie, node_id, offers):
        node = fx.title(node_id, movie.title, year=movie.year, tmdb_id=str(movie.tmdb_id), offers=offers)
        payload = fx.envelope({"popularTitles": {"edges": fx.edges(node)}})

        def http_post(_url, *, json, headers, timeout):
            self.assertEqual(json["operationName"], "GetSearchTitles")
            self.assertEqual(json["variables"]["country"], "NL")
            return fx.FakeResponse(payload=payload)

        service = AvailabilityRefreshService(source=JustWatchSource(client=JustWatchClient(http_post=http_post)))
        attempt = record_title_attempt(movie, "justwatch", "NL")
        result = service.refresh_content(movie, country="NL",
            identity_revision_id=attempt.identity_revision_id, attempt_token=attempt.pk)
        record_title_completion(attempt, result, succeeded=True)
        return service, result

    def test_all_eleven_retained_canonical_offers_persist_and_present(self):
        for number, tmdb_id, node_id, title, year, package, presentation, quality in RECORDS:
            with self.subTest(record=number, title=title, package=package):
                slug, _, _, _, offer_type = PACKAGES[package]
                provider = Provider.objects.get(slug=slug)
                self.assertFalse(provider.is_enabled)
                movie, _ = Movie.objects.get_or_create(
                    tmdb_id=tmdb_id, content_type="movie", defaults={"title": title, "year": year},
                )
                offers = [_offer(package, presentation)]
                if package == "npoplus":
                    offers.append(_offer("npostart"))
                    Subscription.objects.create(user_id=1, provider=provider, name=provider.name, access_mode="included")

                service, result = self._refresh(movie, node_id, offers)

                self.assertTrue(Offer.objects.filter(
                    tmdb_id=tmdb_id, content_type="movie", season_number=None, country__code="NL",
                    provider=provider, offer_type=offer_type, provider_content_id=node_id,
                    quality=quality, source__slug="justwatch",
                ).exists(), f"Missing canonical offer for custody record {number}")
                self.assertEqual(service._provider(package, country="NL"), provider)
                self.assertEqual(service._provider(slug, country="NL"), provider)
                self.assertEqual((result.discovered, result.processed, result.skipped), (len(offers), len(offers), 0))
                self.assertTrue(ContentMapping.objects.filter(
                    provider=provider, provider_content_id=node_id, content__isnull=False,
                    tmdb_id=tmdb_id, source__slug="justwatch",
                ).exists())

                response = self.client.get(f"/api/prime/movie/{tmdb_id}/", {"current_country": "NL"})
                self.assertEqual(response.status_code, 200)
                detail = response.json()
                rows = detail["source_reported_offers"]
                [row] = [row for row in rows if row["entitlement"]["provider"] == slug]
                self.assertEqual((row["offer_type"], row["quality"]), (offer_type, quality))
                self.assertEqual((row["entitlement"]["verdict"], row["entitlement"]["reason"]),
                                 ("UNKNOWN", "SOURCE_REPORTED"))
                self.assertIsNone(row["is_entitled"])
                self.assertIsNone(row["is_accessible"])
                self.assertEqual(row["requires_payment"], offer_type == "rent")
                self.assertEqual(detail["watchability"]["access_flags"]["available_access_types"], [])
                if package == "npoplus":
                    self.assertCountEqual([row["offer_type"] for row in rows], ["subscription", "free_with_ads"])
        self.assertEqual(Subscription.objects.filter(provider__slug__in=[
            "apple_tv_store", "pathe_thuis", "npo_plus",
        ]).count(), 1)

    def test_canonical_offer_can_use_an_unscoped_justwatch_mapping(self):
        ExternalProviderMapping.objects.filter(
            provider__slug="apple_tv_store", integration_name="justwatch", country="NL",
        ).update(country="")
        movie = Movie.objects.create(tmdb_id=27205, title="Inception", year=2010, content_type="movie")

        _, result = self._refresh(movie, "tm92641", [_offer("itunes", "_4K")])

        self.assertEqual((result.processed, result.skipped), (1, 0))
        self.assertEqual(Offer.objects.get(tmdb_id=movie.tmdb_id).provider.slug, "apple_tv_store")

    def test_canonical_offer_requires_market_integration_and_registry_agreement(self):
        ExternalProviderMapping.objects.filter(
            provider__slug="apple_tv_store", integration_name="justwatch", country="NL",
        ).update(country="GB")
        ExternalProviderMapping.objects.filter(
            provider__slug="pathe_thuis", integration_name="justwatch", country="NL",
        ).update(external_id="itunes")
        ExternalProviderMapping.objects.create(
            provider=Provider.objects.get(slug="apple_tv_store"), integration_name="streaming_availability",
            external_id="itunes", country="NL",
        )
        movie = Movie.objects.create(tmdb_id=438631, title="Dune", year=2021, content_type="movie")

        with self.assertLogs("availability.services.refresh", level="WARNING") as logged:
            _, result = self._refresh(movie, "tm305113", [_offer("itunes"), _offer("pathe")])

        self.assertEqual((result.discovered, result.processed, result.skipped), (2, 0, 2))
        self.assertFalse(Offer.objects.filter(tmdb_id=movie.tmdb_id).exists())
        for slug in ("apple_tv_store", "pathe_thuis"):
            self.assertTrue(any(f"provider={slug} country=NL tmdb_id=438631 reason=unsupported_provider"
                                in entry for entry in logged.output))
        self.assertEqual(result.skipped_by_reason, {"unsupported_provider": 2})
