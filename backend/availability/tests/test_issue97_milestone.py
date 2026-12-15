import unittest
from decimal import Decimal

from availability.services.issue97_milestone import (
    FEASIBILITY,
    FULL,
    ORDERED_SCOPE_IDS,
    PRODUCTION,
    STRICT,
    STRICT_MODES,
    evaluate_milestone,
    paid_spend_checks,
    required_checks,
)

BASE = {
    "authorization": True,
    "disposable_target": True,
    "source_access": True,
    "pinned_transport": True,
    "safe_origin": True,
    "revision": True,
    "migration_0022": True,
    "no_production": True,
    "no_retained_writes": True,
    "no_retries": True,
    "ordered_scope_ids": list(ORDERED_SCOPE_IDS),
    "ordered_exactly_inception_then_dune": True,
    "no_scope_expansion": True,
    "no_paid_excess": True,
    "stop_recovery": True,
    "output_custody": True,
    "source_permissions": True,
    "accounting": True,
    "cost_ceiling": True,
    "runtime_receipt": True,
    "original_timestamps": True,
    "tvod_rent_buy": True,
    "maximum_incremental_paid_spend": 0,
    "maximum_retries": 0,
}
PRUNED = (
    "netflix_verification",
    "rakuten_verification",
    "other_titles",
    "batch_b",
    "authenticated_playback",
    "subscription_entitlement",
    "production_activation",
    "full_15_accuracy",
    "artificial_contemporaneity",
    "enterprise_separation",
    "redundant_per_item_owner_signatures",
)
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


class MilestoneTests(unittest.TestCase):
    def test_strict_defaults_and_aliases_require_pruned(self):
        for mode in (None, FULL, STRICT, PRODUCTION):
            kwargs = {} if mode is None else {"milestone": mode}
            req = required_checks(**kwargs)
            self.assertTrue(set(PRUNED).issubset(req))
            result = evaluate_milestone(dict(BASE), **kwargs)
            self.assertTrue(set(PRUNED).issubset(result["missing_or_failed"]))
            self.assertTrue(result["blocked"])

    def test_production_and_full_reject_pruned_as_true_but_spend_not_050(self):
        for mode in (FULL, STRICT, PRODUCTION):
            request = dict(
                BASE,
                **{name: True for name in PRUNED},
                maximum_incremental_paid_spend=0.50,
                verification={name: True for name in BILLING}
            )
            result = evaluate_milestone(request, milestone=mode)
            self.assertTrue(
                any(
                    "maximum_incremental_paid_spend" in blocker
                    for blocker in result["spend_blockers"]
                )
            )
            self.assertTrue(result["spend_blockers"])

    def test_feasibility_does_not_require_pruned_but_retains_safeguards(self):
        req = required_checks(FEASIBILITY)
        self.assertFalse(set(PRUNED).intersection(req))
        self.assertTrue(set(PRUNED).issubset(required_checks(FULL)))
        self.assertTrue(
            set(BASE)
            .intersection(req)
            .issuperset(
                {
                    "authorization",
                    "disposable_target",
                    "source_access",
                    "pinned_transport",
                    "safe_origin",
                    "revision",
                    "migration_0022",
                    "no_production",
                    "no_retained_writes",
                    "no_retries",
                    "no_paid_excess",
                    "stop_recovery",
                    "output_custody",
                    "source_permissions",
                    "accounting",
                    "cost_ceiling",
                    "runtime_receipt",
                    "ordered_exactly_inception_then_dune",
                    "no_scope_expansion",
                    "original_timestamps",
                    "tvod_rent_buy",
                }
            )
        )
        result = evaluate_milestone(dict(BASE), milestone=FEASIBILITY)
        self.assertFalse(result["blocked"], result)
        self.assertEqual(set(result["pruned"]), set(PRUNED))
        self.assertEqual(
            result["pruned_status"], "DEFERRED_OR_NOT_APPLICABLE_FEASIBILITY_NOT_PASSED"
        )

    def test_feasibility_still_requires_safeguards(self):
        for key in sorted(
            required_checks(FEASIBILITY) - {"ordered_exactly_inception_then_dune"}
        ):
            request = dict(BASE, **{key: False})
            result = evaluate_milestone(request, milestone=FEASIBILITY)
            self.assertTrue(result["blocked"], key)
            self.assertIn(key, result["missing_or_failed"], key)
        result = evaluate_milestone(
            dict(BASE, ordered_scope_ids=["movie-438631-nl", "movie-27205-nl"]),
            FEASIBILITY,
        )
        self.assertTrue(result["blocked"])
        result = evaluate_milestone(
            dict(BASE, ordered_scope_ids=["movie-27205-nl", "movie-438631-nl", "x"]),
            FEASIBILITY,
        )
        self.assertTrue(result["blocked"])

    def test_spend_zero_vs_050_fail_closed(self):
        self.assertFalse(
            paid_spend_checks(dict(BASE, maximum_incremental_paid_spend=0), FEASIBILITY)
        )
        self.assertTrue(
            paid_spend_checks(
                dict(BASE, maximum_incremental_paid_spend=0.50), FEASIBILITY
            )
        )
        verified = dict(
            BASE,
            maximum_incremental_paid_spend=0.50,
            paid_spend_so_far=0.25,
            projected_paid_spend=0.25,
            verification={name: True for name in BILLING} | {"cost_ceiling_usd": 0.50},
        )
        self.assertFalse(
            paid_spend_checks(verified, FEASIBILITY),
            paid_spend_checks(verified, FEASIBILITY),
        )
        for key in BILLING:
            blocked = dict(
                verified, verification={name: True for name in BILLING if name != key}
            )
            self.assertTrue(
                any(key in b for b in paid_spend_checks(blocked, FEASIBILITY)), key
            )
        for value in (-0.01, 0.49, 0.51, 1, True, False, None, "nan", "inf", "0.50x"):
            self.assertTrue(
                paid_spend_checks(
                    dict(verified, maximum_incremental_paid_spend=value), FEASIBILITY
                ),
                value,
            )
        self.assertTrue(
            paid_spend_checks(dict(verified, paid_spend_so_far=0.51), FEASIBILITY)
        )
        self.assertTrue(
            paid_spend_checks(dict(verified, projected_paid_spend=0.51), FEASIBILITY)
        )
        self.assertTrue(
            paid_spend_checks(
                dict(verified, paid_spend_so_far=0.5, projected_paid_spend=0.1),
                FEASIBILITY,
            )
        )
        self.assertTrue(
            paid_spend_checks(
                dict(
                    verified,
                    paid_spend_so_far=0.1,
                    projected_paid_spend=0.1,
                    maximum_incremental_paid_spend=0.50,
                    verification={name: True for name in BILLING},
                ),
                FULL,
            )
        )
        self.assertTrue(
            paid_spend_checks(dict(BASE, paid_spend_so_far=0.01), FEASIBILITY)
        )
        self.assertTrue(
            paid_spend_checks(dict(BASE, maximum_incremental_paid_spend=0.0), FULL)
        )
        self.assertTrue(
            paid_spend_checks(
                dict(BASE, maximum_incremental_paid_spend=0.0), PRODUCTION
            )
        )
        self.assertTrue(
            paid_spend_checks(dict(BASE, maximum_incremental_paid_spend=False), FULL)
        )

    def test_no_retries_and_ordered_mode_alias_and_tvod(self):
        self.assertTrue(
            evaluate_milestone(dict(BASE, maximum_retries=1), FEASIBILITY)["blocked"]
        )
        self.assertFalse(evaluate_milestone(dict(BASE), mode=FEASIBILITY)["blocked"])
        self.assertTrue(
            evaluate_milestone(dict(BASE, tvod_rent_buy=False), FEASIBILITY)["blocked"]
        )
        self.assertTrue(
            evaluate_milestone(dict(BASE, original_timestamps=False), FEASIBILITY)[
                "blocked"
            ]
        )


class CorrectionTests(unittest.TestCase):
    def verified(self, **changes):
        request = dict(
            BASE,
            maximum_incremental_paid_spend=Decimal("0.50"),
            paid_spend_so_far=0,
            projected_paid_spend=0,
            verification={name: True for name in BILLING} | {"cost_ceiling_usd": 0.50},
        )
        request.update(changes)
        return request

    def test_spend_rejects_numeric_strings_malformed_and_nonfinite_values(self):
        fields = (
            "maximum_incremental_paid_spend",
            "paid_spend_so_far",
            "projected_paid_spend",
        )
        bad = (
            "0.50",
            "0.5",
            "0.50x",
            "nan",
            "inf",
            "-inf",
            "1",
            "",
            True,
            False,
            None,
            1,
            1.0,
            Decimal(1),
            -1,
            -0.5,
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
            float("nan"),
            float("inf"),
            float("-inf"),
            object(),
        )
        for field in fields:
            for value in bad:
                self.assertTrue(
                    paid_spend_checks(self.verified(**{field: value}), FEASIBILITY),
                    (field, value),
                )
            if field == "maximum_incremental_paid_spend":
                request = self.verified()
                request.pop(field)
                self.assertTrue(paid_spend_checks(request, FEASIBILITY), field)
            else:
                request = self.verified(**{field: "malformed"})
                self.assertTrue(paid_spend_checks(request, FEASIBILITY), field)
        for field in fields:
            self.assertTrue(
                paid_spend_checks(self.verified(**{field: -1}), FEASIBILITY), field
            )

    def test_spend_accepts_integer_zero_and_finite_numeric_values_where_policy_allows(
        self,
    ):
        for zero in (0, Decimal(0), 0.0):
            self.assertFalse(
                paid_spend_checks(
                    dict(BASE, maximum_incremental_paid_spend=zero), FEASIBILITY
                ),
                zero,
            )
        for value in (Decimal("0.50"), 0.5):
            self.assertFalse(
                paid_spend_checks(
                    self.verified(maximum_incremental_paid_spend=value), FEASIBILITY
                ),
                value,
            )
        verified = self.verified(
            maximum_incremental_paid_spend=Decimal("0.50"),
            paid_spend_so_far=Decimal("0.25"),
            projected_paid_spend=Decimal("0.25"),
        )
        self.assertFalse(paid_spend_checks(verified, FEASIBILITY))
        for field in ("paid_spend_so_far", "projected_paid_spend"):
            request = self.verified(maximum_incremental_paid_spend=Decimal("0.50"))
            request.pop(field)
            self.assertFalse(paid_spend_checks(request, FEASIBILITY), field)

    def test_maximum_retries_requires_actual_integer_zero(self):
        for value in (
            False,
            0.0,
            True,
            1,
            Decimal("NaN"),
            float("nan"),
            -1,
            1,
            "0",
            None,
            0.5,
        ):
            self.assertIn(
                "no_retries",
                evaluate_milestone(dict(BASE, maximum_retries=value), FEASIBILITY)[
                    "missing_or_failed"
                ],
                value,
            )
        self.assertNotIn(
            "no_retries",
            evaluate_milestone(dict(BASE, maximum_retries=0), FEASIBILITY)[
                "missing_or_failed"
            ],
        )
        self.assertNotIn(
            "no_retries",
            evaluate_milestone(dict(BASE), FEASIBILITY)["missing_or_failed"],
        )

    def test_scope_pruning_timestamp_and_rent_buy_matrix(self):
        pruned = set(PRUNED)
        for mode in (FULL, STRICT, PRODUCTION):
            checks = required_checks(mode)
            self.assertTrue(pruned.issubset(checks), mode)
            self.assertIn("original_timestamps", checks, mode)
            self.assertIn("tvod_rent_buy", checks, mode)
        self.assertTrue(set(STRICT_MODES).issuperset({FULL, STRICT, PRODUCTION}))
        self.assertNotIn(FEASIBILITY, STRICT_MODES)
        checks = required_checks(FEASIBILITY)
        self.assertFalse(pruned.intersection(checks))
        self.assertIn("original_timestamps", checks)
        self.assertIn("tvod_rent_buy", checks)
        self.assertTrue(pruned.issubset(required_checks(FULL) - checks))
        self.assertFalse(pruned.intersection(required_checks(FEASIBILITY)))
        self.assertIn("original_timestamps", required_checks(FEASIBILITY))
        self.assertIn("tvod_rent_buy", required_checks(FEASIBILITY))

        scope = list(ORDERED_SCOPE_IDS)
        self.assertFalse(
            evaluate_milestone(dict(BASE, ordered_scope_ids=scope), FEASIBILITY)[
                "missing_or_failed"
            ].count("ordered_exactly_inception_then_dune")
        )
        for value in (
            list(reversed(scope)),
            scope + ["x"],
            scope + scope[:1],
            ["x"] + scope,
            scope[:1],
            [],
            None,
            scope[0],
            scope + [None],
            list(reversed(scope + ["x"])),
        ):
            result = evaluate_milestone(
                dict(BASE, ordered_scope_ids=value), FEASIBILITY
            )
            self.assertIn(
                "ordered_exactly_inception_then_dune",
                result["missing_or_failed"],
                value,
            )

        for key, value in (
            ("original_timestamps", False),
            ("original_timestamps", None),
            ("tvod_rent_buy", False),
            ("tvod_rent_buy", None),
        ):
            result = evaluate_milestone(dict(BASE, **{key: value}), FEASIBILITY)
            self.assertIn(key, result["missing_or_failed"], (key, value))
        for extra in (
            "source_timestamps",
            "source_timestamp",
            "preparation_timestamps",
            "preparation_timestamp",
            "observed_at",
            "completed_at",
        ):
            request = dict(BASE, original_timestamps=False, **{extra: True})
            result = evaluate_milestone(request, FEASIBILITY)
            self.assertIn("original_timestamps", result["missing_or_failed"], extra)
        request = dict(
            BASE,
            tvod_rent_buy=False,
            rent=True,
            buy=True,
            rent_buy=True,
            TVOD=True,
            TVOD_RENT_BUY=True,
        )
        self.assertIn(
            "tvod_rent_buy",
            evaluate_milestone(request, FEASIBILITY)["missing_or_failed"],
        )


if __name__ == "__main__":
    unittest.main()
