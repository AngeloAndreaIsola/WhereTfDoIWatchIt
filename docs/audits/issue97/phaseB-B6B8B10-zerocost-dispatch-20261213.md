# Phase B — B6 (zero-cost cost_policy) + B8 (quota-aware factory-AI dispatch) + B10 (abstraction justification) + F-B9 (registry-state correction)

- Branch: `audit/97-phaseB-B6B8B10-zerocost-dispatch`
- Base: `origin/master = b3dd3417e56608d54cf6a25527fea555e4b8e4c0` (verified, unchanged)
- Date: 2026-12-13
- Scope: **DESIGN ONLY.** No implementation code, no runtime build, no dependency/image change, no live/probe request, no spend, no push/PR/merge.
- Authorization status: `PHASE_B_APPROVED_WITH_REQUIRED_CHANGES`.
- B7 (independent review) gates Phase C/D. U1 = authorization packet only (no JustWatch POST here).

> This document is a design and acceptance contract. Every claim about existing code is cited `path:line`. Rejected alternatives state why. Interfaces are precise enough for Phase C implementation without re-deriving intent.

---

## 0. Ratified constraints these designs are bound by

1. **Reuse WTDW infrastructure** — `requests` / `BeautifulSoup` / Postgres-as-queue (`RefreshRequest`) / advisory locks / 14-source `SourceRegistry` / scheduler (`refresh_worker` title+catalogue lanes) / permission+budget machinery / refresh service as sole writer / write barriers. **No** Celery/Redis/Valkey/Temporal/Prefect/new platform.
2. **Factory source-independent** architecturally (all 14 registered sources); initial live scope JustWatch-only.
3. **Prefer reuse** — notably `DirectHTTPTransport` for the HTTP path; justify *every* new abstraction vs an existing seam (F-B10 table below).
4. **Admission boundary preserved** — never bypass via `_send`; any self-hosted/local route still passes the same reserve → permission → budget gates.
5. **Keep dormant, do not delete** — Notte cohort / Stage-D / custody machinery, migrations `0019`/`0022`, SDK code paths: isolated/disabled only. Remove overnight SDK (`notte-sdk==1.10.20`, `backend/requirements.txt`) from the **default** runtime image; keep code dormant.
6. **v2 contract = canonical candidate + generic provenance** (de-Notte names where safe); `TransportResponse != normalized envelope`; refresh service remains sole persistence/write path.
7. **Quotas/pacing are independent of zero monetary cost.**
8. **No automatic escalation** on denial (no TLS-impersonation/CAPTCHA/proxy/browser). Denial ⇒ stop + review. HTTP before browser.
9. **Zero-cost** includes credential isolation, egress allowlist, and negative tests (paid/unknown denied).
10. **Generated functions = untrusted code** (full isolation, sandbox, scoped secrets, immutable versions, human promotion).

---

## B6 — Zero-cost `cost_policy` enforcement

### B6.1 Policy shape (reuses existing config convention)

Config lives alongside present settings in `backend/config/settings.py` (the file uses `os.environ.get(...)` throughout, e.g. `:213-243`; e.g. `RAPIDAPI_KEY`, `WATCHMODE_API_KEY`, `RAIPLAY_MAX_HTTP_REQUESTS`). New settings, same convention, defaulted to the zero-cost posture:

```
AVAILABILITY_COST_POLICY_MODE      = os.environ.get("AVAILABILITY_COST_POLICY_MODE", "zero_external_api_cost")
AVAILABILITY_MAX_SPEND_USD         = os.environ.get("AVAILABILITY_MAX_SPEND_USD", "0")
AVAILABILITY_ALLOW_PAID            = os.environ.get("AVAILABILITY_ALLOW_PAID", "0") == "1"
AVAILABILITY_ALLOW_AUTO_FALLBACK   = os.environ.get("AVAILABILITY_ALLOW_AUTO_FALLBACK", "0") == "1"
```

Semantics of `mode = zero_external_api_cost` (fail-closed):
- Permitted work: **local inference**, **subscription capacity the operator already holds**, and **verified-free** endpoints — each only *within authorized capacity*.
- Any provider whose cost status is **unknown is denied** (not assumed free).
- `allow_paid=false` and `allow_auto_fallback=false` are hard gates, not hints.

Deliberately **not** named to mirror any external API field: this is a local policy enum, resolved by one helper (see B6.2 `resolve_cost_policy`), never read ad hoc across the codebase.

### B6.2 Enforcement points (exact seams)

Each existing seam already fails closed; B6 adds a policy *gate* read at that seam, not a new control plane.

| # | Enforcement point | Existing seam (cite) | B6 gate added |
|---|---|---|---|
| E1 | Admission / pre-send reservation | `_reserve()` `backend/availability/sources/justwatch_transport.py:217`; `check_request_budget()` `:174` | Reject before any charge when the selected source/route is paid-or-unknown under policy. |
| E2 | Permission receipt | `reviewed_permission()` `backend/availability/services/source_permissions.py:271`; `ENDPOINTS` `:27`, `INTERMEDIARIES` `:35` | A route not in the reviewed allowlist is already denied; B6 additionally requires the route's cost class ∈ {free, authorized-capacity}. |
| E3 | Transport selection | `get_transport()` `justwatch_transport.py:589` (already "no automatic fallback") + `configured_transport_name()` `:586` | `allow_auto_fallback=false` forbids any future multi-transport ladder beyond explicit single selection. |
| E4 | Egress destination | `post()` endpoint pin `justwatch_transport.py:608`; `ENDPOINTS`/`INTERMEDIARIES` `source_permissions.py:27-42` | Egress allowlist is the reviewed destination set only; a paid endpoint never appears because registry promotion (E5) denies it. |
| E5 | Registry promotion / source enable | `SourceRegistry.register` `backend/availability/sources/registry.py`; `Source.enabled` (`models.py` `Source`) | A source may be enabled only if its default route cost class is free or owner-held capacity; paid metered sources (`streaming_availability`, `watchmode`) are ineligible under `zero_external_api_cost`. |
| E6 | Metered reserve (quota, independent of spend) | `reserve_streaming_availability_call()` `backend/tracker/services/rate_limit.py:599`; `reserve_watchmode_call()` `:612`; `SOURCE_DAILY_LIMITS` `:82`, `SOURCE_MONTHLY_LIMITS` `:129` | **Unchanged.** Cost policy does not disable quota/pacing; it only forbids the paid call in the first place. |

**Quotas/pacing are orthogonal to cost.** `check_request_budget` `:174` already raises `SourceQuotaExceeded(kind="local_budget"|"rate_limit")`; `rate_limit.py` rolling-window monthly caps remain. Zero monetary cost never waives a quota, and a quota block is never the reason a *free* source is considered "paid".

### B6.3 Credential isolation + egress allowlist (zero-cost envelope)

- **Credential isolation:** the zero-cost mode must be satisfiable with **no paid-provider secret present**. If `RAPIDAPI_KEY` / `WATCHMODE_API_KEY` are unset, paid sources must still *deny* (not crash tracebacks that leak config shape). Reuses existing env handling; adds only presence-agnostic denial.
- **Egress allowlist:** the reviewed destination set is `ENDPOINTS` + `INTERMEDIARIES` (`source_permissions.py:27-42`). Per the ratified scope, **JustWatch (`https://apis.justwatch.com/graphql`) is the only initial live egress.** Discovery already pins TLS/DNS (`backend/tracker/services/discovery_http.py:1,85-138`); B6 does not widen it.

### B6.4 Negative tests (acceptance — design targets for Phase C)

All must **deny** under `zero_external_api_cost`, before any egress or spend:

1. Request routed to `watchmode` (`SOURCE_MONTHLY_LIMITS["watchmode"]`) ⇒ deny (paid; even though unmetered locally it is a paid plan).
2. Request routed to `streaming_availability` (`SOURCE_DAILY_LIMITS`, RapidAPI) ⇒ deny (paid).
3. Unknown/unregistered source slug ⇒ deny (registry `UnknownSourceError`, and cost class unknown).
4. `AVAILABILITY_ALLOW_PAID=0` with a provider whose cost class is `unknown` ⇒ deny (`unknown ⇒ deny`).
5. `AVAILABILITY_ALLOW_AUTO_FALLBACK=0` with a transport/route ladder ⇒ no fallback; single explicit selection only (`get_transport` unchanged behaviour asserted).
6. Notte intermediary route without a reviewed `INTERMEDIARIES` receipt ⇒ deny (`reviewed_permission` already returns `None` ⇒ `SourceFetchStopped`).
7. Paid call attempted **after** a prior denial ⇒ still deny (no escalation, no retry); `budget.denied` sticky (`record_request_budget_response` `:201`, `budget.denied` ⇒ `SourceFetchStopped`).
8. Free JustWatch path with `AVAILABILITY_MAX_SPEND_USD=0` ⇒ **allowed** within quota/pacing (proves zero-cost does not break the authorized free path).

### B6.5 B6 — rejected alternatives

- **Per-call cost DB ledger.** Rejected: duplicates `JustWatchRequestBudget` (`models.py`) accounting; spend is policy=0, so a second ledger adds state without a decision it doesn't already make.
- **New “CostPolicy” service module.** Rejected in favour of one `resolve_cost_policy()` helper reading `settings` (per F-B10: the seam is `settings` + existing `permission`/`reserve`).
- **Disabling quota when free.** Rejected: violates ratified constraint 7 (quotas independent of cost).
- **Auto-switching to a paid source when free is exhausted.** Rejected: `allow_auto_fallback=false`; denial ⇒ stop + review.

---

## B8 — Quota-aware factory-AI dispatch (design)

**Scope disambiguation (required).** This is the **factory-AI dispatcher** that routes *code/model-generation tasks* to AI providers under quota — **not** Orca worker dispatch (Orca worker/session lifecycle is out of scope here and unchanged). The dispatch concern is: given a work item, at most one provider attempt per tier, quota-aware, with reset awareness and terminal-stop classification.

### B8.1 Verified provider-ID ledger (evidence, carried forward)

| Provider id | Status | Signal |
|---|---|---|
| `oz-free-hy4-flash-free` | **OK** | healthy response |
| `ag-gemini-3.5-flash-lite` | **OK** | healthy response |
| `deepseek` (free tier) | **429** | rate-limited (retryable-until-window) |
| `seaglass` | **503** | upstream unavailable (retryable) |
| `catalog` | **503** | upstream unavailable (retryable) |

This ledger is the *initial* dispatch allowlist for free work: only `OK`-verified ids are promotion-eligible; `429`/`503` ids are usable only through tier fallback and reset-aware scheduling, never as sole provider.

### B8.2 Classification rule (mirrors `SourceQuotaExceeded` semantics)

Reuse the already-ratified taxonomy in `backend/availability/sources/base.py:76-139` (`SourceQuotaExceeded.terminal`, `kind ∈ {plan_quota, local_budget, rate_limit, unknown}`):

- **Terminal (do not retry):** auth failure (401/403-equivalent), invalid-model/unknown-model, explicit plan-exhaustion. Map to `kind="plan_quota"` / `local_budget` semantics — settle as blocked, not `failed`.
- **Retryable (window):** `429` with a reset hint ⇒ `kind="rate_limit"`; stays pending, **consumes no attempt**.
- **Transient:** `503` ⇒ retry after backoff, bounded.
- **Unknown:** treat as retryable but cap attempts (base.py:94 rationale).

A terminal auth/invalid-model response **must not** be retried across providers either — it is a configuration fact, not a quota fact.

### B8.3 Tier / fallback chain (reset-aware)

- Primary tier = a verified `OK` id (ledger). On retryable failure, fall to next **interchangeable** provider in the same capability tier (providers are interchangeable by capability, not by name).
- **Quota-reset awareness:** a tier provider blocked until `blocked_until` (reuse the `blocked_until`/`_retry_until` pattern, `justwatch_transport.py:201-214`) is skipped, not polled; the dispatcher picks a different tier or defers the work item.
- **At most one attempt per provider per work item per tick**; no interstate loops.
- **No auto-fallback** when `AVAILABILITY_ALLOW_AUTO_FALLBACK=0` — factory-AI dispatch honours the same global policy flag.

### B8.4 Minimal-context packets

Each dispatch packet carries only: work-item id, target file/paths, the precise task, the acceptance command, and the required output contract. No full-repo dump, no secrets. Rationale: reduces token cost (consistent with zero-cost posture) and keeps prompts interchangeable across providers.

### B8.5 B8 — rejected alternatives

- **Retry a terminal auth error on another provider model.** Rejected: invalid-model/key is a config fact; retrying wastes quota and masks the defect.
- **Eager polling of `429` providers.** Rejected: burns quota against an active window; use reset-aware deferral (`blocked_until`).
- **Weighted scoring across providers.** Rejected: adds state/variance; strict tier + reset-awareness is sufficient and matches the "strict priority, not weighted" project doctrine.
- **A new dispatch queue table.** Rejected: Postgres-as-queue already exists (`RefreshRequest`); factory dispatch reuses DB-as-queue, no new broker.

---

## B10 — Abstraction justification (F-B10) + F-B9 registry-state correction

### B10.1 Justification table — every new abstraction vs existing seam

| Proposed new abstraction | Existing seam it could reuse | Decision |
|---|---|---|
| Cost-policy resolver | `settings.py` env convention + `reviewed_permission()` (`source_permissions.py:271`) | **Helper function only** (`resolve_cost_policy`); no new service/module. |
| Zero-cost admission gate | `_reserve()` + `check_request_budget()` (`justwatch_transport.py:174,217`) | **Extend seam in place**; no parallel admission path (constraint 4). |
| Generic HTTP egress for new source | `DirectHTTPTransport` (`justwatch_transport.py:381`) | **Reuse** `DirectHTTPTransport`; do **not** add an equivalent subclass. |
| Provenance envelope | v2 contract in `notte_global_contract.py` (canonical candidate + `source`/`intermediary`) | **Generalize names** (de-Notte where safe); keep `TransportResponse != normalized envelope`. |
| Factory-AI dispatcher | Postgres-as-queue (`RefreshRequest`) + `rate_limit` reserve semantics + `SourceQuotaExceeded` taxonomy | **Compose reused seams**; no new broker/queue table. |
| Quota/pacing guard | `SOURCE_DAILY_LIMITS`/`SOURCE_MONTHLY_LIMITS` + rolling window (`rate_limit.py:82,129`) | **Reuse unchanged**; cost policy never replaces it. |
| Scheduler | `refresh_worker` title+catalogue lanes (`docker-compose.yml:138,151`) | **Reuse**; factory dispatch rides the existing tick. |
| Write path | refresh service sole writer (`backend/availability/services/refresh.py:782` `_persist`, `:796` `_persist_locked`, `:1006` `persist_targeted_offers`) | **Reuse**; no second writer. |
| Dormant Notte cohort / Stage-D / custody | migrations `0019`,`0022`; `AvailabilityStageDRun`, `AvailabilityNotteCohortRun` (`models.py`) | **Keep dormant, isolate**; do not delete; SDK removed from default image only. |

Net-new code classes/abstractions: **none required.** New behaviour attaches at existing seams; only a small config helper and de-Notte renames are net additions.

### B10.2 F-B9 registry-state correction (must fold into A8 §1.1)

A8 §1.1 currently describes the pinned Notte passthrough function `0c57b182` as **CREATED_UNEXECUTED**. That is stale. Correct classification model and value:

- Three distinct states: `CREATED_UNEXECUTED` → `SMOKE_EXECUTED_ONCE` → `VALIDATED`.
- **`0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963` (v20261213_135620)** — the pinned GraphQL passthrough used by the cohort route (`source_permissions.py` `NOTTE_FUNCTION_ID`) — is **`SMOKE_EXECUTED_ONCE`**: it has been invoked exactly once as the measured **$0.0103 smoke invoke**. It is **not** `CREATED_UNEXECUTED`, and it is **not** yet `VALIDATED` (validation requires independent reconciliation evidence, not one smoke run).
- The older probe function `fe1b97b6-4d60-4371-ab9c-5a52f4f2d973` (v20261124_150434) in `notte_global_contract.py:26-27` is a different, older "country offers" function and must not be conflated with `0c57b182`.

Design-input action: any downstream table/doc that repeats "CREATED_UNEXECUTED" for `0c57b182` must be corrected to `SMOKE_EXECUTED_ONCE`. Distinguish the three states in the registry so "created", "ran once", and "independently validated" are never collapsed.

---

## Interfaces precise enough for Phase C

- **B6 gate** — `resolve_cost_policy() -> CostPolicy` with fields `{mode: "zero_external_api_cost", max_spend_usd: Decimal("0"), allow_paid: bool(False), allow_auto_fallback: bool(False)}`; called at E1 (`_reserve`) and E5 (registry promotion). Raises `SourceFetchStopped` (deny) / `SourceQuotaExceeded(kind="local_budget")` (quota) — no new exception types.
- **B8 dispatch** — one work item ⇒ ordered capability tiers; per tier, provider chosen from the `OK` ledger; on `rate_limit`/`plan_quota`, set/skip via `blocked_until` and choose next tier or defer; terminal auth/invalid-model ⇒ stop, no retry. Output contract = minimal packet round-trip. Reuses `SourceQuotaExceeded` classification, no new taxonomy.
- **F-B9 registry** — state enum `{CREATED_UNEXECUTED, SMOKE_EXECUTED_ONCE, VALIDATED}`; `0c57b182 = SMOKE_EXECUTED_ONCE`.

## Acceptance criteria (Phase C)

1. All B6 negative tests (B6.4 #1–#8) pass; free JustWatch path still succeeds within quota.
2. No new class/abstraction beyond `resolve_cost_policy()` + de-Notte renames (B10.1 holds).
3. `TransportResponse != normalized envelope` preserved; refresh service remains sole writer.
4. `AVAILABILITY_ALLOW_PAID=0`/`ALLOW_AUTO_FALLBACK=0` provably block paid and fallback paths.
5. `notte-sdk` removed from default image; dormant cohort/Stage-D/custody code still importable/disabled; migrations `0019`/`0022` intact.
6. B8 terminal vs retryable classification matches `SourceQuotaExceeded` semantics; no cross-provider retry of auth/invalid-model.
7. `0c57b182` documented as `SMOKE_EXECUTED_ONCE` everywhere; three-state distinction present.

## Open questions for B7 (independent review)

1. Should `resolve_cost_policy()` deny at registry promotion (E5) *and* at reserve (E1), or is E1 sufficient as the single enforcement choke point? (Duplication risk vs defense-in-depth.)
2. Is "subscription capacity the operator already holds" machine-verifiable, or operator-attested? If attested, how is it evidenced in the negative-test matrix?
3. For B8, do factory-AI providers share the `AVAILABILITY_*` policy flags or need their own namespaced flags (they are not the availability API)? Confirm naming to avoid conflating the two cost domains.
4. F-B9: what evidence promotes `SMOKE_EXECUTED_ONCE → VALIDATED` (independent reconciliation thresholds)? Needed before any cohort re-run.

---

### Design-only statement

This deliverable is **design only**: nothing was built, run, probed, or spent; no dependency or image was changed; no push, PR, or merge was performed. It is committed locally on `audit/97-phaseB-B6B8B10-zerocost-dispatch` (off `origin/master = b3dd3417`).
