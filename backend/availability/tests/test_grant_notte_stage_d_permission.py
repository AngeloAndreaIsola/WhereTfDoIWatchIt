"""Management command tests: observed Notte function run, no live network."""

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
    title_source_is_authorized,
)

RUN_ID = "bac363c6-aca3-4877-9c68-ec4b39c9d6bf"


def response(status, payload):
    return Mock(
        status_code=status,
        headers={},
        json=Mock(return_value=payload),
        text=json.dumps(payload),
    )


def offer():
    return {
        "title": "The Matrix",
        "object_type": "movie",
        "release_year": 1999,
        "country": "nl",
        "available": True,
        "provider": "Amazon Prime Video",
        "monetization_type": "subscription",
        "quality": "SD",
        "source_url": "https://www.justwatch.com/nl/movie/the-matrix",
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
        self.get.side_effect = self._limits
        self.run = self.enterContext(
            patch.object(command_module, "_run_function", side_effect=self._run)
        )
        self.credit_request_id = "credit-request-1"
        self.run_id = RUN_ID

    def _limits(self, url, **kwargs):
        self.assertEqual(url, command_module.LIMITS_URL)
        self.credit_request_id = "credit-request-" + str(self.get.call_count)
        return response(
            200,
            {
                "monitors_used": 0,
                "monitors_limit": 100,
                "plan": "free",
                "request_id": self.credit_request_id,
            },
        )

    def _run(self, key, variables):
        self.assertEqual(
            variables,
            {
                "title": "The Matrix",
                "markets": "nl",
                "reference_market": "us",
                "object_type": "movie",
                "release_year": 1999,
            },
        )
        return SimpleNamespace(
            function_id=PROBE_FUNCTION_ID,
            function_run_id=self.run_id,
            status="closed",
            result=[offer()],
        )

    def call(self, *args):
        output = StringIO()
        call_command("grant_notte_stage_d_permission", *args, stdout=output)
        return output.getvalue()

    def test_writes_observed_function_run_receipt(self):
        self.call()
        self.source.refresh_from_db()
        receipt = self.source.configuration[PERMISSION_KEY]
        self.assertEqual(receipt["status"], "authorized")
        self.assertEqual(receipt["attestation"], "observed")
        self.assertEqual(receipt["intermediary"], "notte")
        self.assertEqual(receipt["endpoint"], command_module.DESTINATION_URL)
        self.assertEqual(receipt["transport_endpoint"], command_module.TRANSPORT_URL)
        self.assertEqual(receipt["probe_run_id"], RUN_ID)
        self.assertEqual(receipt["probe_function_id"], PROBE_FUNCTION_ID)
        self.assertEqual(receipt["probe_function_version"], command_module.PROBE_FUNCTION_VERSION)
        self.assertEqual(receipt["probe_tmdb_id"], "603")
        self.assertEqual(receipt["manifest_digest"], MANIFEST_SHA256)
        self.assertEqual(receipt["countries"], ["NL"])
        self.assertEqual(receipt["operations"], ["search"])
        self.assertEqual(receipt["maximum_requests"], 2)
        self.assertEqual(receipt["minimum_interval_seconds"], 1.0)
        self.assertTrue(receipt["valid_from"].endswith("+00:00"))
        self.assertTrue(receipt["valid_until"].endswith("+00:00"))
        self.assertNotIn("probe_request_id", receipt)
        budget = JustWatchRequestBudget.objects.get(
            evidence_reference=receipt["evidence_reference"]
        )
        self.assertEqual(budget.attempts, 0)
        self.run.assert_called_once()
        justwatch, _ = Source.objects.get_or_create(
            slug="justwatch", defaults={"name": "JustWatch", "type": "aggregator"}
        )
        self.assertTrue(
            title_source_is_authorized(
                "justwatch", "NL", "movie", source=justwatch, intermediary="notte",
            )
        )

    def test_idempotent_current_does_not_call_network_or_function(self):
        self.call()
        self.get.reset_mock()
        self.run.reset_mock()
        output = self.call()
        self.assertIn("current", output)
        self.get.assert_not_called()
        self.run.assert_not_called()

    def test_dry_run_writes_nothing(self):
        with patch.object(command_module, "_write_evidence") as write_evidence:
            self.call("--dry-run")
        write_evidence.assert_not_called()
        self.source.refresh_from_db()
        self.assertEqual(self.source.configuration, {})
        self.assertFalse(JustWatchRequestBudget.objects.exists())

    def test_limits_403_aborts_before_writing(self):
        self.get.side_effect = None
        self.get.return_value = response(403, {"detail": "forbidden"})
        with self.assertRaises(CommandError) as error:
            self.call()
        self.assertIn("403", str(error.exception))
        self.run.assert_not_called()
        self.source.refresh_from_db()
        self.assertEqual(self.source.configuration, {})
        self.assertFalse(JustWatchRequestBudget.objects.exists())

    def test_null_limit_balance_aborts(self):
        self.get.side_effect = None
        self.get.return_value = response(200, {"monitors_limit": None, "monitors_used": 0})
        with self.assertRaises(CommandError) as error:
            self.call()
        self.assertIn("null", str(error.exception))
        self.run.assert_not_called()
        self.source.refresh_from_db()
        self.assertEqual(self.source.configuration, {})

    def assert_failed_probe_did_not_write(self):
        self.source.refresh_from_db()
        self.assertEqual(self.source.configuration, {})
        self.assertFalse(JustWatchRequestBudget.objects.exists())

    def test_failed_probe_does_not_write_receipt(self):
        self.run.side_effect = None
        self.run.return_value = None
        with patch.object(command_module, "_run_function", side_effect=CommandError("probe failed")):
            with self.assertRaises(CommandError):
                self.call()
        self.assert_failed_probe_did_not_write()

    def test_empty_payload_fails(self):
        self.run.side_effect = None
        self.run.return_value = SimpleNamespace(
            function_id=PROBE_FUNCTION_ID,
            function_run_id=RUN_ID,
            status="closed",
            result=[],
        )
        with self.assertRaises(CommandError) as error:
            self.call()
        self.assertIn("empty", str(error.exception))
        self.assert_failed_probe_did_not_write()

    def test_payload_without_nl_offer_fails(self):
        self.run.side_effect = None
        record = offer()
        record["country"] = "us"
        self.run.return_value = SimpleNamespace(
            function_id=PROBE_FUNCTION_ID,
            function_run_id=RUN_ID,
            status="closed",
            result=[record],
        )
        with self.assertRaises(CommandError) as error:
            self.call()
        self.assertIn("NL", str(error.exception))
        self.assert_failed_probe_did_not_write()

    def test_malformed_run_id_fails(self):
        self.run.side_effect = None
        self.run.return_value = SimpleNamespace(
            function_id=PROBE_FUNCTION_ID,
            function_run_id="not-a-uuid",
            status="closed",
            result=[offer()],
        )
        with self.assertRaises(CommandError) as error:
            self.call()
        self.assertIn("UUID", str(error.exception))
        self.assert_failed_probe_did_not_write()

    def test_credit_read_id_cannot_be_probe_evidence(self):
        def limits_with_probe_id(url, **kwargs):
            result = self._limits(url, **kwargs)
            payload = result.json()
            payload["request_id"] = RUN_ID
            return response(200, payload)

        self.get.side_effect = limits_with_probe_id
        with self.assertRaises(CommandError) as error:
            self.call()
        self.assertIn("credit-read", str(error.exception))
        self.assert_failed_probe_did_not_write()

    def test_refresh_extends_only_valid_until(self):
        self.call()
        self.source.refresh_from_db()
        before = dict(self.source.configuration[PERMISSION_KEY])
        before["valid_until"] = (timezone.now() + timedelta(minutes=1)).isoformat()
        self.source.configuration[PERMISSION_KEY] = before
        self.source.save(update_fields=["configuration"])
        self.get.reset_mock()
        self.run.reset_mock()
        self.call("--refresh")
        self.get.assert_not_called()
        self.run.assert_not_called()
        self.source.refresh_from_db()
        after = self.source.configuration[PERMISSION_KEY]
        self.assertEqual(
            {key: value for key, value in after.items() if key != "valid_until"},
            {key: value for key, value in before.items() if key != "valid_until"},
        )
        self.assertNotEqual(after["valid_until"], before["valid_until"])

    def test_no_probe_uses_supplied_run_id(self):
        expired = {
            "probe_run_id": "old-run",
            "probe_function_id": PROBE_FUNCTION_ID,
            "probe_function_version": command_module.PROBE_FUNCTION_VERSION,
            "manifest_digest": MANIFEST_SHA256,
            "valid_until": "2020-01-01T00:00:00+00:00",
        }
        self.source.configuration[PERMISSION_KEY] = expired
        self.source.save(update_fields=["configuration"])
        self.call("--no-probe", "--probe-run-id", RUN_ID)
        self.run.assert_not_called()
        self.source.refresh_from_db()
        self.assertEqual(self.source.configuration[PERMISSION_KEY]["probe_run_id"], RUN_ID)
