"""Version-2 global extraction contract: pure, offline coverage tests."""

from django.test import SimpleTestCase

from availability.services.notte_global_contract import (
    SCHEMA_VERSION,
    build_envelope,
    build_offer_record,
    dedupe_offers,
    normalize_offer_type,
    normalize_quality,
    resolve_markets,
)

IDENTITY = {
    "jw_id": "tm10",
    "title": "The Matrix",
    "original_title": "The Matrix",
    "release_year": 1999,
    "object_type": "movie",
    "match_status": "matched",
}


def raw(**overrides):
    value = {
        "title": "The Matrix",
        "jw_id": "tm10",
        "object_type": "movie",
        "release_year": 1999,
        "country": "nl",
        "country_name": "Netherlands",
        "available": True,
        "provider": "Example Provider",
        "provider_technical_name": "exampleprovider",
        "monetization_type": "FLATRATE",
        "presentation_type": "HD",
        "source_offer_id": "offer-1",
        "source_url": "https://www.justwatch.com/nl/movie/the-matrix",
        "observed_at": "2026-11-29T00:00:00Z",
    }
    value.update(overrides)
    return value


class NotteGlobalContractTests(SimpleTestCase):
    def test_all_supported_resolves_only_explicit_supported_codes(self):
        requested, unsupported = resolve_markets(
            "all_supported", ["nl", "IT", "de", "IT"]
        )
        self.assertEqual(requested, ["NL", "IT", "DE"])
        self.assertEqual(unsupported, [])

        requested, unsupported = resolve_markets("NL,XX", ["NL", "IT"])
        self.assertEqual(requested, ["NL", "XX"])
        self.assertEqual(unsupported, ["XX"])

    def test_normalization_preserves_original_values(self):
        self.assertEqual(normalize_offer_type("FLATRATE"), "subscription")
        self.assertEqual(normalize_offer_type("ADS"), "free_with_ads")
        self.assertEqual(normalize_offer_type("unheard-of"), "unknown")
        self.assertEqual(normalize_quality("4K"), "4k")
        self.assertEqual(normalize_quality("HDR"), "hdr")
        self.assertIsNone(normalize_quality(None))

    def test_offer_record_never_fabricates_price_or_languages(self):
        record = build_offer_record(
            raw(reported_price="€ 8,99", price="8,99", audio_languages=None),
            IDENTITY,
        )
        self.assertIsNone(record["price"])
        self.assertEqual(record["price_error"], "no numeric price reported")
        self.assertIsNone(record["audio_languages"])
        self.assertIsNone(record["subtitle_languages"])
        self.assertEqual(record["offer_type"], "subscription")
        self.assertEqual(record["quality"], "hd")
        self.assertEqual(record["monetization_type"], "FLATRATE")
        self.assertEqual(record["source"], "justwatch")
        self.assertEqual(record["intermediary"], "notte")

        empty = build_offer_record(raw(audio_languages=[], subtitle_languages=[]), IDENTITY)
        self.assertEqual(empty["audio_languages"], [])
        self.assertEqual(empty["subtitle_languages"], [])

    def test_dedupe_keeps_markets_and_distinct_variants_separate(self):
        first = build_offer_record(raw(), IDENTITY)
        italy = build_offer_record(raw(country="it", country_name="Italy"), IDENTITY)
        upgraded = build_offer_record(raw(presentation_type="4K"), IDENTITY)
        unique = dedupe_offers([first, dict(first), italy, upgraded])
        self.assertEqual(len(unique), 3)
        self.assertEqual({offer["country"] for offer in unique}, {"NL", "IT"})

    def test_envelope_reports_honest_coverage(self):
        nl = build_offer_record(raw(), IDENTITY)
        offer = build_envelope(
            query={"title": "The Matrix", "markets": "all_supported"},
            identity=IDENTITY,
            requested_markets=["NL", "IT", "DE"],
            market_statuses={
                "NL": "success_with_offers",
                "IT": "success_empty",
                "DE": "not_checked",
            },
            offers=[nl],
            function={"run_id": "run-1"},
        )
        self.assertEqual(offer["schema_version"], SCHEMA_VERSION)
        self.assertEqual(offer["function"]["run_id"], "run-1")
        self.assertEqual(offer["coverage"]["requested_markets"], ["NL", "IT", "DE"])
        self.assertEqual(offer["coverage"]["completed_markets"], ["NL", "IT"])
        self.assertEqual(offer["coverage"]["not_checked_markets"], ["DE"])
        self.assertEqual(offer["coverage"]["total_offers"], 1)
        self.assertFalse(offer["coverage"]["complete"])
        self.assertEqual(
            [row["status"] for row in offer["markets"]],
            ["success_with_offers", "success_empty", "not_checked"],
        )
        self.assertIsNone(offer["markets"][2]["offer_count"])

    def test_failed_market_is_not_reported_as_unavailable(self):
        envelope = build_envelope(
            query={"title": "The Matrix", "markets": "NL,IT"},
            identity=IDENTITY,
            requested_markets=["NL", "IT"],
            market_statuses={"NL": "success_with_offers", "IT": "failed"},
            offers=[build_offer_record(raw(), IDENTITY)],
            errors=[{"country": "IT", "message": "timeout"}],
        )
        self.assertIn("IT", envelope["coverage"]["failed_markets"])
        self.assertNotIn("IT", envelope["coverage"]["markets_with_no_reported_offers"])
        self.assertEqual(envelope["markets"][1]["offer_count"], None)
        self.assertEqual(len(envelope["errors"]), 1)
