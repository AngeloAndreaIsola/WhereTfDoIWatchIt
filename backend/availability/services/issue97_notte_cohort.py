"""Frozen #97 Notte proposal and database readiness checks, with no egress."""

from copy import deepcopy
from pathlib import Path

from django.db import connection
from django.db.models import Sum
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from availability.models import (
    AvailabilityExperimentAttempt,
    AvailabilityNotteBrokerCall,
    AvailabilityNotteCohortReconciliation,
    AvailabilityNotteCohortRun,
    AvailabilityStageDRun,
    JustWatchRequestBudget,
    Source,
)
from availability.services.experiment_runner import (
    ExperimentBlocked,
    database_identity,
    manifest_digest,
    search_payload_for_scope,
)
from availability.services.issue97_collection import load_cohort
from availability.services.issue97_stage_d_identity_provisioning import docs_root
from availability.services.issue97_stage_d_policy import sha256
from availability.services.issue97_stage_d_runner import (
    _identity_blockers,
    _lock_states,
    _queue_blockers,
)
from availability.services.source_permissions import (
    DIAGNOSTIC_REFERENCE,
    INTERMEDIARIES,
    NOTTE_FUNCTION_ID,
    NOTTE_FUNCTION_VERSION,
    NOTTE_FUNCTIONS_CALLS,
    NOTTE_FUNCTIONS_ORIGIN,
    NOTTE_SDK_VERSION,
    PERMISSION_KEY,
    reviewed_notte_cohort_permission,
    reviewed_permission,
)
from availability.sources.justwatch_client import SEARCH_TITLES_QUERY, SEASONS_QUERY

INPUTS = {
    "cohort": (
        Path("docs/audits/stage2b/nl_pilot_cohort_20261122_v2.csv"),
        "abcbb06161a5afc5896b507d4f1b1bf1c4fb9831d72973ed2be47487eb17d40b",
    ),
    "identities": (
        Path("docs/audits/stage2b/identity_manifest_20261122.csv"),
        "ae78a757272aecbb9824d9ef3cea4d8f125bd5e150cc6abafcc96e50e2737925",
    ),
    "comparisons": (
        Path("docs/audits/issue97/stage-e-candidate-matrix.csv"),
        "ac1d37ecf5713e76ef7a146b2f9847e2312050890e769d2fa570ab3e46a4891d",
    ),
}
# Run the independent comparison titles together, in Stage E capture order.
COMPARISON_BATCHES = (
    ("movie-27205-nl", "movie-438631-nl"),
    (
        "series-1396-nl",
        "series-70523-nl",
        "series-66732-nl",
        "movie-619264-nl",
        "movie-840430-nl",
    ),
)


def proposal(milestone="FULL", mode=None, root=None):
    from availability.services.issue97_milestone import (
        FEASIBILITY,
        FULL,
        normalize_milestone,
    )

    if isinstance(milestone, Path) and root is None and mode is None:
        root = milestone
        milestone = FULL
    chosen = normalize_milestone(milestone, mode)
    root = root if root is not None else docs_root()
    hashes = {}
    for key, (relative_path, expected) in INPUTS.items():
        if sha256((root / relative_path).read_bytes()) != expected:
            raise ExperimentBlocked(
                f"Frozen {key} digest differs from the #97 proposal"
            )
        hashes[key] = expected
    scopes = load_cohort(root / INPUTS["cohort"][0], root / INPUTS["identities"][0])
    scoped = {scope["scope_id"]: scope for scope in scopes}
    paired = {scope_id for batch in COMPARISON_BATCHES for scope_id in batch}
    batches = (
        *COMPARISON_BATCHES,
        tuple(scope_id for scope_id in scoped if scope_id not in paired),
    )
    policy = {
        "policy": "issue97-notte-nl-cohort-v1",
        "inputs_sha256": hashes,
        "source": "justwatch",
        "transport": "notte",
        "endpoint": INTERMEDIARIES["notte"]["destination"],
        "configured_receipt_transport_endpoint": INTERMEDIARIES["notte"][
            "transport_endpoint"
        ],
        "sdk_version": NOTTE_SDK_VERSION,
        "broker_origin_to_review": NOTTE_FUNCTIONS_ORIGIN,
        "broker_requests_per_slot_to_review": [
            {"method": method, "path": path} for method, path in NOTTE_FUNCTIONS_CALLS
        ],
        "function_id": NOTTE_FUNCTION_ID,
        "function_version": NOTTE_FUNCTION_VERSION,
        "method": "POST",
        "market": "NL",
        "search_document_sha256": sha256(SEARCH_TITLES_QUERY.encode()),
        "season_document_sha256": sha256(SEASONS_QUERY.encode()),
        "maximum_title_attempts": 15,
        "maximum_separately_reviewed_season_attempts": 5,
        "maximum_combined_attempts": 20,
        "maximum_in_flight": 1,
        "maximum_burst": 1,
        "minimum_seconds_between_sends": 5,
        "maximum_retries": 0,
        "maximum_additional_pages": 0,
        "maximum_incremental_paid_spend": 0,
        "batches": [
            [
                {
                    **scoped[scope_id],
                    "request_sha256": manifest_digest(
                        search_payload_for_scope(scoped[scope_id])
                    ),
                }
                for scope_id in batch
            ]
            for batch in batches
        ],
        "season_candidate_scope_ids": [
            scope["scope_id"] for scope in scopes if scope["pending_season_operation"]
        ],
        "authorized_attempts": 0,
    }
    if chosen == FEASIBILITY:
        policy = deepcopy(policy)
        policy["maximum_incremental_paid_spend"] = 0.50
    return policy


def inspect_target(policy, milestone="FULL", mode=None):
    """Report installed schema, locks, identities and accounting using SELECTs only."""
    from availability.services.issue97_notte_admission import (
        batch_policy,
        proposal_sha256,
    )

    if connection.vendor != "postgresql":
        raise ExperimentBlocked("Cohort target must be PostgreSQL")
    executor = MigrationExecutor(connection)
    pending = [
        f"{m.app_label}.{m.name}"
        for m, _ in executor.migration_plan(executor.loader.graph.leaf_nodes())
    ]
    source = Source.objects.filter(slug="justwatch").first()
    config = (
        source.configuration
        if source and isinstance(source.configuration, dict)
        else {}
    )
    receipt_key = f"{PERMISSION_KEY}:notte"
    report = {
        "database_identity": database_identity(),
        "pending_migrations": pending,
        "canonical_source_enabled": bool(source and source.enabled),
        "canonical_notte_receipt_configured": receipt_key in config,
        "legacy_notte_source_present": Source.objects.filter(slug="notte").exists(),
        "identity_blockers": _identity_blockers(
            [scope for batch in policy["batches"] for scope in batch]
        ),
        "locks": _lock_states(),
        "queue_blockers": _queue_blockers() if not pending else None,
        "runtime_notte_receipt": None,
        "cohort_functions_receipt": None,
        "accounting": None,
        "status": "blocked_pending_reviewed_cohort_execution",
    }
    if pending:
        return report
    now = timezone.now()
    budgets = JustWatchRequestBudget.objects.all()
    broker_calls = AvailabilityNotteBrokerCall.objects.all()
    report["accounting"] = {
        "budget_rows": budgets.count(),
        "reviewed_attempts": budgets.exclude(
            evidence_reference=DIAGNOSTIC_REFERENCE
        ).aggregate(total=Sum("attempts"))["total"]
        or 0,
        "diagnostic_attempts": budgets.filter(
            evidence_reference=DIAGNOSTIC_REFERENCE
        ).aggregate(total=Sum("attempts"))["total"]
        or 0,
        "in_progress": budgets.filter(in_progress=True).count(),
        "denied": budgets.filter(denied=True).count(),
        "cooldowns": budgets.filter(blocked_until__gt=now).count(),
        "stage_d_owns_target": AvailabilityStageDRun.objects.exists(),
        "justwatch_experiment_attempts": AvailabilityExperimentAttempt.objects.filter(
            source_slug="justwatch"
        ).count(),
        "cohort_owns_target": AvailabilityNotteCohortRun.objects.exists(),
        "cohort_broker_reservations": broker_calls.count(),
        "cohort_broker_unknown_outcomes": broker_calls.filter(
            http_status__isnull=True
        ).count(),
        "cohort_upstream_awaiting_reconciliation": (
            broker_calls.filter(ordinal=len(NOTTE_FUNCTIONS_CALLS)).count()
            - AvailabilityNotteCohortReconciliation.objects.count()
        ),
        "cohort_upstream_reconciled": AvailabilityNotteCohortReconciliation.objects.count(),
    }
    # The current application validates a route receipt against its existing
    # manifest pin. A valid receipt here still does not authorize this proposal.
    receipt = (
        reviewed_permission(
            source,
            "NL",
            ["search"],
            now=now,
            intermediary="notte",
            allow_diagnostics=False,
        )
        if source and source.enabled
        else None
    )
    if receipt is not None:
        report["runtime_notte_receipt"] = {
            key: receipt.get(key)
            for key in (
                "valid_from",
                "valid_until",
                "maximum_requests",
                "minimum_interval_seconds",
                "manifest_digest",
            )
        }
        report["runtime_notte_receipt"]["sha256"] = manifest_digest(receipt)
    _, route = batch_policy(milestone, mode)
    cohort_receipt = reviewed_notte_cohort_permission(
        source, proposal_sha256(milestone, mode), route, now=now
    )
    if cohort_receipt:
        report["cohort_functions_receipt"] = {
            "sha256": manifest_digest(cohort_receipt),
            "valid_from": cohort_receipt["valid_from"],
            "valid_until": cohort_receipt["valid_until"],
            "maximum_requests": cohort_receipt["maximum_requests"],
        }
    return report
