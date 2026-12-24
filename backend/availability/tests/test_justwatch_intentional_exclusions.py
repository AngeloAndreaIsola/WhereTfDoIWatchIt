"""Synthetic owner policy regressions; no network or provider creation."""
from unittest.mock import patch

from django.test import SimpleTestCase
from availability.services.issue97_collection import replay_scope
from availability.services.issue97_stage_d_observation import _offers as observe_offers
from availability.sources import justwatch_providers as providers
from availability.sources.justwatch import JustWatchSource
from availability.sources.justwatch_client import _parse_title
from . import aggregator_fixtures as fx

REASON = "intentionally_unsupported_provider"


def offer(package, kind, presentation="HD", offer_id="synthetic", clear=None):
    return fx.offer(offer_id, package, clear or package, "syn", kind, presentation)


def excluded_six():
    return [offer("mejane", "RENT", offer_id=f"synthetic-rent-{i}") for i in range(5)] + [
        offer("cinemember", "FLATRATE", offer_id="synthetic-flat"),
    ]


def node(offers):
    return fx.title("tm98100", "Fixture Movie", tmdb_id="98100", offers=offers)


def replay(offers, country="NL"):
    scope = {"scope_id": "movie-98100-nl", "tmdb_id": 98100, "title": "Fixture Movie",
             "year": 2025, "media_type": "movie", "country": country}
    return replay_scope(scope, fx.envelope({"popularTitles": {"edges": fx.edges(node(offers))}}))


class IntentionalExclusionTests(SimpleTestCase):
    def setUp(self):
        self.enterContext(patch("requests.sessions.Session.request", side_effect=AssertionError("network blocked")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network blocked")))

    def test_exact_package_normalization_not_display_name_or_other_market(self):
        for package in ("mejane", " CINEMEMBER ", "MeJane"):
            self.assertEqual(providers.exclusion_reason_for_package(package, country=" nl "), REASON)
            self.assertFalse(providers.exclusion_reason_for_package(package, country="DE"))
        for package in ("mejane-extra", "unknown", "kinepolis", "amazon", "amazonprimevideo"):
            self.assertFalse(providers.exclusion_reason_for_package(package, country="NL"))
        from types import SimpleNamespace
        self.assertFalse(providers.exclusion_reason_for_package(
            SimpleNamespace(technical_name="unknown", clear_name="Mejane"), country="NL"))

    def test_replay_preserves_all_six_raw_observations_without_positive_presence(self):
        given = excluded_six()
        report = replay(given)
        self.assertEqual(report["status"], "unknown")
        self.assertEqual(report["title_offers"], [])
        self.assertEqual(report["unresolved"], [])
        entries = report["explicit_exclusions"]
        self.assertEqual(len(entries), 6)
        self.assertCountEqual([(e["package"], e["source_monetization"], e["source_presentation"]) for e in entries],
            [("mejane", "RENT", "HD")] * 5 + [("cinemember", "FLATRATE", "HD")])
        for item in entries:
            self.assertEqual((item["tmdb_id"], item["media_type"], item["country"], item["jw_id"], item["season_number"], item["reason"]),
                             (98100, "movie", "NL", "tm98100", None, REASON))
            self.assertEqual(item["variants"][0]["quality"], "hd")
        self.assertEqual(replay(given)["explicit_exclusions"], entries)
        self.assertNotIn("example.test", str(entries))

    def test_mixed_supported_prime_and_unknown_class_unmapped_preserved(self):
        given = excluded_six() + [
            offer("amazon", "RENT"), offer("amazon", "BUY"), offer("amazonprimevideo", "FLATRATE"),
            offer("netflix", "FLATRATE"), offer("amazonmubi", "FLATRATE"), offer("kinepolis", "RENT"), offer("unknown", "FLATRATE", clear="Mejane"),
            offer("mejane", "OTHER"),
        ]
        report = replay(given)
        self.assertCountEqual([(r["provider"], r["offer_class"]) for r in report["title_offers"]],
                              [("prime", "rent"), ("prime", "buy"), ("prime", "subscription"), ("netflix", "subscription"), ("mubi_amazon", "addon")])
        self.assertEqual(len(report["explicit_exclusions"]), 7)
        self.assertEqual(report["explicit_exclusions"][-1]["offer_class"], "unknown")
        self.assertEqual(report["explicit_exclusions"][-1]["offer_class_reason"], "unknown_offer_class")
        self.assertEqual(len(report["unresolved"]), 2)

    def test_series_season_exclusion_keeps_typed_parent_and_native_slot(self):
        scope = {"scope_id": "series-98101-nl", "tmdb_id": 98101, "title": "Fixture Series",
                 "year": 2025, "media_type": "series", "country": "NL"}
        parent = fx.title("ts98101", scope["title"], object_type="SHOW", tmdb_id="98101",
                          offers=[offer("cinemember", "FLATRATE")])
        season = fx.title("tss98101", "Season 1", object_type="SEASON", tmdb_id="98102",
                          season_number=1, offers=[offer("mejane", "RENT", "UHD")])
        report = replay_scope(scope, fx.envelope({"popularTitles": {"edges": fx.edges(parent)}}),
                              seasons_response=fx.envelope({"node": {"seasons": [season]}}))
        self.assertEqual(report["title_offers"], [])
        self.assertEqual(report["season_offers"], [])
        self.assertEqual(report["status"], "unknown")
        entries = report["explicit_exclusions"]
        self.assertEqual([(x["tmdb_id"], x["media_type"], x["season_number"], x["jw_id"], x["source_presentation"]) for x in entries],
                         [(98101, "series", None, "ts98101", "HD"), (98101, "series", 1, "tss98101", "UHD")])

    def test_adapter_distinct_log_and_other_market_generic_unmapped(self):
        given = excluded_six() + [offer("netflix", "FLATRATE"), offer("unknown", "RENT")]
        source = JustWatchSource()
        title = _parse_title(node(given))
        with self.assertLogs("availability.sources.justwatch", level="INFO") as logs:
            result = source._offers_for(title, country="NL", content_type="movie", tmdb_id=98100, content=None)
        self.assertEqual([x.provider_id for x in result], ["netflix"])
        self.assertEqual(sum(REASON in line for line in logs.output), 6)
        self.assertEqual(sum("justwatch_provider_unmapped" in line for line in logs.output), 1)
        with self.assertLogs("availability.sources.justwatch", level="INFO") as logs:
            result = source._offers_for(title, country="DE", content_type="movie", tmdb_id=98100, content=None)
        self.assertEqual([x.provider_id for x in result], ["netflix"])
        self.assertFalse(any(REASON in line for line in logs.output))
        self.assertEqual(sum("justwatch_provider_unmapped" in line for line in logs.output), 7)

    def test_stage_d_preserves_variant_ordinals_and_malformed_unknown(self):
        given = excluded_six() + [offer("mejane", "OTHER"), offer("netflix", "FLATRATE"),
                                   offer("unknown", "RENT"), {"audioLanguages": "nld"}]
        observed = observe_offers(given, "NL")
        self.assertEqual([x["ordinal"] for x in observed["offer_variants"]], list(range(1, 10)))
        self.assertEqual([x["ordinal"] for x in observed["explicit_exclusions"]], list(range(1, 8)))
        self.assertTrue(all(x["reason"] == REASON for x in observed["explicit_exclusions"]))
        self.assertEqual(observed["explicit_exclusions"][-1]["offer_class_reason"], "unknown_offer_class")
        self.assertEqual(observed["presence"], [{"provider": "netflix", "offer_class": "subscription"}])
        self.assertEqual([x["ordinal"] for x in observed["unresolved"]], [9, 10])
        self.assertEqual(observe_offers(excluded_six(), "NL")["status"], "availability_unknown")
        de = observe_offers(excluded_six(), "DE")
        self.assertEqual(de["explicit_exclusions"], [])
        self.assertEqual([x["ordinal"] for x in de["unresolved"]], list(range(1, 7)))
