from django.test import SimpleTestCase, TestCase

from tracker.models import Availability
from tracker.services.streaming_api import normalize_offer_type


class OfferTypeNormalizationTests(SimpleTestCase):
    def test_mapping_table(self):
        cases = {
            "subscription": "subscription",
            "flatrate": "subscription",
            "free": "free",
            "ads": "free_with_ads",
            "free_with_ads": "free_with_ads",
            "free-with-ads": "free_with_ads",
            "avod": "free_with_ads",
            "addon": "addon",
            "add_on": "addon",
            "rent": "rent",
            "buy": "buy",
            "purchase": "buy",
            "cinema": "unknown",
            "CINEMA": "unknown",
            "weird_new_thing": "unknown",
            "": "unknown",
            None: "unknown",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize_offer_type(raw), expected)

    def test_unknown_never_collapses_to_known_class(self):
        for raw in ["cinema", "live_event", "bundle_only", "???"]:
            self.assertEqual(normalize_offer_type(raw), "unknown")


class AvailabilityOfferTypeModelTests(TestCase):
    def test_model_accepts_new_offer_types(self):
        from tracker.models import Movie, Region

        movie = Movie.objects.create(tmdb_id=910001, title="Offer Types", year=2024)
        region = Region.objects.create(provider="netflix", country="NL")
        for offer_type in ["subscription", "free", "free_with_ads", "rent", "buy", "addon", "unknown"]:
            obj = Availability.objects.create(
                movie=movie,
                region=Region.objects.create(provider=f"p-{offer_type}", country="NL"),
                offer_type=offer_type,
            )
            obj.refresh_from_db()
            self.assertEqual(obj.offer_type, offer_type)
