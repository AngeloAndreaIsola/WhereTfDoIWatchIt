# Item 34 — Phase A Consolidation (A8): Zero-Cost Self-Hosted Extraction Function Factory — Reuse vs Build

**Mode:** DOCUMENT-ONLY. This packet synthesizes the four Phase A track reports; it does **not** re-run audits, make code changes, push/PR/merge, call any provider/Notte/TMDb endpoint, or spend. Existing track reports are evidence.
**Base audited:** `origin/master` @ `b3dd3417e56608d54cf6a25527fea555e4b8e4c0` (PR #252 merge over #251). Verified by `git fetch` at consolidation time — **tip unchanged, not moved**. All file:line cites below are against `origin/master` (my worktree originally sat at stale `16ee85af`; this commit is on a fresh branch off `origin/master`).
**North-star:** ChatGPT `PHASE_A_APPROVED` (via ego-browser). This packet is the A8 verdict packet for ChatGPT review.
**Source reports (read in full, cited as A1 / A2A3 / A4A5 / A6A7):**
- A1 = `/tmp/phaseA-a1-report.md` (architecture audit vs `b3dd341`)
- A2A3 = `/tmp/wt38_phase_a_worker_done.md` (Notte SDK SSPL + local Playwright engine; `0c57b182` portability)
- A4A5 = `/tmp/item34-phaseA-discovery.md` (OSS alternatives + existing substrate)
- A6A7 = `/tmp/item34-phaseA-A6-A7-report.md` (licences + hosting)
**Reused evidence (cited, not recopied):** `qs-ops-n3/docs/audits/issue97/` —
`consolidated-operational-readiness-20261208.md`, `notte-self-healing-assessment-20261210.md`,
`notte-spend-ceiling-assessment-20261208.md`, `owner-reported-first-party-20261208.md`,
`n5-operational-authorization-packet-20261208.md`; and on-tree
`docs/audits/issue97/notte-org-recreation-20261213.md` / `.json`.

**Up-front corrections honoured:**
- **F-1 (passthrough identity pin) is CLOSED by merged PR #252** on `b3dd341` — commit `1969b79 fix(#97): F-1 re-pin Notte passthrough to org function 0c57b182 / v20261213_135620`. The A4A5 F-1 note (legacy `fe1b97b6` vs org pin) is treated as a **pre-fix observation, superseded**. The remaining `FUNCTION_ID = fe1b97b6…` const inside `notte_global_contract.py:26-27` is a **different, cosmetic contract-meta pin** (the contract's own declared producer id), not the passthrough identity; it is a Phase-B de-Notte cleanup item under A1 S5/ADAPT, not an open F-1.
- **A4A5 discovery predates #252** in one framing detail (it lists `notte-sdk` as declared); that is correct on `b3dd341` and is used as-is.

---

## 1. Capability inventory + cloud-dependency inventory

### 1.1 Repo components (what exists today on `origin/master`)

Cloud-coupled = does the component require a Notte/cloud/paid service to function. Local equivalent = a self-hostable primitive already present in the repo.

| Component (file:line) | What it does | Cloud-coupled? | Local equivalent exists? | Verdict |
|---|---|---|---|---|
| `AvailabilityTransport._send -> TransportResponse` `justwatch_transport.py:332,265` | Sole egress abstraction (`_send(request)->TransportResponse`) | No | n/a (it *is* the seam) | **REUSE** |
| `DirectHTTPTransport` `justwatch_transport.py:381`, `_send :384`, `session.post :395` | `requests` POST straight to JustWatch GraphQL, no SDK/creds | **No** | **Yes — this is it** | **REUSE** (primary executor) |
| `NotteFunctionTransport` `justwatch_transport.py:502` | Calls Notte cloud function only | **Yes (paid passthrough)** | `DirectHTTPTransport` is equivalent | **DROP** |
| `get_transport` / `AVAILABILITY_EGRESS` `:589`, `post :600` | Selects direct/notte, no fallback | No | n/a | **ADAPT** (add `selfhosted`/registry branch) |
| `TransportResponse` `:265` | status/body/headers/identity + `.json/.content/.text` | No | n/a | **REUSE** (keep as output contract verbatim) |
| Request contract + validators `:341`, `:365` | Pins 6 approved docs, operation/market scope, endpoint check | No | n/a | **REUSE** |
| Budget/reservation `_reserve :217`, `check/charge/record :174-215`, `JustWatchRequestBudget` `models.py:143` | Durable pre-send reservation, pacing, fail-closed stops | No | n/a (DB-backed) | **REUSE** (ADAPT relax `max_requests`/interval for $0 run) |
| Permission receipts `source_permissions.py:271 reviewed_permission`, `INTERMEDIARIES :35` | Operator-reviewed route-bound authorization; evidence≠grant | No | n/a | **ADAPT** (add self-hosted route receipt; drop `intermediary=="notte"` assumption) |
| `JustWatchClient` + parsers `justwatch_client.py:689,872,367` | Builds/queries/parses GraphQL deterministically, no egress | No | n/a | **REUSE** (needs transport injection only) |
| **`notte_global_contract.py`** `:23 SCHEMA_VERSION=2`, `:205 build_offer_record`, `:360 build_envelope`, `:350 dedupe_offers`, `:68 resolve_markets` | Versioned v2 extraction-output contract + normalizers; **only exercised by tests, NOT wired into refresh** | No (pure) | Yes — itself | **REUSE (highest value) / ADAPT** (de-Notte envelope `meta`) |
| Source protocol `base.py:281,244,168` | Source-agnostic retrieval contract + capabilities | No | n/a | **REUSE** |
| Source registry `registry.py:33`, `__init__.py:38-54` | Explicit slug→factory registration (14 sources) | No | n/a | **REUSE** (clone pattern for extraction-function registry) |
| `AvailabilityRefreshService` `services/refresh.py:242` | SyncRun lifecycle, normalize, persist | No | n/a | **REUSE** |
| Scheduled entrypoints `refresh_availability.py`, `refresh_worker.py` | Daily sweep + queued drain (lanes) | No | n/a | **REUSE** |
| DB-as-queue: `RefreshRequest`, atomic `UPDATE…WHERE status=PENDING` claim, per-source advisory lock, `refresh_worker --lane title|catalogue` `refresh_worker.py:45-48,139,266` | Durable work queue | No | Postgres | **REUSE** |
| In-process scheduler `catalogue_discovery_scheduler.py:28,46,61-71` | Opt-in interval/budget/delay schedules (`UNOFFICIAL_CATALOGUE_DISCOVERY_SCHEDULES`) | No | n/a | **REUSE** |
| Write barrier `services/write_barrier.py` | Write gate — sources never write `Offer` directly | No | n/a | **REUSE** |
| Custody `issue97_notte_custody.py:15,18,21,38-49` | Sealed original-body custody (0700/0600, fsync, sha256) | No | n/a | **REUSE** (pattern) |
| Admission + zero-spend ceiling `issue97_notte_admission.py:25,27,74-75,118-125` | HMAC admission, frozen digest, `maximum_incremental_paid_spend == 0` | No | n/a | **REUSE** (this *is* the zero-cost guard) |
| Runner/accounting `issue97_notte_runner.py`, `experiment_runner.py:107,132,152,244` | Ordered slots, once-only accounting, reconcile, ReservedTransport | No | n/a | **ADAPT** (Notte broker shape is #97-only) |
| `notte_cohort_sdk.py:19,38,113` | Constrains pinned Notte SDK HTTP boundary | **Yes (Notte-only)** | pattern reusable | **DROP** (runtime); pattern ADAPT |
| `issue97_notte_{admission,cohort,custody,observation,runner}` + `models.py:245-285` + migration `0022` | Cohort auth, custody signing, broker accounting, observation projection | **Yes (Notte)** | custody/observation pattern | **DROP (runtime) / ADAPT (ideas)** |
| Stage D `issue97_stage_d_*`, `0019`, `AvailabilityStageDRun` `models.py:216` | Spend-verified disposable run ledger | **Yes (paid-spend)** | not needed for $0 | **DROP (for factory)** (keep as optional audit harness) |
| Offline infra `tests/source_stubs.py`, `tests/fixtures/issue97_synthetic_justwatch.json`, `test_justwatch_reviewed_transport.py`, `test_notte_global_contract.py`, `test_issue97_notte_execution.py` | Network-free replay/golden payloads | No | n/a | **REUSE** (factory test harness) |
| Notte org function `0c57b182`/`v20261213_135620` (`notte-org-recreation-20261213.md`; `source_permissions.py:48-49`) | Cloud GraphQL passthrough, CREATED_UNEXECUTED, $0, self_healing=false | **Yes (paid passthrough)** | `DirectHTTPTransport` | **DROP** (the thing the factory replaces) |
| Legacy Personal function `09303f5b`/`v20261201_085723` | Older probe function | **Yes** | none | **DROP** (inaccessible, obsolete) |

### 1.2 Named-library / tool candidates (present @ `b3dd341`?)

Grounded in `backend/requirements.txt` (Django 5.2, DRF 3.16, gunicorn 23, psycopg[binary] 3.2, **requests 2.32**, whitenoise 6.9, pytest 7.4, **beautifulsoup4 4.12**, **notte-sdk==1.10.20**), `frontend/package.json`, and Python imports (A4A5 §A4, A6A7 addendum). Real import count for redis/celery/valkey/trafilatura/selectolax/parsel/browsertrix/pywb/respx/opentelemetry = **0** (false-positive grep hits are a Prime Video fixture "The Love Hypothesis" and a lockfile optional peer).

| Candidate | Present? | Cloud-coupled? | Local equivalent | Verdict |
|---|---|---|---|---|
| `requests` 2.32 | Yes | No | yes (itself) | **REUSE** |
| `beautifulsoup4` 4.12 (+soupsieve) | Yes | No | yes | **REUSE** (HTML sources only; JustWatch is JSON) |
| `httpx` | Transitive only (notte-sdk / cohort shim) | No | requests covers | **ADAPT (conditional)** — do not promote to first-class unless pinned-SDK boundary work continues |
| `curl_cffi` | No | No | yes (TLS-impersonation fallback) | **BUILD-later** — only if a real 403/challenge is observed (after U1) |
| Playwright / Patchright / Camoufox / nodriver / Browser Use / Stagehand | No (frontend lock only) | No (std Playwright is local) | `notte_browser` local Playwright | **DROP** default / **ADAPT** fallback only |
| `notte_browser.NotteSession` (local Playwright engine) | Installed 1.10.20 | **No** (local session) | yes — itself | **REUSE (fallback)** only if U1 forces browser |
| Notte cloud (managed proxy, captcha solver, RemoteSession, FunctionsClient) | Installed 1.10.20 | **Yes** | drop / own proxy | **DROP** |
| Scrapy / Crawlee | No | No | registry+queue exists | **DROP** |
| Celery / Dramatiq / RQ | No | No | Postgres-as-queue | **DROP** |
| Temporal / Prefect / Dagster / Airflow | No | No | mgmt-command loops + in-process scheduler | **DROP** |
| Valkey / Redis | No (`legacy_manual_review.py:153` cache string only) | No | Postgres-as-queue | **DROP** |
| pydantic / jsonschema | No | No | `notte_global_contract.py` hand-rolled validators | **REUSE existing validators** |
| Trafilatura | No (0 backend refs) | No | bs4 | **DROP / optional-later** (no article-text need) |
| Selectolax | No | No | bs4+soupsieve | **DROP** |
| Parsel | No | No | bs4 | **DROP** (no XPath DSL need) |
| Browsertrix | No | No (heavy platform) | — | **DROP** |
| pywb | No | No | — | **DROP** (no WARC replay) |
| RESPX | No | No | current `requests` mocks / `httpx.MockTransport` | **ADOPT-in-tests (optional)** |
| Hypothesis | No (fixture literal only) | No | — | **ADOPT-in-tests (optional)** for S2/S5 validators |
| OpenTelemetry | No (frontend lock optional peer only) | No | audit rows/DB observability | **DEFER** |
| MLX / llama.cpp | No | No | provider APIs (dev-time) | **DROP runtime; optional offline** for discovery/dev only |

### 1.3 Cloud-dependency inventory (every cloud coupling and its local replacement)

| Cloud coupling | Where | Local replacement | Status |
|---|---|---|---|
| Notte Functions execution (`api.notte.cc`) | `NotteFunctionTransport :502`, `endpoints/functions.py FunctionsClient :336` | `DirectHTTPTransport` | **Replaceable now** (pending U1 acceptance) |
| Notte managed residential proxy (`Session(proxies=True)`) | function `0c57b182` source; `notte_core/types.py` | egress from host directly / own proxy | **$0 path drops it** (dominant billed cost) |
| Notte cloud captcha (`solve_captchas=True`) | `session.py:463-473`, `captcha.py:24` | none by default | **Drop**; only if U2 shows captcha, build/opt a solver |
| Notte billing/auth (`NOTTE_API_KEY`, keyring) | `auth.py` | none needed for direct GraphQL | **Drop for factory** |
| Notte telemetry (PostHog/Scarf) | `notte_core/telemetry.py:45,52-54` | `DISABLE_TELEMETRY=true` | **ADAPT** if any Notte code retained |
| Notte SDK runtime dep (SSPL, undeclared licence) | `requirements.txt notte-sdk==1.10.20` | remove from default runtime (isolate adapter) | **Decide — ADR v (recommend DROP from shipped path)** |

**Net §1:** the system is already built around one narrow swappable transport seam above a durable budget/permission gate and below a deterministic client/parser, with a versioned v2 output contract that is code-complete but not yet wired in. The **only** cloud coupling on the paid path is the Notte passthrough, and its credential-free local equivalent (`DirectHTTPTransport`) already exists and is the default egress direction.

---

## 2. Comparison matrix per candidate

Axes: **F**unctionality · **L**icence · **M**aintenance · **R**esources · **L**ocal-capable · **B**YO-model · cloud-**I**ndependence · **C**omplexity · **S**ecurity · **C**ommercial · **H**idden-cost.
Scoring: `✔` strong · `~` partial · `✘` weak · `–` n/a. "BYO-model" = can run with a self-supplied model at $0 (only the AI discovery/dev/repair half needs any model).

| Candidate | F | L | M | R | Local | BYO-model | Cloud-indep | Cmplx | Sec | Comm | Hidden-cost | Verdict + evidence |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **DirectHTTPTransport (requests)** | ✔ | ✔ Apache-2 | ✔ | ✔ | ✔ | – (no model) | ✔ | ~ | ✔ | ✔ | ✘ none | **REUSE** — A1 §2, A2A3, `justwatch_transport.py:381/384/395` |
| **NotteFunctionTransport / fn `0c57b182`** | ✔ | ✘ SSPL/undeclared | ~ | ✘ proxy GB | ✘ | – | ✘ | ✔ | ~ | ~ | ✘ metered + ~97% proxy | **DROP** — A1 §2, A2A3, A6A7 §A6 |
| **Local `notte_browser` (Playwright)** | ✔ | ✘ SSPL | ~ | ✘ RAM/browser | ✔ | – | ✔ (no cloud, own proxy) | ✘ | ~ | ~ | ✘ runtime hours | **ADAPT (fallback only)** — A2A3 |
| **httpx** | ✔ | ✔ BSD-3 | ✔ | ✔ | ✔ | – | ✔ | ~ | ✔ | ✔ | ✘ redundant | **ADAPT (conditional)** — A4A5 §A4 |
| **curl_cffi** | ~ | ✔ | ✔ | ✔ | ✔ | – | ✔ | ~ | ✔ | ✔ | ✘ anti-bot only | **BUILD-later** (post-U1 403) — A4A5 §A4 |
| **beautifulsoup4** | ✔(HTML) | ✔ MIT | ✔ | ✔ | ✔ | – | ✔ | ✔ | ✔ | ✔ | ✘ none | **REUSE** — A4A5 §A4 |
| **notte_global_contract v2** | ✔ | ~ (repo, pure) | ✔ | ✔ | ✔ | – | ✔ | ✔ | ✔ | ✔ | ✘ none | **REUSE/ADAPT** (de-Notte meta) — A1 §2 |
| **DB-as-queue (RefreshRequest)** | ✔ | ✔ (repo) | ✔ | ✔ | ✔ | – | ✔ | ✔ | ✔ | ✔ | ✘ none | **REUSE** — A1 §7.2, A4A5 §A5 |
| **Valkey/Redis** | ✔ | ✔ | ~ | ✘ daemon RAM | ✔ | – | ✔ | ~ | ✔ | ✔ | ✘ ops | **DROP** — A1 §7.2, A6A7 addendum |
| **Celery/Dramatiq/RQ** | ✔ | ✔ | ~ | ✘ | ✔ | – | ✔ | ✘ | ✔ | ✔ | ✘ ops | **DROP** — A4A5 §A4, A6A7 |
| **Temporal/Prefect/Dagster/Airflow** | ✔ | ✔ | ~ | ✘ | ✔ | – | ✔ | ✘✘ | ✔ | ✔ | ✘ ops | **DROP** — A4A5 §A4 |
| **Scrapy/Crawlee** | ✔ | ✔ | ✔ | ~ | ✔ | – | ✔ | ✘ | ✔ | ✔ | ✘ dup registry/quota | **DROP** — A4A5 §A4 |
| **Browsertrix** | ✔ | ✔ | ~ | ✘ heavy | ✔ | – | ✔ | ✘✘ | ✔ | ✔ | ✘ heavy | **DROP** — A1 §7.1, A6A7 |
| **pywb** | ~ | ✔ | ~ | ✔ | ✔ | – | ✔ | ~ | ✔ | ✔ | ✘ irrelevant | **DROP** — A1 §7.1 |
| **Trafilatura** | ~ | ✔ | ✔ | ✔ | ✔ | – | ✔ | ✔ | ✔ | ✔ | ✘ no need | **DROP/optional** — A4A5 §A4, A6A7 |
| **Selectolax** | ~ | ✔ | ✔ | ✔ | ✔ | – | ✔ | ✔ | ✔ | ✔ | ✘ bs4 covers | **DROP** — A4A5 §A4 |
| **Parsel** | ~ | ✔ | ✔ | ✔ | ✔ | – | ✔ | ✔ | ✔ | ✔ | ✘ no XPath need | **DROP** — A4A5 §A4 |
| **RESPX** | ~ | ✔ | ✔ | ✔ | ✔ | – | ✔ | ✔ | ✔ | ✔ | ✘ test-only | **ADOPT-in-tests** — A1 §7.1, A4A5 |
| **Hypothesis** | ~ | ✔ MPL | ✔ | ✔ | ✔ | – | ✔ | ✔ | ✔ | ✔ | ✘ optional | **ADOPT-in-tests (optional)** — A1 §7.1 |
| **OpenTelemetry** | ~ | ✔ | ✔ | ~ | ✔ | – | ✔ | ~ | ✔ | ✔ | ✘ verbosity | **DEFER** — A1 §7.1, A4A5 |
| **MLX/llama.cpp** | ~ | ✔ | ~ | ~ | ✔ | ✔ (local model) | ✔ | ~ | ✔ | ✔ | ✘ dev-time only | **DROP runtime / optional offline** — A1 §7.1, A4A5 |
| **pydantic/jsonschema** | ✔ | ✔ | ✔ | ✔ | ✔ | – | ✔ | ✔ | ✔ | ✔ | ✘ dup | **REUSE validators** — A4A5 §A4 |

**Matrix net:** every RUN-TIME need is served by existing deps (`requests`, `bs4`, Postgres, Django) plus the repo's own seams. No new heavy dependency is justified; `curl_cffi` is the single sanctioned escape hatch, and a browser/Playwright is fallback-only. The addendum candidates (Trafilatura/Selectolax/Parsel/Browsertrix/pywb/RESPX/Hypothesis/OpenTelemetry/MLX-llama.cpp/Valkey) add **zero** new licence surface because none is adopted into the runtime (A6A7 net effect).

---

## 3. Exact portability report — function `0c57b182` / `v20261213_135620`

Restricted source summary (read locally, summary only, no secrets; A2A3): `NotteClient()` → `client.Session(proxies=True, solve_captchas=True)` → `execute(type="goto", url=GRAPHQL_URL)` → `evaluate_js(same-origin fetch POST {query,variables})` → `json.loads(raw)` returning `{status, body, headers}`. No LLM, no retry, no in-body secrets. `GRAPHQL_URL = https://apis.justwatch.com/graphql`. sha256 `3312c2c08dd560285299b57f77f83b0e7e9bb3a74ae7b07bd978c453cb312768`.

### 3.1 Line-by-line coupling

| Function piece | Coupled / portable | Local equivalent |
|---|---|---|
| `NotteClient()` / `NOTTE_API_KEY` auth | **COUPLED (cloud)** | none needed (direct GraphQL has no auth) |
| `Session(proxies=True, solve_captchas=True)` | **COUPLED (managed proxy + cloud captcha)** | DROP; if browser ever needed: `NotteSession(proxies=[own]|None, solve_captchas=False)` |
| `session.execute(goto GRAPHQL_URL)` | ADAPT (only to reach same-origin for browser fetch) | not needed on HTTP path |
| `evaluate_js(same-origin fetch POST {query,variables})` | **PORTABLE logic** | `requests`/`httpx` POST `json={query,variables}` with approved headers |
| `json.loads(raw) -> {status,body,headers}` | **PORTABLE contract** | `resp.status_code` + `resp.text` + `dict(resp.headers)` (already `TransportResponse`) |
| `GRAPHQL_URL` constant | PORTABLE | already `ENDPOINTS["justwatch"]` in `source_permissions` |
| no-LLM / no-retry / no-secret props | PORTABLE (already true of `DirectHTTPTransport`) | keep |

### 3.2 DirectHTTPTransport equivalence (already on master)

`backend/availability/sources/justwatch_transport.py:381 DirectHTTPTransport`, `_send :384` performs `requests.Session().post(destination, json=json_payload, headers=…, timeout=…, allow_redirects=False)` at **`:395`**, with `session.trust_env=False` and `HTTPAdapter(max_retries=0)` (single attempt), behind pinned-query + explicit-market validation (`:341-379`, endpoint check `:369`), wrapped by request-budget reserve/settle (`check_request_budget :174`, `_reserve :217`, `SourceQuotaExceeded`) and response scrubbing. **Conclusion:** the cloud function is only a browser + proxy + captcha wrapper around the same GraphQL passthrough that `DirectHTTPTransport` performs **credential-free** — so the port is mostly **reuse, not new build**.

### 3.3 Minimal local equivalent (HTTP-first, no new service)

```python
# == existing DirectHTTPTransport._send (requests), already in-tree
with requests.Session() as s:
    s.trust_env = False
    s.mount("https://", requests.adapters.HTTPAdapter(max_retries=0))
    resp = s.post(
        ENDPOINTS["justwatch"],                      # https://apis.justwatch.com/graphql
        json={"query": PINNED_QUERY, "variables": {"country": MARKET, ...}},
        headers=APPROVED_HEADERS,                    # reviewed UA + content-type set
        timeout=T, allow_redirects=False,
    )
return TransportResponse(resp.status_code, resp.text, dict(resp.headers))
# Fallback ONLY if Phase B shows anti-bot blocking (U1):
#   from notte_browser.session import NotteSession
#   with NotteSession(headless=True, proxies=[own]|None, solve_captchas=False) as sess:
#       sess.execute(type="goto", url=ENDPOINTS["justwatch"])
#       raw = sess.evaluate_js(same_fetch_post_js); return json.loads(raw)
```

### 3.4 Cost baseline — MEASURED vs EXTRAPOLATED

Billing components (Notte, from `notte-org-recreation-20261213.md` §3): **browser hours, residential proxy GB, Function runtime hours, model calls**. Creation of `0c57b182` was **$0** (upload-only, `GET /usage` balance `5.9198` unchanged, A4A5 economics).

| Quantity | Value | Status |
|---|---|---|
| Single cloud-function smoke invoke — total cost | **$0.0103** | **MEASURED** |
| Single smoke invoke — wall time | **2.97 s** | **MEASURED** |
| Single smoke invoke — LLM/model cost | **$0.00** | **MEASURED** (function is pure passthrough, no model call) |
| Proxy share of smoke cost | **≈97%** | reported (A1 §7.5, A4A5 §85, A6A7 §142) — *derived*, not re-metered |
| Local `DirectHTTPTransport` invoke — model + proxy + runtime $ | **$0.00** | **BY CONSTRUCTION** (no proxy, no model, no managed runtime); *awaiting live acceptance under U1* |
| Extrapolation: full daily sweep via cloud path | **≈ $0.93 / day ≈ $27.9 / month** = 90 calls/day × $0.0103 | **EXTRAPOLATED — illustrative only, not measured at volume; proxy/runtime scales with real payloads** |
| Extrapolation: full daily sweep via local direct path | **$0 external** (electricity/hardware sunk, stated separately) | **EXTRAPOLATED** — depends on U1 reaching JustWatch directly |

Do not conflate the measured single-invoke figure with volume projections; the $0.0103 is **one** browser+proxy invoke and proxy dominates, so removing the proxy (direct path) is where the saving concentrates.

---

## 4. Architecture decision records (ADRs)

### ADR (i) — Control/execution plane split
**Decision:** separate the **control plane** (AI-for-discovery/dev/repair, offline, any model) from the **execution plane** (deterministic, model-free, self-hosted). The control plane *generates* extraction functions/documents under review; the execution plane *runs* them deterministically via the existing transport seam.
**Rationale:** the execution result must never depend on a live agent/Notte/factory (A1 §7.4; A6A7 guardrail). Determinism + reproducibility + $0 run-time. **Consequence:** AI belongs to generation/repair only, never to the hot path; MLX/llama.cpp is optional-offline for the control plane, never the executor.

### ADR (ii) — HTTP-first adapters; browser only when justified
**Decision:** default adapter is `requests` (`DirectHTTPTransport`); escalate to `curl_cffi` TLS-impersonation on an observed 403/challenge, and to local Playwright/Chromium (`notte_browser`, standard browser, no mandatory stealth) **only** if HTTP and `curl_cffi` cannot reach the target.
**Rationale:** JustWatch is a plain GraphQL POST — no JS render needed (A4A5 §A4; A1 §7.4). Browser adds RAM/nondeterminism/runtime cost (A6A7 §A7). **Gate:** escalation requires the U1/U2 evidence (a recorded challenge), not speculation.

### ADR (iii) — Zero-cost enforcement (deny unknown/metered; allow only local + subscription + verified-free)
**Decision:** the executor may spend only on (a) local compute, (b) a subscription the owner already holds, or (c) a **verified-free** endpoint. Any **unknown or metered** cost is **denied fail-closed** before egress.
**Rationale:** existing `maximum_incremental_paid_spend == 0` (`issue97_notte_admission.py:74-75`) + `_reserve` + `SourceQuotaExceeded(plan_quota|local_budget|rate_limit)` (`base.py:76-139`) already implement this; reuse verbatim (A1 §7.4, A4A5 guardrails). **Consequence:** the Notte metered passthrough is denied by default; the direct path is admitted because it is local + free-to-hit.

### ADR (iv) — Untrusted generated-code sandboxing + promotion gates
**Decision:** AI-generated extraction functions are **untrusted**. They run as an isolated process behind the transport seam, returning only `TransportResponse`/the v2 envelope; sandboxed (read-only rootfs + tmpfs, resource limits, scoped secrets), pinned to immutable version identities, and promoted only after **human review** (mirror `reviewed_permission`) + contract-parity tests.
**Rationale:** reuse `compose.release.json` posture (read_only + tmpfs, `pull_policy: never`, frozen env) and immutable pinned identities (`NOTTE_FUNCTION_ID/VERSION`, `FUNCTION_ID/VERSION`) per A6A7 guardrails; generated code never writes availability — the write barrier (`write_barrier.py`) + `AvailabilityRefreshService` owns settlement (A1 §7.4, A4A5).

### ADR (v) — SSPL `notte-sdk` handling
**Decision:** **DROP `notte-sdk` from the shipped default runtime.** Remove it from the zero-cost execution path; if the paid Notte passthrough is retained as an authorized fallback, **isolate** it behind an optional import / optional extras so the default factory runtime imports and ships no SSPL code. Do **not** deprecate the concept — keep the adapter, gate the dependency.
**Rationale:** (1) The local `DirectHTTPTransport` already replaces the runtime need, so the SDK is redundant on the $0 path. (2) `notte-sdk`/`notte-core` licence is **undeclared in wheel metadata** and its bundled LICENSE reads SSPL v1 (A2A3, A6A7). SSPL: personal/VPS **internal** use is fine, but **offering the tracker as a service triggers source-release** — an unacceptable footgun for a shipped runtime. (3) It pulls telemetry (PostHog/Scarf) and cloud-auth surface. **Consequence:** the shipped factory's licence surface stays permissive (psycopg LGPL / certifi MPL weak copyleft only, no SSPL). Blocking follow-up: get the authoritative `notte-sdk` LICENSE/ToS on record (§8) before any future re-enable.

### ADR (vi) — Factory-inside-existing-factory (no new orchestration platform)
**Decision:** the extraction-function factory is a **specialized workflow inside the existing software factory**, not a new platform: (a) one more `AvailabilityTransport` subclass selected via `get_transport()`/`AVAILABILITY_EGRESS`, (b) an "extraction-function" entry in the existing registry pattern, producing the existing v2 output contract. Orchestration stays `AvailabilityRefreshService` + the two DB-backed worker lanes; persistence = Postgres; policy = `source_permissions`; evidence = custody/observation projection.
**Rationale:** the deterministic substrate is **already mature** (durable reservations, single-attempt transport, sealed custody, HMAC admission, zero-spend ceiling, DB-as-queue, validated in-process scheduler) — A4A5 §A5. Adding Celery/Valkey/Temporal would duplicate solved concerns and violate `docs/DELEGATION.md:1142` ("Do not add Celery/Redis unless explicitly approved"). **Consequence:** DROP all new orchestrators; BUILD only the thin factory layer + the AI-generation half.

---

## 5. Updated dependency DAG (mermaid)

Adjusted to Phase A findings. `A` = Phase A tracks complete; `A8` = this report; **U1** = direct-no-proxy acceptance probe (owner-authorized, Phase B/F gate); **F-1** = CLOSED by #252 on `b3dd341`; **LIC** = notte-sdk licence declaration blocker.

```mermaid
flowchart TD
    A["Phase A tracks A1,A2/A3,A4/A5,A6/A7<br/>(DONE, base b3dd341)"] --> A8["A8 consolidation<br/>(this report · READY_FOR_CHATGPT_REVIEW)"]
    A8 --> B["Phase B — contracts<br/>(S1 transport, S5 v2 output, S4 zero-cost, receipts)"]
    DROP["DROP ratification<br/>NotteFunctionTransport · cohort/0022 · Stage-D · experiment_runner<br/>(merged on master; keep-dormant vs remove)"] -. "Phase B decision — owner/ChatGPT ratify" .-> B
    SCOPE["A1-U5 factory scope<br/>JustWatch-only vs all 14 sources<br/>(OPEN — do not presume)"] -. "Phase B decision" .-> B
    B --> B7["B7 — contract review gate"]
    B7 --> VS["Minimal vertical slice<br/>(local synthetic exec · no Notte key · parity fixture · sandbox deny-paid)"]
    VS --> U1{"U1 gate<br/>direct no-proxy POST<br/>to apis.justwatch.com/graphql<br/>accepted? (owner-authorized probe)"}
    U1 -- "200/400 clean JSON" --> DIRECT["Direct HTTP executor primary<br/>ZERO-cost, $0"]
    U1 -- "403 / challenge" --> FALLBACK["curl_cffi TLS fallback →<br/>local Playwright (NotteSession, no cloud)"]
    DIRECT --> CD
    FALLBACK --> CD["C / D in parallel<br/>C: source/adapters breadth · D: AI-for-discovery/repair (offline)"]
    B7 --> CD
    CD --> F["Phase F — hardening<br/>(pacing/ToS, anti-bot, custody evidence)"]
    F --> SEC["Independent security review<br/>(sandbox, scoped secrets, write barrier, SSPL isolation)"]
    SEC --> G["Phase G — ship (owner sign-off)"]

    F1["F-1 passthrough pin"] -. "CLOSED by #252 (1969b79) on b3dd341" .-> A8
    LIC["LIC: notte-sdk licence undeclared<br/>(ADR v: DROP from shipped runtime)"] -. blocks .-> G
    SEC -. requires .-> LIC
```

**Gate annotations:** **U1** gates DIRECT vs FALLBACK (and therefore the `LOCAL_EXECUTION_PROVEN`/`ZERO_EXTERNAL_API_COST_PROVEN` claim). **F-1** is closed (`1969b79`, PR #252) — no longer a gate. **LIC** blocks Phase G ship until `notte-sdk` is either dropped from the shipped runtime (recommended, ADR v) or its licence is declared and cleared.

---

## 6. Vertical-slice definition (post-Phase-B gate, per ChatGPT)

**Goal:** the smallest end-to-end proof that the factory executes locally at $0, produces the contracted output, and cannot spend, with no dependence on Notte keys — before any breadth (C/D) or ship (G).

**Scope (one title, one market, one operation):**
1. **Local synthetic execution, no Notte key.** Run a `selfhosted` `AvailabilityTransport` subclass (direct `requests` path) against a **recorded fixture** / loopback stub — zero external calls, `AVAILABILITY_EGRESS=selfhosted`, `NOTTE_API_KEY` unset. Must succeed and emit a `TransportResponse`.
2. **Contract parity fixture.** Feed the transport output through the v2 contract (`build_envelope`/`build_offer_record`/`dedupe_offers`/`resolve_markets`) and assert byte/field parity against a golden envelope derived from the **same** synthetic payload — proving the de-Notte'd contract is canonical.
3. **Sandbox deny-paid test.** With an unknown/metered cost signalled, the executor **denies before egress** (no network), raising `SourceQuotaExceeded`; assert zero outbound requests and zero spend.
4. **Independent review.** A separate reviewer signs off the slice: seam-only execution, no direct `Offer` writes (write barrier intact), SSPL code not imported on the default path.

**Acceptance checks (all must pass):**
- [ ] Slice runs with `NOTTE_API_KEY` **absent** and `AVAILABILITY_EGRESS=selfhosted`; **zero** outbound network in CI (`requests` mocked) — prove via RESPX/mocks + a guard that fails on real sockets.
- [ ] v2 envelope parity: fixture → `build_envelope` equals golden (field-for-field, `schema_version=2`, Notte `meta` stripped).
- [ ] Deny-paid: a metered/unknown descriptor ⇒ `SourceQuotaExceeded`, **0** HTTP calls, **0** spend, reservation not settled.
- [ ] Determinism: two runs on the same fixture produce identical envelopes.
- [ ] Isolation: default runtime import graph contains **no** `notte_sdk`/`notte_core` module (assert via import-hook test) — enforces ADR v.
- [ ] No-manual-write: slice cannot persist `Offer` directly; only the refresh service does.
- [ ] Reviewer sign-off recorded (immutable pinned versions, scoped secrets, read-only sandbox posture).

Passing the slice does **not** prove U1; U1 is a separate, owner-authorized live probe. The slice proves **local execution + contract + deny-paid + isolation** offline.

---

## 7. Model / provider ledger

**Verified IDs actually used (from track reports + coordinator probes; no IDs invented):**

| Provider/model ID | Probe result | Source |
|---|---|---|
| `oz-free-hy4-flash-free` | **OK** (answered) | coordinator probe; A1 §72 |
| `ag-gemini-3.5-flash-lite` | **OK** (answered, fast) | coordinator probe; A1 §72 |
| `oz-free-deepseek-v4.1-flash-free` | **429** (exhausted) | coordinator probe; A1 §72 |
| `oz-free-seaglass-alpha-free` | **503** | coordinator probe; A1 §72 |

Track note: the four Phase A tracks and this A8 packet were produced by `opencode/big-pickle` directly (no omniroute routes invoked by the workers — A1 §72). The above are the coordinator's prior routing-probe results, recorded, not re-probed.

**Recommended Phase B/C/D assignments per plan tiers (stronger families for architecture/security; fallbacks listed; no invented IDs):**

| Phase / work | Tier | Primary | Fallback |
|---|---|---|---|
| **B contracts** (S1/S5/S4 schemas, validators) | strong reasoning | `ag-gemini-3.5-flash-lite` (verified OK) | `oz-free-hy4-flash-free` (verified OK) |
| **B7 contract review** | strong reasoning / adversarial | strong family (Claude/GPT-class via owner's subscription — *direct-subscription investigation remains OPEN*) | `ag-gemini-3.5-flash-lite` |
| **C source/adapters breadth** | standard | `oz-free-hy4-flash-free` | `ag-gemini-3.5-flash-lite` |
| **D AI discovery/repair (offline)** | standard, offline-only | `oz-free-hy4-flash-free` | local MLX/llama.cpp (offline, optional) |
| **F hardening + security review** | strongest available / independent | strong family (security) — *direct-subscription OPEN* | separate reviewer agent (independent) |
| **A8 / architecture synthesis** | strongest available | strong family — *direct-subscription OPEN* | `ag-gemini-3.5-flash-lite` |

**Caveats:** `oz-free-deepseek` (429) and `oz-free-seaglass` (503) are **not** reliable primaries — use only as last-resort fallbacks. The "strong family for A8/architecture/security" line depends on the **open direct-subscription investigation** (whether the owner wires a first-party subscription model); until resolved, fall back to the verified free IDs. No provider IDs are invented here.

---

## 8. Blockers / unknowns register (+ effort/risk per BUILD item)

### 8.1 Blockers / unknowns

| ID | Item | Type | Owner/next | Phase |
|---|---|---|---|---|
| **U1** | Does a bare server-side, **no-proxy** `POST` to `apis.justwatch.com/graphql` (reviewed headers, no browser/cookies) return clean JSON, or is it anti-bot/WAF gated? Decides DIRECT-primary vs browser-fallback. | **Blocker for execution-token** | **Separate owner-authorized probe** (single controlled request) | B/F |
| **U2** | Captcha requirement under realistic volume / datacenter egress (local path has no solver by default). | Unknown | Follows U1 | B/F |
| **U3** | Proxy sourcing/cost **if** U1 forces browser fallback (target is to eliminate the ~97% proxy driver). | Unknown | Follows U1 | F |
| **LIC** | `notte-sdk`/`notte-core` licence **undeclared** in wheel metadata; bundled LICENSE reads SSPL v1. | **Blocker for ship of Notte path** | Declare licence / ToS **or** ADR v (drop from shipped runtime) | B/G |
| **U4** | SSPL v1 obligations if the tracker is ever offered as a service. | Legal unknown | Owner decision (ADR v posture mitigates) | G |
| **P-1** | Per-invoke pricing residual unknowns (proxy GB vs runtime split; volume scaling of the $0.0103 smoke). | Pricing unknown | Metered only if cloud path retained; $0 path sidesteps | B/F |
| **U5** | Telemetry-disable + local Playwright/Chromium install footprint for self-host (if browser fallback needed). | Ops unknown | If U1 forces browser | F |
| **U6** | Whether the pinned JustWatch GraphQL document/headers stay valid over time (persisting-query drift). | Maintenance risk | Runtime canary + refresh cadence | F/G |
| **F-1c** | `notte_global_contract.py:26-27` legacy `FUNCTION_ID fe1b97b6` const (contract meta, distinct from the #252 passthrough re-pin). | Cleanup | De-Notte envelope meta in Phase B | B |

> **F-1 (passthrough identity) is CLOSED by #252** — not a blocker. `F-1c` is cosmetic contract-meta only.

> **ID reconciliation:** the IDs in this operational register are *track-local*. A1's architecture unknowns use a separate **U1–U8** set, consolidated in **§9.6** — where A1-U1/A1-U2 are the same *direct-no-proxy acceptance* probe as **U1** here, and **A1-U5 is the factory-scope decision (JustWatch-only vs all 14 sources), surfaced for Phase B and deliberately not presumed**. Read §9.6 as the authoritative A1 wording; this table keeps the operational/pricing blockers (LIC, P-1, U2–U6) under their reporting-track IDs.

### 8.2 Effort / risk per **BUILD** item

| BUILD item | Effort | Risk | Notes |
|---|---|---|---|
| `selfhosted` `AvailabilityTransport` subclass + `get_transport` branch (ADR i/ii/vi) | **S** (thin; mirrors `DirectHTTPTransport`) | Low | Reuses seam/validators/budget verbatim |
| De-Notte v2 contract wiring into refresh (S5) | **S–M** | Low | Contract already code-complete; only meta strip + wire-in |
| Extraction-function registry entry | **S** | Low | Clone `registry.py` pattern |
| `curl_cffi` anti-bot escape hatch | **S** (conditional) | Med | Only if U1 403; keep behind flag |
| Local Playwright fallback adapter | **M** | Med–High | RAM/nondeterminism; only if U1 forces browser (ADR ii) |
| Untrusted-code sandbox + promotion gate (ADR iv) | **M** | Med | Reuse `compose.release.json` posture + import-isolation test |
| AI-generation/discovery/repair half (control plane, offline) | **M–L** | Med | Offline only; no runtime hook exists today (A4A5) |
| SSPL isolation (ADR v: optional-import Notte adapter) | **S–M** | Low | Remove from default runtime; isolate adapter |

**Build effort concentration:** the runtime executor is **already built** (`DirectHTTPTransport`) — BUILD is thin (subclass + contract wire-in + registry). The larger, riskier BUILD is the **offline AI control plane** (discovery/repair), which never touches the hot path.

---

## 9. A1 formal worker_done fold-in — consolidated REUSE / ADAPT / BUILD / DROP (Phase B decision surface)

Anchor: A1's formal `worker_done` (dispatch `ctx_30d24d949b6e`, report `/tmp/phaseA-a1-report.md`) is folded in here explicitly. This is the **single** REUSE/ADAPT/BUILD/DROP surface the factory's Phase B inherits from A1; it changes nothing in the verdict (§10) and executes nothing. Crucially, every DROP below that touches code **already merged on `b3dd341`** is a **Phase-B architecture decision requiring owner/ChatGPT ratification** — not an action A8 takes.

### 9.1 REUSE (already on `b3dd341`; keep, wire in, do not rebuild)

| Asset (cite) | Why reuse |
|---|---|
| Transport + response + validators — `AvailabilityTransport._send -> TransportResponse` `justwatch_transport.py:332,265`; `DirectHTTPTransport` `:381/384/395`; request contract + validators `:341,:365` | the sole credential-free egress primitive, with exact request pinning |
| Budget / `_reserve` — `_reserve :217`, `check/charge/record :174-215`, `JustWatchRequestBudget` `models.py:143`, `SourceQuotaExceeded` `base.py:76-139` | durable pre-send reservation + fail-closed zero-cost gate |
| `JustWatchClient` + parsers `justwatch_client.py:689/367/872` | deterministic GraphQL build/parse, egress-free; needs transport injection only |
| Source protocol + registry — `base.py:281,244,168`; `registry.py:33`; `__init__.py:38-54` (**14 sources**) | source-agnostic contract + explicit slug→factory map, to clone for the extractor registry |
| `AvailabilityRefreshService` `services/refresh.py:242` | SyncRun lifecycle, normalize, persist (write barrier intact) |
| Scheduled entrypoints — `refresh_availability.py` (90/day sweep), `refresh_worker.py` (queued lanes) | invocation unchanged |
| Offline fixtures — `tests/source_stubs.py`, `tests/fixtures/issue97_synthetic_justwatch.json`, `test_justwatch_reviewed_transport.py`, `test_notte_global_contract.py`, `test_issue97_notte_execution.py` | network-free golden/replay harness reused by factory tests |

### 9.2 ADAPT (keep the seam; change only the Notte-specific bits)

| Change | Where | What |
|---|---|---|
| `get_transport` selector branch | `justwatch_transport.py:585-600`, `AVAILABILITY_EGRESS` | add a `selfhosted`/registry route alongside `direct`/`notte` |
| Permission receipts | `source_permissions.py:271 reviewed_permission`, `INTERMEDIARIES :35-40`, `NOTTE_* :48-59` | add a **self-hosted route receipt**; **drop the `intermediary=="notte"` requirement** so a direct/self-hosted route can be reviewed + authorised |
| v2 envelope de-Notte | `notte_global_contract.py` (`build_envelope`, `meta`) | strip the producer `function id/version` + `intermediary` from `meta`; keep `schema_version=2` body fields |

### 9.3 BUILD (thin; not present today)

| Build item | Effort | Note |
|---|---|---|
| Self-hosted extractor **runtime/host** — a new `AvailabilityTransport` subclass (or `selfhosted` selector) returning `TransportResponse` | **S** | mirrors `DirectHTTPTransport`; the only new runtime surface |
| Extraction-function **registry** entry — clone the `registry.py:33` pattern | **S** | so a self-hosted extractor registers like the 14 sources |
| (only *if* U1 forces it) `curl_cffi` and/or local Playwright fallback adapter | S / M | browser path is gated on U1 evidence; never the default |

### 9.4 DROP — **Phase B decision to ratify** (merged on master today; A8 removes nothing)

These are present on `b3dd341` and **currently merged**, so removal is an architecture decision needing owner/ChatGPT ratification — A8 only recommends. Candidates: `NotteFunctionTransport` `justwatch_transport.py:502`; `notte_cohort_sdk.py`; `issue97_notte_{admission,cohort,custody,observation,runner}.py` + cohort models `availability/models.py:245-285` + migration `availability/migrations/0022_issue97_notte_cohort.py`; Stage-D `issue97_stage_d_*` + `0019_stage_d_run_ledger` + `AvailabilityStageDRun` `models.py:216`; `experiment_runner.py`.

**Cost of removal vs keeping dormant (flag for ratification):**
- *Remove now:* code deletion + reverse migrations `0022`/`0019` on a single-user prod DB (medium risk); loses the custody + observation provenance pattern, which is independently reusable; large diff across cohort auth/accounting.
- *Keep dormant (recommended through Phase B):* zero runtime cost when not imported/selected, but leaves the Notte/SSPL surface, tests, and import weight in-tree — the SSPL concern persists, mitigated only by ADR v keeping it out of the default import graph.
- **Recommendation:** keep dormant behind a non-default selector through Phase B; decide physical removal in F/G *after* the de-Notte'd v2 contract and self-hosted executor are proven, and only with owner/ChatGPT ratification.

### 9.5 Key asset — adopt the v2 contract as the factory output contract

`notte_global_contract.py` v2 (`SCHEMA_VERSION=2`, `build_envelope`, `build_offer_record`, `dedupe_offers`, `resolve_markets`) is **code-complete but test-only / unwired** — its only caller today is `tests/test_notte_global_contract.py`; nothing in the Django refresh path imports it. **Proposal (Phase B):** adopt it as the factory's canonical output contract (S5) after the §9.2 de-Notte of `meta`, then wire it into `AvailabilityRefreshService`. This is the highest-value single asset in the whole audit: the factory's output schema essentially already exists.

### 9.6 A1 unknowns U1–U8 — surfaced as Phase-B decisions (do not presume)

| ID | Question (A1 §5) | Phase-B disposition |
|---|---|---|
| **A1-U1** | Why Notte at all vs `direct`? Is datacenter/VPS egress blocked, or is Notte only an attestation path? | the single live **"U1 direct-no-proxy acceptance"** probe (§8.1 **U1**); owner-authorized, B/F |
| **A1-U2** | Egress reachability: can the host `POST apis.justwatch.com/graphql`? | collapses into the same U1 probe (network reason vs attestation) |
| **A1-U3** | Exact Notte function I/O `{query,variables}→{status,body,headers}` so the self-hosted equivalent is byte-compatible | confirm from `0c57b182` source / org JSON; **do not presume** shape |
| **A1-U4** | Op parity: Notte handles `search,seasons` only; must self-hosted cover `search,seasons,catalogue,providers,details,episodes`? | Phase-B scope decision |
| **A1-U5** | **Factory scope: JustWatch-only, or all 14 registered sources** (`__init__.py:38-54`)? | **Phase-B decision for ChatGPT/owner — DO NOT PRESUME** |
| **A1-U6** | ToS/legal: self-hosting the GraphQL passthrough = same posture as the Notte function? | owner legal decision (F) |
| **A1-U7** | Keep v2 canonical (recommended) while stripping function/intermediary `meta`, or fork per-producer? | Phase-B decision (§9.5 recommends canonical) |
| **A1-U8** | Retain `max_requests`/`minimum_interval` politeness gating at $0 (yes, for ToS)? | Phase-B/F (ADR iii keeps it) |

**Explicitly not presumed:** the factory's **source breadth (A1-U5) is open** — this packet assumes neither JustWatch-only nor all-14; it is a Phase-B decision for ChatGPT/owner.

---

## 10. Final verdict + outcome token

**Verdict: `READY_FOR_CHATGPT_REVIEW`**
**Outcome token: `PARTIALLY_PORTABLE`**

**Justification (honest, per allowed set):**
- **Passthrough execution IS local and $0 by construction.** `DirectHTTPTransport` (`justwatch_transport.py:381/384/395`) already executes the same JustWatch GraphQL passthrough credential-free, with no proxy/model/managed runtime, and is the **default** egress direction. The cloud function `0c57b182` adds only browser + proxy + captcha around that same POST (A1, A2A3). So on the *code* and *architecture* axes the port is done and zero-cost.
- **But full extraction portability is NOT yet proven.** The one thing A-tracks could not resolve from local evidence is **U1**: whether the target host can `POST` to `apis.justwatch.com/graphql` directly without a browser/proxy, or is WAF/anti-bot gated. Until an owner-authorized probe confirms it, the direct path is **unvalidated against the live endpoint**, and a browser fallback (with its RAM/nondeterminism/proxy costs) remains possible. That is why I do **not** claim `LOCAL_EXECUTION_PROVEN` or `ZERO_EXTERNAL_API_COST_PROVEN` — those require U1 acceptance, not just in-tree code equivalence.
- **Plus a genuine licence blocker.** `notte-sdk`/`notte-core` licence is undeclared and reads SSPL v1 (A6A7 §A6, A2A3); ADR v addresses it by dropping the SDK from the shipped runtime, but the declaration/decision is outstanding. This blocks a clean "ship" but does not block the local direct path.
- **Hence `PARTIALLY_PORTABLE`:** the deterministic passthrough is locally executable and $0 (high confidence, code-proven), but **full** extraction portability (live direct acceptance U1 + licence clearance) is partial and gated. This is the honest token; it distinguishes **passthrough-proven (local, in-tree)** from **full-extraction-unproven (U1 live)**.

**What ChatGPT is asked to review:** (1) the ADRs (§4), especially ADR v (SSPL: drop from shipped runtime — confirm vs isolate), and ADR iii (zero-cost deny rule); (2) the vertical-slice acceptance (§6) as the Phase-B exit gate; (3) confirm U1 is the correct single gate between `PARTIALLY_PORTABLE` and `ZERO_EXTERNAL_API_COST_PROVEN`; (4) the DAG ordering (§5); (5) the §9 **REUSE/ADAPT/BUILD/DROP** fold-in, in particular **ratifying the DROP of the merged `NotteFunctionTransport` / `notte_cohort_sdk` / `issue97_notte_*` + `0022` / Stage-D / `experiment_runner` machinery** (keep-dormant vs remove-and-migrate, with the removal-vs-dormant cost flagged in §9.4); and (6) **decide A1-U5 factory scope (JustWatch-only vs all 14 sources)** — this packet deliberately does not presume it.

---

**Provenance / read-only statement:** This is a documentation-only consolidation. No code changes, no commits beyond this single docs file, no push/PR/merge, no Notte/provider/TMDb calls, no paid spend, no audits re-run (spot-checked citations only: `justwatch_transport.py:381/384/395`, `TransportResponse :265`, `get_transport :589`; F-1 closure `1969b79`/PR #252; pins in `source_permissions.py:48-49` and `notte_global_contract.py:26-27`). Base `origin/master` = `b3dd3417e56608d54cf6a25527fea555e4b8e4c0` (unchanged).
