"""Management command tests: declared authorization, empirical evidence, no limits."""

import json
import os
from datetime import timedelta
from io import StringIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.core.management import CommandError, call_command
from django.test import TransactionTestCase
from django.utils import timezone

from availability.management.commands import grant_notte_stage_d_permission as command_module
from availability.models import JustWatchRequestBudget, Source
from availability.services.issue97_stage_d_policy import MANIFEST_SHA256
from availability.services.source_permissions import (
    PERMISSION_KEY,
    PROBE_FUNCTION_ID,
    PROBE_FUNCTION_VERSION,
    title_source_is_authorized,
)

RUN_ID = "bac363c6-aca3-4877-9c68-ec4b39c9d6bf"
RANDOM_ID = "11111111-2222-3333-4444-555555555555"


def response(status, payload):
    return Mock(
        status_code=status,
        headers={},
        json=Mock(return_value=payload),
        text=json.dumps(payload),
    )


def offer(country="nl"):
    return {
        "title": "The Matrix",
        "jw_id": "tm10",
        "object_type": "movie",
        "release_year": 1999,
        "country": country,
        "country_name": "Netherlands" if country == "nl" else country.upper(),
        "available": True,
        "provider": "Amazon Prime Video",
        "monetization_type": "subscription",
        "source_url": "https://www.justwatch.com/nl/movie/the-matrix",
        "observed_at": "2026-11-29T00:00:00Z",
    }


class GrantNotteStageDPermissionTests(TransactionTestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {"NOTTE_API_KEY": "notte-test-key-abcd"}, clear=False)
        )
        self.source, _ = Source.objects.get_or_create(
            slug="notte", defaults={"name": "Notte", "type": "api", "enabled": True}
        )
        self.get = self.enterContext(patch("requests.Session.get"))
        self.get.side_effect = self._get
        self.run = self.enterContext(
            patch.object(command_module, "_run_function", side_effect=self._run)
        )
        self.count = 17

    def _get(self, url, **kwargs):
        if url == command_module.REQUEST_COUNT_URL:
            self.count += 1
            return response(200, {"data": [{"id": str(i)} for i in range(self.count)]})
        if url.startswith("https://api.notte.cc/functions/") and "/runs/" in url:
            run_id = url.rsplit("/", 1)[-1]
            if run_id == RANDOM_ID:
                return response(404, {"detail": "not found"})
            return response(
                200,
                {
                    "function_id": PROBE_FUNCTION_ID,
                    "function_run_id": run_id,
                    "function_version": PROBE_FUNCTION_VERSION,
                    "status": "closed",
                    "error": None,
                    "result": json.dumps([offer()]),
                },
            )
        raise AssertionError("unexpected GET " + url)

    def _run(self, key, variables):
        self.assertEqual(
            variables,
            {
                "title": "The Matrix", "markets": "nl", "reference_market": "us",
                "object_type": "movie", "release_year": 1999,
            },
        )
        return SimpleNamespace(
            function_id=PROBE_FUNCTION_ID,
            function_run_id=RUN_ID,
            status="closed",
            result=[offer()],
        )

    def call(self, *args):
        output = StringIO()
        call_command("grant_notte_stage_d_permission", *args, stdout=output)
        return output.getvalue()

    def assert_no_receipt(self):
        self.source.refresh_from_db()
        self.assertNotIn(PERMISSION_KEY, self.source.configuration)
        self.assertFalse(JustWatchRequestBudget.objects.exists())

    def test_explicit_probe_writes_authorization_and_evidence(self):
        output = self.call("--probe")
        self.source.refresh_from_db()
        receipt = self.source.configuration[PERMISSION_KEY]
        self.assertIn("authorization", receipt)
        self.assertIn("evidence", receipt)
        self.assertNotIn("attestation", receipt)
        self.assertNotIn("probe_run_id", receipt)
        self.assertNotIn("valid_until", receipt)
        self.assertEqual(receipt["status"], "authorized")
        self.assertEqual(receipt["manifest_digest"], MANIFEST_SHA256)
        auth = receipt["authorization"]
        self.assertTrue(auth["declared"])
        self.assertEqual(auth["basis"], "observed_notte_function_run")
        self.assertEqual(auth["scope"]["intermediary"], "notte")
        self.assertEqual(auth["granted_by"], "stage-d-provisioning")
        self.assertTrue(auth["valid_from"].endswith("+00:00"))
        self.assertTrue(auth["valid_until"].endswith("+00:00"))
        evidence = receipt["evidence"]
        self.assertEqual(evidence["probe_runs"][0]["run_id"], RUN_ID)
        self.assertEqual(evidence["probe_runs"][0]["function_id"], PROBE_FUNCTION_ID)
        self.assertEqual(evidence["probe_runs"][0]["function_version"], PROBE_FUNCTION_VERSION)
        self.assertEqual(evidence["function_version"], PROBE_FUNCTION_VERSION)
        self.assertEqual(evidence["request_count_delta"]["delta"], 1)
        self.assertEqual(JustWatchRequestBudget.objects.get().attempts, 0)
        self.assertIn("request count delta: 1", output)
        self.run.assert_called_once()
        justwatch, _ = Source.objects.get_or_create(
            slug="justwatch", defaults={"name": "JustWatch", "type": "aggregator"}
        )
        self.assertTrue(
            title_source_is_authorized(
                "justwatch", "NL", "movie", source=justwatch, intermediary="notte"
            )
        )

    def test_idempotent_current_does_not_call_network_or_function(self):
        self.call("--probe")
        self.get.reset_mock()
        self.run.reset_mock()
        self.assertIn("current", self.call())
        self.get.assert_not_called()
        self.run.assert_not_called()

    def test_dry_run_has_zero_network_and_zero_writes(self):
        with patch.object(command_module, "_write_evidence") as write_evidence:
            output = self.call("--dry-run")
        self.get.assert_not_called()
        self.run.assert_not_called()
        write_evidence.assert_not_called()
        self.assertIn("no network, no writes", output)
        self.assert_no_receipt()

    def test_dry_run_probe_is_an_error(self):
        with self.assertRaises(CommandError) as error:
            self.call("--dry-run", "--probe")
        self.assertIn("dry-run --probe", str(error.exception))
        self.get.assert_not_called()
        self.run.assert_not_called()

    def test_dry_run_no_probe_prints_unverified_run(self):
        output = self.call("--dry-run", "--no-probe", "--probe-run-id", RANDOM_ID)
        self.assertIn("UNVERIFIED", output)
        self.get.assert_not_called()
        self.run.assert_not_called()
        self.assert_no_receipt()

    def test_no_probe_resolves_run_against_api(self):
        self.call("--no-probe", "--probe-run-id", RUN_ID)
        self.run.assert_not_called()
        self.source.refresh_from_db()
        receipt = self.source.configuration[PERMISSION_KEY]
        self.assertEqual(receipt["evidence"]["probe_runs"][0]["run_id"], RUN_ID)
        self.assertFalse(
            any("limits" in str(call) for call in self.get.call_args_list)
        )

    def test_no_probe_random_uuid_fails(self):
        with self.assertRaises(CommandError) as error:
            self.call("--no-probe", "--probe-run-id", RANDOM_ID)
        self.assertIn("404", str(error.exception))
        self.assert_no_receipt()

    def test_failed_probe_does_not_write_receipt(self):
        with patch.object(
            command_module, "_run_function", side_effect=CommandError("probe failed")
        ):
            with self.assertRaises(CommandError):
                self.call("--probe")
        self.assert_no_receipt()

    def test_empty_payload_fails(self):
        self.run.side_effect = None
        self.run.return_value = SimpleNamespace(
            function_id=PROBE_FUNCTION_ID,
            function_run_id=RUN_ID,
            status="closed",
            result=[],
        )
        with self.assertRaises(CommandError) as error:
            self.call("--probe")
        self.assertIn("empty", str(error.exception))
        self.assert_no_receipt()

    def test_refresh_extends_authorization_window_only(self):
        self.call("--probe")
        self.source.refresh_from_db()
        before = dict(self.source.configuration[PERMISSION_KEY])
        before["authorization"]["valid_until"] = (
            timezone.now() + timedelta(minutes=1)
        ).isoformat()
        self.source.configuration[PERMISSION_KEY] = before
        self.source.save(update_fields=["configuration"])
        self.get.reset_mock()
        self.run.reset_mock()
        self.call("--refresh")
        self.get.assert_not_called()
        self.run.assert_not_called()
        self.source.refresh_from_db()
        after = self.source.configuration[PERMISSION_KEY]
        self.assertNotEqual(after["authorization"]["valid_until"], before["authorization"]["valid_until"])
        self.assertEqual(
            {k: v for k, v in after.items() if k != "authorization"},
            {k: v for k, v in before.items() if k != "authorization"},
        )
        self.assertEqual(
            {k: v for k, v in after["authorization"].items() if k != "valid_until"},
            {k: v for k, v in before["authorization"].items() if k != "valid_until"},
        )
