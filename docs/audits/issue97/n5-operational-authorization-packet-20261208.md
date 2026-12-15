# N5 — Operational Authorization Packet

**Status: PROPOSED ONLY — UNSIGNED — NO AUTHORIZATION GRANTED**

**Artifact:** `docs/audits/issue97/n5-operational-authorization-packet-20261208.md`

**Prepared:** 2026-12-08 (artifact date; N4 was prepared 2026-12-07T23:14:00Z)

**Reviewed revision:** `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1`

**Scope:** exactly two JustWatch/Notte searches, in this order, no expansion:

1. Inception — movie — TMDb 27205 — NL
2. Dune — movie — TMDb 438631 — NL

**Packet verdict:** `BLOCKED_PENDING_EXTERNAL_EVIDENCE`

This is an unsigned operational-readiness packet only. It does not sign, issue, activate, renew, or grant operational authorization. No live Notte, JustWatch, provider execution, retained/production write, paid spend, activation, deployment, merge, issue/PR closure, credential disclosure, or runtime authorization bypass was performed by N5/N4/N1/N6. No evidence was captured during N5 preparation. N2’s historical probes and evidence are prior, separate, ineligible for Inception/Dune, and not current matching evidence. The packet records blockers and requests separate owner decisions; it is not itself a grant.

**Final status fields (proposed; these are the packet's current posture):**

```text
authorization_status=UNSIGNED
execution_authorized=false
live_activation_authorized=false
paid_spend_authorized=false
maximum_incremental_paid_spend=0
initial_batch_size=2
scope_expansion=false
retained_database_untouched=true
production_database_untouched=true
no_live_execution=true
eligible_comparisons=0/15
title_coverage=0/15
accuracy=UNDEFINED
issue_103_mappings=UNKNOWN
packet_verdict=BLOCKED_PENDING_EXTERNAL_EVIDENCE
offline_packet_completeness=COMPLETE_FOR_PROPOSAL
readiness_verdict=NOT_READY_FOR_OWNER_OPERATIONAL_APPROVAL
owner_approval_status=NOT_GRANTED
```

`READY_FOR_OWNER_OPERATIONAL_APPROVAL` is **not** claimed. N5's readiness verdict is not authorization. N4's `overall.execution_ready` is `false`; N4 released gates `[]`; N4 remains `PROPOSED_ONLY_NOT_AUTHORIZED` with zero evidence and zero live requests.

---

## 0. How to read this packet

1. **Scope.** Only Inception and Dune, exactly two application searches, exactly two slot executions if all approvals were later granted. No extra titles, seasons, pagination, retries, redirects, fallback transports, paid variants, or Batch B work. N4's remaining schedule (5 proposed Batch B titles and 8 out-of-panel review-only titles) is explicitly excluded. N6 corrections F1/F3–F9 applied; re-review returned BLOCKED_PENDING_EXTERNAL_EVIDENCE; F2 digest checks verified.
2. **Evidence levels.** This packet distinguishes: (a) facts read from the repository and named reports; (b) task/N0 records that are not independently available in the worktree; (c) N4 proposed material that authorizes nothing; and (d) `UNKNOWN` / `BLOCKED` / `BLOCKED_PENDING_EXTERNAL_EVIDENCE`. No number is inferred from an unrelated counter. No digest, timestamp, remote state, credential, signature, or test result is fabricated.
3. **No execution or capture.** This packet contains preflight and execution *syntax only*. Preflight is proposed and not executed. Execution is proposed, unsigned, and not executed. No command in this packet grants authority.
4. **Retained/production vs disposable.** Retained/production databases are untouched and are not identified as a target. A proposed disposable target is described only by the identity-check procedure; no independently confirmed disposable database identity exists in the accessible evidence. Where that is the case, the packet says `BLOCKED`.
5. **N0 evidence gap.** The task record says N0 verified migration `0022` only on fresh disposable database `n0_reconcile_1796641398`, which may no longer exist. No N0 artifact confirming that database or migration was found in any accessible worktree. The N0 report is a **source gap**. The packet does not substitute N1/N2/N3/N4 evidence for it and does not recreate the database.
6. **N4 is a proposal, not a grant.** N4's `attempts_allowed_in_this_manifest` is `0`, `evidence_collected` is `false`, `live_requests_executed` is `0`, `production_writes` is `0`, and `database_writes` is `0`. N4's `T0` is `not_bound`; its 2026-12-02 windows are `expired_unexecuted` and must not roll forward. N4's proposed slots do not grant capture or execution authority.
7. **N3 is a procedure, not a release.** All N1–N11, P1–P11, and R1–R11 provider gates are `BLOCKED_PENDING_OWNER_SIGN_OFF` (33 gates, 0 released).
8. **N1/N2 are historical/local reports, not remote authorization.** N1 found no Notte credential or usable account state. N2's billing evidence is historical and uses different functions/titles. Neither proves current quota, remote function behavior, or zero paid cost.
9. **No credentials.** Credential *reference names* may be referenced; no secret value appears. If a command would print, export, commit, or log a secret, it is not included.
10. **Owners and reviewers.** Named owner/operator/independent reviewer/custodian/deletion supervisor are not available; N4 X5 is `PENDING_IDENTIFICATION`. The packet cannot name them without inventing people.

---

## 1. Reviewed revision and database identity

### 1.1 Exact reviewed revision

- Full SHA: `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1`
- Short form: `378b8008`
- Subject: `Merge pull request #249 from AngeloAndreaIsola/audit/97-103-acceptance-20261205`
- N0, N1, N2, N3, and N4 are based on this same baseline. N4 records the same `baseline_revision`.
- N5 is prepared from this revision only. Any later commit invalidates this packet's reviewed revision unless the packet is re-reviewed and re-approved.

### 1.2 Database identity method (no credentials, no connection made)

The repository's `database_identity()` computes:

```text
{"backend":"postgresql","actual":[oid, system_identifier]}
SHA-256 over canonical JSON (sorted keys, compact separators, ensure_ascii=True)
```

using PostgreSQL `pg_database.oid` and `pg_control_system().system_identifier` for `current_database()`. For non-PostgreSQL it hashes engine/name/host/port, which is **not** acceptable for the disposable-target identity check in this packet.

**Retained/production databases:** no retained/production database was connected to, inspected, migrated, written, or used. Their identities are not stated because no independently confirmed identity was available and naming one would be speculation. This packet does not target them.

**Proposed disposable target:** no independently confirmed disposable database identity exists in the accessible evidence. N4 X4 is `PENDING_INTEGRATED_PREFLIGHT` and lists `disposable DB identity` as outstanding. N4's `fresh_eligibility_verdict` remains `0/15` eligible. Therefore the proposed disposable target is **not confirmed**, and item 2 is `BLOCKED` on disposable identity and pending-migration verification.

**N0 record vs available evidence:** the task/N0 record says N0 verified migration `0022` only on fresh disposable database `n0_reconcile_1796641398`. That artifact is unavailable and the database may no longer exist. No artifact in the worktree confirms that database, its OID/system identifier, its migration state, or the 0022 result. This is recorded as an N0 source gap. The packet does not treat another database as a substitute and does not create or touch a database.

### 1.3 What is and is not claimed

- Claimed: the reviewed SHA, the identity formula, the migration file's presence, and that N4 X4 is blocked.
- Not claimed: any production/retained database identity, any disposable database identity, any pending-migration count, or any successful migration verification.
- N5 made no database connection and performed no migration.

---

## 2. Disposable-target readiness, migration `0022`, and rollback/recreation

### 2.1 Target requirements

A valid target for this wave would require all of the following, each independently verified:

- PostgreSQL 16 (or the project-supported equivalent proven in preflight) on a dedicated application service/instance with no refresh process, queue producer, competing worker, or other consumer of the reviewed upstream grant.
- An isolated database whose name and service identity are known out of band and whose connection string is supplied only through the secret store.
- No retained/production credentials or environment variables in the execution process.
- `AVAILABILITY_NOTTE_COHORT_DISPOSABLE=1` and `AVAILABILITY_NOTTE_COHORT_REVISION=378b8008b2da2ca0093a110f4cd2ab9078c2f9c1` for operator mode.
- The database identity returned by `database_identity()` matches the identity separately confirmed out of band.
- The target is not a production/retained database; preflight must show that explicitly, not infer it from a convenient name.
- No previous admission, reservation, attempt, checkpoint, or ledger entry for the two ordered digests (or, if present, a clean/reconciled disposition approved by the owner).

The current evidence does not satisfy these requirements. `inspect-target` is read-only and would report database identity, pending migrations, source state, accounting, and receipts, but it cannot by itself prove that the target is disposable; that must be confirmed out of band and recorded. N4 X4 remains blocked.

### 2.2 Migration `0022` in this baseline

`backend/availability/migrations/0022_issue97_notte_cohort.py` (SHA-256 `1f580009c6df1087f81b3f4b7974351f157b8f529e8f49d53893f53676a25cfc` in `qs-ops-n0`) is the highest available migration in this baseline. It:

- creates `availability_availabilitynottecohortrun`, `availability_availabilitynottecohortcapture`, `availability_availabilitynottecohortreconciliation`, and `availability_availabilitynottebrokercall`;
- adds `request_sha256` to the experiment attempt/scope structure used by the cohort runner;
- adds the unique `(attempt, ordinal)` constraint on broker calls;
- installs PostgreSQL-only immutable-table triggers and a settlement function/guard for the cohort ledger tables and broker calls.

The runner requires an empty `MigrationExecutor(connection).migration_plan(loader.graph.leaf_nodes())` before any cohort write; pending migrations are a hard stop. The migration was not applied or verified by N5.

**N0 verification status:** the task/N0 record says N0 verified migration `0022` only on `n0_reconcile_1796641398`. That artifact is unavailable and the database may no longer exist. N1/N2/N3/N4 do not contain N0's migration verification. Therefore:

- Migration `0022` exists in the baseline and its shape is readable.
- Independent migration verification on a freshly created/independently confirmed disposable database: **BLOCKED / NOT PERFORMED**.
- Pending-migration status on any proposed target: **UNKNOWN / BLOCKED**.
- N0's old disposable fingerprint is not a substitute for a current disposable identity.

**Proposed only (not executed), and only after owner approval and on a newly created/independently confirmed disposable database:**

```sh
# Read-only migration checks against the disposable target only.
python3 backend/manage.py makemigrations --check --dry-run
python3 backend/manage.py migrate --check
python3 backend/manage.py showmigrations availability
```

Then, only if the target is new and confirmed disposable, and only with the owner's explicit migration authorization:

```sh
# Proposed, disposable-only write; not executed by N5.
POSTGRES_DB='<new_disposable_db>' \
POSTGRES_USER='<disposable_db_user>' \
POSTGRES_PASSWORD='<from secret store; never printed>' \
POSTGRES_HOST='<disposable_db_host>' \
POSTGRES_PORT='5432' \
python3 backend/manage.py migrate availability 0022
```

After any actual migration, re-run the read-only `inspect-target` checks and record the new identity, applied migration set, and ledger table/trigger state. If the target is not independently confirmed disposable, every migration command is `BLOCKED`.

### 2.3 Rollback/recreation procedure (disposable only; no retained/production rollback)

1. Stop the operator process, revoke or leave the Notte grant disabled, and stop any live capture/execution. Do not attempt a blind retry.
2. Preserve all logs, ledger rows, reservations, checkpoints, digests, and evidence references before any destructive action.
3. Confirm the target is the independently confirmed disposable database. If there is any doubt, do not drop/recreate; stop and escalate.
4. Quiesce application/queue consumers and confirm exclusive ownership.
5. On the disposable database only: terminate connections, drop/recreate the disposable database (or restore from a disposable-only backup if the owner has approved that), reapply migrations through `0022`, and re-run the read-only preflight.
6. Verify zero retained/production connections, zero retained/production writes, and a fresh ledger identity. Recreate the admission/custody references; do not reuse old reservations or checkpoints.
7. If a retained/production database is affected or could be affected, stop, escalate to the database owner, and do not perform N5 rollback. This packet has no authority to restore, roll back, or merge production/retained state.
8. If external transmission already occurred, that transmission cannot be undone. Reconcile it with the provider/JustWatch ledger before any retry; never retry because the local database was recreated.

No production/retained rollback is authorized by N5.

---

## 3. Frozen cohort identities and ordered request digests

### 3.1 Frozen cohort and schedule reference

- Cohort source: `docs/audits/stage2b/nl_pilot_cohort_20261122_v2.csv`, SHA-256 `abcbb06161a5afc5896b507d4f1b1bf1c4fb9831d72973ed2be47487eb17d40b`, 15 titles.
- Frozen comparison panel: `docs/audits/issue97/stage-e-candidate-matrix.csv`, SHA-256 `ac1d37ecf5713e76ef7a146b2f9847e2312050890e769d2fa570ab3e46a4891d`, 15 rows, 7 comparison pairs, 2 controls, 8 out-of-panel/no-index rows.
- N4 manifest: `N4-FRESH-CAPTURE-20261208`, prepared `2026-12-07T23:14:00Z`, artifact date `2026-12-08`, schema `1.0.0`, status `PROPOSED_ONLY_NOT_AUTHORIZED`, file SHA-256 `251338e142208cc7d65f8fe7ca8fa60b475331bd09ed268cb8f8c9430ce25bc9`.
- N4 initial batch: `N4-BATCH-A-INITIAL`, order `["C02","C05"]`, rows `E01,E02,E03,E04,E05,E08` for Inception and `E06,E07,E09` for Dune; 9 panel rows, 7 comparison pairs, 2 controls; first-party GET ceiling 3; JustWatch attempt ceiling 2.
- N4 `fresh_eligibility_verdict`: frozen eligible pairs `0`, frozen confirmed negatives `0`, accuracy status `UNDEFINED`, proposed fresh status `pending_authorization`.
- N3/N4 record that all 15 frozen rows are ineligible for the current comparison: 7 outside_window, 2 unassigned_control Batch A, 6 no_historical_index_pair Batch B. This remains `0/15` unless independently justified with fresh, reviewed evidence. N5 provides no such justification.

### 3.2 Exact ordered identities

| Order | Cohort ID | Title | TMDb | Type | Year | Country | N4 slot | Panel rows | N4 capture scope |
|---:|---|---:|---:|---|---:|---|---|---|---|
| 1 | C02 | Inception | 27205 | movie | 2010 | NL | N4-S1 | E01, E02, E03, E04, E05, E08 | E-C1, E-C2 |
| 2 | C05 | Dune | 438631 | movie | 2021 | NL | N4-S2 | E06, E07, E09 | E-C3 |

Scope IDs in the frozen proposal: `movie-27205-nl` then `movie-438631-nl`. This order is mandatory and is encoded in `SCOPE_IDS` and `MAX_ATTEMPTS` in the reviewed code. No extra title, season, pagination, fallback, or retry is permitted. N4 Batch B is a separate proposed schedule and is not part of this N5 batch.

### 3.3 Exact ordered request digests and algorithm

The reviewed code defines:

```python
def _canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)

def manifest_digest(manifest):
    return hashlib.sha256(_canonical_json(manifest).encode()).hexdigest()
```

`search_payload_for_scope(scope)` builds the fixed one-page `GetSearchTitles` payload with the typed title/country/media type and canonicalizes that payload. The frozen proposal records these exact values:

| Order | Scope | Title | Request SHA-256 |
|---:|---|---|---|
| 1 | `movie-27205-nl` | Inception | `ee850ff3a768d81bd83f7a88cccfd09328223e80149fb43a2a76630c0b8845be` |
| 2 | `movie-438631-nl` | Dune | `5084750f4a1423099805b2d99f866dc3578c13a401de1801ebd21f76a211ff81` |

Physical proposal-file SHA-256 is `2ea023280fa931cfede589a0cdfc47b909d59eb90e22e949e53019c30e14ffd8`. `proposal_sha256` inside the rendered proposal is `e6db5f5999eeeaa77e57a6e5b65d1612b133ce36a034d66658deb1ee29f14e72` (full, not truncated), equal to `manifest_digest` of the proposal with only the `proposal_sha256` key removed; it is **not** the physical-file SHA-256. Its recorded input hashes are:

- cohort: `abcbb06161a5afc5896b507d4f1b1bf1c4fb9831d72973ed2be47487eb17d40b`
- comparisons: `ac1d37ecf5713e76ef7a146b2f9847e2312050890e769d2fa570ab3e46a4891d`
- identities: `ae78a757272aecbb9824d9ef3cea4d8f125bd5e150cc6abafcc96e50e2737925`
- search document: `997e0b1f6ce3bafba0fd722cf62936762a2dfd5d0c2ad3305ad9a382da373f51`
- season document: `1a25d9a644109f471a6a8e3e5c48130339478d9d9967768a7808b6df2b63f859`

The ordered proposal hash is the full 64-character value above. The task's warning about a truncated `e6db5f59...` does not apply: the pinned proposal contains the full proposal hash and both full ordered request hashes. A recomputation check is still required before execution (P11); this packet records the values, not a claim that N5 recomputed them at execution time.

N4 gate X2 records the frozen matrix digest in the manifest but says binding to the signed scope is pending. N4 X3 says the signed scoped manifest digest is pending. These are not released by this packet.

---

## 4. Pinned SDK and remote function identity

### 4.1 Pinned SDK

The reviewed proposal and code pin `1.10.20`:

- `notte` local package: `1.10.20` (verified by `importlib.metadata.version` during N5 preparation).
- `notte-sdk` local package: `1.10.20`.
- `notte-core` local package: `1.10.20`.
- N1 observed the same three versions on 2026-12-07 19:08 UTC in the host Python 3.15 site-packages.
- `notte_cohort_sdk.check_runtime()` requires the installed `notte-sdk` and `notte-core` package versions to equal `NOTTE_SDK_VERSION` (it does not gate the top-level `notte` package); otherwise it raises `SourceFetchStopped`. It also requires `NOTTE_API_KEY` to be present and non-blank, and rejects `NOTTE_API_URL` different from `https://api.notte.cc`, `NOTTE_DB_PREVIEW_BRANCH`, or `NOTTE_AUTH_CAPABILITY`.
- `notte_cohort_sdk.check_runtime()` also requires `NOTTE_API_KEY` to be present and non-blank, and rejects `NOTTE_API_URL` different from `https://api.notte.cc`, `NOTTE_DB_PREVIEW_BRANCH`, or `NOTTE_AUTH_CAPABILITY`.
- The reviewed SDK wrapper enforces `max_retries=0`, fixes the client origin to `https://api.notte.cc`, and rejects any broker exchange that is not exactly the reviewed three-call sequence.

**Local SDK verification:** package metadata confirms `1.10.20` for all three packages in this worktree. N1's observation is 2026-12-07 19:08 UTC. No remote SDK version or installed-in-container version was verified.

### 4.2 Pinned remote function identity

The frozen proposal and `source_permissions.py` pin:

- function ID: `09303f5b-32b0-4fc3-8ae9-332838cbc53b`
- function version: `v20261201_085723`
- broker origin: `https://api.notte.cc`
- path: `/functions/09303f5b-32b0-4fc3-8ae9-332838cbc53b`
- expected three-call sequence:
  1. `GET /functions/09303f5b-32b0-4fc3-8ae9-332838cbc53b`
  2. `POST /functions/09303f5b-32b0-4fc3-8ae9-332838cbc53b/runs/create`
  3. `POST /functions/09303f5b-32b0-4fc3-8ae9-332838cbc53b/runs/{run_id}`
- function name/alias for the pinned ID is **not recorded** in any accessible artifact. The packet does not infer one.

### 4.3 N1 remote conflict and reconciliation

N1 reports that a sanitized function-show showed a **different, unpublished** function/version:

- function ID: `fe1b97b6-4d60-4371-ab9c-5a52f4f2d973`
- latest version: `v20261124_150434`
- published: `false`
- age at N1 observation: 13 days
- alias in the older canary evidence: `stage-a-notte-function`
- the older canary versions include `v20261124_135051`, `v20261124_135131`, `v20261124_135152`, `v20261124_135310`, `v20261124_150411`, `v20261124_150434`.
- source artifact `runs/jw-canary-2026-11-24-evidence/sanitized/function_show.json`; N1’s function-alias row points to it, and N1 itself does not repeat every version in prose.

This is **not** the pinned cohort function. The pinned cohort proposal uses `09303f5b...` and `v20261201_085723`. The older global-contract code (`notte_global_contract.py`) also uses `fe1b97b6...` and `v20261124_150434`; the cohort path in `source_permissions.py` pins `09303f5b...`/`v20261201_085723`. The old function is a separate, unpublished canary/global artifact. It cannot be substituted for the pinned function, and it does not prove the pinned remote function exists, is published, or has the expected behavior.

N2's probe also used the older function (`fe1b97b6...`, `v20261124_150434`, observed 2026-11-29T00:14:25.105511Z, for *The Matrix* on Amazon Prime Video). It is not the pinned cohort function and is not evidence about the pinned remote version.

**Remote verification status: BLOCKED / UNKNOWN.** No remote function-show, remote version query, runtime receipt, or live execution was performed. The pinned remote version `v20261201_085723` is an expected/proposed version, not a verified remote fact. N4 X9 is `BLOCKED_RUNTIME_AUTHORIZATION`; N1 account authentication is `UNKNOWN`. N5 must not claim remote verification.

---

## 5. Current quota evidence and billing units

### 5.1 What is actually available

- N1: account authentication, subscription tier, current quota/usage, billing history, active API-origin configuration, and current remote function version are all `UNKNOWN` or unverified. N1 found no Notte credential, no usable local account, and no auth/config file. It reports only local package readiness.
- N2: billing/operating terms and historical probes. N2 is an operating-terms proposal, not a current quota report. Its historical probes used a different function and title; account difference is not evidenced. N2’s own Batch Mapping names *The Godfather* and *Breaking Bad*, which is **not** the N5 Inception/Dune batch; N2’s counter definitions may be reusable as a taxonomy, but its batch scope is not.
- N4: no quota evidence; it requires a current runtime receipt and quota/accounting binding (X9), which are absent.
- N0: no N0 quota artifact; N0 source gap.

N2's historical evidence:

- `runs/notte-probe-20261128/analytics-response.json`: operation `monitors.credits`, started `2026-11-28T23:34:12.921224Z`, finished `2026-11-28T23:34:12.950656Z`, ingested `2026-11-28T23:34:13.056559Z`, `resources: []`, `session_ledger: []`, `attribution: "session_links_only"`, `charges_final: false`, missing attribution includes `stateless_llm`, `provider_cost`, `edge_delivery_cost`.
- `runs/notte-probe-20261128/credit-usage-before.json` and `credit-usage-after.json`: empty credit usage.
- `runs/notte-probe-20261129/limits-before.json` and `limits-after.json`: `monitors_limit: 100`, `monitors_used: 0`, `plan: "free"`; these two files do not carry their own observation timestamps.
- `runs/notte-probe-20261129/function-run-response.json`: function `fe1b97b6-4d60-4371-ab9c-5a52f4f2d973`, version `v20261124_150434`, run `e1c9358d-dbe2-417d-9a2f-b251933283f1`, observed `2026-11-29T00:14:25.105511Z`, title *The Matrix*, provider Amazon Prime Video.

These are 9–10 days old relative to the 2026-12-08 artifact date and are not current. The 100-monitor allowance is not a quota for two searches and is **not** used as an application, broker, function, upstream, credit, session/compute, or spend budget. No numeric quota is inferred from it.

### 5.2 Billing units (N2 taxonomy; verified billing units are otherwise UNKNOWN)

N2's operating-terms table defines these units, but they are not verified against a live billing system:

| Unit | N2 definition | N5 expected counter | Verified billing unit status |
|---|---|---|---|
| Broker API request | control-plane HTTP requests: metadata resolution, run initiation, status polling | 6 expected (3 per title) | **UNKNOWN / BLOCKED**; no live billing observation |
| Function execution | serverless function runs in isolated containers | 2 expected (1 per title) | **UNKNOWN / BLOCKED** |
| Upstream HTTP | 1 JustWatch search per function | 2 expected (1 per title) | **UNKNOWN / BLOCKED** |
| Credits | per-monitor credits; N2 says null until attributed; free plan 100 monitors | 2 expected (1 per title) per reviewed admission counters | **UNKNOWN / BLOCKED**; N2's free-plan probe is unrelated |
| Session/compute | duration/container startup/request volume | 2 function runs expected; actual duration/compute | **UNKNOWN / BLOCKED** |
| Creation/execution billing | N2 does not define a separate creation unit | no separate creation call in the 3-call sequence | **UNKNOWN / BLOCKED** if the remote emits one; any extra call is a contract violation |

Important reconciliation: N2 describes the third broker call as “status polling.” The reviewed code's exact sequence is metadata, run creation, and **run start** (`/runs/create`, then `/runs/{run_id}`). The packet uses the code sequence. N2's generic label is not used to change the expected counter.

N2's “Maximum Incremental Spend $0.00” is a policy/ceiling in the proposal, not a verified billing result. N2's 6-broker-call/2-function/2-upstream/0-retry table is design expectation. N5 reports them as expected implementation counters, not verified charges.

### 5.3 Source status

- Current quota: **UNKNOWN / BLOCKED**.
- Current remote function version/behavior/auth/published state: **BLOCKED / UNKNOWN** (see §4.3).
- Billing units: **UNKNOWN / BLOCKED** except the design taxonomy above.
- Zero incremental paid spend: not proven by billing. The packet's `maximum_incremental_paid_spend=0` is a policy ceiling and the absence of any authorized paid path, not a measured zero-charge proof. If billing cannot prove zero incremental cost for both calls, item 6 is `BLOCKED`.

No paid fallback and no paid variant are authorized or proposed. Any paid purchase/rental/channel spend would be a hard stop.

---

## 6. Separate budgets, ceilings, and zero paid spend

### 6.1 Separate budget table

These are separate budgets. A value in one does not transfer to another. The Notte budgets and the N4 first-party budgets are separate scopes. N4's 9 panel rows, 7 comparison pairs, and 2 controls are evidence-coverage counts, Notte budgets.

| Budget | Application/request | Broker API | Function execution | Upstream HTTP | Credits | Session/compute | Creation/execution |
|---|---:|---:|---:|---:|---:|---:|---|
| Inception | 1 search | 3 calls | 1 run | 1 search | 1 credit expected | 1 function run | 0 separate calls in verified sequence |
| Dune | 1 search | 3 calls | 1 run | 1 search | 1 credit expected | 1 function run | 0 separate calls in verified sequence |
| Batch total | 2 searches | 6 calls | 2 runs | 2 searches | 2 credits expected | 2 function runs | 0 separate calls |
| Additional/fallback | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Retry | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Expected, not observed: `2` application searches, `6` broker API calls (`3` per title), `2` function runs (`1` per title), `2` upstream searches (`1` per title), `0` retries, `0` additional calls, `0` invalid external requests. The code proves the three-call sequence: `CALLS_PER_ATTEMPT = len(NOTTE_FUNCTIONS_CALLS) = 3`, `MAX_ATTEMPTS = len(SCOPE_IDS) = 2`, so `MAX_BROKER_CALLS = 6`. It is not an observed billing unit.

N4's first-party budget is separate: `3` total first-party GETs (Inception `2`, Dune `1`), with `2` Notte searches. N4's JustWatch attempt ceiling is `2` (one per title), not `3` first-party GETs. N4's batch A row count is 9 panel rows / 7 comparison pairs / 2 controls; those are not request counts. N4's proposed Batch B ceilings (5 first-party GETs, 5 JustWatch attempts) are excluded.

### 6.2 Per-title and batch ceilings

- Inception: 1 application search, 3 broker calls, 1 function run, 1 upstream search, 1 expected credit, 0 retries, 0 additional calls. N4 slot N4-S1 first-party ceiling 2 (E-C1, E-C2).
- Dune: 1 application search, 3 broker calls, 1 function run, 1 upstream search, 1 expected credit, 0 retries, 0 additional calls. N4 slot N4-S2 first-party ceiling 1 (E-C3).
- Batch: 2 application searches, 6 broker calls, 2 function runs, 2 upstream searches, 2 expected credits, 0 retries, 0 additional calls; N4 first-party ceiling 3 total.
- Frozen proposal global ceilings: `maximum_title_attempts=15`, `maximum_combined_attempts=20`, `maximum_retries=0`, `maximum_additional_pages=0`, `maximum_burst=1`, `maximum_in_flight=1`, `minimum_seconds_between_sends=5`. These are global/proposal ceilings, not a batch allowance; this batch uses only 2 attempts.

### 6.3 Denied budgets and zero incremental paid spend

Denied: any paid purchase, rental, channel add-on, paid fallback, paid variant, extra title, season, pagination, retry, redirect, or paid transport. Any possibility of paid spend is a hard stop, not a budget line.

`maximum_incremental_paid_spend=0` is the policy ceiling. N2's `$0.00` is an operating-terms proposal, not a measured zero-charge proof. Current billing/quota evidence is `UNKNOWN / BLOCKED`. If billing cannot prove zero incremental cost for both calls, the zero-cost condition is `BLOCKED`; no execution may proceed.

Reconciliation checks for the zero-cost condition: after each slot, compare expected counters to ledger records; confirm no paid transport/purchase/rental attempt; confirm no extra broker/function/upstream call; confirm no credits beyond the expected 2 (or an approved disposition if the remote reports a different billing unit); confirm no paid spend in any ledger; and require an explicit owner/billing reconciliation before the second slot. Any discrepancy stops the batch.

### 6.4 No unrelated numeric allowance

The N2 probe's `monitors_limit: 100` is not a request/quota budget for two searches. The proposal's `maximum_combined_attempts=20` and `maximum_title_attempts=15` are global ceilings, not batch allowances. N4's `first_party_get_ceiling=3` and `justwatch_attempt_ceiling=2` are first-party/JustWatch ceilings, not Notte broker/function/upstream budgets. No unrelated counter may be converted into a budget.

---

## 7. Pacing, concurrency, ordering, timeouts, and retry restrictions

### 7.1 Concurrency and serialization

- Concurrency: exactly **one** attempt at a time. `maximum_in_flight=1`, `maximum_burst=1`, serial accounting, one attempt per title.
- No parallel titles, no parallel first-party scopes, no parallel Notte calls, and no second title while the first is un-reconciled.
- The runner uses title-drain and source locks; a held shared lock blocks the run (`_run_locks`). No concurrent execution or duplicate admission.
- The two N4 slots are N4-S1 (Inception) and N4-S2 (Dune). N4-S2 must not begin until N4-S1 is reconciled and accepted (X7).

### 7.2 Ordering

1. Inception N4-S1: first-party E-C1 then E-C2 (or the approved order), then the single Notte application search/function run, then capture/reconciliation.
2. Reconcile Inception: outputs, sanitized artifacts, digests, custody, ledger reservation/checkpoint, counters, source grant remaining, no paid spend, no stop condition, original timestamps/freshness, pinned identity unchanged, DB state, evidence expiry.
3. Only after an explicit owner/coordinator checkpoint accepting Inception may Dune N4-S2 begin.
4. Dune N4-S2: E-C3, then its Notte application search/function run, then capture/reconciliation.
5. Final reconciliation after both slots.

No partial retry, no reordering, no “catch-up” execution, and no Batch B.

### 7.3 Pacing

- Proposal floor: `minimum_seconds_between_sends=5`, `maximum_burst=1`, `maximum_in_flight=1`.
- N3 provider runbooks: **one request per 60 seconds per provider domain** for first-party capture; automated scraping is otherwise restricted, and single anonymous HTTPS GETs are the only proposed first-party method. N3 is stricter; N4 is later and permits a 3-second-or-stricter limit, so the stricter N3 60-second rule governs. N4 X7 says “3 seconds (or a stricter reviewed limit)”; the reviewed limit here is 60 seconds per provider domain.
- First-party scopes: serial; E-C1 then E-C2; E-C3 after Inception reconciliation. Different provider domains may not be sent concurrently because concurrency is exactly one; if a stricter per-domain 60-second rule applies, respect the later of the required gaps.
- Notte broker: the reviewed code waits for the reviewed receipt’s `broker_interval_seconds` before the next broker call and rejects a send inside that interval. The code’s floor is the proposal’s 5 seconds. If the reviewed receipt requires a longer interval, use the longer interval. Do not use N2’s generic 429/529/Retry-After language as a retry license; on 429/529 the run stops.
- N4 X7 exact-scope runtime verification of pacing and ordering is pending. The protocol is recorded; runtime verification is not.

### 7.4 Timeouts

- Upstream JustWatch: the reviewed code uses `DEFAULT_TIMEOUT = 30` seconds for the upstream POST. This is the only repo-supported numeric timeout in the path.
- Notte broker per-call timeout: the reviewed wrapper does not set a numeric per-call broker timeout in the accessible code; httpx defaults are not treated as an approved execution timeout. **UNKNOWN / BLOCKED** until preflight sets and records an explicit bounded broker timeout. Do not invent a value.
- First-party provider per-request timeout: N3 does not state a numeric timeout in the accessible runbook. **UNKNOWN / BLOCKED** until preflight sets and records an explicit bounded per-scope timeout. Do not invent a value.
- No indefinite waits. A timeout stops the row/scope; it is not retried. The expanded span must remain ≤10 minutes and inside the half-open 30-minute slot; clock uncertainty ≤5 seconds. If any bound is missed, reject R5/R6/R7 and stop.
- If a timeout occurs after a durable reservation but before a response, the transmission outcome is unknown. Stop and reconcile; do not retry to “clear” the timeout.

### 7.5 Retry, redirect, pagination, season, and fallback prohibitions

- `maximum_retries=0`; the SDK wrapper uses `max_retries=0`; N4 R9 prohibits retry, redirect/follow, paid/purchase/rental transaction, or non-approved transport. N4 B6 records that the fixed prior runtime can retry HTTP 503 and rejects Stage E first-party scopes; that runtime is not approved. Any 503 retry, 429 retry, timeout retry, auth retry, or “replay” is a hard stop.
- No redirects or redirect following; zero redirects/follow-through. A redirect is R9, not a cue to follow.
- No pagination: `maximum_additional_pages=0`; one bounded `GetSearchTitles` per title; no additional pages, cursors, or expanded search windows.
- No seasons or episodes: this is a two-movie batch; `pending_season_operation` is `null` for both; no `GetTitleNode`/season calls.
- No fallback transports: Notte is the only transport; direct JustWatch, another proxy, another provider, or a manual browser is not an approved fallback. No paid fallback.
- No polling expansion: the three broker calls are metadata, run creation, and run start. Any additional status poll or extra call is outside the verified sequence and is a hard stop.
- No second slot before first reconciliation; no partial retry; no catch-up.

### 7.6 Unknown transmission outcome

If the process dies, times out, loses a response, or otherwise cannot determine whether a broker/function/upstream request was transmitted, the outcome is **unknown**. The run stops immediately. It must not retry. Recovery requires reconciling the reservation/checkpoint and external transmission state first. A local database reset or recreation does not prove the remote call did not happen.

---

## 8. Credential custody

### 8.1 References only, no values

- Code reads `NOTTE_API_KEY` from the process environment. The packet references that name only. No credential value is present in this packet, the repository, the logs, or any evidence record.
- N1 (2026-12-07 19:08 UTC) found no `NOTTE`-named environment variables in the inspection shell, no Notte credential variable in `.env.example`, and only `~/.notte/cli/update_check.json` (`0600`) under the inspected CLI directory; no auth/config file was found. N1 therefore reports account authentication `UNKNOWN` and no usable local credential reference.
- N1 found no values were read. N5 reads none and discloses none.

### 8.2 Who supplies which credential

- The owner/operator supplies the Notte API credential, if one exists, into a short-lived process environment from the approved secret store. No named person is identified because N4 X5 is `PENDING_IDENTIFICATION` and inventing a role/person is prohibited.
- The credential is for the reviewed Notte function/account and the reviewed NL cohort scope only. It is not a production/retained database credential, not a provider account credential, and not a general-purpose key.
- If the only available credential is broader than the reviewed scope, or if a least-privilege dedicated key/function cannot be obtained, the run is `BLOCKED`; do not downscope by using a broader key.

### 8.3 Least privilege, storage, and logging

- Least privilege: Notte account/function access limited to the pinned function ID/version, NL, the two exact searches, 2 attempts, 6 expected broker calls, 2 upstream searches, and no other markets/functions/quotas. No production/retained database access. Preflight uses read-only operations only.
- Secure storage: encrypted secret manager or equivalent owner-controlled store; access controlled by named roles; short-lived; not in the repository, commit, issue, PR, chat, email, transcript, note, shell history, or evidence bundle. If a file-based secret is unavoidable, use owner-controlled mode `0600`/encrypted storage and remove it after use; N1 found no such credential, so this is a precondition, not an existing artifact.
- No logs/commits/transcripts/notes: do not print the value, do not use `set -x`, do not use `env`, do not use shell expansion that leaks the secret, do not put it in a command line, do not include it in error messages or crash reports. The reviewed code reads the variable internally; the execution commands below pass no secret.
- Credential references vs secrets: ledger/audit records may store a credential reference, key ID, scope, valid-from/to, rotation/revocation metadata, and a hash/reference only. They must not store the secret. If a system can only store the secret in plaintext, that is a design blocker.
- Redaction: any captured output that could contain a credential must be sanitized; if redaction is not deterministic, quarantine the artifact and do not publish it.
- Revocation/rotation: rotate/revoke on suspicion, after any unauthorized use, or at the owner’s schedule; fail closed if the credential is missing, expired, revoked, or invalid. An auth failure is not retried; it stops and requires owner review.
- Fail-closed: missing `NOTTE_API_KEY`, wrong origin, unexpected `NOTTE_DB_PREVIEW_BRANCH`/`NOTTE_AUTH_CAPABILITY`, extra broker calls, or any unexpected credential error stop the run. There is no silent fallback to a different key/origin/function.

---

## 9. Evidence custody, immutability, and retention

### 9.1 N4 custody model

N4 `custody_and_digests` and the N4 runbook specify:

- **Raw custody:** owner-controlled encrypted vault outside the repository, Git, GitHub, email, chat, shared drives, and production database; encryption at rest and in transit; keys held by the custodian; named authorized readers only; operator/reviewer/custodian roles conflict-checked; write-once or append-only hash-chained storage; no edits, renames without a new entry, or selective deletion. Prohibited locations include Git, GitHub, email, chat, public issue tracker, and production database.
- **Sanitized evidence:** separate evidence store or repository path with different access from raw custody; content allowlist limited to schema version, typed title identity, provider/child identity, NL, offer class/evidence rule, observation UTC start/completion, clock offset/uncertainty, expanded span, binary classification, source document reference, sanitized field list, provenance/raw digest references, operator/reviewer references, review status, and retention/deletion deadline. Forbidden: cookies/session tokens/authorization headers, personal data, IP addresses, device identifiers, private offer URIs, internal account data, full raw HTML/JSON, unredacted headers, and any raw payload.
- **Deterministic sanitization:** sanitizer produces a new sanitized artifact and records the raw digest and sanitized digest; sanitized evidence must not contain raw payloads and must be independently verifiable against the recorded raw digest. A new sanitization creates a new sanitized digest and does not alter the prior entry.
- **Chain of custody:** plan, raw custody, sanitization, observation, review, retention clock, and deletion certificate; append-only ledger; no silent rewrites.
- **Digests:** SHA-256 per raw artifact and SHA-256 over the raw manifest; manifest self-digest omitted from the manifest file; the signed final file’s SHA-256 is recorded in the custody ledger. Digest mismatch stops the row/scope and quarantines the material. The manifest is signed only as the final bytes after all edits; any edit invalidates the signature.

### 9.2 N5 evidence status

N5 collected no evidence. N4 `evidence_collected=false`, `live_requests_executed=0`, `production_writes=0`, `database_writes=0`. No sanitized output exists. This packet does not claim that any raw or sanitized output was created. Any future output is proposed only and requires separate authorization.

- Observation timestamps must be UTC with original `observed_at_utc`/`completed_at_utc`, clock offset and uncertainty, expanded span, attempt serial, ledger entry, scope/ceiling accounting, custody path/access-log reference, sanitized digest, and review status.
- Independent review is required before publication; no publication without sign-off. N4 O9 requires independent review; N4 X9 is runtime authorization; N4 X5 requires named roles, which are not available.
- Permitted capture restrictions: one anonymous/public HTTPS GET per first-party scope, one bounded Notte application search per title, no authenticated playback/purchase/login bypass, no scraping of private data, no raw provider capture unless separately authorized, and no raw JustWatch capture unless separately authorized.
- No raw provider/JustWatch captures are proposed by N5. Any raw capture requires separate explicit owner authorization and a raw-custody plan; otherwise only sanitized/proposed evidence may be created, and no evidence at all without execution authority.

### 9.3 Retention and expiry

N4 retention is proposed, not proof of current source terms:

- Raw first-party: maximum 7 days from slot start.
- Raw JustWatch/app: maximum 14 days from receipt.
- Raw hard deletion: maximum 30 days post-audit.
- Sanitized: maximum 30 days from final review.
- Effective deadline: earliest of the applicable raw deadline, the 30-day post-audit hard deletion, and any stricter source-term deadline.
- Source terms may shorten retention; if source terms prohibit retention, capture is prohibited for that source/artifact.
- A deletion certificate with date, scope, method, custodian, and verification is required.
- Any retention beyond 30 days post-audit is disallowed.

The packet itself has no owner-approved expiry. N4’s approval expiry `2026-12-02T15:30:00Z` is expired; N4 requires each new approval to expire before its slot, with no rollover. N5 must not assert a packet expiry; the owner must set one before T0.

---

## 10. First-party capture procedures (N3 reuse)

### 10.1 Scope and identity

First-party capture is separate from the two Notte application searches. N4’s proposed slots are not authorization. N4’s first-party ceiling is 3 total GETs: N4-S1 (Inception) 2 (E-C1 Netflix, E-C2 Prime Video), N4-S2 (Dune) 1 (E-C3 Rakuten TV). N3’s capture runbook permits one exact anonymous HTTPS GET per scope, one request per 60 seconds per provider domain, zero retries, zero redirects/follow-through, zero paid/purchase/rental requests, and no authenticated playback, purchase, login bypass, or non-public interaction.

| Scope | Title / TMDb / year | Provider | Exact identity | Offer classes present in scope | Panel rows | Notes |
|---|---|---|---|---|---|---|
| E-C1 | Inception / 27205 / 2010 | Netflix NL | Netflix video ID `70131314`; canonical path `/nl/title/70131314` | `subscription` only | E01 | Flat-rate subscription tiers; no rentals, purchases, or free AVOD; “Standard with ads” is paid, not free AVOD. Actual playback requires an active authenticated subscription session. |
| E-C2 | Inception / 27205 / 2010 | Prime Video NL | Amazon GTI / ASIN; N4 native detail ID `0FFJSDLK6HUWC5T8XJUQODMFJ3`, GTI `amzn1.dv.gti.04a9f72c-f9c8-c4d1-f97b-6d7ad986a51f` | `addon`, `buy`, `free`, `rent`, `subscription` | E02, E03, E04, E05, E08 | Dual model: base Prime, paid channel add-on, standalone rent/buy, free/ad-supported windows. `max_amazon` is a Prime child add-on, not base Prime. P4 requires separating base Prime benefit from rent/buy and channel add-on on the same GTI. |
| E-C3 | Dune / 438631 / 2021 | Rakuten TV NL | N4 native path ID `dune-2021`; Rakuten internal catalog ID remains unverified without Worker C product review | `buy`, `free_with_ads`, `rent` | E06, E07, E09 | R3 requires binding to the 2021 Denis Villeneuve edition. R9 requires explicit free-with-ads (`E09`) zero-payment verification terms. Rakuten is predominantly transactional; plan_id and starts_at/ends_at remain unverified (U8/B9). |

The exact provider path/target is in the private allowlist and is not reproduced in the public manifest. N4 requires exact private allowlist binding (X1/X7); the path is not to be inferred from a search result. N4 U12 notes the frozen `max_amazon` Prime channel add-on slug is retained but its exact current UI label is unknown; it does not change the child add-on identity.

### 10.2 Procedure

1. Confirm N1–N11 / P1–P11 / R1–R11 are resolved or the scope is pruned. N3 currently has all 33 gates `BLOCKED_PENDING_OWNER_SIGN_OFF`; N4 X1–X9 remain blocked; N4 `overall.execution_ready=false`.
2. Confirm exact typed title, provider/child identity, NL market, offer class/evidence rule, and native identity. Any mismatch is R1–R4 and stops the row/scope.
3. Confirm the private allowlist entry and exact target; no search-derived or inferred path.
4. Send one anonymous/public HTTPS GET for that scope, with no redirect follow-through and no paid action. Respect 60 seconds per provider domain and serial concurrency.
5. Record method, literal target digest, request time, response status/body digest, clock offset/uncertainty, expanded span, operator/reviewer references, custody reference, and sanitized digest.
6. Classify affirmative positive, affirmative negative, contradictory, unknown, or not_captured. Negative evidence must be affirmative, attributable, current, and complete enough; empty result, no listings, generic error, 404 for a different route, login wall, CAPTCHA, truncated/shell-only response, absence in JustWatch alone, absence in a cache/stale index, or absence inferred from a different title/year/provider/market/class are **not** negatives (R11).
7. Independently review the sanitized evidence. Entitlement and playback remain untested unless separately authorized; this wave does not authorize playback, purchase, rental, login, or account access.
8. If any hard rejection applies, stop, quarantine, record the rejection, and do not retry. Do not retry to obtain a different result.

### 10.3 Advertised vs actual; negative evidence; limits

- Advertised availability is a public metadata/storefront claim. Actual entitlement requires an active authenticated subscription/channel/VOD relationship; actual playback requires device, account, and tier verification. This packet does not authorize either. N4 R10 blocks authenticated playback, login bypass, purchase/rental execution, and other non-public interaction.
- Negative evidence is required for absent classes and is defined by N4: explicit provider statement/document, or an explicit current complete offer set for the exact title/class that does not include the class; for E08, an explicit full-film zero-payment offer without membership/ads; for E09, an explicit full-feature zero-payment ad-funded offer in NL. Absence of a quote is not a negative.
- N4 U9 asks whether E08/E09 have explicit full-film zero-payment or full-feature zero-payment ad-funded offers; it remains unknown and non-blocking for the initial batch but must be resolved before any affirmative classification of those rows. N4 U8/Rakuten plan/time fields remain unknown/non-blocking but must be resolved before exact plan/time claims.
- N4 B9: some native/child identities, Rakuten plan/time fields, and localized labels remain unverified or unreviewed; only frozen recorded values are reproduced. Do not claim more than the frozen row.
- First-party capture is not a substitute for the Notte search and is not merged with the application echo. N4 keeps JustWatch index, app advertisement, first-party provider, and same-source echo separate; a SAME_SOURCE_ECHO is not independent corroboration.

### 10.4 N4 first-party location and authorization status

- Proposed first-party sanitized location is separate from Notte evidence (§17). N4’s manifest/runbook are the source; no first-party evidence has been collected (`evidence_collected=false`).
- N4’s first-party GET ceilings and N3 runbooks are proposals. N4’s X1–X9 and N3’s N1–N11/P1–P11/R1–R11 are not released. N4’s `attempts_allowed_in_this_manifest=0` and `execution_authorized=false` remain.
- If a first-party capture cannot be completed exactly within the slot, ceiling, 60-second pacing, zero-retry rules, and evidence rules, stop and quarantine; do not substitute a different provider, path, class, or market.

## 11. Freshness, evidence expiry, contemporaneity, and T0

### 11.1 T0 and absolute windows

N4’s `T0` is `not_bound`: it is the UTC instant at the first instant of N4-S1, to be owner-bound only after signing and preflight. N5 does not bind T0 and asserts no absolute execution time. N4’s slot plan is relative:

- N4-S1 (Inception): window `[T0+00:00:00, T0+00:30:00)`, target band `T0+00:05:00`–`T0+00:13:00`, maximum expanded span 10 minutes, clock uncertainty at most 5 seconds per host.
- N4-S2 (Dune): window `[T0+01:00:00, T0+01:30:00)`, target band `T0+01:05:00`–`T0+01:13:00`, same span/clock limits.
- The combined span must stay ≤10 minutes within each slot; expanded start-5s to end+5s must remain inside the half-open slot.
- N4’s original 2026-12-02 windows (`N4-S1-20261202` 14:00–14:30Z and `N4-S2-20261202` 15:00–15:30Z) are `expired_unexecuted` and must not roll forward. N4’s approval expiry `2026-12-02T15:30:00Z` is expired. Each new approval expires before its slot; any T0 change requires re-signing and re-preflight.

T0 must be a separate owner-approved absolute UTC instant. No current/future-dated observation in this packet is presented as current. N4’s `prepared_at_utc=2026-12-07T23:14:00Z` is a preparation timestamp, not an observation, not T0, and not evidence of a current provider state. N5’s 2026-12-08 artifact date is likewise not an observation.

### 11.2 Evidence expiry and freshness matrix

| Artifact / evidence | Freshness / expiry rule | Source | Current status |
|---|---|---|---|
| N4 manifest/runbook | Proposal, not evidence; must be signed and rebound to the exact scope before use; any edit invalidates digest | N4 manifest/runbook | `PROPOSED_ONLY_NOT_AUTHORIZED`; not evidence; no T0 |
| N4 first-party / JustWatch / app evidence | First-party `observed_at_utc + 7 days`; JustWatch/app `received_at_utc + 14 days`; stricter source-term deadline wins | N4 `evidence_rules.evidence_expiry` | Not collected; `evidence_collected=false` |
| N4 authorization packet / N5 packet | No owner-approved expiry; N4’s old approval expiry is expired; each new approval must expire before its slot; no rollover | N4 `clock_and_windows.approval_expiry` | Expired old approval; new expiry required |
| Capture evidence | Must be inside the approved half-open slot and before `evidence_expires_at`; stale if now > expiry, source terms require earlier deletion, slot/approval expired, clock uncertainty >5s, span >10min, or any R1–R16 rejection | N4 `evidence_rules` | Not collected |
| Digests | Immutable; recompute and compare after any sanitization/copy; mismatch stops and quarantines; manifest self-hash omitted and final hash recorded in ledger | N4 `custody_and_digests` | No digests exist yet; no outputs claimed |
| Remote function version | Re-verified immediately before execution; no cached version; if pinned version/behavior/origin differs, stop | N4 X9; N4 `reuse` | Pinned expected `v20261201_085723`; remote state UNKNOWN/BLOCKED |
| Quota observations | Must be current at execution with timestamp/source; N4 does not set a numeric freshness window; owner must set one before execution; otherwise BLOCKED | N4 U5; N2 historical probes only | Historical 2026-11-28/29 probes, not current; current quota UNKNOWN/BLOCKED |
| Cohort operating terms/admission | `checked_at` must be within `FRESHNESS = 1 hour` of now; future-dated or stale terms blocked; terms must bind revision, database identity, custody hash, and function-review hash | code `issue97_notte_admission._validate_terms` / `FRESHNESS` | No current terms/receipt in accessible evidence; BLOCKED |
| Disposable database state | Verified at execution; identity must match the separately confirmed disposable identity; if recreated, the identity changes and manifest/admission must be rebound; no stale migration/pending state | N4 X4; code `inspect_target` | No confirmed disposable identity; BLOCKED |
| N1/N2/N3/N4 reports | N1/N2/N3 dated 2026-12-07; N4 prepared 2026-12-07T23:14:00Z; N2 probes 2026-11-28/29. They are context/authorization inputs, not current remote proof | Named artifacts | N1 account UNKNOWN; N2 historical; N3 procedure; N4 proposal |
| Frozen 0/15 eligibility | Remains `0/15` unless independently justified with fresh, reviewed evidence; frozen historical evidence may be cited for context only, never rolled into a new slot | N4 `fresh_eligibility_verdict` | `0/15`; `accuracy=UNDEFINED` |

N2’s historical probe evidence is 9–10 days old relative to 2026-12-08. N1/N2/N3/N4 are not used to assert a current remote function, current quota, or current provider entitlement. If a required observation is older than the owner-approved freshness window, it is rejected; no rollover.

### 11.3 Rejection criteria (R1–R16)

Any hard rejection stops the row/scope, quarantines the material, records the rejection, and prohibits retry to obtain a different result.

- R1 wrong typed identity (media type, TMDb ID, year, exact label; unresolved `latestYear` display).
- R2 wrong provider/child or parent/child relationship (`max_amazon` remains a Prime child add-on).
- R3 wrong market (not explicitly NL; locale/geolocation inference alone).
- R4 wrong offer class (merged, substituted, trial/channel-only/unrelated edition).
- R5 outside slot (any expanded UTC bound outside the approved half-open slot).
- R6 span >10 minutes.
- R7 clock missing/unverifiable/>5 seconds.
- R8 attempt/ceiling breach, >1 in flight, or sends closer than 3 seconds or a stricter reviewed limit (here 60 seconds per provider domain).
- R9 retry, redirect/follow, paid/purchase/rental transaction, or non-approved transport observed or attempted.
- R10 authenticated playback, login bypass, purchase/rental execution, or other non-public interaction required.
- R11 non-affirmative negative (empty result, no listings, generic error, 404 for a different route, login wall, CAPTCHA, truncated/shell-only, JustWatch-only absence, cache/stale index absence, or absence inferred from a different title/year/provider/market/class).
- R12 contradiction or unresolved conflict between evidence streams.
- R13 attempt/ledger/custody/integrity failure.
- R14 output schema rejection or missing required field.
- R15 stale or expired evidence (past `evidence_expires_at`, stricter source terms, expired slot/approval, clock/span failure, or any R1–R16 rejection).
- R16 unresolved unknown (any required field unknown, unordered, unverifiable, or unknown where affirmative is required).

Unknown is the default when evidence is insufficient, ambiguous, contradictory, or not affirmative. A rejection does not become a negative by retrying.

### 11.4 N4 gate/blocker/unknown status (remain unless independently resolved)

| Gate | N4 status | Effect on N5 |
|---|---|---|
| X1 | `OUTSTANDING_OWNER_SIGNATURE` | Private allowlist digest/manifest binding not signed; no first-party scope authorized |
| X2 | `RECORDED_BUT_BINDING_PENDING` | Frozen matrix digest recorded but not bound to the signed scope; X2 not released |
| X3 | `PENDING_SIGNATURE` | Scoped manifest/typed identity digest unsigned; X3 not released |
| X4 | `PENDING_INTEGRATED_PREFLIGHT` | Exact revisions/NL egress/disposable DB identity/integrated preflight pending; no execution-ready DB |
| X5 | `PENDING_IDENTIFICATION` | Named owner/operator/reviewer/custodian/deletion supervisor missing; custody/roles blocked |
| X6 | `WINDOWS_PROPOSED_ABSOLUTE_T0_AND_CLOCK_EVIDENCE_PENDING` | No absolute T0 or clock evidence; N5 does not bind T0 |
| X7 | `PROTOCOL_RECORDED_EXACT_SCOPE_VERIFICATION_PENDING` | Pacing/order protocol recorded; exact-scope runtime verification and Inception reconciliation pending |
| X8 | `CEILINGS_PROPOSED_EXACT_SCOPE_APPROVAL_PENDING` | Ceilings proposed, not approved; Batch B excluded |
| X9 | `BLOCKED_RUNTIME_AUTHORIZATION` | No current JustWatch receipt/quota/accounting binding/clean runtime preflight; no runtime authority |
| Overall | `execution_ready: false`; released gates `[]` | N4 remains `PROPOSED_ONLY_NOT_AUTHORIZED` |

| ID | N4 blocker / unknown | Status | Effect on N5 |
|---|---|---|---|
| B1 | 0/15 frozen rows eligible: 7 outside_window, 2 unassigned_control Batch A, 6 no_historical_index_pair Batch B | blocks_capture | Frozen eligibility stays `0/15`; no eligibility claim |
| B2 | All N1–N11, P1–P11, R1–R11 provider gates `BLOCKED_PENDING_OWNER_SIGN_OFF` (33 gates, 0 released) | blocks_capture | No first-party capture scope released |
| B3 | X1/X3 signatures, X4 integrated preflight, X5 roles, X6 T0/clock, X9 runtime authorization outstanding; X2/X7/X8 only partially recorded | blocks_capture | N4 X1–X9 not released |
| B4 | No source-specific access/extraction/retention/publication decisions for NL Netflix, Prime Video, Rakuten TV; historical access is feasibility only | blocks_capture | First-party evidence rules incomplete |
| B5 | Owner/operator/independent reviewer/custodian/deletion supervisor not identified; names must not be invented | blocks_capture | X5/U2 remain; no roles can be named |
| B6 | No current JustWatch runtime receipt/endpoint-operation-quota binding/clean read-only runtime preflight; fixed runtime rejects Stage E first-party scopes and can retry HTTP 503 | blocks_capture | X9/runtime authorization blocked; no retry/503 fallback |
| B7 | No absolute T0 and no dated clock synchronization evidence; windows relative only | blocks_capture | X6/U3 remain; N5 does not bind T0 |
| B8 | Source terms may impose stricter extraction/retention/publication/rate limits; none reviewed here | blocks_capture | Stricter terms may block or shorten capture/retention |
| B9 | Some native/child identities, Rakuten plan/time fields, localized labels unverified/reviewed; only frozen recorded values reproduced | blocks_capture | No broader identity/plan/label claims (U8/U12) |
| B10 | Manifest grants no execution/live-capture authority; future execution needs a separate signed scope and exact-scope owner approval | blocks_capture | N4 remains `PROPOSED_ONLY_NOT_AUTHORIZED` |
| U1 | Current provider terms/retention/publication decisions for NL Netflix/Prime Video/Rakuten TV | unknown, blocking | Must be obtained or scope pruned |
| U2 | Named owner/operator/independent reviewer/custodian/deletion supervisor | unknown_by_policy_not_invented, blocking | Roles/custody cannot be named |
| U3 | Absolute T0 and measured clock offset/uncertainty | not_captured, blocking | N4 X6/U3 blocked; N5 does not bind T0 |
| U4 | Integrated live preflight on disposable infrastructure with exact revisions and NL egress | not_run, blocking | N4 X4 blocked; no disposable identity |
| U5 | Current JustWatch runtime receipt, quota, endpoint/operation binding, ledger state | unknown, blocking | X9 blocked; current quota/billing BLOCKED |
| U6 | Whether each frozen historical document still serves its exact classes today | unknown, blocking | Frozen evidence cannot be treated as current |
| U7 | Exact private allowlist bindings for all capture scopes | pending, blocking | X1/X7 blocked; first-party paths not authorized |
| U8 | Rakuten `plan_id` and `starts_at`/`ends_at` without Worker C product review | unknown, non-blocking | No plan/time claims beyond frozen values |
| U9 | Whether E08/E09 have explicit full-film zero-payment or full-feature zero-payment ad-funded offers | unknown, non-blocking | Must be resolved before affirmative classification of those rows |
| U10 | Whether proposed Batch B ceilings remain acceptable | separate_decision_required, blocking | Batch B excluded/not approved |
| U11 | Whether any out-of-panel cohort title should ever be in a Stage E comparison | not_applicable_no_panel_row, non-blocking | No effect on initial two-title batch |
| U12 | Exact current UI label for frozen `max_amazon` Prime channel add-on | frozen_slug_retained, non-blocking | No broader UI-label claim; child add-on identity retained |

These N4 blockers/unknowns are not released by this packet. They are the substance of `BLOCKED_PENDING_EXTERNAL_EVIDENCE`.

---

## 12. Preflight commands (proposed, not executed)

No preflight command in this packet has been executed. Preflight is not a formality and cannot be waived. A single failed check stops the plan. Offline fixtures and mocked transport do not prove live readiness. Commands are ordered; if a command is unavailable or cannot be made read-only/disposable-only, mark it `BLOCKED` rather than inventing or running a live/write command.

| ID | Check | Proposed command / evidence | Pass condition | Status / note |
|---|---|---|---|---|
| P1 | Reviewed revision and clean isolated worktree | `git rev-parse HEAD`; `git diff --quiet`; `git diff --cached --quiet`; `git status --porcelain` | HEAD is exactly `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1`; no staged/unstaged tracked changes; untracked audit artifacts are not committed and do not alter the execution worktree | `PROPOSED`; run read-only. Preserve unrelated uncommitted work; do not commit or stash without owner approval. |
| P2 | Disposable target identity and no production/retained env | Out-of-band confirmation of the disposable DB name/service; `python3 -c` printing only `POSTGRES_DB`/`POSTGRES_HOST` (never `POSTGRES_PASSWORD`); `inspect-target` (below) | Target is the approved disposable DB; no retained/production credentials/env; `database_identity` matches the separately confirmed identity | `BLOCKED` — no confirmed disposable identity; `inspect-target` would report it but cannot prove disposability by itself. |
| P3 | Migration 0022 and pending migrations | `python3 backend/manage.py makemigrations --check --dry-run`; `python3 backend/manage.py migrate --check`; `python3 backend/manage.py showmigrations availability`; then `inspect-target` | No model drift; no unapplied migrations; 0022 applied; ledger tables/triggers present; pending-migration plan empty | `BLOCKED` — N0 0022 evidence unavailable; `n0_reconcile_1796641398` may not exist. Migration writes are proposed disposable-only, not executed. |
| P4 | No previous reservation/attempt for the ordered digests | `inspect-target` aggregate counters; if a digest-scoped read-only DB query is needed, use an approved repo-supported query or mark BLOCKED | Zero cohort attempts/runs/broker calls for `movie-27205-nl` / `movie-438631-nl`, or an explicitly owner-approved clean/reconciled disposition; no orphan reservation/checkpoint | `BLOCKED` / no repo-supported digest-scoped query found; aggregate `inspect-target` is not sufficient by itself. |
| P5 | Pinned SDK/remote function/version/origin | `python3 -c` with `importlib.metadata.version` for `notte`, `notte-sdk`, `notte-core`; import `NOTTE_FUNCTION_ID`, `NOTTE_FUNCTION_VERSION`, `NOTTE_FUNCTIONS_ORIGIN` from `source_permissions`; `git show 378b8008:backend/availability/sources/notte_cohort_sdk.py` and the admission module | Local packages all `1.10.20`; code constants exactly `09303f5b-...`, `v20261201_085723`, `https://api.notte.cc`; `max_retries=0`; no extra env | `PROPOSED` for local/code; `BLOCKED_REMOTE_FUNCTION` for remote published/behavior/version. No remote query. |
| P6 | Disabled live grants/activation; canonical JustWatch source | `inspect-target`; read-only source/receipt checks | Canonical JustWatch source enabled as the intended source; no unintended legacy Notte source; no live activation/grant enabling command or flag; receipt bound to the exact manifest/route/function | `BLOCKED_RUNTIME_AUTHORIZATION` — no current receipt; N4 X9 blocked. |
| P7 | No paid spend possibility | `inspect-target` accounting; N2/N4 policy review; no paid transport configuration | No paid path, purchase/rental/channel spend, paid fallback, or extra calls; expected counters within ceilings | `BLOCKED_BILLING` — current billing/quota not verified; zero incremental cost not proven. |
| P8 | Source permissions and canonical JustWatch source | `inspect-target`; read-only permission/receipt checks | Canonical JustWatch source and the exact reviewed cohort receipt are present; legacy/global Notte source not substituted; NL/search scope exact | `BLOCKED_RUNTIME_AUTHORIZATION` — no current receipt; N1 account UNKNOWN. |
| P9 | Credentials present but not printed | `python3 -c 'import os; print("NOTTE_API_KEY_PRESENT=" + str(bool(os.environ.get("NOTTE_API_KEY", "").strip())))'` | Only `true`/`false` is printed; no secret value; credential available from secret store | `PROPOSED`; if false, fail closed. No command prints the value. |
| P10 | Evidence directories empty and correctly owned | `find <evidence_dir> -mindepth 1 -maxdepth 1 -print`; `stat -c '%U:%G %a %n' <evidence_dir>` | Required raw/sanitized/reports/event-log/digest directories exist or can be created only by owner-approved process; empty for new evidence; owner/group/mode as approved | `PROPOSED`; no evidence dirs are claimed to exist. If non-empty with unowned/unapproved content, stop. |
| P11 | Ordered digest recomputation | Python snippet using the repo’s `manifest_digest`/`search_payload_for_scope` (see below) | Proposal hash and both per-title request hashes match the pinned values; order is Inception then Dune; no extra scope | `PROPOSED`; recomputation is a preflight item, not a claim of prior execution. |
| P12 | Packet digest and expiry | `sha256sum docs/audits/issue97/n5-operational-authorization-packet-20261208.md`; owner ledger; owner-approved T0/expiry | Final packet bytes hashed; self-hash omitted; owner-approved T0 and packet expiry recorded; no rollover | `BLOCKED` — no owner-approved T0/expiry; N4 old expiry expired. |
| P13 | Owner approvals/gates | Signed manifest/admission/terms, X1–X9, N1–N11/P1–P11/R1–R11, N4 O1–O10; no repo command can create these | All required approvals present and bound; no unsigned auto-approval; N4 X1–X9 released; provider gates resolved/pruned; T0/clock bound; source terms current | `BLOCKED` — N4 `released_gates=[]`; all X gates blocked; 33 provider gates blocked; no approvals. |
| P14 | Stop/recovery readiness | Procedural: named stop authority, custody/deletion supervisor, ledger dump procedure, rollback/recreation plan for disposable only, no production/retained rollback | A single person can stop; logs/ledger/evidence can be preserved; recovery path approved; no blind retry | `BLOCKED` — roles/custodian unavailable (N4 U2/X5). |
| P15 | No previous attempt/duplicate admission | `inspect-target` plus approved read-only ledger query | No duplicate admission for the two ordered digests; no orphan attempt/reservation/checkpoint; no ordinary refresh consuming the grant | `BLOCKED` — digest-scoped repo command not found; aggregate checks insufficient. |
| P16 | Quota/billing evidence | No repo command; N2 historical probes and owner-provided current billing/quota evidence only | Current, timestamped quota/billing evidence shows sufficient budget and zero incremental paid cost; no unrelated-counter inference | `BLOCKED_BILLING` — current evidence absent. |
| P17 | Source permissions / canonical source | `inspect-target`; read-only source config | Canonical JustWatch source enabled; Notte is transport only; no legacy global Notte substitution; exact function/version/origin | `BLOCKED_RUNTIME_AUTHORIZATION` — no current receipt. |
| P18 | First-party scope/allowlist | Private allowlist digest and X1/X7 binding; N3 runbooks; N4 capture scopes | Exact allowlist paths, identities, classes, 60-second pacing, zero retry/redirect/paid; N3 gates resolved/pruned | `BLOCKED` — X1/X7 pending; N3 33 gates blocked. |
| P19 | Output schema and custody | N4 schema/checklist; deterministic sanitizer; owner-confirmed output paths/permissions | Output schema valid; raw/sanitized separation; no secrets/PII/raw payloads; digests/custody references; deletion plan | `BLOCKED` — no outputs exist; schema/custody ready only after evidence collection. |
| P20 | Final stop/recovery and batch gate | Procedural; `inspect-target` after each slot | First-slot reconciliation accepted before second; all stop conditions defined; no partial retry; owner checkpoint recorded | `BLOCKED` — no first-slot reconciliation and no owner checkpoint. |

**Ordered digest recomputation snippet (read-only, proposed):**

```python
import os, json, django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
import json
from pathlib import Path
from availability.services.experiment_runner import manifest_digest, search_payload_for_scope

p = json.loads(Path("docs/audits/issue97/notte-cohort-proposal-20261205.json").read_text())
proposal = {k: v for k, v in p.items() if k != "proposal_sha256"}
assert manifest_digest(proposal) == p["proposal_sha256"]
scopes = p["batches"][0]
assert len(scopes) == 2
assert [s["scope_id"] for s in scopes] == ["movie-27205-nl", "movie-438631-nl"]
assert [s["title"] for s in scopes] == ["Inception", "Dune"]
for s in scopes:
    actual = manifest_digest(search_payload_for_scope(s))
    assert actual == s["request_sha256"], (s["scope_id"], actual, s["request_sha256"])
print("ordered digests OK")
```

This recomputes from the pinned proposal and reviewed code. It does not create a reservation, send a request, or grant authority. If Django dependencies or the exact worktree are absent, the command is `BLOCKED`; do not substitute a manual hash.

**Credential presence check (boolean only, no value):**

```sh
python3 -c 'import os; print("NOTTE_API_KEY_PRESENT=" + str(bool(os.environ.get("NOTTE_API_KEY", "").strip())))'
```

This prints only `true`/`false`. It does not print, log, or pass the secret. If `false`, fail closed; do not substitute a different origin/function.

---

## 13. Execution commands (proposed, unsigned, not executed; separately authorized only)

These are syntax reconstructions, not grants. They are proposed only for exactly two ordered searches and two first-party slots. No command here enables activation, deployment, merge, production/retained writes, paid fallback, retries, or secret printing. The commands use explicit config/env placeholders only. The credential is read by the reviewed code from the process environment; it is never passed as a command-line argument or printed.

**Preconditions (all must be true before the first command):** exact revision; disposable DB identity confirmed; migrations 0022 applied and pending plan empty; no prior reservation/attempt for the ordered digests; signed operator terms; restricted custody directory; signed admission for the cohort; pinned SDK/remote function/origin verified or explicitly blocked; current JustWatch receipt; current quota/billing evidence; owner approvals and T0/expiry; evidence dirs ready; stop authority. If any precondition is missing, the corresponding command is `BLOCKED_RUNTIME_AUTHORIZATION`, `BLOCKED_EXTERNAL_EVIDENCE`, `BLOCKED_REMOTE_FUNCTION`, or `BLOCKED_BILLING` as applicable. No command in this section grants authority.

**Common environment (placeholders only; no secret values):**

```sh
export DJANGO_SETTINGS_MODULE=config.settings
export POSTGRES_DB='<disposable_db_name>'
export POSTGRES_USER='<disposable_db_user>'
export POSTGRES_PASSWORD='<from secret store; never printed>'
export POSTGRES_HOST='<disposable_db_host>'
export POSTGRES_PORT='5432'
export AVAILABILITY_NOTTE_COHORT_DISPOSABLE=1
export AVAILABILITY_NOTTE_COHORT_REVISION=378b8008b2da2ca0093a110f4cd2ab9078c2f9c1
```

Do not export `NOTTE_API_KEY` in a persistent shell; the reviewed code reads it from the process environment. Do not use `set -x`, `env`, `printenv`, or any command that would print it. Do not pass it on the command line.

**Step 0 — prepare the unsigned admission (operator/read-only; does not execute a search):**

```sh
python3 backend/manage.py issue97_notte_cohort --prepare-admission \
  --database '<confirmed_disposable_db_identity>' \
  --terms-file '<operator_terms_path>' \
  --custody-directory '<restricted_custody_path>' \
  > '<unsigned_admission_stdout_path>'
```

The reviewed operator mode requires `--terms-file` and `--custody-directory`; `--prepare-admission` requires an active current reviewed cohort receipt. If the receipt is absent, the command raises `BLOCKED_RUNTIME_AUTHORIZATION`; it is not a grant. The command prints the unsigned admission to stdout; capture it to an owner-controlled path and sign it outside the repository using the approved key. Do not place a secret value in this packet, the command, or the captured path. The `--admission-file` option is used by the execute/reconcile modes, not by `--prepare-admission`.

**Step 1 — execute Inception slot N4-S1 (exactly one application search/function run):**

```sh
python3 backend/manage.py issue97_notte_cohort --execute-slot 1 \
  --database '<confirmed_disposable_db_identity>' \
  --terms-file '<operator_terms_path>' \
  --admission-file '<signed_admission_path>' \
  --custody-directory '<restricted_custody_path>'
```

**Step 2 — prepare Inception reconciliation evidence (operator/read-only; does not reconcile):**

```sh
python3 backend/manage.py issue97_notte_cohort --prepare-reconciliation 1 \
  --database '<confirmed_disposable_db_identity>' \
  --terms-file '<operator_terms_path>' \
  --reconciliation-file '<inception_evidence_path>' \
  --custody-directory '<restricted_custody_path>'
```

**Step 3 — sign the Inception reconciliation evidence outside the repository, then reconcile slot 1:**

```sh
python3 backend/manage.py issue97_notte_cohort --reconcile-slot 1 \
  --database '<confirmed_disposable_db_identity>' \
  --terms-file '<operator_terms_path>' \
  --reconciliation-file '<signed_inception_reconciliation_path>' \
  --custody-directory '<restricted_custody_path>'
```

**Step 4 — owner/coordinator checkpoint:** only after a successful slot-1 reconciliation and explicit checkpoint, proceed to Dune. Do not run slot 2 before this checkpoint.

**Step 5 — execute Dune slot N4-S2 (exactly one application search/function run):**

```sh
python3 backend/manage.py issue97_notte_cohort --execute-slot 2 \
  --database '<confirmed_disposable_db_identity>' \
  --terms-file '<operator_terms_path>' \
  --admission-file '<signed_admission_path>' \
  --custody-directory '<restricted_custody_path>'
```

**Step 6 — prepare Dune reconciliation evidence:**

```sh
python3 backend/manage.py issue97_notte_cohort --prepare-reconciliation 2 \
  --database '<confirmed_disposable_db_identity>' \
  --terms-file '<operator_terms_path>' \
  --reconciliation-file '<dune_evidence_path>' \
  --custody-directory '<restricted_custody_path>'
```

**Step 7 — sign and reconcile Dune:**

```sh
python3 backend/manage.py issue97_notte_cohort --reconcile-slot 2 \
  --database '<confirmed_disposable_db_identity>' \
  --terms-file '<operator_terms_path>' \
  --reconciliation-file '<signed_dune_reconciliation_path>' \
  --custody-directory '<restricted_custody_path>'
```

**Step 8 — final reconciliation/report:** use the reviewed `inspect-target`/ledger/evidence checks and the N4 reconciliation requirements; do not run a batch command, extra slot, or remaining-cohort command. N4’s remaining schedule has no command here.

**Blocking conditions for these commands:**

- No current JustWatch cohort receipt / account auth: `BLOCKED_RUNTIME_AUTHORIZATION`.
- No T0/clock/source terms/provider gates/allowlist binding: `BLOCKED_EXTERNAL_EVIDENCE`.
- Remote pinned function/version/origin/published state unverified: `BLOCKED_REMOTE_FUNCTION`.
- Current quota/billing/zero incremental paid cost not proven: `BLOCKED_BILLING`.
- No confirmed disposable DB identity or pending migrations: `BLOCKED` (target readiness).
- SDK/local code mismatch: `BLOCKED` (pinned SDK).
- Any output-schema/accounting/custody failure: stop; do not retry.

No auto-approval, no shell expansion of secrets, no `--execute-slot 1 && --execute-slot 2` batch, no `--execute-slot 2` before the slot-1 checkpoint, no `--execute-slot 3`, and no Batch B command. If the first-slot outcome is unknown, stop; do not proceed to Dune.

## 14. Expected accounting results for Inception then Dune

### 14.1 Per-title and batch expected counters

| Counter | Inception | Dune | Batch total | Status |
|---|---:|---:|---:|---|
| Application searches (`GetSearchTitles`) | 1 | 1 | 2 | Expected, not observed |
| Broker API calls | 3 | 3 | 6 | Expected, not observed |
| Function runs | 1 | 1 | 2 | Expected, not observed |
| Upstream searches | 1 | 1 | 2 | Expected, not observed |
| Credits | 1 | 1 | 2 | Expected per reviewed admission counters; billing UNKNOWN |
| Retries | 0 | 0 | 0 | Required |
| Additional calls | 0 | 0 | 0 | Required |
| Rejected invalid external requests | 0 | 0 | 0 | Required |
| Session/compute units | 1 function run | 1 function run | 2 function runs | Expected; actual duration/compute UNKNOWN |
| Separate creation calls | 0 | 0 | 0 | Required; any extra is a contract violation/stop |

Broker call sequence per title (exact code order):

1. `GET /functions/09303f5b-32b0-4fc3-8ae9-332838cbc53b` — metadata.
2. `POST /functions/09303f5b-32b0-4fc3-8ae9-332838cbc53b/runs/create` — run creation; returns `run_id`.
3. `POST /functions/09303f5b-32b0-4fc3-8ae9-332838cbc53b/runs/{run_id}` — run start; returns the result.

Any fourth call, any status poll, any extra attempt, or any different method/path is outside the verified sequence and is a hard stop. N2’s “3 calls per search slot (metadata/init/status)” is a generic description; the third call in the reviewed code is run start, not a status poll.

### 14.2 Expected DB ledger balances

On a clean disposable target before execution:

- 0 cohort attempts/runs/broker calls/captures/reconciliations for the two ordered digests; no orphan reservation/checkpoint; no duplicate admission.

After a clean Inception slot:

- 1 experiment attempt for slot 1; 1 cohort run; 3 broker-call rows with ordinals 1–3 and unique `(attempt, ordinal)`; 1 capture; 1 reconciliation; no unknown/outstanding broker outcome; no upstream-awaiting-reconciliation; no orphan/unreconciled reservation.

After a clean Dune slot:

- 2 experiment attempts (one per slot); 2 cohort runs; 6 broker-call rows (3 per attempt, ordinals 1–3 within each attempt); 2 captures; 2 reconciliations; no unknown/outstanding broker outcome; no upstream-awaiting-reconciliation; no orphan/unreconciled reservation; no duplicate admission.

The reviewed `inspect-target` accounting fields to check include `cohort_attempts`, `cohort_reconciliations`, `cohort_captures`, `cohort_broker_reservations`, `cohort_broker_unknown_outcomes`, `cohort_upstream_awaiting_reconciliation`, `cohort_owns_target`, and per-attempt/ordinal broker reservations. After a clean batch, historical 3-per-title broker rows are expected and accounted; “no orphan/unreconciled reservations” means zero unexplained, unreconciled, or duplicate entries — not zero historical broker rows. Ordinary refresh/Stage D must not consume the cohort grant; any ordinary refresh that would consume it is a stop.

### 14.3 Reservations/checkpoints and first-slot gate

- Each title has its own reservation and checkpoint; the first slot must reconcile and be accepted before the second slot starts.
- Unknown transmission outcome after a durable reservation stops the run; it does not retry and does not start the second slot. Reconciliation must determine whether the reservation was transmitted and whether the remote state is accounted for before any disposition.
- No partial retry; no “resume from step 2” that reuses an ambiguous attempt without reconciliation.
- Expected application searches 1+1=2; expected broker calls 3+3=6; expected function runs 1+1=2; expected upstream searches 1+1=2; retries=0; additional calls=0; rejected invalid requests=0; no extra titles/seasons/pagination/fallback.
- These are expected implementation counters. They are not verified billing units. Billing/quota remain `UNKNOWN / BLOCKED` until current evidence is provided.

---

## 15. Reconciliation requirements between first and second slots

### 15.1 Before Inception is accepted

Inception must produce, and an independent reviewer must accept, all of the following before Dune may start:

1. Exact typed identity: Inception / movie / 27205 / 2010 / NL; scope `movie-27205-nl`; request digest `ee850ff3a768d81bd83f7a88cccfd09328223e80149fb43a2a76630c0b8845be`; no wrong title/year/provider/class/market.
2. Sanitized artifacts and raw custody references: one Notte capture/reconciliation; first-party E-C1/E-C2 artifacts (if separately authorized) with their own digests; no raw payloads in sanitized evidence; deterministic sanitizer records.
3. Digests: final manifest/admission/reconciliation hashes; per-artifact SHA-256; raw manifest hash; sanitized digest; custody ledger entry; no digest mismatch.
4. Accounting: one attempt, one function run, 3 broker calls, 1 upstream search, expected credits or an approved billing disposition; reservation/checkpoint status; no unknown/outstanding broker outcome; no upstream-awaiting-reconciliation; no orphan/unreconciled reservation; no duplicate admission; no ordinary refresh consuming the grant.
5. Counters: application 1; broker 3; function 1; upstream 1; credits expected 1 (or approved disposition); retries 0; additional calls 0; rejected invalid external requests 0; no paid spend; no paid fallback; no extra titles/seasons/pagination.
6. Source authorization/grant remaining: receipt still valid and bound; no grant overrun; no grant consumed by ordinary refresh; no disabled/missing source; no new grant needed without owner approval.
7. Stop condition: no unresolved stop condition; no timeout/unknown transmission; no quota unknown/exhausted; no budget overrun; no custody/integrity failure; no output-schema rejection.
8. Original timestamps/freshness: observed_at/completed_at, clock offset/uncertainty, expanded span, slot bounds; evidence not stale; expiry recorded.
9. Pinned identity unchanged: full SHA `378b8008...`; SDK `1.10.20`; function ID/version/origin; T0 unchanged or re-approved; DB identity unchanged; admission/terms/custody unchanged or re-approved.
10. DB state: migrations 0022 applied/pending empty; ledger identity; no production/retained writes; disposable target still isolated; no unexpected rows/locks/orphans.
11. Evidence expiry: all evidence within its expiry; no stale/contradictory evidence; no expired slot/approval; no R1–R16 rejection.
12. Explicit owner/coordinator checkpoint: named checkpoint, time, scope, acceptance/rejection, and the exact conditions for proceeding to Dune. N4 X7 requires Inception reconciliation before Dune; N4 X9 requires runtime authorization; N4 O8 requires a separate decision to proceed.

If any item fails, the first slot is not accepted. Dune does not start. The failure is recorded; no partial retry; no catch-up; no scope expansion.

### 15.2 Dune execution and final reconciliation

- Dune may start only after the Inception checkpoint. It uses its own reservation/checkpoint and separate evidence; it must not reuse Inception’s reservation or append to its evidence as if it were one artifact.
- Final reconciliation after Dune must repeat the same checks for Dune and the batch: 2 application searches, 6 broker calls, 2 function runs, 2 upstream searches, expected 2 credits (or approved disposition), 0 retries, 0 additional calls, 0 rejected invalid external requests, 0 paid spend, no extra titles/seasons/pagination/fallback, no duplicate admission, no orphan/unreconciled entries, no grant overrun, no production/retained writes.
- Final reconciliation must also confirm first-slot evidence and custody were preserved and not altered; final digests/ledger balances; source authorization/grant remaining; original timestamps/freshness; pinned identity unchanged; DB state; evidence expiry; and the final owner/coordinator sign-off point.
- If any final item fails, the batch stops; no eligibility/accuracy claim is made. The frozen 0/15 and UNKNOWN statuses remain unless independently justified.

### 15.3 What reconciliation does not authorize

Reconciliation is not authorization to expand scope, renew authorization, create a new grant, change T0, change the cohort, retry a failed attempt, or touch a retained/production database. It only records whether the already-approved exact slot is accounted for. Any scope/grant change requires a new owner approval.

## 16. Stop conditions and recovery procedures

### 16.1 Stop conditions (any one stops; do not retry to continue)

1. Preflight failure: revision/worktree, disposable identity, migration/pending state, source/grant, receipts, quotas/billing, custody, T0/clock, owner approvals, output schema, or evidence-directory checks fail.
2. Expired or future-dated observation; evidence past `evidence_expires_at`; stale source terms; expired slot/approval; clock uncertainty >5s or span >10 minutes.
3. Contradictory or unverifiable evidence; wrong title/TMDb/year/provider/child/offer class/country; wrong order; duplicate/concurrent execution; exclusive ownership conflict; reservation/checkpoint conflict; duplicate admission.
4. Source disabled/missing; canonical JustWatch source unavailable; legacy/global Notte substitution; pinned function/version/origin mismatch; SDK mismatch; remote behavior/version/auth/published state unverified; auth failure; credential missing/revoked/invalid.
5. Quota unknown/exhausted; budget overrun for application/broker/function/upstream/credit/session/compute; any paid spend possibility; any purchase/rental/channel/paid fallback; any retry/redirect/pagination/season/fallback/polling expansion; any extra broker/function/upstream call; any status poll or different path.
6. Timeout; unknown transmission outcome; accounting mismatch; ledger/orphan/reservation/checkpoint anomaly; custody/integrity/digest failure; output-schema rejection; provider/first-party blocker; stop-loss.
7. Any indication of production/retained writes or contamination; any retained/production connection; any inability to prove disposable target; any request outside NL/search; any attempt to use a broader credential.

On any stop: freeze the row/scope; do not retry; preserve raw/sanitized evidence and logs; revoke or leave the grant disabled; notify owner and independent reviewer; reconcile reservation/checkpoint and external transmission before anything; inspect both slots; quarantine the material; record stop reason, timestamps, clock, attempt serial, ledger entry, and digests. Do not close the batch or claim eligibility.

### 16.2 Recovery rules

- Stop first. Preserve evidence and logs. Never blind retry, never replay a paid/retried request, never recreate a database to hide an unknown transmission, and never use a broader credential or another function/provider.
- Reconcile the reservation/checkpoint and external transmission state before any recovery action. If the outcome is unknown, treat the remote call as potentially spent/occurred; do not assume it did not happen. A local DB reset or recreation does not prove otherwise.
- Revoke/leave disabled the Notte grant; rotate/revoke the credential on any suspicion or unauthorized use; restore least privilege only with owner approval.
- Inspect both slots and the ledger; identify the first inconsistency; quarantine affected evidence; record the recovery plan. Do not use the second slot to compensate for the first.
- Only separately authorized owner recovery may proceed. N5 recovery does not expand scope, renew authorization, change T0, change the cohort, or close the incident.
- Recreate the disposable database only if safe and approved: stop/revoke, confirm disposable identity, preserve evidence, terminate connections, drop/recreate or restore a disposable-only backup, reapply migrations through 0022, re-run preflight, recreate empty ledger/admission/custody references, verify no retained/production connection. If external transmission may have occurred, reconcile with the provider/JustWatch ledger before any retry. If a retained/production database is affected or could be affected, stop and escalate to the database owner; N5 has no production/retained rollback authority.
- Do not restore, roll back, merge, deploy, or close any production/retained state. Do not make unsupported claims about remote state, billing, quota, or evidence.

### 16.3 Stop-loss

Any paid spend possibility, any extra/unapproved call, any auth/credential compromise, any custody/digest failure, any unknown transmission outcome after a paid-capable path, or any production/retained contamination is a stop-loss: stop, preserve, revoke/leave disabled, reconcile, and escalate. No recovery path may retry to “avoid” the stop-loss.

---

## 17. Sanitized evidence output locations (proposed; no files claimed created)

No evidence has been collected. N4 `evidence_collected=false`, `live_requests_executed=0`, `production_writes=0`, `database_writes=0`. The paths below are proposals only; no actual files exist from N5. N4’s manifest/runbook remain at their existing paths; N4 outputs are referenced, not recreated.

| Purpose | Proposed location (owner/access controlled) | Contents / rules |
|---|---|---|
| Raw custody | `/secure/issue97-custody/20261208/n4/raw/` (owner-controlled, outside repo; encrypted, write-once, 0700/0600 as approved) | Raw Notte and, only if separately authorized, raw first-party/JustWatch captures; no secrets; raw manifest; SHA-256 per artifact; append-only chain; deletion certificate. If raw capture is not separately authorized, this location stays empty. |
| Notte sanitized evidence | `docs/audits/issue97/n4-evidence-20261208/notte/Inception/` and `.../notte/Dune/` (or an approved separate evidence store with different access) | Sanitized per-title Notte evidence only; schema, typed identity, counters, digests, clock/span, classification, review status, retention deadline; no raw payloads/secrets/PII/IP/device/private URIs; deterministic sanitizer records. |
| N4 first-party proposed evidence (separate from Notte) | `docs/audits/issue97/n4-evidence-20261208/first-party/Inception/` and `.../first-party/Dune/` (owner/access-controlled; separate from Notte) | E-C1/E-C2 and E-C3 first-party sanitized evidence only; exact allowlist path/native identity/class, observation UTC, clock/span, negative evidence, review status; no authenticated playback/purchase/login; N4 proposed, not collected. |
| Reports | `docs/audits/issue97/n4-evidence-20261208/reports/` | Slot/report records, reconciliation reports, stop records, accounting/ledger summaries, N4 references; no secrets/raw payloads; review status. |
| Event log | `docs/audits/issue97/n4-evidence-20261208/event-log.jsonl` (hash-chained/append-only) | Ordered attempt/checkpoint/stop/reconciliation events with attempt serial, UTC, ledger references, digests; no secrets; no silent rewrites. |
| Digests | `docs/audits/issue97/n4-evidence-20261208/digests/` | SHA-256 per raw/sanitized artifact, raw manifest hash, manifest/admission/reconciliation hashes; self-hash omitted where self-referential; ledger records final hashes. |
| N4 source outputs | Existing N4 manifest/runbook/pinned packet paths | Reference only; N4 proposed, not evidence; no copy of raw payloads. |

**Redaction/separation:** sanitized evidence must not contain cookies/session tokens/authorization headers, personal data, IP addresses, device identifiers, private offer URIs, internal account data, full raw HTML/JSON, unredacted provider headers, or any raw payload. Use the deterministic N4 sanitizer; if redaction is not deterministic, quarantine and do not publish. Raw and sanitized storage must have different access. No secrets in any path, name, log, event record, or digest label. Retention: raw first-party max 7 days from slot start; JustWatch/app max 14 days from receipt; raw hard deletion max 30 days post-audit; sanitized max 30 days from final review; earliest of those and stricter source terms; deletion certificate required. No retention beyond 30 days post-audit.

**N4 first-party proposed location is separate** from the two Notte searches and from the N4 manifest/runbook. N4’s proposed slots do not grant first-party capture authorization. N4 X1–X9 and N3 gates remain blocked.

---

## 18. Exact owner approval requests

Each approval below is separate. Approving one item does not approve another. This packet is unsigned; no approval has been granted. The owner must sign a separate operational authorization; this packet does not sign, issue, activate, renew, or grant anything.

| ID | Approval requested | Related gate/blocker | What it unlocks | What it does **not** authorize |
|---|---|---|---|---|
| A1 | Accepting that the named blockers remain resolved or are explicitly accepted; no blanket waiver | N4 B1–B10, U1–U12; N3 gates | A documented blocker disposition for review | Execution, scope, T0, or any authorization |
| A2 | Exact reviewed revision `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1` | N1/N2/N4 baseline | Re-review at that revision only | Later commits, scope, execution |
| A3 | Disposable DB identity and migration-0022 readiness on a newly created/independently confirmed disposable DB | N4 X4; N0 source gap; item 2 | Disposable-only migration/preflight on that DB | Production/retained DB, rollback, retained writes |
| A4 | Frozen cohort C02/C05 and full ordered request digests (`ee850ff3...`, `5084750f...`, proposal `e6db5f59...`) | N4 X2/X3; item 3 | Exact-scope review/recomputation | Extra titles, Batch B, retries, scope expansion |
| A5 | N4 fresh T0, absolute half-open 30-minute slots, contemporaneity, clock evidence, packet expiry | N4 X6; item 11 | Binding T0 after signing/preflight | Changing T0 later, rollover, execution before approvals |
| A6 | N4 provider schedule and first-party capture procedures (E-C1/E-C2/E-C3; 60s/domain; one GET/scope; negative evidence) | N3 N1–N11/P1–P11/R1–R11; N4 X1–X8 | First-party plan review | Capture, playback, purchase, login, extra scopes |
| A7 | N3 provider gates N1–N11, P1–P11, R1–R11 resolved/pruned (33 gates) | N3; N4 B2; item 10 | Release of selected first-party scopes | Other providers/classes/markets; playback; paid actions |
| A8 | N4 X1–X9 and N4 O1–O10 approvals; current JustWatch runtime receipt (X9) | N4 overall; item 12/13 | Exact-scope execution review | Remote function/version verification by assertion; other scopes |
| A9 | Pinned SDK `1.10.20`, remote function `09303f5b-...`/`v20261201_085723`/`https://api.notte.cc`, and remote behavior/version/auth/published-state verification | N4 X9; item 4; §4.3 | Use of the pinned function if independently verified | Assuming old `v20261124_150434`/`fe1b97b6...`; unverified remote use |
| A10 | Current quota/billing/free-tier evidence and billing units; current timestamp/source; zero incremental paid cost | N4 X9/U5; item 5/6 | Billing reconciliation; zero-cost condition | A different account/plan, numeric quota inference, paid fallback |
| A11 | Zero incremental paid spend for both calls; no paid fallback/paid variant; no purchase/rental/channel spend | Item 6; N2 | Policy ceiling/proof obligation | Any paid path, extra spend, retrospective spend |
| A12 | Separate application/request, broker, function, upstream, credit, session/compute, and creation/execution budgets; per-title and batch ceilings; denied budgets | Items 5/6/14; N4 X8 | Budgeted execution review | Global ceilings as batch allowances; unrelated counters as budget |
| A13 | Pacing/concurrency/ordering/timeout/retry/redirect/pagination/season/fallback/telemetry restrictions, including 60s per provider domain and serial first reconciliation | Item 7; N3 N8; N4 X7 | Exact-scope runtime review of pacing/ordering | Changing limits, retries, fallback, Batch B |
| A14 | Credential custody: `NOTTE_API_KEY` reference only; owner supply; least privilege; secure storage; no logs/commits/transcripts/notes; redaction; references vs secrets; revocation/rotation; fail-closed | Item 8; N1; N4 X5 | Credential-handling review | Disclosing values; broad keys; other credentials |
| A15 | Raw/sanitized evidence custody, retention/expiry, independent review, chain of custody, permitted capture restrictions, output locations | N4 custody; item 9/17 | Evidence-collection review | Raw captures not separately authorized; retention beyond 30 days; publication without review |
| A16 | Source permissions/current dated terms for NL Netflix, Prime Video, Rakuten TV; extraction/retention/publication; canonical JustWatch source; no legacy/global Notte substitution | N3 gates; N4 X1/X9; item 12 | Source-permission review | New source scopes, legacy function, production source changes |
| A17 | First-party capture as a separately authorized scope (not part of the two Notte searches) | N4 S1/S2; item 10 | First-party capture review | Notte execution; playback/purchase/login; other titles |
| A18 | Exact preflight commands (P1–P20) and exact execution command sequence (§13), including operator/signing steps and checkpoint | Items 12/13; N4 X4/X9 | Approved command review | Auto-approval; batch/extra slots; retained/production writes; secret printing |
| A19 | Expected accounting 2/6/2/2, 0 retries/additional/rejected; per-title reservations/checkpoints; DB ledger balances | Item 14/15; N4 X7 | Accounting review | Changing expected counts; retry to fix mismatch; second slot before first reconciliation |
| A19b | Reconciliation and first/second-slot checkpoint approval: Inception outputs/artifacts/digests/custody, accounting reservation/checkpoint status, no extra broker/function/upstream requests, counters, grant remaining, no paid spend, no stop condition, timestamps/freshness, pinned identity, DB state, evidence expiry, explicit owner/coordinator checkpoint; Dune may not start until accepted; final reconciliation after second | Item 15; N4 X7/X9 | Reconciliation review | Partial retry; scope expansion; starting Dune before acceptance; using reconciliation as new authorization |
| A20 | Stop conditions and recovery procedures, including stop-loss, unknown transmission outcome, disposable-only recreation, no production/retained rollback | Item 16; N4 B10 | Recovery review | Blind retry; scope expansion; renewed authorization; production rollback |
| A21 | Sanitized evidence output locations, redaction, retention/expiry, deletion certificates, independent review | Item 17/18; N4 custody/retention | Output-location review | Raw capture, retention beyond 30 days, publication without review |
| A22 | Packet expiry and owner-approved T0; no rollover; N4 old expired approval not reusable | Item 11; N4 X6 | Timing review | Treating preparation/observation as current; old approval reuse |
| A23 | Explicit two-title scope: exactly Inception then Dune, 2 searches, 6 expected broker calls, 2 function runs, 2 upstream searches, 0 retries; no extra titles/seasons/pagination/fallback | Item 1/3/14; N4 initial batch | Scope review | Batch B, out-of-panel titles, seasons, expansion |
| A24 | Offline packet completeness and readiness disposition: `BLOCKED_PENDING_EXTERNAL_EVIDENCE`; no owner approval granted | Item 20 | Independent review of this packet | Treating readiness as authorization; issuing/signing/activating |

**What can proceed offline:** local read-only inspection, code/migration review, digest recomputation on the pinned proposal (with dependencies), documentation, evidence-design review, and preparation of unsigned material. **BLOCKED_PENDING_EXTERNAL_EVIDENCE:** remote function/version/auth/published state, current quota/billing, current JustWatch receipt/account, disposable DB identity/migration verification, provider gates, T0/clock/allowlist, first-party source terms, owner approvals, and any execution/capture. **BLOCKED_RUNTIME_AUTHORIZATION:** no current runtime receipt/authorization. **BLOCKED_REMOTE_FUNCTION:** remote function/version/origin/published state/behavior unverified. **BLOCKED_BILLING:** current quota/billing/zero-cost proof absent.

---

## 19. Requested vs effective model/provider/reasoning routing

Orca launch is a Pi agent with no explicit model or effort override. Orca reports requested model `null`, effective model `null`, and effort `null`. If actual Pi provider/model/reasoning cannot be verified from Orca, the actual value is `UNKNOWN`; it must not be invented.

| Source | Reported value | Status / note |
|---|---|---|
| Orca launch | Pi agent; no explicit model/effort override; requested model `null`; effective model `null`; effort `null` | Launch configuration only; not a provider attestation |
| Orca-reported effective route (N4 Appendix D) | model_id `nousfree/upstage/solar-mini4:free`; provider `omniroute`; reasoning level `off`; Orca app `1.4.294`; agent session `8d1e9833-594f-4a77-a4ae-2b10493ccae7` | N4 runtime-reported, not independent; conflicts with Orca’s null requested/effective report; not verified from Orca |
| N2 operating-terms header | effective model `ag-gemini-3.5-flash-lite` via `omniroute` | N2's own report; conflicts with N4/Orca; not used for source evidence |
| Original N5 assignment (context) | GPT-6.2 Sol / High with fallbacks | Assignment mismatch with current owner-selected Pi-without-model; record only; no model fallback inside N5 unless separately verified and authorized |
| Actual N5 Pi provider/model/reasoning | **UNKNOWN** | Not verifiable from Orca in this packet; no claim; does not affect the authorization verdict |

This routing does not affect the authorization verdict. No model fallback is included in this N5 preparation. N4/N2/N1 route descriptions are not used as evidence about any source.

---

## 20. Final status fields and packet verdict

```text
authorization_status=UNSIGNED
execution_authorized=false
live_activation_authorized=false
paid_spend_authorized=false
maximum_incremental_paid_spend=0
initial_batch_size=2
scope_expansion=false
retained_database_untouched=true
production_database_untouched=true
no_live_execution=true
eligible_comparisons=0/15
title_coverage=0/15
accuracy=UNDEFINED
issue_103_mappings=UNKNOWN
packet_verdict=BLOCKED_PENDING_EXTERNAL_EVIDENCE
offline_packet_completeness=COMPLETE_FOR_PROPOSAL
readiness_verdict=NOT_READY_FOR_OWNER_OPERATIONAL_APPROVAL
owner_approval_status=NOT_GRANTED
```

**Packet verdict:** `BLOCKED_PENDING_EXTERNAL_EVIDENCE`. This is the honest verdict because N1/N2 remote/quota evidence is unknown, N4’s X1–X9/provider gates/T0/allowlist/first-party source terms are blocked, and no independently confirmed disposable database identity or current runtime receipt exists. `READY_FOR_OWNER_OPERATIONAL_APPROVAL` is not claimed, and this readiness verdict is not authorization.

**Offline packet completeness:** `COMPLETE_FOR_PROPOSAL` — this packet addresses all 20 required items and records every block, unknown, source gap, and owner decision; N6 corrections F1/F3–F9 have been applied. It does not make operational readiness complete. N4’s remaining schedule is out of scope. No evidence was captured, no credential was disclosed, no signing/issuance/activation/renewal occurred, and no live execution or retained/production write occurred **during N5/N4 preparation**. N2’s historical live probes and evidence are prior, separate, outside this batch, and not current authorization. No evidence was captured, no credential was disclosed, no signing/issuance/activation/renewal occurred, and no live execution or retained/production write occurred **by N5/N4/N1/N6**.

**Signature:** **NONE — UNSIGNED.** No owner approval, key, HMAC, timestamp, or signature is attached. The owner must issue separate operational authorization after resolving the blockers above.

---

## Source register (references and hashes)

| Artifact | Path / reference | SHA-256 / note | Use in this packet |
|---|---|---|---|
| Baseline | `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1` | `qs-ops-n1/n2/n3` verified at this SHA; `qs-ops-n0` migration present at recorded hash but baseline/report/DB identity unverified/source gap | Reviewed revision |
| N1 | `qs-ops-n1/docs/audits/issue97/notte-account-readiness-20261207.md` | `8d5844f1d0891c8b66c61b74111469642b61ea729b7dddfa7a3d7c0b8c48de6a` | SDK 1.10.20; no credential/account; remote conflict; account UNKNOWN |
| N2 | `qs-ops-n2/docs/audits/issue97/notte-billing-operating-terms.md` | `a73e23f0ecf38dec698b26670c903daf42506bad7b44356e81f316a837cfb906` | Billing taxonomy; historical probes; batch mapping mismatch (*The Godfather* / *Breaking Bad*, not Inception/Dune) |
| N3 | `qs-ops-n3/docs/audits/issue97/stage-e-nl-provider-verification-runbooks.md` | `5f124ae3a9571380ddb13bdd0a0482ba0c5de1efe627bc286f82af0a6820d8b7` | Provider procedures; 33 gates; 60s/domain; one GET/scope; negative evidence |
| N4 manifest | `qs-ops-n3/docs/audits/issue97/n4-fresh-capture-manifest-20261208.json` | `251338e142208cc7d65f8fe7ca8fa60b475331bd09ed268cb8f8c9430ce25bc9` | Cohort/scopes/digests/plan/gates/blockers/unknowns/custody/model route |
| N4 runbook | `qs-ops-n3/docs/audits/issue97/n4-fresh-capture-runbook-20261208.md` | `f77da6a8a40566aa58f90406864a31efd5dad5173885fa7eaf7affb65747cf12` | Preflight/reconciliation/stop/retention/procedure |
| Pinned Stage E packet | commit `f929c4b96ddc5e1da48377c6d7f323585ff4fc0c`, `docs/audits/issue97/stage-e-nl-evidence-packet.md` | `e77fc0e17f911d0a2523a7bf7e3547b3f3658ca24bd6d5533ab314469041b3c3` | Frozen 15-row context; reuse, not re-collect |
| Batch A plan | `docs/audits/issue97/stage-e-batch-a-plan.md` | `7b3f4f4aa59894944386dd87c86bbb882c45ea27badec0b515143985461ddd7d` | Expired 2026-12-02 slots; BLOCKED |
| Authorization request | `docs/audits/issue97/stage-e-authorization-request.md` | `10640ce4abbc5e8bd5714510d4924b58cac45cdae21f22d73cf2464bc5c0d045` | Batch A/B ceilings; execution pending |
| Cohort proposal | `docs/audits/issue97/notte-cohort-proposal-20261205.json` | `2ea023280fa931cfede589a0cdfc47b909d59eb90e22e949e53019c30e14ffd8` | Function/SDK/policy/budgets/ordered digests |
| Frozen cohort | `docs/audits/stage2b/nl_pilot_cohort_20261122_v2.csv` | `abcbb06161a5afc5896b507d4f1b1bf1c4fb9831d72973ed2be47487eb17d40b` | 15-title cohort; C02/C05 |
| Frozen panel | `docs/audits/issue97/stage-e-candidate-matrix.csv` | `ac1d37ecf5713e76ef7a146b2f9847e2312050890e769d2fa570ab3e46a4891d` | 15 rows / 7 pairs / 2 controls; 0/15 eligible |
| N0 migration | `qs-ops-n0/backend/availability/migrations/0022_issue97_notte_cohort.py` | `1f580009c6df1087f81b3f4b7974351f157b8f529e8f49d53893f53676a25cfc` | 0022 shape; N0 DB evidence gap |
| N0 report | No artifact found | Source gap | `n0_reconcile_1796641398` / 0022 verification unconfirmed |

**No N0 reconciliation artifact, no N0 terminal migration report, and no N0 database identity artifact were available in the accessible worktrees.** This is a source gap; N1/N2/N3/N4 were not substituted for it.

---

**End of N5 packet. UNSIGNED. NO AUTHORIZATION GRANTED. BLOCKED_PENDING_EXTERNAL_EVIDENCE.**