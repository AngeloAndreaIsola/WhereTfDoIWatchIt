# Notte account, credential and billing reconciliation

**Date:** 2026-12-10 (UTC 21:31 / CET 22:31; Phase 3 evidence appended later that day)  
**Scope:** Standalone infrastructure investigation. No #97/#103 authorization workflow restart, no feasibility-runner redesign, no new execution packet.  
**Authorization:** Read-only local inspection, authenticated read-only browser/API inspection, official SDK/CLI/docs analysis, sanitized local diagnostics, and one approved diagnostic API-key creation/secure storage. No function invocations, billable test calls, new charges, credential rotation/revocation, remote function mutation, production changes, WTDWI activation/merge/closure, or support-message send.  
**Verdict:** `PARTIAL — ACCOUNT_RECOVERY_OUTCOME_B`  
**Residual:** `OUTCOME_B_FUNCTION_RECOVERY_REQUIRED`; Anything API UI confirmation still pending.  
**Execution authorized:** `false`
**Secrets:** No raw API keys, cookies, tokens, or keyring values are included. Credentials are represented by length, prefix, masked suffix where already displayed by the provider, and keyed HMAC fingerprints. The fingerprint key is local and is not reproduced.

---

## 1. Executive summary

1. **The repository `.env` key is not the dashboard `default` key.** The dashboard key was created 2026-12-09, is the only key in the console, and displays the masked suffix `8cb`. The repository key was last written to `.env` on 2026-11-24 15:16 CET, is 73 characters, has a different suffix, and is not present in the console's single-key list. The two are distinct credentials.
2. **The dashboard and the Functions API are not the same wallet view.** The console organization `f8777706-057b-441c-9f00-fa10708d2955` is Free, has one member, shows **$5.92** available, **$0.00** usage over 30 days, **0 functions**, 0/5 parallel sessions, no payment method, and no auto-recharge. The repository key's workspace reports **25 sessions**, **38 function count**, **$4.0801** total cost, a **$10** top-up limit, **zero balances**, and **`is_usage_limit_exceeded: true`**. It also exposes four active functions, including the pinned `09303f5b-32b0-4fc3-8ae9-332838cbc53b`.
3. **The arithmetic correlation is not a reconciliation.** `$10 − $4.0801 = $5.9199`, which rounds to the dashboard's `$5.92`. But the dashboard organization shows `$0.00` usage and `0` functions, while the repository key's workspace shows `$4.0801` and 38 function count. The match is therefore either a coincidence, a shared account balance across different product/workspace namespaces, or a provider billing-representation issue. The supported interfaces do not distinguish these.
4. **The repository key's zero balances and exceeded flag are not explained by the available evidence.** `/usage` reports all three balances as `0.0`, `topup_limit_amount: 10.0`, `subscription_limit_amount: 0.0`, and `is_usage_limit_exceeded: true`, while the cost breakdown totals `$4.0801`. `/payments` is empty, `/payments/connection` is `not_connected`, and `/session-tag-limits` is empty. `/usage/logs` contains 924 unique API entries from 2026-11-17 through 2026-12-10, including 38 `workflows.runs.start`, 24 `sessions.start`, and 707 `page.execute`, but it is an API-call log, not a billing ledger, and contains no amounts. The zero-balance/exceeded state therefore remains provider-confirmation-dependent.
5. **The documented container runtime does not receive the Notte key.** `docker-compose.yml` does not pass `NOTTE_API_KEY` to `backend` or `worker`; `backend/.dockerignore` excludes `.env`; the Dockerfile copies the backend build context, not the repository-root `.env`; and `docs/DEPLOYMENT.md` §2 lists only TMDB, RapidAPI, and the frontend `BACKEND_URL`. The SDK's auth precedence is explicit key → `NOTTE_API_KEY` → CLI keyring. The CLI keyring is empty on this machine. If the app runs through the documented compose stack, it would therefore not resolve the repository key; if it runs outside Docker with `NOTTE_API_KEY` exported, it resolves that key. No local backend/Next.js process is running, and Docker Desktop's daemon is not reachable, so the live container environment could not be inspected. This is a configuration gap, not proof that production uses a different key.
6. **The repository `.env` was mode `0644`** (world-readable) and contained the only local Notte key. I applied `chmod 600 .env`; the credential value was not changed. This is a local hardening step, not a rotation.
7. **No function was run and no charge was initiated.** The `/usage` total was unchanged at `$4.0801` before and after read-only metadata calls. Those calls appear as `workflows.download` entries at `2026-12-10T20:47:31Z` and `20:47:39Z`; the provider may meter them with a lag, so this report does not claim they are provably free.

**Bottom line:** the dashboard/API discrepancy is explained as a **credential/workspace/namespace mismatch**, not as a simple ledger error within one wallet. The repository key is a different credential from the dashboard key, and the dashboard organization does not show the functions or usage that the repository key's workspace reports. The zero-balance/exceeded accounting is a separate, unresolved billing question. A correction is ready for owner approval: confirm the intended workspace, then either keep the repository key and reconcile its billing or create a fresh key in the intended organization and recreate/migrate the functions. Do not rotate, revoke, or start a run without that approval.

---

## 2. Credential inventory (Task A)

### 2.1 Method

- Read-only local file/config inspection.
- Keyed fingerprints: HMAC-SHA256 over the secret with a local 32-byte ephemeral key stored in the scratch directory with mode `0600`; only the first 16 hex characters are reported. The key is not reproduced. Fingerprints are comparable only within this investigation because the key is local.
- No raw key, cookie, token, or keyring value was printed. The dashboard's already-displayed masked suffix (`8cb`) is referenced only to compare the repository key.
- The repository `.env` was mode `0644` at inspection; it was changed to `0600` after inventory. The key value was not modified.

### 2.2 Findings

| Context | Location / alias | Length | Fingerprint / marker | Status | Notes |
|---|---|---:|---|---|---|
| Repository runtime key | `/Users/angeloandreaisola/Documents/GitHub/WhereTfDoIWatchIt/.env:56` (`NOTTE_API_KEY`) | 73 | HMAC-SHA256 `717544c82eb70f36`; prefix `sk-notte-` | Present; **not** the dashboard key | `.env` is gitignored (`.gitignore:21`), not in `git log --all -- .env`, and was last modified 2026-11-24 15:16 CET. Suffix does not match the dashboard's displayed `8cb`. Mode was `0644`; now `0600`. |
| Dashboard key | Console → API Keys → `default` | Not disclosed locally | Masked suffix `8cb`; created 2026-12-09; last used 2026-12-10 | Present in dashboard; **not** the repository key | Only key in the console (1–1 results). Owner: Angelo Andrea Isola. The full value is not displayed and was not obtained. |
| Notte CLI keyring | macOS Keychain service `notte-cli`, accounts `api_key:prod` and legacy `api_key` | — | No item found | Empty | `security find-generic-password` returned item-not-found for both accounts. |
| Notte CLI file backend | `~/.notte/cli/` | — | Only `update_check.json` | Empty | No encrypted key file. `~/.notte/.cache` contains only telemetry/download-version files. |
| 1Password | Desktop app / CLI integration | — | Not available | Unavailable | `op item list` failed: desktop app/CLI integration not reachable. No item enumeration was possible. |
| Hermes / MCP / shell | `~/.hermes`, shell rc files, MCP config | — | No literal `NOTTE_API_KEY` or `sk-notte-` value | No local credential found | Config scan covered `~/.hermes`, `~/.config`, shell rc files, and relevant directories. |
| Anything API | `https://anything.notte.cc/` | — | Signed out | No account | Public catalog; “Not signed in”; “Nothing shipped yet. Your endpoints land here.” Not the user's authenticated workspace. |
| Proposed replacement key | Not created | — | — | Not authorized | No new key was created, rotated, or revoked. |

**Distinct credential count:** one local credential (the repository `.env` key). The dashboard `default` key is a second, separate credential that is not stored locally. No CLI, MCP, Hermes, shell, or 1Password copy was found.

### 2.3 SDK/CLI resolution behavior (Task D input)

Installed SDK: `notte`, `notte-browser`, `notte-core`, `notte-sdk` **1.10.20** under the global Homebrew Python 3.15 environment. The repository `.venv` does not include the SDK.

`notte_sdk/auth.py:336-338`:

```python
def resolve_api_key(api_key: str | None, server_url: str) -> str | None:
    """Resolve an API key from code, then `NOTTE_API_KEY`, then the notte-cli keyring."""
    return api_key or os.getenv("NOTTE_API_KEY") or get_keyring_api_key(server_url)
```

- Keyring service: `notte-cli`; account: `api_key:prod` for production, with legacy `api_key` fallback. The macOS Keychain read is bounded and may prompt; it returned no item.
- File backend: `~/.notte/cli/<key>` encrypted with a fixed local password; only `update_check.json` exists, so no file key.
- Default API URL: `https://api.notte.cc` (production); `NOTTE_API_URL` can override it. The SDK has no documented workspace/organization header or selector in the inspected code; the API key binds the workspace. The console organization switcher is a UI control, not an SDK header.
- `justwatch_transport.py:348` calls `NotteClient(api_key=os.environ.get("NOTTE_API_KEY"))`. If the variable is set, the SDK uses that value; if it is `None`, the SDK falls back to the CLI keyring, which is empty, and would raise an authentication error.
- The pinned function source (`09303`, lines 11–23) calls `NotteClient()` with no explicit key, so it relies on the ambient environment/keyring in the function runtime. It does not select a workspace.

### 2.4 Runtime wiring finding

- `docker-compose.yml` `backend` and `worker` environments include `AVAILABILITY_CONSULT_METERED_ONLY_WHEN_UNRESOLVED`, `DEFAULT_PREFERENCE_PROVIDER`, `DJANGO_*`, `POSTGRES_*`, `RAPIDAPI_KEY`, `TMDB_API_KEY`, and `UNOFFICIAL_CATALOGUE_DISCOVERY_SCHEDULES`, but **not** `NOTTE_API_KEY`.
- `docker-compose.dev.yml` only overrides commands and mounts `./backend:/app`; it does not add `NOTTE_API_KEY`.
- `backend/.dockerignore` excludes `.env`; the build context is `backend/`, so the repository-root `.env` is not baked into the image.
- `docs/DEPLOYMENT.md` §2 says to copy `.env.example` to `.env` and configure TMDB/RAPIDAPI; it does not mention `NOTTE_API_KEY`.
- No local `manage.py`/`gunicorn`/`uvicorn` process is running; only local PostgreSQL is listening. Docker Desktop's daemon socket is not reachable (`/Users/angeloandreaisola/.docker/run/docker.sock` does not exist), so the container environment could not be inspected directly.

**Interpretation:** the documented compose stack would not supply the repository key to the backend. If the application is run outside Docker with `NOTTE_API_KEY` exported, it uses the repository key. If it is run through the documented compose stack without another injection, the Notte transport would fail to authenticate. The actual production/runtime credential therefore depends on a deployment/secret-injection path that is not present in the local compose files. This is a configuration gap to confirm with the owner; it is not evidence that the repository key is the wrong key.

---

## 3. Workspace/account comparison (Task B)

### 3.1 Console — authenticated Andrea profile (Ego Lite Profile 1)

Observed at `https://console.notte.cc` on 2026-12-10:

| Field | Observed value |
|---|---|
| Organization ID | `f8777706-057b-441c-9f00-fa10708d2955` |
| Organization name | Angelo Andrea's organization |
| Plan | Free |
| Members | 1 |
| Available balance | **$5.92** |
| Usage, last 30 days | **$0.00** across Browsing, LLM, Proxy, Function runs, Agent tools; 0 API calls |
| Functions dashboard | **All functions 0** |
| Direct pinned function URL | “Function unavailable — may not exist, or you may not have access.” |
| Parallel sessions | 0 / 5 |
| Advanced stealth / paused sessions | Not enabled for this organization |
| Vaults / Personas | 0 / 5 each |
| Rate limits | 50/minute, 200/hour, 600/day |
| Max session length | 15 minutes |
| File retention | 1 day |
| API keys | One key: `default`, created 2026-12-09, last used 2026-12-10, masked `sk-notte...8cb`, owner Angelo Andrea Isola |
| Payment method | No payment method yet; auto-recharge “No card yet” |
| Billing logs | One visible top-up entry: Dec 9 15:12, `+ $5.92`, wallet `$0` (the page's log view was partial/paginated) |
| Sessions page | Rows dated Aug 21–18, 2026 (SDK Python, Function, CLI, MCP, Console); the page also displayed “Viewing 0 results” while showing rows, so its list/filter state is unreliable |
| Organization switcher | One organization: Angelo Andrea's organization |

The console's billing page showed a `$5.92` balance and a visible Dec 9 top-up of `+ $5.92`; the wallet column showed `$0`. The usage page showed `$0.00` for 11 Nov–10 Dec. The limits page showed `$5.92 left`, Free plan, 0/5 parallel sessions, 0/5 vaults, 0/5 personas, and the rate/session limits above.

### 3.2 Anything API

`https://anything.notte.cc/` is a public catalog and was **signed out**:

- “Not signed in”; “Nothing shipped yet. Your endpoints land here.”
- It lists public catalog endpoints (Google, YouTube, Instagram, etc.), not the user's functions or balance.
- It is not an authenticated workspace view and does not explain the repository key's billing.

### 3.3 Repository-key workspace (Functions API)

Authenticated with the repository `.env` key against `https://api.notte.cc` on 2026-12-10:

| Field | Observed value |
|---|---|
| `plan_type` | `free` |
| `period` | `December 2026` |
| `session_count` | 25 |
| `function_count` | 38 |
| Browser cost | `$0.0073` |
| Proxy cost | `$1.33` |
| LLM cost | `$2.7292` |
| Function cost | `$0.0136` |
| `total_cost` | `$4.0801` |
| `subscription_limit_amount` | `0.0` |
| `topup_limit_amount` | `10.0` |
| `subscription_balance_amount` | `0.0` |
| `topup_balance_amount` | `0.0` |
| `balance_amount` | `0.0` |
| `is_usage_limit_exceeded` | `true` |
| `/functions` | 4 active functions (below) |
| `/payments` | `items: []`, no pages |
| `/payments/connection` | `mode: live`, `status: not_connected`, all identifiers null |
| `/session-tag-limits` | `items: []` |
| `/audit-events` | HTTP 403: “Audit log is available on the Startup plan.” |
| `/usage/logs` | 924 unique entries, 2026-11-17T17:19:26Z through 2026-12-10T20:47:39Z |

Active functions returned by `/functions`:

| Function ID | Name | Source | Self-healing | Latest version | Upload SDK | Created |
|---|---|---|---|---|---|---|
| `09303f5b-32b0-4fc3-8ae9-332838cbc53b` | JustWatch GraphQL Passthrough | python-sdk | false | `v20261201_085723` | 1.10.20 | 2026-12-01T08:57:23Z |
| `fe1b97b6-4d60-4371-ab9c-5a52f4f2d973` | JustWatch Country Offers | anything | true | `v20261124_150434` | dev | 2026-11-24T13:50:51Z |
| `52a90ddb-17f5-4b59-9464-f06463a53dfa` | Cineblog Movie Series Metadata | anything | true | `v20261117_172624` | dev | 2026-11-17T17:26:24Z |
| `502aec7f-c63f-4924-9892-a7e0db88a84f` | CineBlog01 Movie Metadata | anything | true | `v20261117_172359` | dev | 2026-11-17T17:23:06Z |

The pinned function metadata also returned: status `active`, `source: python-sdk`, `self_healing: false`, `default_runtime: standard`, `sdk_generation: v19`, `upload_sdk_version: 1.10.20`, `published: false`, `shared: false`, `domain: justwatch.com`, `required_secrets: []`, no schedule, version origin `python-sdk` with no heal/restore, and variables `query` (str, default `""`) and `variables` (dict, default `null`). The pinned source is 1,139 bytes / 23 lines; it creates `client.Session(proxies=True, solve_captchas=True)`, navigates to `https://apis.justwatch.com/graphql`, evaluates a fetch POST, and returns only `{status, body, headers}`. It contains no `session_id` field and never sets it to `null`.

### 3.4 Comparison

| Dimension | Console org `f877...` | Repository-key workspace |
|---|---|---|
| Plan | Free | Free per `/usage` |
| Members | 1 | Not exposed |
| Balance | $5.92 | `balance_amount` 0.0; all balance fields 0.0 |
| Usage | $0.00 / 30 days | $4.0801 / period “December 2026” |
| Functions | 0 | 4 active; `function_count` 38 |
| Sessions | 0/5 parallel; old rows only | `session_count` 25; 24 `sessions.start` log entries |
| Payment | No card; no auto-recharge | `/payments` empty; connection `not_connected`; no card surfaced |
| Key | `default`, created 2026-12-09, suffix `8cb` | Repository key, `.env` modified 2026-11-24, different suffix; not in keyring |
| Function access | Direct pinned URL unavailable | Pinned metadata/source accessible |
| Audit | Free plan; audit not mentioned | 403: audit requires Startup |
| Logs | Billing/usage pages only | 924 API log entries; no amounts |

**Finding:** the two views are not the same credential/workspace view as reported. The dashboard organization does not show the repository key's functions or usage. The repository key's workspace does not show the dashboard's `$5.92` balance or `$0.00` usage. This is consistent with a different workspace/organization, or with the same account but different product/workspace namespaces; the interfaces do not expose a workspace/org ID for the API key to prove which.

---

## 4. API versus dashboard billing (Task E)

### 4.1 Reconciliation table

| Field | Console org `f877...` | Repository-key workspace | Notes |
|---|---|---|---|
| Account/org ID | `f8777706-057b-441c-9f00-fa10708d2955` | Not exposed | API key workspace ID not returned by `/usage`, `/functions`, or `/functions/{id}` |
| Plan | Free | `free` | Both report free; this alone does not prove same workspace |
| Credential | `default`, created 2026-12-09, suffix `8cb` | Repository key, `.env` modified 2026-11-24, suffix not `8cb` | Distinct credentials |
| Balance | $5.92 | 0.0 (`balance_amount`, `topup_balance_amount`, `subscription_balance_amount`) | Dashboard is a UI balance; API is a structured balance |
| Subscription limit | Not shown / Free | 0.0 | — |
| Top-up limit | Not shown | 10.0 | The `$10` may be a cap, not a spendable wallet |
| Total cost | $0.00 / 30 days | $4.0801 / period “December 2026” | Different periods/scopes |
| Cost breakdown | $0.00 all categories | Browser 0.0073; Proxy 1.33; LLM 2.7292; Functions 0.0136 | API only |
| Usage-limit flag | Not shown | `true` | — |
| Payment connection | No card | `/payments` empty; `not_connected` | Dashboard has no card; API has no payment items |
| Auto-recharge | No card; unavailable | Not exposed | — |
| Session count | 0/5 parallel; old rows | 25 | Different scopes |
| Function count | 0 | 38; 4 active functions | Different scopes |
| Audit | Not applicable/ Free | 403: Startup plan | Not independent proof of mismatch |
| Observation | 2026-12-10 (browser) | 2026-12-10T21:xxZ (API) | Timestamps in UTC |

### 4.2 Arithmetic and interpretations

- `$10.00 − $4.0801 = $5.9199`, which rounds to `$5.92`.
- The dashboard balance is `$5.92`; the API balances are `0.0`.
- The dashboard organization shows `$0.00` usage and `0` functions; the API workspace shows `$4.0801` and 38 function count / 4 active functions.
- Therefore the numerical match is **not** a demonstrated ledger reconciliation. It is consistent with:
  1. **Different wallets/organizations:** the dashboard `$5.92` belongs to org `f877...`; the API zero balances belong to the repository key's workspace. The arithmetic is a coincidence.
  2. **Same account, different product/workspace namespace:** the account balance is `$5.92`, while the Functions product/workspace reports zero product balances and its own usage. The console Functions page may be scoped to a different project/workspace.
  3. **Provider billing representation:** the API's zero-balance/exceeded fields are a different accounting view (e.g., a cap/limit, a product-level zero, or a pending/held balance) rather than the spendable wallet.
- The supported interfaces do not expose the API key's workspace/org ID, the ledger transaction IDs, or a field definition for `balance_amount`, `topup_limit_amount`, or `is_usage_limit_exceeded`. The SDK model (`notte_sdk/_generated/models.py:4192-4207`) has field names but no descriptions.

### 4.3 `/usage/logs` findings

- 924 unique entries across 10 pages (100 per page; last page 24), from `2026-11-17T17:19:26Z` to `2026-12-10T20:47:39Z`.
- Endpoint counts: `page.execute` 707, `workflows.download` 104, `workflows.runs.start` 38, `sessions.stop` 24, `sessions.start` 24, `page.observe` 16, `sessions.network.logs` 7, `scrape` 3, `sessions.script` 1.
- Activity is concentrated:
  - 2026-11-17: 17 `page.execute`, 2 `sessions.start`, 13 `workflows.runs.start`.
  - 2026-11-24: 646 `page.execute`, 12 `sessions.start`, 15 `workflows.runs.start`.
  - 2026-11-29: 28 `page.execute`, 2 `sessions.start`, 2 `workflows.runs.start`.
  - 2026-12-01: 16 `page.execute`, 8 `sessions.start`, 8 `workflows.runs.start`.
  - 2026-12-09/10: only `workflows.download` entries, including the two metadata calls at `20:47:31Z` and `20:47:39Z`; no function runs.
- The 38 `workflows.runs.start` and 24 `sessions.start` counts align with the `/usage` counters (`function_count` 38, `session_count` 25). The logs are API-call records, not a billing ledger; they contain no costs, wallet IDs, or transaction IDs.
- The `/usage` total was `$4.0801` before and after the metadata calls. The calls still appear as `workflows.download` entries. The provider may meter them with a lag; this report does not claim they are free. The brief's warning about read-only requests is therefore respected operationally, but the metadata calls were not proven cost-free.
- `/usage` period is `December 2026`, while the logs include 2026-11-17/24/29. The period label may be a billing period, a calendar month, or a trailing window; the API does not define it. This is another reconciliation ambiguity.

### 4.4 Other billing endpoints

- `/payments`: `items: []`, `page: 1`, `page_size: 20`, no next/previous.
- `/payments/connection`: `id: null`, `mode: live`, `status: not_connected`, all connection fields null. This does not prove the absence of a separate payment method; it only shows no connected payment object on this API key's workspace.
- `/session-tag-limits`: `items: []`.
- `/audit-events`: 403, “Audit log is available on the Startup plan.” This is not independent proof of a workspace mismatch because both interfaces report `free`; it is consistent with a different plan/feature entitlement or a different workspace.

---

## 5. Hypotheses H1–H10

| # | Hypothesis | Evidence for | Evidence against / limits | Status |
|---|---|---|---|---|
| H1 | Repository key belongs to a different organization or workspace | Repo key ≠ dashboard key (suffix; single-key list); dashboard 0 functions/$0 vs repo-key 4 functions/$4.0801; dashboard org Free/1 member; repo-key workspace 25 sessions/38 functions; audit 403 Startup; repo-key workspace has functions the console cannot access | Both report `free`; no workspace/org ID for the API key; could be same account with different product/workspace namespaces | **Likely, not proven** |
| H2 | Browser and API use different accounts/auth identities | Different creation dates; repo key owner not displayed; dashboard key owner Andrea; different key names/suffixes | Both are in Andrea's authenticated context; no evidence of a different person; the API key may be an older key of the same user | **Unknown; likely same user** |
| H3 | Anything API and Notte Console use different resource namespaces/accounting views | `anything.notte.cc` is a public catalog signed out; console Functions 0; API returns 4 functions; different product surfaces | The repo key is a Functions API key, not an Anything key; the discrepancy is not explained by Anything alone; the console is the standard Console, not the Anything app | **Partial / possible** |
| H4 | Repository credential predates the current dashboard key or comes from an old integration | `.env` last modified 2026-11-24 15:16 CET; dashboard key created 2026-12-09; repo key suffix differs; repo key is the older integration artifact | `.env` mtime is file modification, not key creation; the key could be newer but the file untouched; no key-creation timestamp for the repo key | **Likely** |
| H5 | CLI/SDK/env/MCP/shell overrides the intended credential | SDK precedence explicit → env → keyring; CLI keyring empty; `~/.notte/cli` has no key; no MCP/Hermes literal key; compose does not pass `NOTTE_API_KEY`; `.dockerignore` excludes `.env`; deployment doc omits it | If run outside Docker with env, the repo key is used; no second credential was found; the compose gap is a launch-configuration issue, not an alternate key | **Configuration gap confirmed; credential selection depends on launch** |
| H6 | API key uses a different environment, endpoint, API generation, or workspace context | Different hosts (console vs api); SDK default prod; no explicit workspace; API key workspace ID hidden | Same `api.notte.cc` endpoint; same Free plan; function metadata/source matches the pinned version; no staging endpoint or environment evidence | **Unknown / unsupported** |
| H7 | Usage response is stale, inconsistent, or misunderstood | Zero balances vs $4.0801 total; `topup_limit_amount` 10; exceeded true; logs lack amounts; period “December 2026” vs November logs; SDK model has no field descriptions | Could be correct semantics (limit vs balance; product-level zero; held/pending balance); no evidence of staleness | **Unresolved; provider confirmation required** |
| H8 | The `$10` top-up limit is not a spendable wallet balance | `topup_limit_amount` 10, all balances 0; `topup_balance_amount` 0; `/payments` empty; connection `not_connected`; dashboard has no card | The arithmetic implies a `$10` top-up; the dashboard shows a `$5.92` balance/top-up; the field names suggest a limit, but the API does not define it | **Plausible, not proven** |
| H9 | Promotional credits are available in one interface but not the other | No promotional fields in `/usage`; dashboard shows no promo; the `$5.92` could be promo/legacy | No evidence of promo credits; the dashboard's top-up entry is a regular top-up, not a promo | **Unsupported / unknown** |
| H10 | Legacy account/organization migration or product-namespace split explains the discrepancy | Repo key older; functions created 2026-11-17/24 and 2026-12-01; dashboard key newer; console 0 functions; possible migration/product split | No migration logs, workspace IDs, or account-change records; audit 403; both Free | **Plausible, not proven** |

**Most consistent combination:** H1 + H4 (the repository key is an older/different credential in a different workspace) with H7/H8 as the unresolved billing-representation question for that workspace. H3 is a possible mechanism if the difference is product/workspace namespace rather than a different organization. H2/H5/H6 are secondary; H5 is a real configuration gap in the local compose path.

---

## 6. Established root cause and limits

### 6.1 Established

1. The repository `.env` key and the dashboard `default` key are **different credentials**: different suffix, different creation/modification context, and the dashboard has only one key. The repository key is not the dashboard key.
2. The dashboard organization `f877...` has **0 functions, $0.00 usage, and $5.92**; the repository key's workspace has **4 active functions, 38 function count, $4.0801**, and zero balances with `is_usage_limit_exceeded: true`.
3. The repository key's workspace has historical activity: 924 API log entries, 38 workflow runs, 24 session starts, and 707 page executions, concentrated on 2026-11-17, 2026-11-24, 2026-11-29, and 2026-12-01. This is consistent with the four functions' creation dates and the Anything API development/self-healing activity described in the brief.
4. The documented container path does not pass `NOTTE_API_KEY` to the backend/worker; the CLI keyring is empty; the repository `.env` is the only local credential. If the app runs through that compose path without another injection, it would not resolve the repository key. If it runs with the variable exported, it resolves the repository key.
5. The `$5.92` / `$10 − $4.0801` arithmetic is a **correlation across different views**, not a ledger reconciliation. The dashboard's `$0.00` usage and `0` functions conflict with the repository key's `$4.0801` and 38/4 function counts.

### 6.2 Not established / remaining

- The repository key's workspace/org ID and whether it is the same account as `f877...` or a different organization/product namespace.
- The intended workspace for WTDWI: the dashboard organization or the repository key's workspace (where `09303` lives).
- The meaning of the zero balances and `is_usage_limit_exceeded: true`; whether this is a provider billing inconsistency, a product-level zero, a limit/cap semantics issue, or a held/pending balance.
- Whether the `$5.92` is a shared account balance, a different organization's balance, or a promotional/legacy allocation.
- Whether the repository key is stale or the dashboard key is the new intended key.
- The source of the LLM cost (`$2.7292`) and whether the pinned function (which has no LLM) or another function/proxy generated it; the logs show API calls but no costs.
- Whether the read-only metadata calls consumed credits with a lag; `/usage` was unchanged, but they appear in `/usage/logs`.

**Root-cause statement:** the dashboard/API discrepancy is explained by a **credential/workspace/namespace mismatch**: the repository key is not the dashboard key, and the dashboard organization does not show the repository key's functions/usage. The zero-balance/exceeded flag is a separate **billing-representation/provider-confirmation** issue that the available interfaces cannot resolve. The exact intended workspace and the provider ledger still require owner/provider input.

### 6.3 Phase 3 — Credential B, A/B comparison, and Outcome B (2026-12-10)

1. **A dedicated organization-scoped diagnostic key exists and is securely stored.** `WTDWI-diagnostic` was created in organization `f8777706-057b-441c-9f00-fa10708d2955`, masked as `sk-notte-o…f36`, length 77. It was stored in the macOS Keychain and the read-back matched the value. No existing credential was revoked or overwritten. It was used only for read-only metadata calls.
2. **The A/B/B comparison is established.** The repository key (Credential A) and the diagnostic key (Credential B) were used against the documented read-only metadata endpoints. The table below is sanitized; no key values are reproduced.

| Probe | Credential A — repository key (Personal workspace) | Credential B — `WTDWI-diagnostic` (organization) |
|---|---|---|
| `GET /usage` | `total_cost=4.0801`; `balance_amount`, `topup_balance_amount`, `subscription_balance_amount` all `0.0`; `topup_limit_amount=10.0`; `is_usage_limit_exceeded=true`; 25 sessions; 38 function count | `total_cost=0.0`; `balance_amount`, `topup_balance_amount`, `topup_limit_amount` all `5.9198`; `is_usage_limit_exceeded=false`; 0 sessions; 0 function count |
| `GET /functions` | 4 active functions, including `09303f5b-32b0-4fc3-8ae9-332838cbc53b` | 0 functions |
| `GET /functions/09303f5b-32b0-4fc3-8ae9-332838cbc53b` | 200; pinned metadata/source: `python-sdk`, `v20261201_085723`, `self_healing=false`, `standard`, `justwatch.com`, no required secrets | 403 with provider text: the function “is in your personal workspace, but this request comes from a different workspace. Use an API key from your personal workspace.” |
| `GET /payments` / `/payments/connection` | empty / `not_connected` | empty / `not_connected` |

3. **Outcome B is confirmed.** The new organization credential has the migrated balance (`5.9198`, displayed as `$5.92`) but cannot access the existing private functions. The 403 is a workspace-binding error, not a transient quota, permission, or stale-key error. The same 403 payload includes `session_id: null`; this establishes that the field is present and null in that error response, but it does not establish session semantics for a successful run.
4. **The functions did not move with the wallet.** The Personal workspace still owns `09303` and the other three functions. The organization has no functions. This is consistent with the 9 Dec email (“We moved the $5.92 left in your personal wallet to Angelo Andrea's organization … Nothing was spent”) and the 9 Dec changelog entry about the personal workspace moving into the organization. The arithmetic `$10 − $4.0801 = $5.9199` remains a cross-wallet correlation, not a ledger reconciliation: `$4.0801` is Personal historical spend; `$5.9198` is the organization balance.
5. **Recovery path.** No documented cross-workspace function export/import/migration was found in the official docs or public search. The provider-supported recovery is therefore to recreate only `09303f5b-32b0-4fc3-8ae9-332838cbc53b` in the organization from its pinned source/version metadata, subject to source permissions and separate owner approval. Do not recreate all four functions, and do not revoke/mutate the Personal function until the replacement is verified. If the provider offers a supported transfer, that path should be used instead.
6. **Permanent credential.** The organization-scoped diagnostic key is the only valid organization credential currently available. It can be promoted as the permanent WTDWI credential after function recovery, or replaced by a dedicated key created at that point. The dashboard `default` key should not be used for application traffic. The exact permanent name/creation is an owner decision; no new key has been created.

**Anything API UI status:** API-level function visibility is established above. The authenticated Anything API dashboard view (account settings, model integrations, BYOK, self-healing configuration) still requires the existing Safari tab to be switched to; no additional screenshot/tab search was performed. The API evidence is sufficient to establish that the functions remain in the Personal namespace, but it is not a substitute for the dashboard's account-level configuration.

---

## 7. Proposed correction (Task F)

Do **not** rotate, revoke, overwrite the repository key, or start a function run without owner approval. Prepare the smallest reversible path; choose one branch after confirming the intended workspace.

### Branch A — Repository key's workspace is the intended WTDWI workspace

1. Keep the repository key as the runtime credential (or rotate only with approval and a verified replacement).
2. If the runtime is containerized with the documented compose stack, add `NOTTE_API_KEY` through an approved secret/environment injection (not a committed file), or document the non-compose launch that exports it. Do not commit the key.
3. Record the repository key's workspace/org ID and function ownership in the run book; treat the console organization `f877...` as a different view, not the runtime wallet.
4. Request a provider ledger reconciliation for the zero balances and `is_usage_limit_exceeded: true`; include the `/usage` field definitions and the 924-entry log summary. Do not start a run until the provider confirms the wallet/limit state.
5. If the provider confirms the workspace is intended but the zero-balance state is a provider inconsistency, open a billing correction; do not purchase credits or change the plan without approval.

### Branch B — Console organization `f877...` is the intended WTDWI workspace

1. Create a fresh dedicated API key in the verified console organization (owner action; do not paste the key into chat). Store it in an approved local secret location (1Password/Keychain/secret manager), not in the repository or chat.
2. Compute/record a keyed fingerprint and compare it to the dashboard key's masked suffix/creation context before switching. In Phase 3, `WTDWI-diagnostic` (`sk-notte-o…f36`, 77 chars) was created in the organization and stored in Keychain; it is valid for read-only metadata but is diagnostic, not yet the permanent application credential.
3. Prepare a reversible configuration change: keep the old repository key in place, add the new key as a separate variable/secret, switch the runtime via the approved environment, and roll back by restoring the old reference. Do not modify the existing `.env` value until the replacement is verified. The local Compose patch now injects `NOTTE_API_KEY` into backend/worker only when the operator sets it; `AVAILABILITY_EGRESS=notte` remains the explicit activation switch.
4. Because the console organization has 0 functions, the existing functions (including `09303`) are not available there; the B key returns a 403 stating that `09303` is in the Personal workspace. The smallest safe path is to recreate only `09303` in the organization from its pinned source/version metadata, or to confirm a supported transfer/migration path with the provider. Do not recreate all four functions unnecessarily. Do not assume that access to the correct wallet grants access to the existing private function.
5. Validate with read-only metadata calls (`/functions`, `/functions/{id}`, `/usage`) before any live run. No live JustWatch search, function invocation, or billable test call without separate approval.
6. If function recreation is required, preserve the pinned source and version metadata; document the new function ID/version and update the application configuration only after the owner approves.

### Branch C — The repository key is stale and the dashboard key is the intended key, but the function must move

This is a subset of Branch B: the correct workspace is the dashboard organization, so a fresh key plus function recreation/migration is required. Do not reuse the old key for the new workspace; do not assume the function transfers.

### Security hardening

- `.env` was changed from `0644` to `0600`; the key value was not changed. Continue to keep `.env` gitignored and out of images (`backend/.dockerignore` already excludes it).
- Prefer a secret manager/Keychain item over a plaintext `.env` for the runtime key; if `.env` is retained, keep it `0600` and back it up encrypted.
- Do not print keys in logs, prompts, or reports. The report uses fingerprints and masked suffixes only.

### Verification before execution

- Re-run the credential inventory and confirm the intended key's fingerprint/suffix/creation context.
- Re-read `/usage`, `/functions`, `/functions/{id}`, `/payments`, and `/usage/logs` in the intended workspace.
- Confirm the intended workspace/org ID and that the pinned function/version is present.
- Confirm no auto-recharge, no card, no additional charges, and no paid fallback for the proposed execution.
- Only then consider a bounded run, if the owner explicitly authorizes one; this investigation did not.

---

## 8. Verification matrix (Task G)

| Context | Function visibility | Billing fields | Workspace binding | Access eligibility | Payment/auto-recharge | Run authorized? |
|---|---|---|---|---|---|---|
| Repository `.env` key | 4 active functions via `/functions`; pinned metadata/source accessible; console cannot access | `$4.0801`; zero balances; exceeded true; `$10` top-up limit | Not exposed; differs from dashboard key/org | API key valid; function metadata/source readable | `/payments` empty; connection `not_connected`; no card surfaced | **No** — no run started |
| Console `default` key | Dashboard Functions 0; direct pinned URL unavailable | Dashboard `$5.92`; `$0.00`/30 days | Org `f877...`; full value not locally available | Dashboard session authenticated; key value not displayed | No card; no auto-recharge | **No** |
| Diagnostic org key `WTDWI-diagnostic` | `/functions` 0; pinned `09303` 403 workspace-binding | `/usage` `$5.9198` balance/top-up limit; `total_cost=0.0`; exceeded false | Org `f877...`; created 2026-12-10; 77 chars; Keychain-verified | Read-only metadata 200; pinned 403; no function invocation | `/payments` empty; connection `not_connected` | **No** |
| CLI keyring | No key | — | — | Empty | — | **No** |
| 1Password | Unavailable (desktop integration) | — | — | Unavailable | — | **No** |
| Hermes/MCP/shell | No literal key | — | — | No credential found | — | **No** |
| Anything API | Public catalog, signed out | No account | Not authenticated | Not signed in | — | **No** |

The matrix is intentionally negative on execution: no context was authorized to run a function, and no run was started.

---

## 9. Remaining uncertainties

1. Whether WTDWI should recreate only `09303` in the organization or keep the Personal workspace as the function namespace. The API proves the function remains Personal and the organization has 0 functions; the owner must choose the operating model.
2. Source permissions and provider acceptance for recreating `09303` in the organization, and whether the provider offers a supported transfer rather than recreation.
3. Whether the organization-scoped diagnostic key should be promoted as the permanent WTDWI credential or replaced by a dedicated key created after function recovery.
4. The exact Anything API dashboard account-level configuration (model integrations, BYOK, self-healing, settings) has not been inspected in the authenticated UI; API-level function visibility is established.
5. The zero-balance/exceeded semantics for the Personal workspace remain provider-confirmation questions; the organization balance is now clearly `$5.9198`, but the Personal ledger/ledger-field definitions are still unresolved.
6. Source of the LLM cost (`$2.7292`) and whether the pinned function (no LLM) or another function/proxy generated it; metadata-call metering lag is not excluded.
7. The actual runtime launch path (compose vs non-compose) and whether secret injection exists outside the local files; the Compose patch is local and not activated.
8. The full payment/top-up ledger; `/payments` is empty and `/payments/connection` is `not_connected`, which does not prove the absence of a separate payment method.

---

## 10. Exact owner action required

1. **Confirm the operating model:** recreate only `09303f5b-32b0-4fc3-8ae9-332838cbc53b` in organization `f8777706-057b-441c-9f00-fa10708d2955` from its pinned source/version metadata, or keep the Personal workspace as the function namespace. Do not recreate all four functions. This is the only decision that determines whether a remote function recovery action is needed.
2. **Approve the recovery scope if recreation is chosen:** the single pinned function, source `python-sdk`, version `v20261201_085723`, `self_healing=false`, `default_runtime=standard`, domain `justwatch.com`, no required secrets, and the existing `query`/`variables` variables. Source permissions and provider acceptance still apply. No remote mutation or recreation has been performed.
3. **Decide the permanent credential:** promote the Keychain-stored `WTDWI-diagnostic` key as the permanent WTDWI credential after recovery, or create a dedicated key at that point. Do not use the dashboard `default` key for application traffic. If the diagnostic key is to be replaced, create a new organization key only after the recovery plan is approved.
4. **Approve the local secret-injection patch:** it is implemented and offline-tested (6 tests pass), and `docker compose config` validates. It injects `NOTTE_API_KEY` into backend/worker only when set; `AVAILABILITY_EGRESS=notte` remains the explicit activation switch. No production activation, image bake, or committed secret is authorized.
5. **If Anything API account-level inspection is required:** switch the existing Safari tab to `https://anything.notte.cc/personal/settings/api-keys` and confirm the workspace selector and function list. No login is required if that tab is already authenticated; no additional screenshot/tab search is needed.
6. **If a support request is desired:** approve the updated migration/recovery draft below. It has not been sent.
7. **Confirm no financial action:** no top-up, plan change, paid fallback, new charges, credential rotation/revocation, production activation, merge, or issue closure. The diagnostic-key creation was the only credential mutation and was explicitly approved.

**Local hardening already applied:** `.env` mode `0600`; `.env` value unchanged. `NOTTE_API_KEY`/file helper added to `justwatch_transport.py` with fail-closed errors; backend/worker Compose injection added; `docs/operations/phase17-notte-local-development.md` updated. The diagnostic key is in Keychain; the original repository key is untouched.

---

## 11. Evidence references and timestamps

### Local files / configuration

- `/Users/angeloandreaisola/Documents/GitHub/WhereTfDoIWatchIt/.env:56` — `NOTTE_API_KEY` (value not reproduced); file mode `0600`; mtime `2026-11-24T14:16:16Z`; 2,806 B / 56 lines. The value was not changed by the Phase 3 work.
- `.gitignore:21` — `.env` ignored.
- `backend/availability/sources/justwatch_transport.py:318` — `_notte_api_key()` fail-closed helper (env or `NOTTE_API_KEY_FILE`, no repository fallback); `:367` — pinned function path passes the resolved key to `NotteClient`.
- `backend/.dockerignore` — excludes `.env`.
- `docker-compose.yml:41` — backend `NOTTE_API_KEY` optional external injection; `:131` — worker same; default remains direct.
- `docker-compose.dev.yml` — inherits base environment; overrides commands/volumes only.
- `docs/operations/phase17-notte-local-development.md` — “Notte credential injection” section added.
- `backend/availability/tests/test_notte_transport_config.py` — 6 offline tests: missing/blank fail closed, env/file precedence, unreadable file fail closed. `manage.py test` result: 6 passed.
- `~/.notte/cli/update_check.json` — CLI update check only; no key file.
- `~/.hermes`, shell rc files, MCP config — no literal Notte key found.
- Installed SDK 1.10.20: `notte_sdk/auth.py:336-338` (precedence), `notte_sdk/_generated/models.py:4192-4207` (UsageResponse fields).
- Pinned source downloaded read-only from the function's signed source URL; 1,139 bytes / 23 lines; key lines 11–23 create `client.Session(proxies=True, solve_captchas=True)` and return `{status, body, headers}`; no `session_id`.
- Credential B `WTDWI-diagnostic`: org `f8777706-057b-441c-9f00-fa10708d2955`, created 2026-12-10, 77 chars, masked `sk-notte-o…f36`, stored in macOS Keychain; Keychain read-back matched. It was used only for read-only metadata probes.

### API observations (2026-12-10, UTC)

- `GET /usage` with the repository key — `$4.0801`, zero balances, `is_usage_limit_exceeded: true`, `topup_limit_amount: 10.0`, 25 sessions, 38 function count. Unchanged before/after metadata calls.
- `GET /usage/logs?page=1..10&page_size=100` with the repository key — 924 unique entries, 2026-11-17T17:19:26Z to 2026-12-10T20:47:39Z; endpoint counts and daily concentration as in §4.3. The two `20:47:31Z` / `20:47:39Z` entries are this investigation's metadata/source downloads.
- `GET /functions` with the repository key — 4 active functions (table in §3.3).
- `GET /functions/09303f5b-32b0-4fc3-8ae9-332838cbc53b` with the repository key — pinned metadata (version, source, self-healing, upload SDK 1.10.20, etc.).
- `GET /payments` — empty; `GET /payments/connection` — `not_connected`; `GET /session-tag-limits` — empty; `GET /audit-events` — 403 Startup plan.
- **Credential B (`WTDWI-diagnostic`, organization)** — `GET /usage` returned `total_cost=0.0`, all three balances/top-up limit `5.9198`, `is_usage_limit_exceeded=false`, 0 sessions/0 function count. `GET /functions` returned an empty list. `GET /functions/09303f5b-32b0-4fc3-8ae9-332838cbc53b` returned HTTP 403 with provider text: the function “is in your personal workspace, but this request comes from a different workspace. Use an API key from your personal workspace.” `GET /payments` and `/payments/connection` were empty/`not_connected`. The 403 payload included `session_id: null`.
- The `/usage` total was checked before and after metadata calls; it did not change. The metadata calls still appear in `/usage/logs` as `workflows.download`; provider metering with a lag is not excluded.

### Browser observations (2026-12-10, Ego Lite Profile 1 “Andrea”)

- `https://console.notte.cc` — org `f877...`, Free, 1 member, `$5.92`, `$0.00`/30 days, Functions 0, 0/5 sessions, no card, no auto-recharge, one API key `default` created 2026-12-09/last used 2026-12-10/masked `8cb`; direct pinned function URL “Function unavailable”; sessions rows dated Aug 2026 with an inconsistent “Viewing 0 results” label.
- `https://console.notte.cc/billing` — `$5.92`, Free, no payment method, auto-recharge “No card yet”, one visible Dec 9 top-up `+ $5.92`/wallet `$0`, no receipts, usage table `$0.00` for 11 Nov–10 Dec.
- `https://console.notte.cc/billing/limits` — `$5.92 left`, Free, 0/5 parallel sessions, 0/5 vaults, 0/5 personas, 50/min, 200/hour, 600/day, 15-minute max session, 1-day retention.
- `https://anything.notte.cc/` — public catalog, “Not signed in”, “Nothing shipped yet. Your endpoints land here.”

### Prior artifacts

The four `.md` artifacts named in the prior review (`notte-self-healing-assessment-20261210.md`, `notte-spend-ceiling-assessment-20261208.md`, `feasibility-disposable-admission-scheduling-procedure-20261210.md`, `independent-sanitized-review-issue97-feasibility-20261210.md`) were not found in the repository or `~/.hermes` by filename search. This report is standalone and does not rely on them beyond the pasted evidence.

---

## 12. Support message (prepared, not sent)

**Subject:** Notte personal-to-organization migration — function workspace binding and recovery for `09303f5b-32b0-4fc3-8ae9-332838cbc53b`

Hello Notte Support,

On 9 December you moved the remaining `$5.92` from my personal wallet to Angelo Andrea's organization and stated that nothing was spent. My local API key still resolves the Personal workspace and its functions, while a new key in the organization has the `$5.9198` balance but reports zero functions. I have not started a function run, changed the original key, or revoked either credential.

Observed with read-only metadata calls:

1. Personal key: `GET /usage` returns `total_cost=4.0801`, all balance fields `0.0`, `topup_limit_amount=10.0`, `is_usage_limit_exceeded=true`, 25 sessions, and 38 function count. `GET /functions` returns 4 active functions, including `09303f5b-32b0-4fc3-8ae9-332838cbc53b`; `GET /functions/09303...` returns its pinned metadata/source (`python-sdk`, `v20261201_085723`, `self_healing=false`, `standard`, `justwatch.com`, no required secrets).
2. Organization key (`WTDWI-diagnostic`, created 2026-12-10): `GET /usage` returns `total_cost=0.0`, all balance/top-up limit fields `5.9198`, `is_usage_limit_exceeded=false`, 0 sessions, and 0 function count. `GET /functions` returns an empty list. `GET /functions/09303...` returns HTTP 403: “The function '09303f5b-32b0-4fc3-8ae9-332838cbc53b' is in your personal workspace, but this request comes from a different workspace. Use an API key from your personal workspace.” The 403 payload includes `session_id: null`.

Questions:

1. Is `09303...` still owned by the Personal workspace and should it be recreated in the organization? Is there a supported export/import, transfer, or provider-side migration path for a private function? If no supported transfer exists, can you confirm the source/version metadata and recreate only this function in the organization? I do not want to recreate all four functions unnecessarily.
2. What are the source permissions and provider acceptance requirements for recreating `09303...` with source `python-sdk`, version `v20261201_085723`, `self_healing=false`, `default_runtime=standard`, domain `justwatch.com`, no required secrets, and the existing `query`/`variables` variables?
3. For the Personal key, why do all balance fields return `0.0` while `total_cost=4.0801` and `is_usage_limit_exceeded=true`? Please provide the ledger/transaction IDs and the definitions of `balance_amount`, `topup_balance_amount`, `subscription_balance_amount`, `topup_limit_amount`, and `is_usage_limit_exceeded`.
4. Is the organization `$5.9198` the same account/wallet history as the Personal `$4.0801`? The arithmetic `$10 − $4.0801 = $5.9199` is only a correlation; I need the ledger relationship, not the arithmetic.
5. For the Anything API/Console product surface, did the 9 December migration preserve the functions namespace, or are the functions intentionally left in Personal? Please confirm how an organization-scoped application should reach the existing private function or what recovery path the provider supports.

No function run, billable call, top-up, plan change, credential rotation/revocation, or remote function mutation has been performed. The diagnostic key was created and stored locally for this metadata comparison and has not been shared.

Thank you.

---

## 13. Sanitization and artifact notes

- No raw API key, keyring value, cookie, or token is included. The repository key is represented by length, prefix, HMAC fingerprint, and the fact that its suffix differs from the dashboard's displayed `8cb`.
- The dashboard key's full value was not displayed or obtained; only its provider-visible metadata and masked suffix are reported.
- The diagnostic key is represented by length 77, prefix `sk-notte-o`, and masked suffix `f36`; its full value was not included. It was stored in macOS Keychain, and the Keychain read-back matched.
- The pinned function source was downloaded read-only for inspection; the function itself was not modified. The report includes only the relevant lines needed to establish the `Session`/return shape.
- The `.env` mode is `0600`; the value was not changed. The local secret-injection patch adds an optional `NOTTE_API_KEY`/file helper, Compose injection, tests, and documentation; no credential is committed or baked into an image.
- One diagnostic API key was created in the organization; no existing credential was rotated, overwritten, or revoked. No function run, billable call, charge, remote function mutation, production change, or support-message send occurred.
- The JSON summary is machine-readable and mirrors this report's sanitized facts and verdict.

---

### Verdict detail

- **Overall:** `PARTIAL — ACCOUNT_RECOVERY_OUTCOME_B`. Credential B is a valid, Keychain-verified organization credential with `$5.9198` and `is_usage_limit_exceeded=false`, but it cannot access the existing private functions: `/functions` is empty and pinned `09303` returns a 403 workspace-binding error. The Personal workspace still owns `09303` and the other three functions.
- **Recovery:** no documented cross-workspace function transfer/export/import was found; the proposed path is to recreate only `09303` in the organization from its pinned source/version metadata, subject to source permissions and separate owner approval. Do not recreate all four functions. If the provider offers a supported transfer, use that instead.
- **Residual:** `OUTCOME_B_FUNCTION_RECOVERY_REQUIRED`. The Anything API dashboard account-level configuration (model integrations, BYOK, self-healing, settings) still requires the existing Safari tab to be switched to. The Personal zero-balance/`is_usage_limit_exceeded` ledger semantics also remain provider-confirmation questions.
- **Credential:** `WTDWI-diagnostic` (`sk-notte-o…f36`, 77 chars) is the only valid organization credential currently available. It can be promoted as the permanent WTDWI credential after recovery, or replaced by a dedicated key; the dashboard `default` key should not be used for application traffic.
- **Local runtime:** the optional `NOTTE_API_KEY`/`NOTTE_API_KEY_FILE` helper, backend/worker Compose injection, tests, and documentation are in place and offline-tested. `AVAILABILITY_EGRESS=notte` remains the explicit activation switch; no production activation or committed secret.
- **Execution authorized:** `false`. No function run, billable call, charge, rotation/revocation, remote mutation, production activation, merge, or issue closure.
