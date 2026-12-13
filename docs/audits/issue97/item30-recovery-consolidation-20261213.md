# Item 30 — Recovery Wave (Tracks A–D) Consolidated Packet

- **Base:** `origin/master` @ `8bd612ebed8bd0639e5855e953be302ea3d5f1c8` (merge of PR #251 from `38f53d0`; item 31 DONE — not reopened). Fetched at start of this consolidation; tip unchanged.
- **Date (UTC):** 2026-12-13
- **Author:** Orca dispatched worker (`orca_session_id:f9f46545-eb90-40ed-82a1-07eb3daa934f`), task `task_c015cff67654`, dispatch `ctx_36d8960b47cc`.
- **Coordinator:** `orca_session_id:ddf5707d-88db-4000-b9cf-13c3db52605b`.
- **Scope (locked):** exactly two titles — **Inception TMDb `27205` / NL**, then **Dune TMDb `438631` / NL**. Nothing here expands scope.
- **Live execution:** **DISABLED.** This packet authorizes no run, no provider call for data, no spend, no remote mutation, no production/retained DB write, no deploy/merge, no issue closure. It is consolidation of read-only analysis only.
- **Relationship to prior packets:** this packet *reuses* (does not redo) `consolidated-operational-readiness-20261208.md`, `notte-self-healing-assessment-20261210.md`, `notte-spend-ceiling-assessment-20261208.md`, `owner-reported-first-party-20261208.md`, and `n5-operational-authorization-packet-20261208.md` (all in `qs-ops-n3/docs/audits/issue97/`). N5's `BLOCKED_PENDING_EXTERNAL_EVIDENCE` verdict stands; this packet does not supersede or re-sign N5.

> Source reports (all read in full, each on its own sibling worktree branch — **none on `origin/master`**):
> - **A** — `cowrie` @ `6608b3b`, `docs/audits/issue97/notte-org-recreation-runbook-20261213.md`
> - **B** — `larvacean` @ `43f5271`, `docs/audits/issue97/permissions-billing-options-20261213.md` (filename confirmed via `ls`; task's guessed name was `track-b-permissions-billing-…`)
> - **C** — `kelpie` @ `352bb2e`, `docs/audits/issue97/track-c-anything-api-model-eligibility-20261213.md`
> - **D** — `monkfish` @ `d61214b`, `docs/audits/issue97/track-d-notte-session-usage-contract-20261213.md` (filename confirmed via `ls`; task's guessed name was `track-d-session-usage-contract-…`)
>
> Each source report cites the same base `8bd612e` and attests no live execution, no spend, no remote mutation, no production writes.

---

## 1. Per-track summary

### Track A — Notte organization recreation of the legacy JustWatch function

- **Objective:** obtain an **organization-owned** copy of legacy function `09303f5b-32b0-4fc3-8ae9-332838cbc53b` (`JustWatch GraphQL Passthrough`) and document the exact, *not-executed* recreation runbook and its permission prerequisites. *[A §1]*
- **Key findings:**
  - Function of record: `source=python-sdk`, `published=false`, `shared=false`, `self_healing=false`, `sdk_generation=v19`, `upload_sdk_version=1.10.20`, `default_runtime=standard`, `domain=justwatch.com`, `latest_version=v20261201_085723`, `schedules=[]`, `required_secrets=[]`; behavior = `NotteClient` → `Session(proxies=True, solve_captchas=True)` → `execute` POST to `https://apis.justwatch.com/graphql`; **no LLM, no retry loop, no embedded credentials**. *[A §2]*
  - Read-only inventory with the **only** credential present on this machine (`personal-scope` `NOTTE_API_KEY`, `.env`, value never printed) returned **4 functions**, all `shared=false`, `status=active`, **no schedules**: `09303f5b…`, `fe1b97b6…` (JustWatch Country Offers), `52a90ddb…`, `502aec7f…`. Critical consequence: that personal key **can see `09303f5b`**, so it is **not** the org credential that cannot. *[A §3]*
  - **Fork is unavailable** for `09303` (SDK `fork()` docstring requires a *shared* function; `shared=false`). **Option B (download source → create in org)** is recommended; **Option C (reimplement from §2 spec → create)** is the fallback. *[A §5]*
  - The org-side work is **blocked** on an organization-scoped credential that is **not present** anywhere on this machine (process env, `~/.notte/`, 1Password service-account 4 vaults, repo `.env`, prior n3 scan). *[A §4]*
  - Full recreation runbook (Steps 0–6) documented but **every mutating step NOT EXECUTED**; Step 6 (validation run + app re-pin of `source_permissions.py`) is explicitly a **separate** authorization. *[A §6, §7]*
- **Verdict:** `BLOCKED_PARTIAL` — runbook, option recommendation, and prerequisites complete; org-scoped inventory blocked on missing org credential. *[A header + §8]*

### Track B — Permissions and billing/counter options (org-owned function)

- **Objective:** enumerate the permission model that must hold before any org-owned execution and price the realistic options with **no invented prices**. *[B §0, §5]*
- **Key findings:**
  - **Code-side controls are SATISFIED** (C1–C9): durable pre-send reservation, budget ceiling, denied-stop on 401/403/3xx, Retry-After honored, single-owner exclusivity, `MAX_ATTEMPTS=2`/`CALLS_PER_ATTEMPT=3`/`MAX_BROKER_CALLS=6`, prior-slot reconciliation gate, route/scope-bound receipt, pinned identity. *[B §3.1]*
  - **F-1 (identity inconsistency) — MISSING.** `notte_global_contract.py:26-27` pins the **legacy** `fe1b97b6-4d60-4371-ab9c-5a52f4f2d973` / `v20261124_150434`, while the authorised/cohort identity is `09303f5b…` / `v20261201_085723` (`source_permissions.py:48-49`). N5 A9 forbids assuming the old `fe1b97b6…`. Verified directly on `8bd612e` during this consolidation. *[B §3.2 (report lines 83–89)]*
  - **Every org/platform-side permission P1–P9 is MISSING**: org workspace binding, least-privilege key, lifecycle create/publish/run rights, audit-events read scope (`GET /audit-events` = 403 `insufficient scope` on 2026-12-10), named roles, signed source-authorization receipt (A16), HMAC cohort key (`AVAILABILITY_NOTTE_COHORT_AUTH_KEY`), disposable DB identity + migration 0022, and T0/clock/allowlist/expiry (A5/A22). *[B §3.3]*
  - **Billing is enforced in-DB but externally UNVERIFIED.** Runtime = **$0.05/hour** (time-based, official); **fixed per-search invocation price is NOT documented/verified**; **no provider-enforced hard monthly cap** exists (official docs: no self-set workspace cap; the `$0.50` figure is an *owner-requested* bound, not provider-enforced). *[B §5; spend-ceiling §1, §7–8]*
  - Free-plan `GET /usage` snapshot (2026-12-10) is **STALE**: `total_cost=4.0801`, `topup_limit_amount=10`, but `balance_amount=subscription_balance=topup_balance=0` and `is_usage_limit_exceeded=true` — which does **not** reconcile with the owner-reported `$5.92`. **Do not infer a spendable balance from `$5.92`.** *[B §7]*
  - **Defensible incremental-`$` ceiling today is `$0.00`**, because per-search price is undocumented, no provider hard cap is verified, and the free-plan balance reads `0` with `is_usage_limit_exceeded=true`. `$0.50` remains an owner-requested, unverified bound. *[B §5 "Ceiling reality", §5 row B]*
- **Verdict:** `PERMISSIONS_INCOMPLETE / BILLING_CEILING_UNVERIFIED — BLOCKED_PENDING_OWNER_AND_PROVIDER_ACTIONS`. *[B header]*

### Track C — Anything API authenticated model configuration (Codex / OpenRouter eligibility)

- **Objective:** determine how the Notte Anything API agent model is selected and whether Codex-subscription or OpenRouter-BYOK-free can serve it under zero-paid-spend. *[C §1]*
- **Key findings:**
  - **There is no Anything-API model-selection configuration in the repository.** `git grep` over tracked files (excluding `docs/audits/issue97`) returns **zero** matches for `OPENROUTER`, `OPENROUTER_API_KEY`, `NOTTE_MODEL`, `ANYTHING_MODEL`, `LLM_MODEL`, `MODEL_PROVIDER`, `BYOK`, `codex subscription`. Model choice lives **console-side** on `anything.notte.cc`; the repo holds only transport credential + egress mode + pinned function identity. *[C §2, §2.2]*
  - Eligibility: **Codex subscription = OV** (owner-verified eligible, owner decision T4.4; bills the owner's existing ChatGPT/Codex subscription, **no** Anything-balance charge) — primary. **OpenRouter BYOK free-tier = DOC** (via Settings → Bring your own key; free-tier availability for the self-heal picker **UNK**) — fallback. Paid-tier OpenRouter models are **NOT ELIGIBLE** (paid spend). Anything-default org model bills balance — **not preferred**. *[C §3, §5]*
  - Gaps G1–G6 are all **owner console actions** (record chosen model path, confirm self-heal model source, confirm OpenRouter key tier, re-check org balance/no auto-recharge, confirm per-run price/provider cap, keep `OPENROUTER_API_KEY` out of repo env). No repo code change is possible or needed. *[C §4]*
  - **Track C is independent of Track A:** it configures *which model authors/heals* functions, and needs **no** org function to be created or run. It can proceed in parallel with A/B/D. *[C §1, §5; see §3 below]*
- **Verdict:** `READY_FOR_NEXT_GATE` — analysis complete; residual cells are owner console actions, not analysis blockers. *[C §6]*

### Track D — `session_id=null` + `is_usage_limit_exceeded` contract closeout

- **Objective:** reconcile the two observed signals into a precise, SDK-grounded contract and produce send-ready provider questions and N6 acceptance criteria, without new execution. *[D §1]*
- **Key findings (SDK `notte 1.10.20`, re-verified):**
  - `session_id` on a function run is **nullable by contract** (`FunctionRunResponse.session_id: str|None`; `GetFunctionRunResponse.session_id: str|None = None`) — `null` is **not itself an error**; must be read with `status` + `error`. *[D §3A]*
  - `is_usage_limit_exceeded` is an **account-usage** field on `UsageResponse` (`GET /usage`), **not** a per-run field; it reflects the credential's wallet/plan state independently of any run. *[D §3B]*
  - The two signals are **independent reads**; they are *consistent with* "run aborted pre-session because account over limit" but that causal link is **not proven** by the two fields alone. *[D §4]*
  - The legacy `09303f5b…` lives in the **personal** workspace and is **not** reachable by the org credential; any reproduction must run against a function **recreated in the org workspace** (== Track A). *[D §5]*
  - **Unknowns U1–U6** (run `status`/`error` kind, period/credential match, SDK accessor for `/usage`, pre-session code abort, exact org balance vs limits) are all **external-evidence** items — resolvable by provider answers + **one approved read-only `GET /usage`** with the org credential (AP-1; optional AP-2 provider response). *[D §6, §7, §10]*
- **Verdict:** `READY_FOR_NEXT_GATE` — contract table, unknown register, send-ready provider questions, and N6 acceptance criteria complete; remaining unknowns are external evidence, not local work. *[D §10]*

---

## 2. Cross-track dependency graph

```
                       ┌──────────────────────────────────────────────┐
   OWNER INPUTS (§4)   │  (i) org credential  (ii) create approval      │
   (Step 0, $0,         │  (iii) GET /usage    (iv) F-1 re-pin decision  │
    no mutation)        │  (v) console model   (vi) no spend today       │
                       └───────────────┬──────────────┬───────────────┘
                                       │              │
              ┌────────────────────────┘              └───────────────┐
              ▼                                                        ▼
   ┌───────────────────────┐                             ┌──────────────────────────┐
   │ A: org inventory →    │  gates execution            │ C: Anything API model     │
   │ recreate (create only)│───────────────┐             │ selection (console-side)  │
   │ → identity record     │               │             │ INDEPENDENT of A          │
   └───────────┬───────────┘               │             │ can run in parallel;      │
               │                            │             │ needs no org function     │
               │ F-1 re-pin (new 3rd id)    │             └──────────────────────────┘
               ▼                            ▼
   ┌───────────────────────┐      ┌───────────────────────────┐
   │ B: permissions + price│◀────▶│ Execution (any run/smoke)  │
   │ gates A AND execution │      │ LIVE + SPEND — separate    │
   │ ceiling $0.00 today   │      │ approval, priced by B      │
   └───────────┬───────────┘      └───────────────────────────┘
               │
               ▼
   ┌───────────────────────┐      ┌───────────────────────────┐
   │ D: U1–U6 resolved by  │◀────▶│ one read-only GET /usage   │
   │ provider answers +    │      │ (org cred) + provider reply │
   │ AP-1 GET /usage       │      └───────────────────────────┘
   └───────────────────────┘
```

- **A (org function) gates execution.** No org-owned function ⇒ nothing to run. *[A; D §5]*
- **B prices and gates A and execution.** A's create step and any run sit behind B's P1–P9 permissions and B's `$0.00`-today ceiling. *[B §3.3, §5]*
- **C is independent.** It configures Anything-API models (console-side) and can proceed **in parallel**; it needs **no** org function and authorizes **no** run/spend. *[C §1, §5]*
- **D's U1–U6** are resolvable by **one approved read-only `GET /usage` (org credential)** + provider answers; D also depends on A (a recreated org function) for any *future* run's comparability. *[D §6, §10]*

---

## 3. Unified approval list (the owner ask — deduplicated, ordered)

Ordered by unblocking leverage. Each item: **exact action · credential (name/location only, never value) · cost ceiling · irreversibility.** No item authorizes a live function run unless it explicitly says so (none do except the separately-gated Step 6 in §5).

| # | Exact action | Credential needed (name/location only) | Cost ceiling | Irreversibility |
|---|---|---|---|---|
| **(i)** | **Provide the organization-scoped Notte credential via secure injection.** Delivered as an `op://vault/item/field` reference the 1Password service account can read, **or** an env-var name + injection method. Unblocks **A** org inventory + recreation, **B** balance re-read, and **D** AP-1 `GET /usage`. Value never printed/logged/committed. *(maps to N5 A14 / A9)* | Org-scoped Notte API key — not on this machine today; inject from owner's secure store | **$0.00** (enables read-only inventory; not execution) | **None** — credential delivery + reads only |
| **(ii)** | **Approve organization function recreation — Option B** (`download` reviewed legacy source with existing personal cred → `functions.create` in org). **Create only; no execution.** Source-review sign-off on the exact `.py`; capture new `function_id`/`version`; keep `shared=False`, `restricted=True`, `sdk_generation=v19`. *(maps to A §6 Steps 1–5, B P3, N5 A8)* | Org credential **with create/write scope** (from (i)); plus read on `09303` for the download | **$0.00 today** — creation is not a run; no execution/spend in this step | **Mutation:** creates a new org function. Reversal (delete) is itself a separate mutation requiring its own approval. Legacy personal `09303` **unchanged** |
| **(iii)** | **Approve exactly ONE read-only `GET /usage` with the org credential** (matching period), recording `is_usage_limit_exceeded`, `balance_amount`, `subscription_limit_amount`, `topup_limit_amount`, `total_cost` + timestamp. Closes D U3/U6 and refreshes B's stale balance. *(= Track D AP-1; N5 A10)* | Org credential (from (i)) | **$0.00** (read-only) | **None** |
| **(iv)** | **Track B F-1 re-pin decision.** Legacy pin `fe1b97b6…`/`v20261124_150434` (`notte_global_contract.py:26-27`) vs authorised `09303f5b…`/`v20261201_085723` (`source_permissions.py:48-49`). A recreated org function will mint a **third** identity. **Packet's proposed resolution:** after (ii) creates the org function, **re-pin** `notte_global_contract.py` **and** `source_permissions.py` to the **new org identity** in a **separate PR** with existing test/CI gates — **conditional** on first confirming **no** org-owned path imports the v2 global contract; if unused for the NL-only org run, instead document it **out-of-scope** and leave the pin untouched. Decide which branch before the separate PR. *(N5 A9)* | None to decide; the re-pin PR needs normal code review (no provider credential) | **$0.00** | **Code change only** (labelled "F-1 re-pin") — reversible via git; **not** pushed/merged under this packet |
| **(v)** | **Track C console-side model selection — owner action, names only.** In the Anything console (`anything.notte.cc`) select **Codex subscription** as the primary Anything model path (owner-verified eligible, T4.4); optionally confirm **OpenRouter BYOK free-tier** as documented fallback. Keep `self_healing=false` on the pinned/org function. Record the choice. *(= C-A1 … C-A5)* | Owner's existing **ChatGPT/Codex subscription** (console-side); optional OpenRouter key label (`OPENROUTER_API_KEY`) — never printed/rotated | **$0.00** Anything-balance spend (uses existing subscription); no paid OpenRouter tier | **Console setting** — reversible; no code change |
| **(vi)** | **Spend approval — NOT requested today.** No track priced a concrete executable next step above `$0.00`. Track B's defensible incremental ceiling is **`$0.00` today** (per-search price undocumented, no provider hard cap verified, balance reads `0` + `is_usage_limit_exceeded=true`). **Preserve `$0.00`; do not invent prices.** Any future spend request must be re-priced by B after (i)+(iii) refresh the evidence. *(B §5)* | Would require refreshed billing evidence from (iii) | **$0.00 (current defensible ceiling)** | **None today** (nothing authorized) |

> N5 A-IDs not individually re-listed here (A1–A7, A11–A13, A15–A24, A19b) remain as recorded in `n5-operational-authorization-packet-20261208.md §18` and are **not** weakened or satisfied by this consolidation. This packet deduplicates the *new* owner asks from Tracks A–D into (i)–(vi).

---

## 4. Sequenced next-gate plan

Every step below marks **spend / mutation / live** explicitly. Ladder: no step skips the one before it. Nothing in this plan is executed by this packet.

| Step | Action | Spend | Mutation | Live provider call | Gate |
|---|---|---|---|---|---|
| **0 — Owner inputs** | Owner supplies §3 items (i)–(v); confirms (vi) `$0.00`. | $0.00 | none | none | **Owner** |
| **1 — Org inventory** | With org cred (i): `GET /functions/` confirms `09303` **absent** from org + enumerate org functions + obtain org workspace id (console/owner). | $0.00 | none | **read-only GET** (approved under (i)) | needs (i) |
| **2 — Recreation (create only)** | Option B: download reviewed legacy source (personal cred, read-only) → `functions.create` in org (org cred) → `metadata_update` parity (runtime `standard`, domain `justwatch.com`, `self_healing=False`, `shared=False`) → verify via `functions.get`/`list_schedules`. **No run.** | $0.00 today (no execution) | **CREATE** (new org function) | create (mutation) only | needs (i)+(ii) + source-review |
| **3 — Identity binding + F-1 re-pin** | Record new `function_id`/`version`; per (iv) decision, either re-pin `notte_global_contract.py` + `source_permissions.py` to the new identity in a separate PR, or document v2 contract out-of-scope. Append binding record (evidence custody). | $0.00 | **code change** (separate PR) | none | needs Step 2 + (iv) |
| **4 — Permissions check** | Verify B P1–P9 posture for the org function: workspace binding, least-privilege key scoped to NL/`search`, audit-events scope, HMAC cohort key, disposable DB + migration 0022, T0/allowlist/expiry feasibility, F-1 consistency. | $0.00 | none | none (config verification) | needs Steps 2–3 |
| **5 — Provider questions sent** | Send Track D §7 six questions (run `status`/`error`, period/credential match, figures, error code for usage-limit, org-wallet metering, self-set cap?) + receive (iii) `GET /usage` result. | $0.00 | none | out-of-band (owner/provider) | needs (i)+(iii) |
| **6 — ONE approved smoke execution proposal** | Draft a single-run smoke proposal for the **recreated org function**, priced by B against **refreshed** billing (post-(iii)). **Separate approval required**; not authorized here. If B cannot price above `$0.00`, do not run. | **SPEND** (only if B re-prices > $0.00 with evidence; else $0.00) | run = remote execution | **LIVE** execution | **separate approval**, needs Steps 1–5 |
| **7 — N5-style fresh authorization packet refresh** | Only after Steps 1–6: refresh a fresh authorization packet (T0/schedule/manifests/`T0` binding/expiry) for Inception-then-Dune against the **new** org identity. | $0.00 (packet prep) | none | none | needs Step 6 authorized + completed |

> Step ordering note: Step 7 must **not** be drafted as if authorized until the org function exists, its identity is bound (F-1 resolved), permissions are verified, and any execution has its own separate approval. N5's existing packet is bound to the **legacy** `09303f5b` identity and must be **refreshed**, not reused, once the org identity changes.

---

## 5. Explicit non-actions + stale-evidence register

### Non-actions (this consolidation pass)
- **No push, no PR, no merge** — local doc commit only, in a fresh worktree off `origin/master` @ `8bd612e`.
- **No live Notte/provider execution**, no provider search/call for data, no `create/publish/run/delete/heal/update/fork`, no `metadata_update`.
- **No spend**; no credential value read, printed, logged, or committed.
- **No remote mutation**, no production/retained DB write, no deploy.
- **No issue closure** — #97 and #103 remain open. **Item 33 (PR #250) untouched.** Item 31 (PR #251) not reopened.

### Stale-evidence register (do not rely on for go/no-go)
| Evidence | State | Why stale / action |
|---|---|---|
| Org balance **`$5.9198` / `$5.92`** | **STALE** (last inspection 2026-12-10) | API reads `balance_amount=subscription_balance=topup_balance=0` + `is_usage_limit_exceeded=true`; does not reconcile. **Re-read via (iii) `GET /usage`.** Do **not** infer a spendable balance. *[B §7; spend-ceiling §19]* |
| `total_cost=4.0801` free-plan snapshot | **STALE** (2026-12-10) | Refresh in (iii); period/credential match unverified (D U3). |
| Session/usage unknowns **U1–U6** | **OPEN** | Resolved only by provider answers + one approved `GET /usage` (D §6). |
| Per-search price / provider hard cap / `$0.50` | **UNVERIFIED** | Not documented; `$0.50` is owner-requested, not provider-enforced. Preserve `$0.00` ceiling. *[B §5; spend-ceiling §1]* |
| **F-1** legacy pin `fe1b97b6…` in `notte_global_contract.py:26-27` | **OPEN / INCONSISTENT** | Item (iv) decision; re-pin vs out-of-scope note. *[B §3.2]* |
| `$5.92` owner-reported credit | **STALE context only** | Owner-reported UI context; not current quota proof. *[owner-reported §1 rows 1 & 3]* |
| Anything org balance `~$5.9198` (Track C) | **STALE, not re-read** | Carried forward; re-check in Track C console action (C-A3). *[C §3, §7]* |
| `09303f5b` **absent from org** | **UNVERIFIED** | Only provable with org credential (Step 1). *[A §8]* |
| Target **org workspace id** | **UNKNOWN** | Not API-exposed; console/owner read in Step 1. *[A §8]* |
| Anything **self-heal model source** / OpenRouter key tier | **UNKNOWN** | Track C console inspection (G2/G3). *[C §4]* |

### Superseded / unaffected by PR #251
- **Item 31 (PR #251)** merged from `38f53d0`; **DONE**, not reopened. Error taxonomy in D §3E is the **post-#251** state; permission/ledger controls in B §3.1 are the **post-#251** state.
- The self-healing assessment's note that `fe1b97b6` has `self_healing=true` (vs the pinned `09303f5b` `self_healing=false`) is carried context only; it **does not** reopen #251 or alter F-1.
- **Item 33 (PR #250)** untouched by all four tracks and this packet.

---

## 6. End verdict

**`BLOCKED_PENDING_OWNER_INPUTS`**

Not `READY_FOR_CHATGPT_OPERATIONAL_REVIEW` — that verdict is **not** met. Blocking owner inputs:

1. **(i)** Organization-scoped Notte credential via secure injection (unblocks A inventory + recreation, B balance re-read, D AP-1).
2. **(ii)** Approval to recreate the function in the org — **Option B, create only, no execution** — with source-review sign-off.
3. **(iii)** Approval of **one** read-only org-credential `GET /usage`.
4. **(iv)** Track B **F-1** re-pin decision (re-pin to new org identity post-creation **vs** document v2 global contract out-of-scope).
5. **(v)** Track C console-side **Codex** model selection (owner in-console action, names only).
6. **(vi)** No spend approval requested; **`$0.00` ceiling preserved** unless a track re-prices a concrete next step from refreshed evidence.

Per-track verdicts: **A** `BLOCKED_PARTIAL` (org credential missing) · **B** `PERMISSIONS_INCOMPLETE / BILLING_CEILING_UNVERIFIED` · **C** `READY_FOR_NEXT_GATE` (independent, parallel) · **D** `READY_FOR_NEXT_GATE` (external-evidence only).

Nothing was pushed; no live calls, spend, mutations, or production writes occurred; item 33 untouched. This packet is consolidation and analysis only, not authorization.
