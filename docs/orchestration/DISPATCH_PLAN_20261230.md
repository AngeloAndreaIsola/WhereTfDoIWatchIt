# Swarm dispatch plan — 2026-12-30

**Status:** proposal. Nothing here is dispatched. A lane starts when the owner says go.
**Baseline:** master `243692a` (#305), CI green. Rebase and re-check each brief before starting it.
**Method:** GitHub API, git history and a source read. No tests were run for this audit, and no serving database or provider was contacted.

## 1. Inventory

| Item | Count | Reading |
|---|---|---|
| Open issues | 46 | 25 have work a swarm can do now; 21 are gated (section 6) |
| Open PRs | 2 | #273 and #184, both drafts and both conflicting with master |
| Remote branches | 273 | Excludes master and this session's branch |

### Branches

| Class | Count | Action |
|---|---|---|
| Head equals the head of a merged PR | 193 | Deletion candidates |
| Head is an ancestor of master | 9 | Deletion candidates |
| PR merged, branch moved afterwards | 4 | Review the extra commits first |
| PR closed without merging | 13 | Review, then archive or delete |
| Never had a PR | 52 | Triage; some hold documents that are not on master |
| Open PR | 2 | See T3 and T4 |

Behind/ahead counts mislead here. The repository squash-merges, and some old branches share no merge base with master.

## 2. Quota

**Live omniroute quota: unknown.** The auditing session had no omniroute tool, endpoint or credential. The only snapshot in the repository is from 2026-11-27: 79 connections, `percentRemaining` null for essentially all of them, and some tokens `expiring` or `expired`. It cannot be used for scheduling.

Repository records from the same period show `omniroute/ag-gemini-3.8-flash-tiered` failing repeatedly with 503 `ALL_TARGETS_SKIPPED`, and one run failing with 401. `hy4-flash-free` answered. Re-probe both.

**Preflight, from a session that has omniroute:**

1. Run `omniroute_check_quota` and `omniroute_list_models_catalog`.
2. Send one trivial prompt to each route you intend to use. Record the requested model and the model that actually answered.
3. Treat null quota as unknown, not as available.

The full procedure, task requirements and matching rules are in [OMNIROUTE_INVENTORY_BRIEF.md](./OMNIROUTE_INVENTORY_BRIEF.md).

**Lane admission:**

| Tier | Work | Admit when |
|---|---|---|
| Light | T1–T5, research | Probe passes. Null quota is acceptable because the work restarts cheaply |
| Standard | Wave 1 and 2 code | Probe passes, and a second working route exists as fallback |
| Strong | Wave 3, and review of every concurrency change | Known remaining quota covers implementation **and** review |

Start with **3 writers and 1 reviewer**. Raise it only if quota is known and merges are keeping up: CI takes about 5–8 minutes per run and merges are serial. The reviewer must run on a different model from the writer.

## 3. Rules for every lane

- One branch and one worktree per task, from current master. One owner per file.
- Tests run on disposable PostgreSQL with `scripts/test-backend-isolated.sh`. Bug fixes show the test failing first.
- No provider traffic, serving-database access, deployment, scheduler activation or metered calls.
- One migration owner at a time. Stop and ask before adding any migration not named in the brief.
- Agents open draft PRs. They do not merge, close issues or delete branches.
- The repository is public. Do not commit account, billing or personal-export data.

**Serialized files:** `tracker/views.py`, `refresh_requests.py`, `bulk_refresh.py`, `repositories.py`, `candidate_acceptance.py`, `frontend/lib/api.ts`.

## 4. Waves

### Wave 0 — small, no application code (all parallel)

| ID | Task | Writes | Done when |
|---|---|---|---|
| T1 | Correct stale docs. CLAUDE.md still says Phase 0/1 and "eight core models"; DELEGATION.md still assigns work to Jules, which is no longer available | `CLAUDE.md`, `docs/DELEGATION.md` | Status matches master; old queue marked historical |
| T2 | #93 closeout. #299 and #304 merged the fix, and the issue's last comment predates both | none (report) | Each acceptance item mapped to a test, or a gap named |
| T3 | #273 salvage. Its request-retention design landed through #279, #281 and #287, but five of its tests are not on master by name | `tests/test_identity_guards.py` | Tests that still apply are ported, then recommend closing. `test_type_only_relink_discards_old_languages_and_refresh_requests` conflicts with the retention design; do not port it as is |
| T4 | #184 salvage. The inventory command is already on master; `ownership.py` is not | none (report) | Remaining gaps handed to T9, then recommend closing. Do not rebase: 33 files, no merge base |
| T5 | Branch manifest and evidence rescue. Eight `audit/97-*` branches hold documents missing from master, and #254 relies on some of them | `docs/audits/issue97/` | Every branch has a SHA and a disposition; rescued files are sanitized. **No deletion** |

### Wave 1 — small code (T6, T7 and T8a in parallel; T8b follows T8a)

| ID | Task | Writes | Done when |
|---|---|---|---|
| T6 | #290 part 1: stop lost updates. `request_catalogue_refresh` merges `sources` without a row lock, and the worker can settle a marker whose sources grew after it read them | `refresh_requests.py`, `bulk_refresh.py`, new test | Concurrent adds keep both sources; a late source ends up in a new pending marker with its attribution. No migration |
| T7 | #288 M3: `ContentMappingRepository.record` does a read then a create, so concurrent inserts can raise 23505 | `repositories.py`, new test | The loser re-reads and applies the normal precedence rules; the caller's transaction survives |
| T8a | #110 scale: store ratings out of 10. Double Letterboxd ratings on import, range-check the watched endpoint, show `/ 10` on both detail pages, and add a reversible data migration for existing rows | `letterboxd.py`, `views.py` (watched endpoint only), both detail pages, one `tracker` migration, tests | Import, re-import and display agree; migration rehearsed forward and back on disposable PostgreSQL. Ships as one release: see D1 |
| T8b | #110 backend: set and clear a rating without touching watched state. After T8a | new view module, `tracker/urls.py`, new test | Accepts 1–10 and null; out-of-range, NaN and non-numeric values get 400; no watch event or watchlist change |

### Wave 2 — medium

| ID | Task | After | Writes |
|---|---|---|---|
| T9 | #96 slice: replace hardcoded `user_id=1` with `viewer_id(request)`. 32 matching lines in non-test code, some only docstrings. No schema change | T4, T8a | `views.py`, `serializers.py`, `api_v2.py` |
| T10 | #110 frontend: 10-point rating editor on film and TV pages | T8b | new component, both detail pages, `lib/api.ts` |
| T11 | #290 part 2: single execution claim and crash recovery. Design first; a lifecycle state probably needs a migration | T6 | `refresh_requests.py`, `bulk_refresh.py`, maybe `models.py` |
| T12 | #111: "Refresh my subscriptions", with skip reasons and per-provider results | T9, T11 | new endpoint, `subscriptions/page.tsx` |
| T13 | #99: offline RaiPlay legacy/current parity report. No retirement | — | `docs/audits/`, fixtures |
| T14 | #100: idempotent watched-progress contract on the mock adapter. No real sites | — | `extension/**` |

**Research filler** — one new document each, no code, parallel with anything: #158, #162, #163, #164, #165, then #167 followed by #168, #169 and #170.

### Wave 3 — hard, one at a time where files overlap

| ID | Task | After | Why it is hard |
|---|---|---|---|
| T15 | #288 M2: two slots sharing a native mapping key both report success with inconsistent audit and link | T7 | Wrong-title risk; needs an ownership rule |
| T16 | #288 M1: canonical lock order across refresh, acceptance and provider deletion | T15 | Six reproduced deadlock scenarios; touches every mapping writer |
| T17 | #98: re-benchmark the 200 and 400 title sweeps, then remove remaining N+1 reads | T11 | Must preserve freshness decisions; metered gate stays off |
| T18 | #161: coverage counters and provider/country catalogue design, then one slice | T9 | Broad; must not imply complete coverage |
| T19 | #156: display-title preference (original, English, local) | T10 | Crosses most pages; must never alter identity |
| T20 | #157 and #159: connect the merged preview parsers to a confirm-then-import flow | T9 | Personal data and ambiguous matches |
| T21 | #147: notification event contract, then inbox | T9, T16 | Needs trustworthy availability transitions |
| T22 | #153 and #154: design documents only | T9 | Privacy and credential handling |

**Critical path:** T7 → T15 → T16 → T21 for data integrity, and T6 → T11 → T12 for refresh.

## 5. First dispatch

1. Run the quota preflight.
2. Start T1, T3 and T5 as writers. Give T2 and T4 to the reviewer lane; both are reports.
3. As slots free up, start T6 and T7. Their files do not overlap.
4. Start T8a, then T8b. T8a owns the only migration slot in Wave 1.

Re-plan after Wave 1 using actual quota spent per task.

## 6. Do not dispatch

| Issues | Blocked on |
|---|---|
| #104, #123, #125, #127 | Access to the Mac host, plus deployment approval |
| #112, #113, #190 | Approved record-specific corrections to the serving database |
| #106 | Owner approval of the account mapping and constraint (shared with #96) |
| #101 | Authorized serving-data cohort; the code and fixture part is done |
| #124, #126, #128 | Owner hold on Tubi outreach; live request budget is zero |
| #179 | Original historical import evidence |
| #248, #254–#260 | Owner deferred the extraction factory |

## 7. Owner decisions

- **D1, rating scale: decided 2026-12-30, ratings are out of 10.** Letterboxd ratings run 0.5–5 and are stored unconverted in `UserMovieData.rating` and `MovieWatchEvent.rating`, so existing rows need doubling (0.5 becomes 1, 5 becomes 10). Consequences:
  - The import change, the migration and the display change must deploy together. Otherwise old and new values mix, and a stored 4 is ambiguous.
  - Rows carry no scale marker. A value above 5 cannot have come from Letterboxd; the migration must stop and report such rows, not double them. A value of 5 or less that was sent directly to the watched API cannot be told apart, so inventory first.
  - Running the migration on the serving database needs a backup and separate owner approval.
- **D2, branch deletion (after T5).** Approve deleting the 202 candidates from the reviewed manifest.
- **D3, public repository.** Master contains a September database dump (`backups/`) and Notte probe output (`runs/`), and an unmerged branch contains a Notte account and billing report. The dump has no user rows, password hashes or email addresses. Decide whether the repository should be private, and whether these files should go. Deleting them does not remove them from git history.
