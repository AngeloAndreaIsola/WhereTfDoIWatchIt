# Notte — Organization Recreation of Legacy JustWatch Passthrough (Execution Record)

- **Date (UTC):** 2026-12-13T13:56:20Z (create); record authored same session
- **Task:** `task_75fde2d0586d` · **Dispatch:** `ctx_0343168a0f2b`
- **Worker session:** `orca_session_id:d9d9f274-00e8-457b-975d-9ae4f9435ca5`
- **Coordinator session:** `orca_session_id:ddf5707d-88db-4000-b9cf-13c3db52605b`
- **Base commit:** `8bd612e` (`origin/master`, PR #251 merge)
- **Status:** `CREATED_UNEXECUTED` — org function created and verified read-only; **no run**, **no publish/share**, **no heal**, **no schedule**.

> Scope: recreate **only** legacy Personal function `09303f5b-32b-4fc3-8ae9-332838cbc53b`
> (`JustWatch GraphQL Passthrough`, `v20261201_085723`) as an **organization-owned**,
> functionally equivalent, **unexecuted** function, and record its identity for a
> separate F-1 re-pin decision.
>
> Authorization honored: **create-only**. The single mutation issued this session was
> `POST /functions/`. No execution, publish, share, heal, schedule, metadata update,
> delete, rollback, fork, or provider data call was performed. No push/PR/merge.

---

## 1. Result — new organization identity

| Field | Value |
|---|---|
| `function_id` | `0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963` |
| `workflow_id` | `0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963` |
| `slug` | `justwatch-graphql-passthrough-ag3m` |
| `latest_version` | `v20261213_135620` |
| `versions` | `[v20261213_135620]` |
| `created_at` / `updated_at` | `2026-12-13T13:56:20.761100Z` |
| `status` | `active` |
| `source` | `python-sdk` |
| `sdk_generation` | `v19` |
| `upload_sdk_version` | `1.10.20` |
| `default_runtime` | `standard` |
| `domain` | `justwatch.com` |
| `self_healing` | `false` |
| `required_secrets` | `[]` |
| `published` / `shared` | `false` / `false` |
| `deletion_protected` | `false` |
| `expected_errors` | `[]` |
| `schedules` | `[]` (`state=null`, `paused_reason=null`) |
| Variables | `query: str = ""`, `variables: dict | None = null` |

Workspace scope = **organization**. Evidence: pre-create `GET /functions/` under the
org key returned **0** functions and **no** `09303f5b…`; post-create list returns exactly
the one function above.

---

## 2. Parity vs legacy `09303f5b…v20261201_085723`

Source of legacy values: `qs-ops-n3/docs/audits/issue97/notte-self-healing-assessment-20261210.md`
§26–§27 (metadata + sanitized behavior).

| Field | Legacy | New org | Match |
|---|---|---|---|
| `name` | JustWatch GraphQL Passthrough | JustWatch GraphQL Passthrough | ✅ |
| `description` | Passthrough | Passthrough | ✅ |
| `source` | python-sdk | python-sdk | ✅ |
| `sdk_generation` | v19 | v19 | ✅ |
| `upload_sdk_version` | 1.10.20 | 1.10.20 | ✅ |
| `default_runtime` | standard | standard | ✅ |
| `domain` | justwatch.com | justwatch.com | ✅ |
| `self_healing` | false | false | ✅ |
| `required_secrets` | [] | [] | ✅ |
| `published` | false | false | ✅ |
| `shared` | false | false | ✅ |
| `deletion_protected` | false | false | ✅ |
| `expected_errors` | [] | [] | ✅ |
| `versions` | single `v20261201_085723` | single `v20261213_135620` | ✅ (version id differs by upload time) |
| `schedules` | [] | [] | ✅ |
| Variables | `query:str=""`, `variables:dict|null` | `query:str=""`, `variables:dict|null` | ✅ |
| Behavior | `NotteClient` → `Session(proxies=True, solve_captchas=True)` → `goto https://apis.justwatch.com/graphql` → browser `fetch` POST JSON → `{status, body, headers}` | same | ✅ |

**No `metadata_update` was required or issued**: the create call inherited settings that
already equal legacy (`domain`, `self_healing=false`, `required_secrets=[]`, `published`,
`source`), confirmed via read-only `GET /functions/` list.

---

## 3. Creation cost — $0 (no paid spend)

Pre-create evidence that a create-only call is free: Notte bills only **browser hours**,
**residential proxy GB**, **Function runtime hours**, and **model calls**
(`docs/platform/pricing.md`, `docs/platform/billing.md`, `docs/resources/control-your-spend.md`).
Creating a function uploads source and runs nothing, so it consumes none of these sources.

Observed usage (read-only `GET /usage`):

| Field | Before | After |
|---|---|---|
| `plan_type` | free | free |
| `function_usage_cost` | 0.0 | 0.0 |
| `total_cost` | 0.0 | 0.0 |
| `balance_amount` | 5.9198 | 5.9198 |
| `is_usage_limit_exceeded` | false | false |

---

## 4. Pre-create checks (read-only)

- Org key fingerprint: `sha256[:10] = a30b71891f` — matches dispatch. Value never printed.
- `GET /usage` → balance `5.9198`, not exceeded, no prior function cost.
- `GET /functions/` → `0` functions; legacy `09303f5b…` **absent** ⇒ correct org workspace, no collision.

---

## 5. Source artifact and review

- Repo copy: `docs/audits/issue97/notte-org-function-justwatch-passthrough-v20261213_135620.py`
- SHA-256 (uploaded **and** stored/downloaded, byte-identical): `3312c2c08dd560285299b57f77f83b0e7e9bb3a74ae7b07bd978c453cb312768`
- Size: 1901 bytes; imports `json`, `notte_sdk` only; one top-level `run()`; one URL
  (`https://apis.justwatch.com/graphql`); no `os`/`subprocess`/`pathlib`/`socket`; no retry
  loop; no LLM call; no embedded credentials. Uploaded with `restricted=True`.
- Verified post-create by downloading the stored source: SHA-256 matches the reviewed file.

**Reconstruction disclosure:** the verbatim legacy source was **not** available to this
task (the assessment retained only the sanitized behavioral description). This source is a
faithful **minimal reconstruction** of the documented behavior. Deliberate choices:
- Mirrors legacy session kwargs exactly (`proxies=True, solve_captchas=True`); does **not**
  add idle/max-duration bounds, to avoid behavior drift from legacy.
- Sends `variables` as `{}` when `None`, and returns the raw `{status, body, headers}` with no
  parsing/reshaping.
- Uses `session.evaluate_js` with a same-origin `fetch` POST, matching the described transport.

---

## 6. F-1 re-pin — RECORDED ONLY (not applied)

This new identity replaces the **GraphQL passthrough** function. The app pin for that
function is in `backend/availability/services/source_permissions.py` (comment at :45–47
explicitly names the passthrough and says it is *not* the older "country offers" probe).

At base `8bd612e`:

| File:line | Current | Proposed |
|---|---|---|
| `backend/availability/services/source_permissions.py:48` | `NOTTE_FUNCTION_ID = "09303f5b-32b-4fc3-8ae9-332838cbc53b"` | `"0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963"` |
| `backend/availability/services/source_permissions.py:49` | `NOTTE_FUNCTION_VERSION = "v20261201_085723"` | `"v20261213_135620"` |

These propagate automatically (no separate edits): `:53` `NOTTE_FUNCTIONS_PATH`,
`:55–58` `NOTTE_FUNCTIONS_CALLS`, `:140` and `:158` validation checks, `:258`
`transport_endpoint`, and the aliases at
`backend/availability/sources/justwatch_transport.py:56–57`.

**Explicitly out of scope (must NOT be repointed to this passthrough):**
`backend/availability/services/notte_global_contract.py:26–27` pins
`fe1b97b6-4d60-4371-ab9c-5a52f4f2d973` / `v20261124_150434` — a **different** function
(the "country offers" probe). Repointing it would be a separate decision with its own review.

Re-pin is a code change requiring its own PR/authorization; **not landed here**.

---

## 7. Exact mutations performed / not performed

**Performed (authorized create-only):**
- `POST /functions/` — create + source upload (`restricted=True`, `shared=False`, `sdk_generation="v19"`).

**Not performed:**
- any `run` / `create_run` / execution
- `publish`, `share`, `fork`
- self-healing enable/trigger
- schedule create
- `metadata_update` / `PATCH`
- delete / rollback
- JustWatch or any provider data call
- push / PR / merge

Read-only calls used: `GET /usage`, `GET /functions/`, `GET /functions/{id}` (via
`download_url`), `GET /functions/{id}/schedules`, and source download.

---

## 8. Open items for owner

1. Decide the F-1 re-pin (proposed values in §6) as a separate reviewed change.
2. Separately authorize any **validation run** (execution is still not authorized; runtime
   would create a browser session with `proxies=True` + `solve_captchas=True` and incur billing).
3. If desired, compare this reconstruction against the real legacy source (if it is ever
   retrieved) and open a new version if any material difference exists.

---

## 9. Provenance

- Base commit: `origin/master` `8bd612ebed8bd0639e5855e953be302ea3d5f1c8`.
- Legacy metadata/behavior: `qs-ops-n3/docs/audits/issue97/notte-self-healing-assessment-20261210.md` §26–§27.
- Runbook (documented steps): `cowrie/docs/audits/issue97/notte-org-recreation-runbook-20261213.md` §2/§6.
- SDK: `notte_sdk` / `notte_core` `1.10.20` (local Python 3.15 site-packages).
- Billing model: `https://docs.notte.cc/docs/platform/pricing.md`, `.../billing.md`, `.../resources/control-your-spend.md`.
- Machine-readable record: `docs/audits/issue97/notte-org-recreation-20261213.json`.
