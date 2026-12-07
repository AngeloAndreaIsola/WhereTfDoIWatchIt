import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase

from availability.services.experiment_runner import ExperimentBlocked, manifest_digest, search_payload_for_scope
from availability.services.issue97_notte_cohort import INPUTS, proposal
from availability.services.issue97_notte_observation import project_capture
from availability.sources.justwatch_client import SEASONS_QUERY
from availability.sources.justwatch_transport import TransportResponse

FIXTURES = json.loads(Path(__file__).with_name("fixtures").joinpath("issue97_synthetic_justwatch.json").read_text())
OBSERVED = datetime(2026, 11, 24, 10, 0, tzinfo=timezone.utc)


def captured(body):
    return TransportResponse(200, body, {"Content-Type": "application/json"}, transport_identity="notte")


class NotteCohortTests(SimpleTestCase):
    def setUp(self):
        self.policy = proposal()
        self.by_id = {scope["scope_id"]: scope for batch in self.policy["batches"] for scope in batch}
        self.movie = self.by_id["movie-27205-nl"]
        self.series = self.by_id["series-1396-nl"]

    def test_exact_frozen_scope_and_budget(self):
        self.assertEqual([len(batch) for batch in self.policy["batches"]], [2, 5, 8])
        self.assertEqual(len(self.by_id), 15)
        self.assertEqual(len(self.policy["season_candidate_scope_ids"]), 5)
        self.assertEqual(self.by_id["movie-220289-nl"]["year"], 2014)
        self.assertEqual(self.by_id["series-2316-nl"]["title"], "The Office")
        self.assertEqual(self.policy["authorized_attempts"], 0)
        self.assertEqual(self.policy["maximum_retries"], 0)
        for scope in self.by_id.values():
            self.assertEqual(scope["request_sha256"], manifest_digest(search_payload_for_scope(scope)))

    def test_changed_frozen_input_fails_closed(self):
        relative, _ = INPUTS["cohort"]
        with TemporaryDirectory() as directory:
            altered = Path(directory) / relative
            altered.parent.mkdir(parents=True)
            altered.write_text("changed")
            with self.assertRaisesRegex(ExperimentBlocked, "cohort digest"):
                proposal(Path(directory))

    @patch("availability.sources.justwatch_transport.post", side_effect=AssertionError("Unexpected egress"))
    def test_projection_preserves_reported_metadata_without_provider_urls(self, post):
        source = deepcopy(FIXTURES[self.movie["scope_id"]]["search"])
        offers = source["data"]["popularTitles"]["edges"][0]["node"]["offers"]
        rent = next(row for row in offers if row["monetizationType"] == "RENT")
        rent.update(availableTo="2026-12-10T00:00:00Z", audioLanguages=["nl"], subtitleLanguages=["en"])
        rent["standardWebURL"] = "https://example.test/unused?private=example"
        offers.append({**rent, "retailPriceValue": 9.99, "currency": "EUR"})
        report = project_capture(self.movie, search_payload_for_scope(self.movie), captured(source), observed_at=OBSERVED)
        rent_rows = [row for row in report["variants"] if row["offer_class"] == "rent"]
        self.assertEqual(len(rent_rows), 2)
        self.assertEqual(len({row["variant_sha256"] for row in rent_rows}), 2)
        self.assertTrue(all(row["observed_at"] == OBSERVED.isoformat() for row in rent_rows))
        self.assertTrue(all(row["audio_languages"] == ["nl"] and row["subtitle_languages"] == ["en"] for row in rent_rows))
        self.assertTrue(all(row["available_until"] == "2026-12-10T00:00:00+00:00" for row in rent_rows))
        self.assertTrue(all(row["package"] and row["available_from"] is None for row in rent_rows))
        self.assertNotIn("https://", json.dumps(report))
        self.assertEqual(report["claim"], "source_reported")
        self.assertFalse(report["authoritative"])
        post.assert_not_called()

    def test_market_and_exact_request_are_checked(self):
        source = deepcopy(FIXTURES[self.movie["scope_id"]]["search"])
        request = search_payload_for_scope(self.movie)
        source["data"]["popularTitles"]["country"] = "DE"
        with self.assertRaisesRegex(ExperimentBlocked, "response market"):
            project_capture(self.movie, request, captured(source), observed_at=OBSERVED)
        del source["data"]["popularTitles"]["country"]
        request["variables"]["offset"] = 20
        with self.assertRaisesRegex(ExperimentBlocked, "frozen client payload"):
            project_capture(self.movie, request, captured(source), observed_at=OBSERVED)

    def test_missing_identity_yields_unknown(self):
        source = {"data": {"popularTitles": {"edges": []}}}
        report = project_capture(self.movie, search_payload_for_scope(self.movie), captured(source), observed_at=OBSERVED)
        self.assertFalse(report["identity_matched"])
        self.assertEqual(report["status"], "unknown")
        self.assertEqual(report["variants"], [])

    def test_season_response_is_bound_to_the_exact_captured_request(self):
        node_id = "synthetic-SHOW-1396"
        request = {
            "query": SEASONS_QUERY, "operationName": "GetTitleNode",
            "variables": {
                "country": "NL", "language": "en", "formatOfferIcon": "PNG", "formatPoster": "JPG",
                "profile": "S718", "backdropProfile": "S1920", "filter": {"bestOnly": True}, "nodeId": node_id,
            },
        }
        source = FIXTURES[self.series["scope_id"]]["seasons"]
        report = project_capture(self.series, request, captured(source), observed_at=OBSERVED, parent_node_id=node_id)
        self.assertEqual(report["native_title_id"], node_id)
        self.assertEqual(report["variants"][0]["season_number"], 1)
        with self.assertRaisesRegex(ExperimentBlocked, "frozen client payload"):
            project_capture(self.series, request, captured(source), observed_at=OBSERVED, parent_node_id="different")
