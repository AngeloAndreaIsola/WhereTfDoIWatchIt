"""Version-2 global extraction contract: pure, offline coverage tests."""

from django.test import SimpleTestCase

from availability.services.notte_global_contract import (
    DEDUP_ADDED_FIELDS,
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

    def test_normalizers_match_repository_vocabulary(self):
        self.assertEqual(normalize_quality("_4K"), "4k")
        self.assertEqual(normalize_offer_type("SVOD"), "subscription")
        self.assertEqual(normalize_offer_type("TVOD"), "buy")
        self.assertEqual(normalize_offer_type("FREEMIUM"), "free")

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

    def test_dedupe_handles_nested_language_observations(self):
        nested = [{"code": "nl", "variants": [{"role": "dub"}]}]
        first = build_offer_record(raw(audio_languages=nested), IDENTITY)
        duplicate = build_offer_record(raw(audio_languages=nested), IDENTITY)
        different = build_offer_record(
            raw(audio_languages=[{"code": "nl", "variants": [{"role": "original"}]}]),
            IDENTITY,
        )
        unique = dedupe_offers([first, duplicate, different])
        self.assertEqual(len(unique), 2)
        self.assertEqual(unique, [first, different])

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
        self.assertEqual(envelope["errors"][0]["message"], "timeout")
        self.assertNotIn(
            "offers_excluded_from_coverage",
            [error.get("code") for error in envelope["errors"]],
        )

    def test_success_empty_cannot_coexist_with_offers(self):
        with self.assertRaises(ValueError) as error:
            build_envelope(
                query={"title": "The Matrix", "markets": "NL"},
                identity=IDENTITY,
                requested_markets=["NL"],
                market_statuses={"NL": "success_empty"},
                offers=[build_offer_record(raw(), IDENTITY)],
            )
        self.assertIn("success_empty", str(error.exception))

    def test_success_with_offers_requires_an_offer(self):
        with self.assertRaisesRegex(ValueError, "success_with_offers but has no offers"):
            build_envelope(
                query={"title": "The Matrix", "markets": "NL"},
                identity=IDENTITY,
                requested_markets=["NL"],
                market_statuses={"NL": "success_with_offers"},
                offers=[],
            )

    def test_unsupported_market_status_excludes_offers_from_coverage(self):
        envelope = build_envelope(
            query={"title": "The Matrix", "markets": "NL,IT"},
            identity=IDENTITY,
            requested_markets=["NL", "IT"],
            market_statuses={"NL": "success_with_offers", "IT": "unsupported_market"},
            offers=[
                build_offer_record(raw(), IDENTITY),
                build_offer_record(raw(country="it", country_name="Italy"), IDENTITY),
            ],
        )
        self.assertEqual(envelope["coverage"]["unsupported_markets"], ["IT"])
        self.assertEqual(envelope["coverage"]["total_offers"], 1)
        self.assertEqual(envelope["coverage"]["markets_with_offers"], ["NL"])
        self.assertFalse(envelope["coverage"]["complete"])
        self.assertEqual(envelope["errors"][0]["country"], "IT")

    def test_explicitly_unsupported_market_cannot_claim_success(self):
        with self.assertRaisesRegex(ValueError, "unsupported but marked successful"):
            build_envelope(
                query={"title": "The Matrix", "markets": "NL,IT"},
                identity=IDENTITY,
                requested_markets=["NL", "IT"],
                market_statuses={"NL": "success_with_offers", "IT": "success_with_offers"},
                offers=[build_offer_record(raw(), IDENTITY)],
                unsupported_markets=["IT"],
            )

    def test_empty_market_scope_is_not_complete(self):
        envelope = build_envelope(
            query={"title": "The Matrix", "markets": []},
            identity=IDENTITY,
            requested_markets=[],
            market_statuses={},
            offers=[],
        )
        self.assertFalse(envelope["coverage"]["complete"])

    def test_offers_from_failed_or_unrequested_markets_do_not_count(self):
        offers = [
            build_offer_record(raw(), IDENTITY),
            build_offer_record(raw(country="it", country_name="Italy"), IDENTITY),
            build_offer_record(raw(country="de", country_name="Germany"), IDENTITY),
        ]
        envelope = build_envelope(
            query={"title": "The Matrix", "markets": "NL,IT"},
            identity=IDENTITY,
            requested_markets=["NL", "IT"],
            market_statuses={"NL": "success_with_offers", "IT": "failed"},
            offers=offers,
        )
        self.assertEqual(envelope["coverage"]["total_offers"], 1)
        self.assertEqual(
            [offer["country"] for offer in envelope["offers"]], ["NL"]
        )
        self.assertEqual(envelope["coverage"]["markets_with_offers"], ["NL"])
        self.assertEqual(envelope["coverage"]["failed_markets"], ["IT"])
        self.assertNotIn("DE", envelope["coverage"]["requested_markets"])
        self.assertEqual(
            {error["country"] for error in envelope["errors"]}, {"DE", "IT"}
        )


# One explicit test per field that the original dedup key omitted.
_DEDUP_VARIANTS = {
    "title": ({"title": "The Matrix Reloaded"}, None),
    "jw_id": ({"jw_id": "tm11"}, None),
    "object_type": ({"object_type": "tv-show"}, None),
    "release_year": ({"release_year": 2003}, None),
    "audio_languages": ({"audio_languages": ["nl"]}, None),
    "subtitle_languages": ({"subtitle_languages": ["en"]}, None),
    "video_technology": ({"video_technology": "HDR10"}, None),
    "audio_technology": ({"audio_technology": "Dolby Atmos"}, None),
    "available_from": ({"available_from": "2026-01-01"}, None),
    "available_until": ({"available_until": "2026-02-01"}, None),
    "observed_at": ({"observed_at": "2026-11-30T00:00:00Z"}, None),
    "source": ({}, "source"),
    "intermediary": ({}, "intermediary"),
    "flags": ({}, "flags"),
    "country_name": ({"country_name": "Holland"}, None),
    "available": ({"available": False}, None),
    "provider_technical_name": ({"provider_technical_name": "other"}, None),
    "package_node_id": ({"package_node_id": "new-package-node"}, None),
    "offer_type": ({}, "offer_type"),
    "reported_price": ({"reported_price": "€ 8,99"}, None),
    "price_error": ({}, "price_error"),
    "source_url": ({"source_url": "https://www.justwatch.com/nl/other"}, None),
    "raw_variant": ({}, "raw_variant"),
}

for _field in DEDUP_ADDED_FIELDS:
    _raw_override, _mutate = _DEDUP_VARIANTS[_field]

    def _make_dedup_test(field, raw_override, mutate):
        def test(self):
            first = build_offer_record(raw(), IDENTITY)
            second = build_offer_record(raw(**raw_override), IDENTITY)
            if mutate:
                second[field] = {
                    "source": "watchmode",
                    "intermediary": "direct",
                    "flags": ["adjudicate"],
                    "offer_type": "rent",
                    "price_error": "invalid_source_price",
                    "raw_variant": {"element_count": 2},
                }[field]
            self.assertNotEqual(first[field], second[field])
            self.assertEqual(len(dedupe_offers([first, second])), 2)

        return test

    setattr(
        NotteGlobalContractTests,
        f"test_dedupe_keeps_{_field}",
        _make_dedup_test(_field, _raw_override, _mutate),
    )
