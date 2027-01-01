from django.test import SimpleTestCase, TestCase

from tracker.models import Availability
from tracker.services.cache import AvailabilityCache
from tracker.services.streaming_api import (
    StreamingAvailabilityClient,
    StreamingOffer,
    StreamingResult,
    normalize_offer_type,
)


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


class IngestPassThroughTests(TestCase):
    """addon/unknown must survive _parse_offers into stored Availability rows."""

    def _payload(self, raw_type):
        return {"streamingOptions": {"NL": [{
            "type": raw_type,
            "service": {"id": "somechannel", "name": "Some Channel"},
            "link": "https://example.invalid/x",
        }]}}

    def test_addon_and_unknown_reach_stored_offer_type_via_ingest(self):
        from tracker.models import Movie

        movie = Movie.objects.create(tmdb_id=910002, title="Ingest Types", year=2024)
        for raw, expected in [("addon", "addon"), ("cinema", "unknown")]:
            with self.subTest(raw=raw):
                offers = StreamingAvailabilityClient._parse_offers(self._payload(raw))
                self.assertEqual([o.offer_type for o in offers], [expected])
                AvailabilityCache()._write_result(
                    movie, StreamingResult(tmdb_id=movie.tmdb_id, offers=offers)
                )
                row = Availability.objects.get(movie=movie, offer_type=expected)
                self.assertEqual(row.offer_type, expected)

    def test_a_rental_never_replaces_the_included_row(self):
        from tracker.models import Movie

        movie = Movie.objects.create(tmdb_id=910003, title="Both", year=2024)
        offers = [o for raw in ("subscription", "rent") for o in
                  StreamingAvailabilityClient._parse_offers(self._payload(raw))]
        AvailabilityCache()._write_result(movie, StreamingResult(tmdb_id=movie.tmdb_id, offers=offers))
        self.assertEqual(Availability.objects.get(movie=movie).offer_type, "subscription")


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
