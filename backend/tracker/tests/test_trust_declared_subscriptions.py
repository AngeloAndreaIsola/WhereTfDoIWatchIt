"""Counting "I have this service" where no reviewed plan gives an answer."""
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings

from availability.persistence.repositories import OfferRepository
from tracker.models import (
    Movie, Preference, Subscription, ViewerMarketSelection, WatchlistItem,
)

# The module, not its classes: importing those would run their tests twice.
from . import test_issue103_api as plans

LABEL = "Included with your subscription, plan not checked"


@override_settings(TRUST_DECLARED_SUBSCRIPTIONS=True)
class TrustDeclaredSubscriptionsTests(plans.ProductFixture, TestCase):
    offer = plans.OfferProjectionTests.offer
    rule = plans.OfferProjectionTests.rule

    def setUp(self):
        super().setUp()
        self.movie = Movie.objects.create(tmdb_id=910003, title="Synthetic title")
        self.source = plans.Source.objects.create(slug="synthetic-rights", name="Synthetic rights")
        plans.declare_freshness(self, self.source.slug)
        self.preference, _ = Preference.objects.update_or_create(
            user_id=1, defaults={"current_country": "NL", "audio_languages": ["EN"]},
        )
        self.numbers = iter(range(100, 200))
        WatchlistItem.objects.create(movie=self.movie)
        self.enterContext(patch("tracker.views.request_title_refresh"))

    def subscribe(self, **fields):
        return Subscription.objects.create(provider=self.host, name="Aster", **fields)

    def declare(self, holding, country="NL"):
        return ViewerMarketSelection.objects.create(
            user_id=1, provider_slug=self.host.slug, billing_country=country, holding=holding, revision=1,
        )

    def result(self):
        response = self.client.get(f"/api/prime/movie/{self.movie.tmdb_id}/?current_country=NL")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        report = self.client.get("/api/watchlist/report/?watchable=1&audio_languages=EN").json()["report"]
        # The detail page and the watchlist must agree.
        self.assertEqual(data["watchability"]["verdict"] in ("available_here", "available_vpn"), bool(report))
        return data["watchability"]["verdict"], [row["entitlement"] for row in data["offers"]], data["offers"]

    def test_subscription_counts_without_a_reviewed_plan(self):
        self.offer(review=False)
        self.assertNotEqual(self.result()[0], "available_here")
        self.subscribe()
        verdict, [entitlement], [offer] = self.result()
        self.assertEqual(verdict, "available_here")
        self.assertEqual((entitlement["verdict"], entitlement["reason"]), ("INCLUDED", "SUBSCRIPTION_DECLARED"))
        self.assertEqual(offer["access_label"], LABEL)
        self.assertIn("unverified", entitlement["caveats"][0])

    def without_package(self, **fields):
        """An offer as Streaming Availability stores it: no package, no variant."""
        OfferRepository().upsert(
            provider=self.host, country=self.nl, source=self.source, content_type="movie",
            tmdb_id=self.movie.tmdb_id, provider_url="https://example.test/plain",
            observed_at=self.now, now=self.now, audio_languages=["EN"], **fields,
        )

    def test_offer_without_a_package_counts_but_an_addon_does_not(self):
        self.subscribe()
        self.without_package(offer_type="addon")
        self.assertNotEqual(self.result()[0], "available_here")
        self.without_package(offer_type="subscription")
        verdict, entitlements, _ = self.result()
        self.assertEqual(verdict, "available_here")
        self.assertEqual([e["reason"] for e in entitlements if e["verdict"] == "INCLUDED"], ["SUBSCRIPTION_DECLARED"])
        self.declare("no")
        self.assertNotEqual(self.result()[0], "available_here")

    def test_switched_off_keeps_the_strict_answer(self):
        self.offer(review=False)
        self.subscribe()
        with self.settings(TRUST_DECLARED_SUBSCRIPTIONS=False):
            verdict, [entitlement], _ = self.result()
        self.assertEqual((verdict, entitlement["reason"]), ("unknown", "SOURCE_UNSUPPORTED"))

    def test_an_answer_for_the_country_wins(self):
        self.offer(review=False)
        self.subscribe()
        profile = self.declare("no")
        self.assertNotEqual(self.result()[0], "available_here")
        ViewerMarketSelection.objects.filter(pk=profile.pk).update(holding="yes")
        self.assertEqual(self.result()[0], "available_here")
        Subscription.objects.all().delete()
        self.assertEqual(self.result()[0], "available_here")
        # Having it in another country says nothing about this one.
        ViewerMarketSelection.objects.filter(pk=profile.pk).update(billing_country="DE")
        self.assertNotEqual(self.result()[0], "available_here")

    def test_only_offers_in_the_own_country_count(self):
        self.subscribe()
        self.preference.vpn_enabled = True
        self.preference.save()
        self.offer(review=False, country=self.de)
        verdict, [entitlement], _ = self.result()
        self.assertEqual((verdict, entitlement["verdict"]), ("unknown", "UNKNOWN"))

    def test_rent_buy_and_channels_stay_separate(self):
        self.subscribe()
        for kind in ("rent", "buy", "addon"):
            self.offer(review=False, kind=kind)
        channel = plans.EntitlementChannel.objects.get(package_id="orbit")
        self.offer(channel=channel)
        verdict, entitlements, _ = self.result()
        self.assertNotIn(verdict, ("available_here", "available_vpn"))
        self.assertFalse([e for e in entitlements if e["verdict"] in ("INCLUDED", "FREE_WITH_ADS")])

    def test_free_offers_count_only_on_a_declared_service(self):
        self.offer(review=False, kind="free_with_ads")
        self.assertNotEqual(self.result()[0], "available_here")
        self.subscribe()
        verdict, [entitlement], _ = self.result()
        self.assertEqual((verdict, entitlement["verdict"]), ("available_here", "FREE_WITH_ADS"))

    def test_old_offers_and_reviewed_exclusions_stay_negative(self):
        self.subscribe()
        self.offer(review=False, freshness=self.now - timedelta(days=30))
        self.assertEqual(self.result()[0], "needs_recheck")
        self.assertEqual(self.put().status_code, 200)
        row, package = self.offer()
        self.rule(row, package, effect="deny")
        self.assertNotEqual(self.result()[0], "available_here")

    def test_subscription_marked_as_not_owned_does_not_count(self):
        self.offer(review=False)
        self.subscribe(access_mode="none")
        self.assertNotEqual(self.result()[0], "available_here")

    def test_language_rules_still_apply(self):
        self.offer(review=False)
        self.subscribe()
        self.preference.audio_languages = ["IT"]
        self.preference.save()
        response = self.client.get(f"/api/prime/movie/{self.movie.tmdb_id}/?current_country=NL").json()
        self.assertNotEqual(response["watchability"]["verdict"], "available_here")

    def test_compose_sets_one_value_for_backend_and_workers(self):
        # At the repository root, or mounted into the test container's /app.
        text = next(
            path for parent in Path(__file__).resolve().parents
            if (path := parent / "docker-compose.yml").is_file()
        ).read_text()
        self.assertEqual(text.count("TRUST_DECLARED_SUBSCRIPTIONS: ${TRUST_DECLARED_SUBSCRIPTIONS:-1}"), 2)
