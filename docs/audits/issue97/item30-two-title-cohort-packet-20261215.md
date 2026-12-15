# Item 30 — Two-title cohort packet (PREPARE ONLY, NO RUN) — 2026-12-15

**Verdict: `READY_FOR_CHATGPT_REVIEW` / `overall_readiness=BLOCKED` / `execution_authorized=false`.**
This packet prepares execution; it does not execute. No invoke, no spend, no
push/PR/merge for this packet. Live collection stays **DISABLED** until every
gate in §7 is satisfied and separately approved/signed.

## 0. Provenance & placement
- Packet base code: `origin/master` `0f25c5ffa4b4882af5cf9c5324db2a291927e656`
  (pin verified there: `NOTTE_FUNCTION_ID=0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963`,
  `NOTTE_FUNCTION_VERSION=v20261213_135620`).
- This packet file lives in kelp (`audit/97-phaseB-u1-probe-packet` @ `0bbe81c`,
  clean) to avoid colliding with live workers: U1 `ctx_7d759df94d2b` still
  working in shovelnose @ `f29bb03`; canary `ctx_0d8d8a5de8a9` settled in tang
  @ `3090ffc8` (clean). Packet assembly touched no live worktree.
- Honesty note on canary reuse: tang canary evidence (`/tmp/issue97-canary/`,
  runner sha256 `42c46a53…`) shows a Dec-14 2/2 pass (Inception tm92641/27205,
  Dune tm305113/438631, NL) — but the worker found it **pre-existing** (evidence
  timestamps predate dispatch; 2 attempts already spent). This packet does
  **not** claim a fresh canary pass and does not re-run it. New attempts need
  fresh authorization counting those 2.

## 1. Frozen scope (exact)
`SCOPE_IDS=("movie-27205-nl","movie-438631-nl")` — Inception (2010, TMDb 27205)
then Dune (2021, TMDb 438631), country NL, `GetSearchTitles`, ordered,
exactly two slots. `MAX_ATTEMPTS=2`, `CALLS_PER_ATTEMPT=3` (GET + create + run),
`MAX_BROKER_CALLS=6`, `maximum_retries=0`. Proposal pin in code:
`PROPOSAL_SHA256=cd30425d5b1c6c9a9343907c48870e40db820cad16c5e126df2fb48c21986fd4`
(`FULL`); FEASIBILITY digest in the qs-ops line differs (`b895354f…`) — **recompute
at execution time from the executing HEAD; do not copy stale constants.**
Request digests (proposal JSON @kelp HEAD, verified): Inception
`ee850ff3a768d81bd83f7a88cccfd09328223e80149fb43a2a76630c0b8845be`, Dune
`5084750f4a1423099805b2d99f866dc3578c13a401de1801ebd21f76a211ff81`.

## 2. Target (verified read-only)
Function `0c57b182…`/`v20261213_135620` (only version), active, `source=python-sdk`,
`self_healing=false`, `schedules=[]`, `required_secrets=[]`. Source: browser
session `proxies=True, solve_captchas=True`, one `goto` + one in-page `fetch`
POST per invoke; **no LLM call in code path**, no retry loop. Usage baseline:
free, `total_cost=$0.0103` (1 prior smoke invoke), `balance_amount=$5.9095`,
`topup_limit_amount=$5.9198`, `is_usage_limit_exceeded=false`, 0 active runs.

## 3. Pricing for the cohort (no run)
Measured smoke invoke: $0.0103 (proxy $0.0100 ≈97%, browser $0.0002,
function $0.0001, LLM $0.0000), ~2.9s, 1 MB proxy rounding floor.
| Scenario (both titles) | Cost | vs $0.50 cap |
|---|---|---|
| Expected (2× smoke shape) | ~$0.021 | PASS |
| Realistic (proxy ≤5 MB/invoke) | ~$0.099 | PASS |
| HIGH packet worst (120s, 20 MB) | $0.394 | PASS (tight) |
| Time-meter cap only (15 min ×2) | $0.030 | PASS |
Authorize/keep **$0.50 total cap**; stop on any slot delta breaching it.

## 4. Code contract (from executing HEAD — re-verify at run time)
- `proposal()` / `batch_policy()` / `proposal_sha256(chosen)` — frozen policy + digests.
- `review()` — validates terms (checked_at freshness ≤1h, database, custody,
  revision, review sha, intervals, counters, paid checks) then `verify()` HMAC admission.
- `CohortSlot` / `execute()` / `reconcile()` — per-slot: reserve → 3 broker calls →
  project (status=closed **and `session_id is None` required**) → reconcile actuals.
- `open_custody()` — mode-0700 dir outside git, sealed originals 0600, digest check.
- Management command `issue97_notte_cohort`: `--inspect-target`, `--prepare-admission`,
  `--execute-slot N`, `--prepare-reconciliation N`, `--reconcile-slot N` (+ `--milestone`).

## 5. Disposable target procedure (E3, engineering — not yet executed)
1. Ephemeral Postgres (`scripts/test-backend-isolated.sh` pattern): create DB,
   migrate to leaf incl. `0022_issue97_notte_cohort`, verify `_confirmed_database`
   identity bound, empty `AvailabilityExperiment/Attempt/Outcome`, `AvailabilityNotte*`,
   `JustWatchRequestBudget`, `COUNTERS` zeroed, `_source/_queue_blockers/_run_locks/
   _identity_blockers` clear, autocommit check. Destroy after; never production.
2. Custody: `mktemp -d` chmod 0700 outside repo; `open_custody`; record `custody_sha256`.
3. Admission: build terms (operator/custodian, evidence ref, intervals ≥5s,
   counters broker=3/function=1/upstream=1 per title, paid evidence) → independent
   sign (outside runner) → `verify()` must pass before slot 1.

## 6. Schedule procedure (E4 — deliberately NOT generated)
Do not stamp a `T0` until §7 gates pass (avoid premature expiry; rev4 expired).
When ready: fresh UTC `T0`, half-open 30-min slots `[T0,T0+30m)` Inception,
`[T0+30m,T0+60m)` Dune, `approval_expiry/evidence_expiry/packet_expiry/retention`,
per-slot `sntp` with `abs(offset)+uncertainty ≤ 5s` (packet arithmetic uses
`offset+uncertainty`; record actual offset+uncertainty), recompute
`schedule_digest`+`packet_digest` after final edits; `execution_authorized=false`
until separately flipped by signed admission.

## 7. Open gates (all must clear; pricing cleared ≠ execution cleared)
- **session_id conflict:** runner requires `session_id is None`; passthrough
  opens a session (smoke run had `session_id` present). Needs provider
  clarification or a verified-compatible function — **hard blocker**.
- **E1:** reviewed JustWatch+Notte source permission + legal + runtime receipt
  (route/manifest/review sha/valid window/probe evidence per `reviewed_permission`).
- **E2:** enforceable $0.50 cap or verified equivalent + current quota/billing +
  `projected/paid_so_far/actual` reconciliation per slot (smoke $0.0103 supports
  affordability; hard cap itself unproven).
- **E3:** §5 disposable execution (prepared procedure only).
- **E4:** §6 fresh schedule at run time.
- **O1:** original timestamps + `TVOD rent/buy` provenance with source URLs/digests.

## 8. Explicit non-actions in this packet
No invoke (Notte or direct justWatch), no spend, no DB writes beyond packet
assembly reads, no push/PR/merge, no schedule stamped, no secrets printed.
Next step needs owner choice: clarify session_id / complete E1–E2 evidence /
authorize execution prep — pricing alone does not authorize running.
