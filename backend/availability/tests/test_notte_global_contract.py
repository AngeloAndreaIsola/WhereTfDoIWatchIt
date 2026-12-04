"""Version-2 global extraction contract: pure, offline coverage tests."""

from decimal import Decimal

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

    def test_implicitly_unsupported_market_is_not_reported_unchecked(self):
        envelope = build_envelope(
            query={"title": "The Matrix", "markets": "NL,DE"},
            identity=IDENTITY,
            requested_markets=["NL", "DE"],
            market_statuses={"NL": "success_empty"},
            offers=[],
            unsupported_markets=["DE"],
        )
        de = next(row for row in envelope["markets"] if row["country"] == "DE")
        self.assertEqual(de["status"], "unsupported_market")
        self.assertEqual(envelope["coverage"]["unsupported_markets"], ["DE"])
        self.assertNotIn("DE", envelope["coverage"]["not_checked_markets"])
        self.assertFalse(envelope["coverage"]["complete"])

    def test_unsupported_market_cannot_declare_partial_or_failed(self):
        for status in ("partial", "failed", "title_not_found", "not_checked"):
            with self.subTest(status=status):
                with self.assertRaisesRegex(ValueError, "unsupported but declares status"):
                    build_envelope(
                        query={"title": "The Matrix", "markets": "NL,DE"},
                        identity=IDENTITY,
                        requested_markets=["NL", "DE"],
                        market_statuses={"NL": "success_empty", "DE": status},
                        offers=[build_offer_record(raw(country="de"), IDENTITY)],
                        unsupported_markets=["DE"],
                    )

    def test_conflicting_normalized_market_aliases_are_rejected(self):
        # Conflicting normalized aliases with different statuses (e.g. "nl" and "NL"
        # mapping to different statuses) must be rejected rather than silently resolved or overwritten.
        with self.assertRaisesRegex(ValueError, "conflicting market status for NL"):
            build_envelope(
                query={"title": "The Matrix", "markets": "NL"},
                identity=IDENTITY,
                requested_markets=["NL"],
                market_statuses={"nl": "failed", "NL": "success_empty"},
                offers=[],
            )

    def test_conflicting_normalized_market_aliases_both_insertion_orders(self):
        # Verify both insertion orders (uppercase first vs lowercase first) correctly trigger conflict rejection.
        for statuses in (
            {"NL": "failed", "nl": "success_empty"},
            {"nl": "success_empty", "NL": "failed"},
        ):
            with self.subTest(statuses=statuses):
                with self.assertRaisesRegex(ValueError, "conflicting market status for NL"):
                    build_envelope(
                        query={"title": "The Matrix", "markets": "NL"},
                        identity=IDENTITY,
                        requested_markets=["NL"],
                        market_statuses=statuses,
                        offers=[],
                    )

    def test_conflicting_partial_and_failed_aliases(self):
        with self.assertRaisesRegex(ValueError, "conflicting market status for NL"):
            build_envelope(
                query={"title": "The Matrix", "markets": "NL"},
                identity=IDENTITY,
                requested_markets=["NL"],
                market_statuses={"nl": "partial", "NL": "failed"},
                offers=[],
            )

    def test_identical_normalized_market_aliases_are_deterministic(self):
        # Identical statuses under different casing ("nl" and "NL") should merge deterministically without error.
        envelope = build_envelope(
            query={"title": "The Matrix", "markets": "NL"},
            identity=IDENTITY,
            requested_markets=["NL"],
            market_statuses={"nl": "success_empty", "NL": "success_empty"},
            offers=[],
        )
        self.assertEqual(envelope["coverage"]["markets_with_no_reported_offers"], ["NL"])

    def test_market_status_value_types_and_unsupported_semantics(self):
        # List, dict, None, and boolean status values must be rejected appropriately.
        for bad_status in (["success_empty"], {"status": "success_empty"}, None, True):
            with self.subTest(status=bad_status):
                with self.assertRaises(ValueError):
                    build_envelope(
                        query={"title": "The Matrix", "markets": "NL"},
                        identity=IDENTITY,
                        requested_markets=["NL"],
                        market_statuses={"NL": bad_status},
                        offers=[],
                    )

    def test_unsupported_market_coverage_semantics_and_rejection(self):
        # Ensure unsupported markets exclude offers from coverage and preserve coverage semantics.
        envelope = build_envelope(
            query={"title": "The Matrix", "markets": "NL,DE"},
            identity=IDENTITY,
            requested_markets=["NL", "DE"],
            market_statuses={"NL": "success_empty"},
            offers=[build_offer_record(raw(country="de"), IDENTITY)],
            unsupported_markets=["DE"],
        )
        self.assertEqual(envelope["coverage"]["unsupported_markets"], ["DE"])
        self.assertNotIn("DE", envelope["coverage"]["markets_with_no_reported_offers"])
        self.assertTrue(any(err["code"] == "offers_excluded_from_coverage" for err in envelope["errors"]))

    def test_unsupported_market_outside_requested_scope_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "not requested"):
            build_envelope(
                query={"title": "The Matrix", "markets": "NL"},
                identity=IDENTITY,
                requested_markets=["NL"],
                market_statuses={"NL": "success_empty"},
                offers=[],
                unsupported_markets=["DE"],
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

    def test_malformed_market_inputs_are_rejected(self):
        for bad in (None, 7, [["nl"]], {"nl": "Netherlands"}, b"NL"):
            with self.subTest(markets=bad):
                with self.assertRaises(ValueError):
                    resolve_markets(bad, ["NL"])
        for bad in (["NL", None], ["NL", 7], ["NL", ["IT"]], ["USA"], ["N1"]):
            with self.subTest(markets=bad):
                with self.assertRaises(ValueError):
                    resolve_markets(bad, ["NL"])
        with self.assertRaises(ValueError):
            resolve_markets("NL,USA", ["NL"])
        with self.assertRaises(ValueError):
            resolve_markets("all_supported", ["NL", None])

    def test_offer_country_must_be_iso_alpha_two(self):
        for country in (None, "", "NLD", 12):
            with self.subTest(country=country):
                with self.assertRaises(ValueError):
                    build_offer_record(raw(country=country), IDENTITY)

    def test_typed_identity_does_not_preserve_bad_scalar_types(self):
        typed = build_offer_record(
            raw(release_year="1999", jw_id=10, object_type="TV-Show"),
            IDENTITY,
        )
        self.assertEqual(typed["release_year"], 1999)
        self.assertEqual(typed["jw_id"], "10")
        self.assertEqual(typed["object_type"], "tv-show")

        bad = build_offer_record(
            raw(release_year="not-a-year", object_type="banana"),
            IDENTITY,
        )
        self.assertIsNone(bad["release_year"])
        self.assertEqual(bad["object_type"], "UNKNOWN")
        self.assertIn("release_year_not_integer", bad["flags"])

        bool_year = build_offer_record(raw(release_year=True), IDENTITY)
        self.assertIsNone(bool_year["release_year"])

    def test_envelope_types_identity_block(self):
        envelope = build_envelope(
            query={"title": "The Matrix"},
            identity={
                "title": " The Matrix ",
                "jw_id": 10,
                "object_type": "Movie",
                "release_year": "1999",
            },
            requested_markets=["NL"],
            market_statuses={"NL": "success_with_offers"},
            offers=[build_offer_record(raw(), IDENTITY)],
        )
        self.assertEqual(envelope["identity"]["title"], "The Matrix")
        self.assertEqual(envelope["identity"]["jw_id"], "10")
        self.assertEqual(envelope["identity"]["object_type"], "movie")
        self.assertEqual(envelope["identity"]["release_year"], 1999)

    def test_price_validity_and_currency_are_honest(self):
        decimal = build_offer_record(raw(price=Decimal("8.99"), currency="eur"), IDENTITY)
        self.assertEqual(decimal["price"], 8.99)
        self.assertEqual(decimal["currency"], "EUR")
        self.assertIsNone(decimal["price_error"])

        for invalid in (True, float("nan"), float("inf"), -1.5, "8,99"):
            with self.subTest(price=invalid):
                record = build_offer_record(raw(price=invalid), IDENTITY)
                self.assertIsNone(record["price"])
                self.assertEqual(record["price_error"], "no numeric price reported")

        bad_currency = build_offer_record(raw(price=8.99, currency="EURO"), IDENTITY)
        self.assertEqual(bad_currency["price"], 8.99)
        self.assertIsNone(bad_currency["currency"])
        self.assertEqual(bad_currency["price_error"], "invalid currency code")

        zero = build_offer_record(raw(reported_price=0.0), IDENTITY)
        self.assertEqual(zero["reported_price"], 0.0)

    def test_language_unknown_and_malformed_values_are_distinguished(self):
        unknown = build_offer_record(
            raw(audio_languages="UNKNOWN", subtitle_languages=["UNKNOWN"]),
            IDENTITY,
        )
        self.assertEqual(unknown["audio_languages"], ["UNKNOWN"])
        self.assertEqual(unknown["subtitle_languages"], ["UNKNOWN"])

        malformed = build_offer_record(
            raw(audio_languages="en", subtitle_languages=("nl",)),
            IDENTITY,
        )
        self.assertIsNone(malformed["audio_languages"])
        self.assertIsNone(malformed["subtitle_languages"])
        self.assertIn("audio_languages_not_array", malformed["flags"])
        self.assertIn("subtitle_languages_not_array", malformed["flags"])

        missing = build_offer_record(raw(audio_languages=None), IDENTITY)
        empty = build_offer_record(raw(audio_languages=[]), IDENTITY)
        self.assertIsNone(missing["audio_languages"])
        self.assertEqual(empty["audio_languages"], [])

    def test_quality_falls_back_to_reported_quality_and_keeps_technologies(self):
        record = build_offer_record(
            raw(
                presentation_type="unrecognised",
                quality="4K",
                video_technology="HDR10",
                audio_technology="Dolby Atmos",
            ),
            IDENTITY,
        )
        self.assertEqual(record["quality"], "4k")
        self.assertEqual(record["video_technology"], "HDR10")
        self.assertEqual(record["audio_technology"], "Dolby Atmos")
        self.assertEqual(record["presentation_type"], "unrecognised")

    def test_availability_dates_are_preserved_and_validated(self):
        good = build_offer_record(
            raw(
                available_from="2026-01-01",
                available_until="2026-02-01T00:00:00Z",
            ),
            IDENTITY,
        )
        self.assertEqual(good["available_from"], "2026-01-01")
        self.assertEqual(good["available_until"], "2026-02-01T00:00:00Z")
        self.assertFalse([flag for flag in good["flags"] if "available" in flag])

        bad = build_offer_record(
            raw(available_from="not-a-date", available_until=20260201),
            IDENTITY,
        )
        self.assertEqual(bad["available_from"], "not-a-date")
        self.assertEqual(bad["available_until"], 20260201)
        self.assertIn("available_from_invalid", bad["flags"])
        self.assertIn("available_until_invalid", bad["flags"])

        inverted = build_offer_record(
            raw(available_from="2026-03-01", available_until="2026-02-01"),
            IDENTITY,
        )
        self.assertIn("availability_window_inverted", inverted["flags"])

    def test_source_reported_tokens_are_preserved(self):
        record = build_offer_record(
            raw(
                monetization_type="FLATRATE",
                presentation_type="WEIRD",
                reported_price="€ 8,99",
            ),
            IDENTITY,
        )
        self.assertEqual(record["monetization_type"], "FLATRATE")
        self.assertEqual(record["presentation_type"], "WEIRD")
        self.assertEqual(record["reported_price"], "€ 8,99")
        self.assertEqual(record["offer_type"], "subscription")
        self.assertIsNone(record["quality"])

    def test_partial_market_offers_are_kept_but_incomplete(self):
        envelope = build_envelope(
            query={"title": "The Matrix", "markets": "NL,IT"},
            identity=IDENTITY,
            requested_markets=["NL", "IT"],
            market_statuses={"NL": "success_with_offers", "IT": "partial"},
            offers=[
                build_offer_record(raw(), IDENTITY),
                build_offer_record(raw(country="it", country_name="Italy"), IDENTITY),
            ],
        )
        self.assertEqual(envelope["coverage"]["failed_markets"], ["IT"])
        self.assertFalse(envelope["coverage"]["complete"])
        self.assertEqual(envelope["coverage"]["total_offers"], 2)
        self.assertEqual(envelope["coverage"]["markets_with_offers"], ["IT", "NL"])
        partial_row = next(row for row in envelope["markets"] if row["country"] == "IT")
        self.assertEqual(partial_row["status"], "partial")
        self.assertEqual(partial_row["offer_count"], 1)
        self.assertFalse(
            [error for error in envelope["errors"] if error.get("country") == "IT"]
        )

    def test_title_not_found_cannot_carry_offers(self):
        with self.assertRaisesRegex(ValueError, "title_not_found"):
            build_envelope(
                query={"title": "The Matrix"},
                identity=IDENTITY,
                requested_markets=["NL"],
                market_statuses={"NL": "title_not_found"},
                offers=[build_offer_record(raw(), IDENTITY)],
            )

    def test_market_status_for_unrequested_market_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unrequested"):
            build_envelope(
                query={"title": "The Matrix"},
                identity=IDENTITY,
                requested_markets=["NL"],
                market_statuses={
                    "NL": "success_with_offers",
                    "IT": "success_with_offers",
                },
                offers=[build_offer_record(raw(), IDENTITY)],
            )

    def test_unsupported_market_must_be_requested(self):
        with self.assertRaisesRegex(ValueError, "not requested"):
            build_envelope(
                query={"title": "The Matrix"},
                identity=IDENTITY,
                requested_markets=["NL"],
                market_statuses={"NL": "success_with_offers"},
                offers=[build_offer_record(raw(), IDENTITY)],
                unsupported_markets=["IT"],
            )

    def test_excluded_offer_error_names_the_market_status(self):
        envelope = build_envelope(
            query={"title": "The Matrix", "markets": "NL,IT"},
            identity=IDENTITY,
            requested_markets=["NL", "IT"],
            market_statuses={"NL": "success_with_offers", "IT": "failed"},
            offers=[
                build_offer_record(raw(), IDENTITY),
                build_offer_record(raw(country="it", country_name="Italy"), IDENTITY),
            ],
        )
        error = next(error for error in envelope["errors"] if error.get("country") == "IT")
        self.assertEqual(error["status"], "failed")
        self.assertIn("failed", error["reason"])

    def test_non_json_observation_is_rejected_by_fingerprint(self):
        offer = build_offer_record(raw(), IDENTITY)
        offer["audio_languages"] = [{"nested": {1, 2}}]
        with self.assertRaisesRegex(ValueError, "JSON-serializable"):
            dedupe_offers([offer])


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
