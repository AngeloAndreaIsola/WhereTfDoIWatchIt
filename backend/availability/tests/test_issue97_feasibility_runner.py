import unittest
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from availability.services.issue97_milestone import FEASIBILITY, paid_spend_checks
from availability.services.issue97_notte_admission import (
    FEASIBILITY_PROPOSAL_SHA256,
    batch_policy,
    proposal_sha256,
)
from availability.services.issue97_notte_cohort import proposal
from availability.services.issue97_notte_runner import paid_spend_reconciliation

BILLING = (
    "no_additional_charges",
    "no_auto_recharge",
    "existing_credits_only",
    "remaining_credits_sufficient",
    "no_paid_fallback",
    "no_paid_topup",
    "enforceable_cost_ceiling",
    "runtime_billing_verified",
)


class FeasibilityRunnerTests(unittest.TestCase):
    def test_feasibility_proposal_and_paid_checks(self):
        policy = proposal(FEASIBILITY)
        self.assertEqual(policy["maximum_incremental_paid_spend"], 0.50)
        self.assertIs(type(policy["maximum_incremental_paid_spend"]), float)
        self.assertEqual(proposal_sha256(FEASIBILITY), FEASIBILITY_PROPOSAL_SHA256)
        self.assertEqual(
            [x["scope_id"] for x in batch_policy(FEASIBILITY)[0]],
            ["movie-27205-nl", "movie-438631-nl"],
        )
        verified = {name: True for name in BILLING} | {
            "cost_ceiling_usd": Decimal("0.50")
        }
        self.assertFalse(
            paid_spend_checks(
                {
                    "maximum_incremental_paid_spend": Decimal("0.50"),
                    "verification": verified,
                },
                FEASIBILITY,
            )
        )
        self.assertTrue(
            paid_spend_checks(
                {"maximum_incremental_paid_spend": "0.50", "verification": verified},
                FEASIBILITY,
            )
        )

    def test_paid_spend_reconciliation_and_rejects_mismatch(self):
        now = timezone.now()
        evidence = {
            "milestone": FEASIBILITY,
            "paid_spend_verified": True,
            "no_additional_charges_verified": True,
            "no_auto_recharge_verified": True,
            "paid_spend_usd_before": Decimal("1"),
            "paid_spend_usd_after": Decimal("1.25"),
            "incremental_paid_spend_usd": Decimal("0.25"),
            "projected_paid_spend_usd": Decimal("0.25"),
            "paid_spend_usd_delta": Decimal("0.25"),
            "cost_ceiling_usd": Decimal("0.50"),
            "billing_evidence_reference": "billing",
            "billing_observed_at": (now - timedelta(minutes=1)).isoformat(),
            "billing_expiry": (now + timedelta(minutes=5)).isoformat(),
            "evidence_reference": "evidence",
        }
        paid_spend_reconciliation(evidence, 1, None, now)
        with self.assertRaises(ValueError):
            paid_spend_reconciliation(
                evidence | {"paid_spend_usd_delta": Decimal("0.26")}, 1, None, now
            )
