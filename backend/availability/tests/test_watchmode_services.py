"""Watchmode's services by id, and its 30-day storage limit."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import TestCase
from django.utils import timezone

from availability.models import (
    ContentMapping, Country, Offer, OfferEvidence, OfferPrice, ProviderContent, Source,
)
from availability.services.refresh import AvailabilityRefreshService
from availability.services.retention import delete_expired_source_data
from availability.services.write_barrier import MaintenanceInProgress
from availability.sources.base import ContentRequest
from availability.sources.watchmode import PROVIDER_IDS, WatchmodeSource
from tracker.models import Movie, Preference, Provider


def row(source_id, name, kind="sub", region="NL"):
    return SimpleNamespace(
        source_id=source_id, name=name, type=kind, region=region,
        web_url=f"https://example.invalid/{source_id}/{kind}", format="HD", price=None,
    )


class WatchmodeTestCase(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=98101, title="Services", year=2020)
        Preference.objects.update_or_create(user_id=1, defaults={"current_country": "NL"})
        for code in ("NL", "CA"):
            Country.objects.update_or_create(code=code, defaults={"name": code, "enabled": True})
        for slug, enabled in (("prime", True), ("netflix", True), ("max", True), ("videoland", False),
                              ("apple", True), ("apple_tv_store", False), ("max_amazon", False)):
            Provider.objects.update_or_create(
                slug=slug, defaults={"name": slug.title(), "is_enabled": enabled, "category": "official"},
            )

    def result(self, *rows):
        return WatchmodeSource(client=MagicMock())._to_result(
            rows, request=ContentRequest.from_content(self.movie), content_type="movie",
        )

    def refresh(self, *rows):
        source = WatchmodeSource(client=MagicMock())
        with patch.object(source, "fetch", return_value=self.result(*rows)):
            AvailabilityRefreshService(source=source).refresh_content(self.movie)


class WatchmodeServiceTests(WatchmodeTestCase):
    def found(self, *rows):
        return [(o.provider_id, str(o.offer_type)) for o in self.result(*rows).offers]

    def test_reviewed_ids_name_the_service(self):
        self.assertEqual(
            self.found(row(26, "Prime Video"), row(24, "Amazon", "rent"), row(24, "Amazon", "buy"),
                       row(465, "Videoland"), row(464, "SkyShowtime"), row(349, "AppleTV", "rent")),
            [("prime", "subscription"), ("prime", "rent"), ("prime", "buy"), ("videoland", "subscription"),
             ("skyshowtime", "subscription"), ("apple_tv_store", "rent")],
        )

    def test_a_paid_channel_is_an_add_on_and_never_the_base_service(self):
        self.assertEqual(self.found(row(490, "MAX (Via Amazon Prime)")), [("max_amazon", "addon")])

    def test_a_store_never_counts_as_included(self):
        for source_id, name in ((24, "Amazon"), (349, "AppleTV"), (637, "Pathé Thuis")):
            for kind in ("sub", "free"):
                with self.subTest(source_id=source_id, kind=kind):
                    self.assertEqual(self.found(row(source_id, name, kind)), [])

    def test_rentals_only_for_a_selected_country(self):
        offers = self.result(row(24, "Amazon", "rent"), row(24, "Amazon", "rent", "CA")).offers
        self.assertEqual([offer.country for offer in offers], ["NL"])

    def test_unknown_services_are_reported_once_per_answer(self):
        with self.assertLogs("availability.sources.watchmode", "INFO") as logs:
            self.assertEqual(self.found(row(9999, "New Service"), row(9999, "New Service", region="CA")), [])
        self.assertEqual(len(logs.output), 1)
        self.assertIn("count=1", logs.output[0])
        self.assertIn("New Service", logs.output[0])

    def test_offers_of_a_disabled_service_are_stored(self):
        self.refresh(row(465, "Videoland"), row(26, "Prime Video"))
        self.assertEqual(
            set(Offer.objects.values_list("provider__slug", "source__slug")),
            {("videoland", "watchmode"), ("prime", "watchmode")},
        )

    def test_every_id_names_a_known_service(self):
        # A misspelled slug would drop a service without an error.
        known = {"prime", "hulu", "netflix", "tubi", "apple_tv_store", "disney", "max", "pluto_tv", "rakuten_tv",
                 "paramount", "skyshowtime", "videoland", "nlziet", "max_amazon", "pathe_thuis", "npo_plus"}
        self.assertEqual(set(PROVIDER_IDS.values()), known)


class RetentionTests(WatchmodeTestCase):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()

    def age(self, days, **where):
        seen = self.now - timedelta(days=days)
        for model in (Offer, OfferEvidence, ProviderContent):
            model.objects.filter(source__slug="watchmode", **where).update(last_seen=seen)

    def counts(self, slug="watchmode"):
        return [model.objects.filter(source__slug=slug).count()
                for model in (Offer, OfferEvidence, ContentMapping, ProviderContent)]

    def test_everything_goes_after_28_days_and_not_before(self):
        self.refresh(row(26, "Prime Video"), row(203, "Netflix"))
        offer = Offer.objects.filter(provider__slug="prime").get()
        OfferPrice.objects.create(
            source=offer.source, offer_identity=offer.identity, provider_slug="prime", country_code="NL",
            content_type="movie", tmdb_id=self.movie.tmdb_id, offer_type="subscription",
            first_seen=self.now, last_seen=self.now - timedelta(days=29), observed_at=self.now,
        )
        self.age(27)
        OfferPrice.objects.update(last_seen=self.now - timedelta(days=27))
        before = self.counts()
        self.assertTrue(all(before))
        self.assertEqual(delete_expired_source_data(now=self.now), {})
        self.assertEqual(self.counts(), before)
        self.age(29)
        OfferPrice.objects.update(last_seen=self.now - timedelta(days=29))
        self.assertEqual(delete_expired_source_data(now=self.now), {"watchmode": sum(before) + 1})
        self.assertEqual(self.counts(), [0, 0, 0, 0])
        self.assertFalse(OfferPrice.objects.exists())
        self.assertTrue(Movie.objects.filter(pk=self.movie.pk).exists())
        self.assertEqual(delete_expired_source_data(now=self.now), {})

    def test_only_what_was_not_seen_again_goes(self):
        self.refresh(row(26, "Prime Video"), row(203, "Netflix"))
        self.age(40)
        self.refresh(row(203, "Netflix"))
        delete_expired_source_data(now=timezone.now())
        for model in (Offer, ContentMapping, ProviderContent):
            self.assertEqual(
                list(model.objects.filter(source__slug="watchmode").values_list("provider__slug", flat=True)),
                ["netflix"],
            )

    def test_other_sources_keep_their_rows_however_old(self):
        self.refresh(row(26, "Prime Video"))
        other, _ = Source.objects.get_or_create(slug="justwatch", defaults={"name": "JustWatch"})
        for model in (Offer, OfferEvidence, ContentMapping, ProviderContent):
            model.objects.filter(source__slug="watchmode").update(source=other)
        for model in (Offer, OfferEvidence, ProviderContent):
            model.objects.update(last_seen=self.now - timedelta(days=400))
        before = self.counts("justwatch")
        self.assertEqual(delete_expired_source_data(now=self.now), {})
        self.assertEqual(self.counts("justwatch"), before)

    def test_a_busy_database_defers_it(self):
        self.refresh(row(26, "Prime Video"))
        self.age(40)
        before = self.counts()
        with patch("availability.services.retention.deletion_barrier", side_effect=MaintenanceInProgress("busy")):
            self.assertEqual(delete_expired_source_data(now=self.now), {})
        self.assertEqual(self.counts(), before)
        self.assertEqual(delete_expired_source_data(now=self.now), {"watchmode": sum(before)})
