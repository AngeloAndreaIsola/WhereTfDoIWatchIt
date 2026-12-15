from decimal import Decimal, InvalidOperation
from math import isfinite

FULL = "FULL"
STRICT = "STRICT"
FEASIBILITY = "FEASIBILITY"
BENCHMARK = "BENCHMARK"
PLAYBACK = "PLAYBACK"
PRODUCTION = "PRODUCTION"
MILESTONES = (FULL, STRICT, FEASIBILITY, BENCHMARK, PLAYBACK, PRODUCTION)
STRICT_MODES = (FULL, STRICT, BENCHMARK, PLAYBACK, PRODUCTION)

ORDERED_SCOPE_IDS = ("movie-27205-nl", "movie-438631-nl")
MAXIMUM_INCREMENTAL_PAID_SPEND = Decimal("0.50")

ALWAYS_REQUIRED = frozenset(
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
        "ordered_exactly_inception_then_dune",
        "no_scope_expansion",
        "no_paid_excess",
        "stop_recovery",
        "output_custody",
        "source_permissions",
        "accounting",
        "cost_ceiling",
        "runtime_receipt",
    }
)
PRUNED_FEASIBILITY = frozenset(
    {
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
    }
)
ORIGINAL_TIMESTAMPS = frozenset({"original_timestamps"})
TVOD_RENT_BUY = frozenset({"tvod_rent_buy"})


def normalize_milestone(milestone="FULL", mode=None):
    chosen = mode if mode is not None else milestone
    chosen = FULL if chosen is None else str(chosen).upper()
    if chosen not in MILESTONES:
        raise ValueError(
            f"Unknown milestone {chosen!r}; choose {', '.join(MILESTONES)}"
        )
    return chosen


def required_checks(milestone="FULL", mode=None):
    chosen = normalize_milestone(milestone, mode)
    required = set(ALWAYS_REQUIRED) | set(ORIGINAL_TIMESTAMPS) | set(TVOD_RENT_BUY)
    if chosen in STRICT_MODES:
        required |= PRUNED_FEASIBILITY
    if chosen == PRODUCTION:
        required.add("production_activation")
    return frozenset(required)


def _decimal(value, name):
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{name} must be numeric")
    if isinstance(value, str):
        raise ValueError(f"{name} must be numeric, not a numeric string")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{name} must be numeric") from exc
    if not number.is_finite() or number < 0:
        raise ValueError(f"{name} must be finite and non-negative")
    return number


def paid_spend_checks(terms, milestone="FULL", mode=None):

    chosen = normalize_milestone(milestone, mode)
    if "maximum_incremental_paid_spend" not in terms:
        return ["maximum_incremental_paid_spend is required"]
    raw_spend = terms["maximum_incremental_paid_spend"]
    if chosen != FEASIBILITY and (type(raw_spend) is not int or raw_spend != 0):
        return ["maximum_incremental_paid_spend must be integer 0 in strict modes"]
    try:
        spend = _decimal(raw_spend, "maximum_incremental_paid_spend")
        paid_so_far = _decimal(terms.get("paid_spend_so_far", 0), "paid_spend_so_far")
        projected = _decimal(
            terms.get("projected_paid_spend", 0), "projected_paid_spend"
        )
    except ValueError as exc:
        return [str(exc)]
    blockers = []
    if spend == 0:
        if paid_so_far + projected > 0:
            blockers.append(
                "no paid excess: paid_spend_so_far + projected_paid_spend must be 0"
            )
        return blockers
    if spend != MAXIMUM_INCREMENTAL_PAID_SPEND:
        blockers.append(
            "maximum_incremental_paid_spend must be 0 or 0.50 in FEASIBILITY; 0 only in strict modes"
        )
        return blockers
    if chosen != FEASIBILITY:
        blockers.append(
            "maximum_incremental_paid_spend=0.50 requires FEASIBILITY; FULL/STRICT/PRODUCTION reject it"
        )
        return blockers
    verification = terms.get("verification", terms)
    verification = verification if isinstance(verification, dict) else {}
    required_true = (
        "no_additional_charges",
        "no_auto_recharge",
        "existing_credits_only",
        "remaining_credits_sufficient",
        "no_paid_fallback",
        "no_paid_topup",
        "enforceable_cost_ceiling",
        "runtime_billing_verified",
    )
    for key in required_true:
        if verification.get(key) is not True:
            blockers.append(
                f"BLOCKED_BILLING: independently verified {key}=true required; fail closed"
            )
    try:
        ceiling = _decimal(verification.get("cost_ceiling_usd"), "cost_ceiling_usd")
    except ValueError as exc:
        blockers.append(str(exc))
    else:
        if ceiling != MAXIMUM_INCREMENTAL_PAID_SPEND:
            blockers.append(
                "verification.cost_ceiling_usd must equal maximum_incremental_paid_spend=0.50"
            )
    if paid_so_far + projected > MAXIMUM_INCREMENTAL_PAID_SPEND:
        blockers.append(
            "paid_spend_so_far + projected_paid_spend exceeds maximum_incremental_paid_spend=0.50"
        )
    return blockers


def evaluate_milestone(request, milestone="FULL", mode=None):

    chosen = normalize_milestone(milestone, mode)
    checks = required_checks(chosen)
    missing = sorted(name for name in checks if request.get(name) is not True)
    scope_ids = request.get("ordered_scope_ids")
    if scope_ids != list(ORDERED_SCOPE_IDS) and scope_ids != ORDERED_SCOPE_IDS:
        missing.append("ordered_exactly_inception_then_dune")
        missing = sorted(set(missing))
    if (
        type(request.get("maximum_retries", 0)) is not int
        or request.get("maximum_retries", 0) != 0
    ):
        missing.append("no_retries")
    if request.get("no_additional_calls", True) is not True:
        missing.append("no_scope_expansion")
    if request.get("milestone") and normalize_milestone(request["milestone"]) != chosen:
        missing.append("milestone_mismatch")
    spend = paid_spend_checks(request, chosen)
    return {
        "milestone": chosen,
        "blocked": bool(missing or spend),
        "missing_or_failed": missing,
        "spend_blockers": spend,
        "pruned": sorted(PRUNED_FEASIBILITY - checks) if chosen == FEASIBILITY else [],
        "pruned_status": "DEFERRED_OR_NOT_APPLICABLE_FEASIBILITY_NOT_PASSED",
    }
