# Notte — Organization Recreation of Legacy JustWatch Function (Track A Runbook)

- **Date (UTC):** 2026-12-13T11:03Z (read-only inventory timestamp)
- **Author:** Orca dispatched worker (`[redacted: local session ID]`)
- **Task:** `[redacted: local task ID]` · **Dispatch:** `[redacted: local dispatch ID]` · **Coordinator:** `[redacted: local session ID]`
- **Base:** `origin/master` @ `8bd612e` (PR #251, already merged — not reopened)
- **Status:** `BLOCKED_PARTIAL` — runbook + option recommendation + prerequisites complete; **org-scoped inventory blocked on missing credential** (see §4).

> Scope: recreate **only** the legacy private function `[redacted: function ID A]` (`JustWatch GraphQL Passthrough`) in the **organization** engine, and document exact steps + permission prerequisites.
> Hard constraints honored: **no** Notte function create/publish/run/delete/heal/update, **no** provider searches/calls for data, **no** paid spend, **no** production/retained DB writes, **no** deployment/merge, **no** issue closure (#97/#103 stay open). Read-only inspection only.

---

## 1. What this runbook answers

1. Which **supported** path exists to obtain an organization-owned copy of the legacy function.
2. The **exact** recreation commands (documented, **not executed**).
3. The **permission/ownership** prerequisites an owner/admin must satisfy first.

---

## 2. Legacy function of record (from prior evidence, re-verified metadata)

| Field | Value |
|---|---|
| `function_id` | `[redacted: function ID A]` |
| `name` / `description` | `JustWatch GraphQL Passthrough` / `Passthrough` |
| `source` | `python-sdk` |
| `published` / `shared` | **`false`** / **`false`** |
| `self_healing` | `false` |
| `status` | `active` |
| `sdk_generation` / `upload_sdk_version` | `v19` / `1.10.20` |
| `default_runtime` / `domain` | `standard` / `justwatch.com` |
| `latest_version` / `versions` | `v20261201_085723` / `[v20261201_085723]` |
| `schedules` | `[]` (none) |
| `required_secrets` | `[]` (none) |
| Variables | `query: str = ""`, `variables: dict = null` |
| Behavior (sanitized) | `run(query, variables)` → `NotteClient` → `with client.Session(proxies=True, solve_captchas=True)` → `execute(goto https://apis.justwatch.com/graphql)` → `evaluate_js` browser `fetch` **POST** `application/json` → returns `{status, body, headers}`. **No LLM, no retry loop, no embedded credentials.** |

Provenance: `notte-self-healing-assessment-20261210.md` §26–§27 (only existing copy lives in sibling worktree `qs-ops-n3`, untracked; not on any git ref at time of writing).

---

## 3. Read-only inventory actually performed (this session)

- **Method:** Notte SDK `1.10.20` (installed, `notte_sdk`/`notte_core` local), `NotteClient(server_url="https://api.notte.cc", max_retries=0)`, calls limited to `GET /functions/` (`functions.list`) and `GET /functions/{id}` (`functions.get`, deprecated) + `functions.list_schedules`. **No run/create/mutate.**
- **Credential:** the only Notte credential present on this machine — `NOTTE_API_KEY` from `/Users/[redacted: user name]/Documents/GitHub/WhereTfDoIWatchIt/.env` ([redacted: credential length]), injected into an isolated process only; **value never printed/logged/committed**.
- **Timestamp:** `2026-12-13T11:03:28Z` / `11:03:45Z`.
- **Result:** `GET /functions/` → **4** functions, all `shared=false`, `status=active`, **no schedules on any**:

| function_id | name | latest_version | #versions |
|---|---|---|---|
| `[redacted: function ID A]` | JustWatch GraphQL Passthrough | `v20261201_085723` | 1 |
| `fe1b97b6-4d60-4371-ab9c-5a52f4f2d973` | JustWatch Country Offers | `v20261124_150434` | 6 |
| `[redacted: function ID B]` | Cineblog Movie Series Metadata | `v20261117_172624` | 1 |
| `[redacted: function ID C]` | CineBlog01 Movie Metadata | `v20261117_172359` | 2 |

**Key consequence:** the only credential on this machine **can see `[redacted: function ID A]`**, so it is **not** the “organization credential that cannot access `[redacted: function ID A]`.” The organization-scoped inventory step therefore could not be executed here (see §4).

---

## 4. Blocker — organization credential not present on this machine (exact dependency)

Checked and **not found** (metadata/titles only, no secret values):

| Source | Result |
|---|---|
| Process env | no `NOTTE*` variables |
| `~/.notte/` | only `cli/update_check.json` + telemetry cache; **no auth/config** |
| Credential store | No matching organization credential found. [redacted: unrelated inventory] |
| Repo `.env` | only the personal-scope key above (sees `[redacted: function ID A]`) |
| Prior `qs-ops-n3` scan | same conclusion (no org key found) [redacted: credential store inventory] |

**Required to finish §1 of Track A (org inventory):** an **organization-scoped Notte API key** delivered via secure injection — either an `op://vault/item/field` reference the service account can read, or an env var name + injection method. With it: `GET /functions/` (confirm `[redacted: function ID A]` **absent** from org), plus the **target org workspace id(s)** (not exposed by `whoami`; console read may be required). Until then §5/§6 are documented but the “confirm absent from org” proof cannot be produced here.

---

## 5. Supported recovery options (SDK `1.10.20`, authoritative docstrings)

| Option | Mechanism | Available for `[redacted: function ID A]`? | Notes |
|---|---|---|---|
| **A. Fork** | `POST /functions/{id}/fork` · `NotteFunction.fork()` | **NO** | Docstring: *“Fork a **shared** function into your own private function.”* `published=false`, `shared=false` → fork cannot be assumed/used. |
| **B. Download source → Create in org** | `NotteFunction.download(path=…)` (read-only) then `functions.create(path=…, …)` | **YES** (recommended) | Source is `python-sdk`, downloadable; create uploads a reviewed `.py`. Creation is a mutation → **not executed here**. |
| **C. Reimplement from documented spec → Create** | Author source from §2 sanitized spec, then `functions.create(path=…)` | **YES** (fallback) | Equivalent output; avoids cross-workspace download if that read is disallowed. |
| **D. Update existing org function** | `NotteFunction.update(path=…, version=…)` | **N/A** | No org function exists to update. |
| **E. Publish legacy → Fork** | `metadata_update(shared=True)` then `fork()` | Technically yes | **Not recommended** — mutates/change exposure of the legacy function and is itself a publish-class mutation. |

Create/update signatures (verbatim): `functions.create(*, restricted=True, path: str, name?, description?, shared?, sdk_generation 'v19'|'v110')`; `metadata_update(default_runtime, name, description, domain, self_healing, shared, deletion_protected, response_format, expected_errors)`.

---

## 6. Exact recreation runbook (DOCUMENTED — every step NOT EXECUTED)

### Option B — recommended (download source → create in org)

**Step 0 — prerequisites**
- Org credential with function **create** scope, injected securely (never printed).
- Target org workspace id confirmed (console/owner).
- Source-review sign-off on the downloaded function code (§7 reviewers).
- Confirm the legacy function is unchanged: `GET /functions/[redacted: function ID A]` (read-only).

**Step 1 — (read-only) download legacy source** *[NOT EXECUTED]*
```python
# personal credential; read-only
fn = client.Function("[redacted: function ID A]")
src_path = fn.download(path="justwatch_passthrough_v20261201_085723.py",
                       version="v20261201_085723")
```
**Step 2 — review/sanitize** *[NOT EXECUTED]*: confirm no embedded credentials, no LLM call, no retry loop; confirm variables `query:str=""`, `variables:dict|null`; matches §2 behavior. Compute a SHA-256 of the reviewed file for the record.

**Step 3 — (MUTATION) create in organization** *[NOT EXECUTED — requires create authorization]*
```python
# ORG credential
new_fn = client.functions.create(
    path="justwatch_passthrough_v20261201_085723.py",
    name="JustWatch GraphQL Passthrough",
    description="Passthrough",
    shared=False,
    restricted=True,
    sdk_generation="v19",
)
new_id = new_fn.function_id            # capture
new_ver = new_fn.latest_version        # capture
```
**Step 4 — (MUTATION) metadata parity** *[NOT EXECUTED]*
```python
client.functions.metadata_update(
    new_id,
    default_runtime="standard",
    domain="justwatch.com",
    self_healing=False,
    shared=False,
)
```
**Step 5 — (read-only) verify new org function** *[NOT EXECUTED]*: `functions.get(new_id)` + `functions.list_schedules(new_id)` with **org** credential → record `function_id`, `latest_version`, `versions`, `status`, `schedules=[]`, `self_healing=false`, `required_secrets=[]`.

**Step 6 — (separately authorized) validation run + app re-pin** *[NOT EXECUTED]*: `new_fn.create_run()` / `new_fn.run(...)` only under a separate run authorization; then update `NOTTE_FUNCTION_ID`/`NOTTE_FUNCTION_VERSION`/`transport_endpoint` in `backend/availability/services/source_permissions.py` (currently pinned to `[redacted: function ID A]`/`v20261201_085723`). Not part of this runbook’s authorization.

### Option C — fallback (spec → create)
Identical to Steps 3–6, substituting a source file authored from §2 instead of Step 1’s download; still requires a source-review sign-off and create authorization.

---

## 7. Permission / ownership prerequisites (must hold before Step 3)

1. **Org workspace ownership/admin** sufficient to create functions in the target org; confirm target org workspace id (API does not expose it).
2. **Org API credential with create/write scope**, delivered by secure injection (no plaintext in chat/commits).
3. **Source-review sign-off** on the exact file to be uploaded (function-code review, not the app cohort receipts).
4. **Ownership decision recorded**: legacy personal function stays unchanged (recommended); do **not** publish/share or fork it.
5. **Separate run/validation authorization** before any `create_run`/`run` (Track A forbids run).
6. **App re-pin change control** (separate PR) to point `source_permissions` at the new org function/version, with the existing test/CI gates.
7. **No cross-consumer conflicts**: org side currently has no schedules on any function (verified for the personal-scope list; re-verify under org credential).

---

## 8. Evidence vs unknowns

| Item | State |
|---|---|
| Legacy function metadata + behavior | **Verified** (prior + this session) |
| `fork` unavailable (`shared=false`) | **Verified** (docstring + metadata) |
| `create/download/update/metadata_update` semantics 1.10.20 | **Verified** (installed SDK) |
| This machine can create a Notte function in **org** | **Unverified** — no org credential present |
| `[redacted: function ID A]` absent from organization | **Unverified** — org credential unavailable |
| Target org workspace id | **Unknown** (not API-exposed) |
| Whether owner prefers Option B vs C | **Open decision** |

---

## 9. Exact approvals / dependencies to proceed

1. **Org credential** (op:// ref or env name + injection) → unblocks §4 org inventory (confirm `[redacted: function ID A]` absent + org workspace id + org function list).
2. **Create authorization** in target org (mutation gate) for Step 3–4.
3. **Source-review reviewer** named for Step 2.
4. **Owner choice** of Option B (download→create) vs Option C (spec→create).
5. (Later, separate) **run/validation authorization** and **app re-pin PR** approval.

---

## 10. What was NOT done (explicit)

No function **create / publish / run / delete / heal / update / fork**; no `metadata_update`; no schedules changed; no provider (JustWatch/TMDb) calls; no paid spend; no production/retained DB writes; no deployment/merge; no issue closure. Only read-only `GET /functions/`, `GET /functions/{id}`, `GET list_schedules` were issued.

---

## 11. Provenance

- Installed SDK source: `notte_sdk`/`notte_core` `1.10.20` (local `Python 3.15` site-packages).
- Prior evidence (sibling worktree only, untracked): `qs-ops-n3/docs/audits/issue97/notte-self-healing-assessment-20261210.md`.
- Base commit: `origin/master` `8bd612e`.
