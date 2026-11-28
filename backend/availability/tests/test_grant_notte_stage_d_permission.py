"""Management command tests: observed Notte receipt, no live network."""

import json
import os
from datetime import timedelta
from io import StringIO
from unittest.mock import Mock, patch

from django.core.management import CommandError, call_command
from django.test import TransactionTestCase
from django.utils import timezone

from availability.management.commands import grant_notte_stage_d_permission as command_module
from availability.models import JustWatchRequestBudget, Source
from availability.services.issue97_stage_d_policy import MANIFEST_SHA256
from availability.services.source_permissions import PERMISSION_KEY


def response(status, payload, headers=None):
    return Mock(
        status_code=status,
        headers=headers or {},
        json=Mock(return_value=payload),
        text=json.dumps(payload),
    )


class GrantNotteStageDPermissionTests(TransactionTestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {"NOTTE_API_KEY": "notte-test-key-abcd"}, clear=False)
        )
        self.source, _ = Source.objects.get_or_create(
            slug="notte", defaults={"name": "Notte", "type": "api", "enabled": True}
        )
        self.get = self.enterContext(patch("requests.Session.get"))
        self.post = self.enterContext(patch("requests.Session.post"))
        self.probe_id = "probe-9f8e7d"
        self.get.side_effect = self._get
        self.post.return_value = response(
            200, {"markdown": "observed", "request_id": self.probe_id}
        )

    def _get(self, url, **kwargs):
        if url == command_module.CREDIT_USAGE_URL:
            return response(
                200,
                {
                    "data": [],
                    "total_credits": None,
                    "credit_attribution": "unavailable",
                    "request_id": "credit-" + str(self.get.call_count),
                },
            )
        if "/data/analytics/requests/" in url:
            request_id = url.rsplit("/", 1)[-1]
            return response(200, {"data": [{"request_id": request_id}]})
        raise AssertionError("unexpected GET " + url)

    def call(self, *args):
        output = StringIO()
        call_command("grant_notte_stage_d_permission", *args, stdout=output)
        return output.getvalue()

    def test_writes_observed_receipt_and_zero_attempt_budget(self):
        self.call()
        self.source.refresh_from_db()
        receipt = self.source.configuration[PERMISSION_KEY]
        self.assertEqual(receipt["status"], "authorized")
        self.assertEqual(receipt["attestation"], "observed")
        self.assertEqual(receipt["intermediary"], "notte")
        self.assertEqual(receipt["endpoint"], command_module.DESTINATION_URL)
        self.assertEqual(receipt["transport_endpoint"], command_module.TRANSPORT_URL)
        self.assertEqual(receipt["probe_request_id"], self.probe_id)
        self.assertEqual(receipt["probe_tmdb_id"], "603")
        self.assertEqual(receipt["manifest_digest"], MANIFEST_SHA256)
        self.assertEqual(receipt["countries"], ["NL"])
        self.assertEqual(receipt["operations"], ["search"])
        self.assertEqual(receipt["maximum_requests"], 2)
        self.assertEqual(receipt["minimum_interval_seconds"], 1.0)
        self.assertTrue(receipt["valid_from"].endswith("+00:00"))
        self.assertTrue(receipt["valid_until"].endswith("+00:00"))
        self.assertEqual(
            receipt["evidence_reference"],
            "stage-d:notte:nl:getsearchtitles:" + MANIFEST_SHA256[:16],
        )
        budget = JustWatchRequestBudget.objects.get(
            evidence_reference=receipt["evidence_reference"]
        )
        self.assertEqual(budget.attempts, 0)
        self.post.assert_called_once()

    def test_idempotent_current_does_not_call_network(self):
        self.call()
        self.get.reset_mock()
        self.post.reset_mock()
        output = self.call()
        self.assertIn("current", output)
        self.get.assert_not_called()
        self.post.assert_not_called()

    def test_dry_run_writes_nothing(self):
        with patch.object(command_module, "_write_evidence") as write_evidence:
            self.call("--dry-run")
        write_evidence.assert_not_called()
        self.source.refresh_from_db()
        self.assertEqual(self.source.configuration, {})
        self.assertFalse(JustWatchRequestBudget.objects.exists())

    def test_credit_usage_401_aborts_before_writing(self):
        self.get.side_effect = None
        self.get.return_value = response(403, {"detail": "forbidden"})
        with self.assertRaises(CommandError) as error:
            self.call()
        self.assertIn("403", str(error.exception))
        self.post.assert_not_called()
        self.source.refresh_from_db()
        self.assertEqual(self.source.configuration, {})
        self.assertFalse(JustWatchRequestBudget.objects.exists())

    def test_refresh_extends_only_valid_until(self):
        self.call()
        self.source.refresh_from_db()
        before = dict(self.source.configuration[PERMISSION_KEY])
        before["valid_until"] = (timezone.now() + timedelta(minutes=1)).isoformat()
        self.source.configuration[PERMISSION_KEY] = before
        self.source.save(update_fields=["configuration"])
        self.get.reset_mock()
        self.post.reset_mock()
        self.call("--refresh")
        self.get.assert_not_called()
        self.post.assert_not_called()
        self.source.refresh_from_db()
        after = self.source.configuration[PERMISSION_KEY]
        self.assertEqual(
            {key: value for key, value in after.items() if key != "valid_until"},
            {key: value for key, value in before.items() if key != "valid_until"},
        )
        self.assertNotEqual(after["valid_until"], before["valid_until"])

    def test_no_probe_reuses_supplied_request_id(self):
        expired = {
            "intermediary": "notte",
            "manifest_digest": MANIFEST_SHA256,
            "probe_request_id": "old-probe",
            "valid_until": "2020-01-01T00:00:00+00:00",
        }
        self.source.configuration[PERMISSION_KEY] = expired
        self.source.save(update_fields=["configuration"])
        self.call("--no-probe", "--probe-request-id", "supplied-probe")
        self.post.assert_not_called()
        self.source.refresh_from_db()
        receipt = self.source.configuration[PERMISSION_KEY]
        self.assertEqual(receipt["probe_request_id"], "supplied-probe")
