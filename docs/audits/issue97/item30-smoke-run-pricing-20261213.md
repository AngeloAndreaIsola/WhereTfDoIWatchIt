# Item 30 — Price ONE bounded smoke run of the org JustWatch passthrough (2026-12-13)

- **Task:** `task_e4aeee49aca2` · **Dispatch:** `ctx_36f2866666c3`
- **Worker session:** `orca_session_id:24219e1c-fb7b-4d9f-bfb5-07ceac8f6482`
- **Base commit:** `origin/master` `b3dd3417e56608d54cf6a25527fea555e4b8e4c0` (PR #252 merge; F-1 re-pin)
- **Scope:** **pricing packet only.** No function run/execution, no provider data call, no spend, no remote mutation
  beyond the explicit read-only `GET`s listed in §6. No push/PR/merge. Local docs commit only.
- **Item 30 live execution remains DISABLED** until a separately approved authorization.
- **Verdict:** `PRICED_PENDING_OWNER_DECISION` — expected cost ≈ `$0.0099`/invoke; time-meter hard bound `$0.0150`;
  historical-average bound `$0.0539`; recommended worst-case authorization **`$0.50`** (owner cap).

---

## 0. Target identity (re-verified read-only, cheap)

| Field | Value | Source |
|---|---|---|
| Org key fingerprint | `sha256[:10]=a30b71891f` (matches dispatch); value never printed | `GET /functions/` under key |
| `function_id` | `0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963` | `GET /functions/{id}` |
| `latest_version` / `versions` | `v20261213_135620` / `[v20261213_135620]` (single) | `GET /functions/{id}` |
| `status` / `source` / `default_runtime` | `active` / `python-sdk` / `standard` | `GET /functions/{id}` |
| `self_healing` / `published` / `shared` | `false` / `false` / `false` | `GET /functions/{id}` |
| Schedules | none (`schedule_cron=null`, `schedules=null`) | `GET /functions/{id}` |
| `updated_at` | `2026-12-13T13:56:20.761100Z` (unchanged since create) | `GET /functions/{id}` |
| Runs | `items: []` → **unexecuted** | `GET /functions/{id}/runs` |
| Custody source sha256 | `3312c2c08dd560285299b57f77f83b0e7e9bb3a74ae7b07bd978c453cb312768` (matches dispatch `3312c2c0…`) | local `shasum -a 256` of restricted file |

The restricted source was **read locally for hash + behavior summary only** and is **not** copied into this repo
or this report beyond its hash and the behavioral summary already public in
`docs/audits/issue97/notte-org-recreation-20261213.md`.

---

## 1. Meter-by-meter cost model for ONE smoke invoke

### 1.1 What the function does (behavior, from custody source, hash-verified)

`run(query="", variables=None)` opens `NotteClient().Session(proxies=True, solve_captchas=True)`, does one
`session.execute(type="goto", url="https://apis.justwatch.com/graphql")`, then one
`session.evaluate_js(...)` that issues a same-origin browser `fetch` POST to the same URL with
`{query, variables}`, and returns raw `{status, body, headers}`. Then the `with` block closes the session.
- **No LLM / model call anywhere in the source** → the LLM meter is `$0` by construction (see §1.3).
- **No retry loop, no scheduling, no embedded credentials.**

### 1.2 Official rates (fetched 2026-12-13; URLs in §5)

Notte bills four credit sources, matching the four `UsageResponse` components:

| `UsageResponse` field (SDK 1.10.20) | Official rate | Unit basis | Applies to this invoke? |
|---|---|---|---|
| `browser_usage_cost` | **$0.01 / browser hour** | browser-session wall time | **Yes** — the invoke opens one browser session |
| `function_usage_cost` | **$0.05 / Function hour** | Function host wall time | **Yes** — the invoke is a hosted function run |
| `proxy_usage_cost` | **$10 / residential proxy GB** (Notte proxies) | request+response bytes, **rounded up to next MB per session** | **Yes** — `proxies=True` |
| `llm_usage_cost` | model-call tokens | per model call | **No** — source has no model call ⇒ `$0` |

> The docs pricing page example explicitly lists **Browser** ($0.01/browser hr) and **Function, if hosted**
> ($0.05/Function hr) as **separate** line items, i.e. a function-hosted session is metered on **both** time
> tracks. The SDK schema itself gives only field names/titles (`Field(title="Function Usage Cost")` etc.) with
> **no formula or unit**; the unit interpretation is the official docs pricing page, not the SDK. The SDK
> `UsageResponse` (`notte_sdk/_generated/models.py:4192-4213`, v1.10.20) confirms the four components and
> `total_cost` but adds no semantics. `function_usage_cost` is therefore a **runtime-hours** charge, **not** a
> fixed per-invocation fee (no per-call price appears anywhere in the SDK or docs).

### 1.3 LLM = $0 (proof from source summary, no republish)

The custody source (sha256 `3312c2c0…`, 1901 bytes) imports only `json` and `notte_sdk`; its only provider
interaction is a browser `fetch` POST to `https://apis.justwatch.com/graphql`; it contains **no** `litellm`,
`openai`, model name, or `Agent`/LLM call. Therefore `llm_usage_cost` delta for this invoke is **$0**.
(Remote runtime *contains* `litellm 1.80.0` per the prior health probe, but presence is not a call; the source
makes none.)

### 1.4 Duration estimate (LOW / MED / HIGH)

Native `session.execute`/`evaluate_js` are not separately documented for duration; anchors:

- **MED anchor (historical):** Personal `function_usage_cost=$0.0136` over `function_count=38` ⇒
  `$0.000358/run` ⇒ `$0.000358 / ($0.05/hr) = 0.00716 hr ≈ 25.8 s` average function runtime/run.
- **Session timeout defaults (SDK + docs):** `idle_timeout_minutes=3`, `max_duration_minutes=15`
  (Free plan session-duration limit = 15 min). The `with` block closes on return, so runtime ≈ session time +
  small overhead.

| Scenario | Function/browser duration | Proxy bytes (per-session MB rounding) | Basis |
|---|---|---|---|
| LOW | 5 s | 1 MB (rounding minimum) | fast JSON API goto+fetch; synthetic error/tiny response |
| MED | 26 s | 2 MB | historical function-runtime average (25.8 s); tiny JSON payload |
| HIGH | 120 s | 20 MB | slow proxied session; generous byte allowance |

### 1.5 Arithmetic — total estimate range (USD)

`Function = (s/3600) × $0.05`; `Browser = (s/3600) × $0.01`; `Proxy = (MB/1024) × $10`; `LLM = $0`.

**LOW (5 s, 1 MB):**
- Function: `(5/3600) × 0.05 = 0.0013889 × 0.05 = $0.0000694`
- Browser:  `(5/3600) × 0.01 = $0.0000139`
- Proxy:    `(1/1024) × 10 = 0.0009766 × 10 = $0.009766`
- **Total LOW ≈ $0.00985**

**MED (26 s, 2 MB):**
- Function: `(26/3600) × 0.05 = 0.0072222 × 0.05 = $0.0003611`
- Browser:  `(26/3600) × 0.01 = $0.0000722`
- Proxy:    `(2/1024) × 10 = 0.0019531 × 10 = $0.019531`
- **Total MED ≈ $0.01996**

**HIGH (120 s, 20 MB):**
- Function: `(120/3600) × 0.05 = 0.033333 × 0.05 = $0.0016667`
- Browser:  `(120/3600) × 0.01 = $0.0003333`
- Proxy:    `(20/1024) × 10 = 0.019531 × 10 = $0.19531`
- **Total HIGH ≈ $0.19731**

**Estimate range for one invoke: `$0.0099 – $0.197`, centered ≈ `$0.020`.** The **proxy meter dominates** at every
level (browser + function time together are < 3% of the total). Because the synthetic payload's request+response
is ≪ 1 MB, the realistic proxy charge is the **1-MB rounding floor** (`$0.009766`), so the **most likely actual
cost is ≈ `$0.0099`** (about one cent).

### 1.6 Cross-check vs historical Personal per-invocation averages

Stale Personal breakdown (2026-12-10; **different/prior workspace** — the org workspace currently shows `0`
usage, §6): `browser 0.0073 / proxy 1.33 / llm 2.7292 / function 0.0136`, `total 4.0801`,
`session_count=25`, `function_count=38`.

| Metric | Per-unit | Back-solved | Note |
|---|---|---|---|
| Function | `0.0136/38 = $0.000358`/run | 25.8 s @ $0.05/hr | agrees with MED duration |
| Browser | `0.0073/25 = $0.000292`/session | 105 s @ $0.01/hr | full browser sessions, not one API hit |
| Proxy | `1.33/25 = $0.0532`/session | 5.45 MB @ $10/GB | multi-resource page loads |
| LLM | `2.7292/25 = $0.1092`/session | — | **agent/Anything functions — not the passthrough** |
| Total | `4.0801/25 = $0.1632`/session | — | includes the LLM spend above |

**The session-average ($0.163/session) overstates a single passthrough invoke** for two reasons:
(1) it folds in `$0.109/session` of **LLM** that the passthrough **does not incur** (excluded → residual
`$1.3509/25 = $0.054/session`), and (2) the residual is dominated by `$0.053/session` **proxy from full
multi-resource browser page loads**, whereas the passthrough hits **one JSON API endpoint** whose payload
rounds to the **1-MB floor (~$0.0098)**. A single synthetic passthrough invoke should land at ~**$0.01**, an
order of magnitude below the raw per-session average.

---

## 2. Worst-case bound

**Time meters at the 15-minute Free-plan session cap** (`max_duration_minutes=15`; §5 docs + SDK default):

- Function: `(900/3600) × $0.05 = 0.25 × 0.05 = $0.01250`
- Browser:  `(900/3600) × $0.01 = 0.25 × 0.01 = $0.00250`
- **Time-meter hard bound = `$0.01500`.**

**Proxy is byte-metered and is NOT bounded by the 15-minute timer** — no per-session proxy byte cap is
documented. So a strict "hard" total is `$0.0150 + proxy_bytes`. At `$10/GB`:

- 1 MB (rounding floor) → `$0.00977` ⇒ **LOW bound ≈ `$0.0248`** (`$0.0150 + $0.0098`).
- 20 MB (generous, HIGH) → `$0.1953` ⇒ **HIGH bound ≈ `$0.2103`** (`$0.0150 + $0.1953`).
- `$0.50` (owner cap) funds `0.05 GB = 51.2 MB` of proxy in addition to the `$0.0150` time meters.

**Comparison:**
- vs owner-requested `$0.50` cap (Track B): the time meters consume only **3%** of it (`$0.0150/$0.50`); the cap
  absorbs up to **~51 MB** of proxy. A single synthetic `{ __typename }` passthrough transfers ≈1 MB, so the
  realistic total (`≈$0.010–0.025`) is **well inside** `$0.50`.
- vs `$5.9198` balance: even the HIGH bound (`≈$0.21`) is **~3.5%** of balance; the LOW/expected cost is
  **~0.17%** of balance. One invoke cannot plausibly exhaust the workspace balance.

**Logarithmic conclusion:** the only non-time-bounded term is proxy bytes; for the fixed synthetic payload it is
practically floored at 1 MB (`$0.0098`). An adversarial/pathological multi-MB response is not part of this
smoke spec (single `{ __typename }`), so the defensible worst-case for *this* payload is `≈$0.025`, and `$0.50`
is a comfortable authorization ceiling.

---

## 3. Unknowns register (what stays undocumented, and its bound impact)

| # | Unknown | Impact on bound |
|---|---|---|
| U1 | **Fixed per-invocation function price** — not documented; only time-based `$0.05/Function hr` exists in SDK + docs. | None if time-only; **plainly: no per-call price is documented/verified**, so use runtime-meter bound (`$0.0150` time-only) + proxy. Do **not** invent a per-call price. |
| U2 | **Exact proxy bytes for this payload** — only `$10/GB` + per-session MB rounding is documented; no byte volume published. | **Dominant residual.** Bounded empirically by the post-run `GET /usage` delta (§4). MIN = 1 MB (`$0.0098`). |
| U3 | **Function-host overhead beyond browser time** (cold start, session setup). | Small; function runtime ≈ session time (the run returns when the `with` block exits). If overhead existed it is still under the 15-min plan cap for a healthy run. |
| U4 | **Whether browser + function meters both apply** to a function-hosted session. | Docs pricing example lists them **separately** (implies both). Impact either way ≤ `$0.0025` at cap. |
| U5 | **Provider-enforced hard cap** — docs explicitly state **“There is no workspace-level monthly spending cap that you set yourself.”** | `$0.50` is an **owner-requested** cap, **not** provider-enforced. The real absolute ceiling is the **`$5.9198` workspace balance**. |
| U6 | `is_usage_limit_exceeded` / `balance_amount` semantics. | Org currently reports `false` and `balance_amount=5.9198`, `topup_balance_amount=5.9198`, `topup_limit_amount=5.9198`; treated as authoritative live. |

**Defensible figures if a per-invocation price stays undocumented (it does):**
- **Runtime-meter-only bound:** `$0.0150` (function+browser at 15-min cap; excludes proxy).
- **Historical-average bound:** `$0.0539/session` = proxy `$0.0532` + browser `$0.000292` + function
  `$0.000358` (LLM excluded; personal browser-average proxy).
These are the honest ceilings; there is **no** documented per-call price to quote.

---

## 4. Smoke-run spec (for LATER approval — **NOT executed here**)

**Invoke (one call, one attempt, no retries — per #251 B12):**
- Function: `0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963`, version `v20261213_135620` (pinned).
- Path (repo `CohortHTTPClient`): `POST /functions/{id}/runs/create` then `POST /functions/{id}/runs/{run_id}`,
  `stream=false`, **`max_retries=0`**.
- **Exact synthetic payload:** `query="{ __typename }"`, `variables={}`.
  - This is a single GraphQL introspection of the root type name — **no catalog/search/collection semantics**,
    no title variables, no two-title batch. It exercises the full passthrough (goto → `fetch` POST → raw
    `{status, body, headers}`) and returns immediately.
  - (`query="" , variables={}` is an acceptable fallback; it yields a GraphQL parse-error body, still proving
    the passthrough, still tiny. Prefer `{ __typename }` for a clean 200.)

**Expected response shape:** `{ "status": <int>, "body": "<raw JSON string>", "headers": {<dict>} }`;
for `{ __typename }` expect `status=200` and `body` containing `{"data":{"__typename":"Query"}}`.

**Success / failure observables:**
- Success: run reaches terminal `closed`; result `status==200`; `body` parses to `data.__typename`.
- Failure: run `failed`/`errored`; result `status` 4xx/5xx; `body` contains `errors`; or session timeout
  (`max_duration`/`idle_timeout`).

**Pre-run gate (read-only):** `GET /usage` (record baseline incl. all four cost components + counts),
`GET /functions/{id}` (assert version `v20261213_135620`, `self_healing=false`, schedules empty),
`GET /functions/{id}/runs` (assert empty). Abort if `is_usage_limit_exceeded=true` or
`balance_amount < approved_cap`.

**Post-run `GET /usage` delta check:** compute `Δtotal_cost`, `Δfunction_usage_cost`, `Δbrowser_usage_cost`,
`Δproxy_usage_cost`, `Δllm_usage_cost`, `Δsession_count`, `Δfunction_count`. Assert:
`Δllm_usage_cost == 0` (proves no model call); `Δfunction_count == 1`, `Δsession_count == 1`;
`Δtotal_cost ≤ approved_cap`; `Δtotal_cost ≤ HIGH bound` sanity (else flag).

**Abort conditions (no retry):** pre-run gate fails; balance < cap; a `POST` returns non-2xx on create; the run
does not reach terminal within the 15-min session cap; any unexpected extra call. **One invocation, no retries,
no collection, no second search.**

---

## 5. Recommendation

**Authorize up to `$0.50` (the owner-requested worst-case cap) for ONE smoke invoke.**

One-sentence rationale: the two time meters are hard-bounded to **`$0.0150`** at the 15-minute Free-plan session
cap, LLM is **`$0`** by source, and the only non-time-bounded meter — proxy at **`$10/GB`, 1-MB rounding** — makes
a single `{ __typename }` passthrough cost **≈`$0.0099`** (HIGH bound ≈`$0.21`), so `$0.50` (≈51 MB of proxy
headroom) is comfortably above the realistic cost and far below the `$5.9198` balance.

- Expected actual: **≈ `$0.0099`** (proxy 1-MB floor dominates).
- Time-meter hard bound: **`$0.0150`**.
- Historical-average bound (incl. personal-browser proxy): **`$0.0539`**.
- If the owner prefers a strict, provable figure: the runtime-meter-only bound is **`$0.0150`** and the proxy
  term must be confirmed by the post-run `GET /usage` delta (it cannot be proven *a priori* from docs).

**Owner decides.** This packet runs nothing.

---

## 6. Live read-only checks performed (and only these)

All `GET`, no `POST`, no run, no provider data call, no mutation. Key loaded from
`/Users/angeloandreaisola/Documents/GitHub/WhereTfDoIWatchIt/.env` (`NOTTE_API_KEY`), fingerprint
`sha256[:10]=a30b71891f` verified; value never printed.

`GET /usage` (org workspace, 2026-12-13):
```text
plan_type=free  period=December 2026
session_count=0  function_count=0
browser_usage_cost=0.0  proxy_usage_cost=0.0  llm_usage_cost=0.0  function_usage_cost=0.0
total_cost=0.0
subscription_limit_amount=0.0  topup_limit_amount=5.9198
subscription_balance_amount=0.0  topup_balance_amount=5.9198  balance_amount=5.9198
is_usage_limit_exceeded=false
```
`GET /functions/0c57b182-…`: single version `v20261213_135620`, `self_healing=false`, no schedules,
`updated_at` unchanged from create. `GET /functions/0c57b182-…/runs`: `items: []` → **unexecuted**.

Org balance **`$5.9198` API-verified, not exceeded, no spend this period.**

---

## 7. Sources (official, fetched 2026-12-13)

- **Rates** — https://docs.notte.cc/pricing — “At the published rates of **$0.01 per browser hour, $10 per
  residential proxy GB and $0.05 per Function hour**…”; example separately line-items *Browser* and *Function*.
- **Spend controls / timeouts / no self-set cap** — https://docs.notte.cc/control-your-spend — “**There is no
  workspace-level monthly spending cap that you set yourself.** Limits come from your plan's allowances and your
  credit balance.”; `idle_timeout_minutes` default 3 / max 30, `max_duration_minutes` default 15 / up to 1440.
- **Proxy billing** — https://docs.notte.cc/docs/stealth/proxies — “Notte proxies **$10 per GB**”; bandwidth is
  “request plus response bytes, **rounded up to the next MB per session**.”
- **Limits** — https://docs.notte.cc/docs/platform/limits — default idle 3 min, default max duration 15 min;
  plan session-duration limit applies (`422 NotteApiMaxSessionDurationExceededError` above plan cap).
- **Plan session-duration** — https://www.notte.cc/pricing — Free: `$10` credits, **Session duration 15 min**.
- **SDK 1.10.20 (local, read-only)** — `notte_sdk/_generated/models.py:4192` `UsageResponse`
  (`browser_usage_cost`,`proxy_usage_cost`,`llm_usage_cost`,`function_usage_cost`,`total_cost`,…);
  `notte_sdk/_generated/models.py:8472` `ApiSessionStartRequest` (`max_duration_minutes=15`,
  `idle_timeout_minutes=3`, `proxies=True`, `solve_captchas=True`).
- Carry-over analysis: `qs-ops-n3/docs/audits/issue97/notte-spend-ceiling-assessment-20261208.md`,
  `.../notte-self-healing-assessment-20261210.md`; Track B
  `larvacean/docs/audits/issue97/permissions-billing-options-20261213.md` §5/§7/§8.

---

## 8. What this does NOT do / authorize

No `POST`/run/execute, no `runs/create`, no provider/JustWatch request, no publish/share/heal/schedule/metadata
mutation, no delete/rollback/fork, no paid spend, no push/PR/merge. **Item 30 execution remains DISABLED**;
the smoke-run spec in §4 is for a later, separate approval. Nothing was pushed; this is a local docs commit only.
