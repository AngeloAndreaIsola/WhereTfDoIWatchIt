# N0 disposable PostgreSQL + frozen artifact recheck

- Report: `n0-disposable-recheck-20261208.md`
- Worktree: `qs-ops-n0`
- Baseline: `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1`
- Observation timestamp (UTC): `2026-12-09T12:06:24Z`
- Observation completed (UTC): `2026-12-09T12:06:31Z`
- Overall verdict: `BLOCKED_PENDING_EXTERNAL_EVIDENCE` (unchanged by this recheck)
- Disposable recheck result: PASS on the new disposable target; N0 source gap remains UNKNOWN; no retained/production writes; no live/paid/capture/activation; no signing; no scope expansion.
- Status: UNSIGNED. No owner signature or operational authorization was issued.

## 1. Scope and hard boundaries

This was a local, permission-bounded evidence recheck in the existing `qs-ops-n0` worktree. It used a newly created, independently confirmed disposable PostgreSQL 16 database in ephemeral storage. It did not use `scripts/test-backend-isolated.sh`, did not run a full backend suite, and did not connect to any other host or database.

Permitted work performed: local read-only inspection; creation of a new disposable PostgreSQL container/network/database in ephemeral storage; migrations only on that disposable target; migration/0022/pending/schema/trigger/accounting/lock checks; frozen artifact/cohort/proposal digest verification; read-only `batch_policy()`, `proposal()`, and `inspect_target(proposal())` with inert Django settings; sanitized report writing; cleanup of the disposable resources.

Prohibited work not performed: no edits inside any repository; no production or retained database connections, reads, writes, migrations, rollback, recreation, or inspection; no live Notte/JustWatch/provider collection or provider capture; no paid spend; no activation; no deployment, merge, closure, credential disclosure, or scope expansion; no full backend suite; no owner signature or operational authorization issuance; no remote calls; no production/retained database inspection; no production backend log inspection.

The disposable app process was run with an explicitly constructed environment containing only disposable PostgreSQL credentials and required inert Django settings; inherited base-image metadata was inert (PATH/LANG/Python build information), with no retained/production or Notte/JustWatch credentials. The unique password was generated locally, supplied through a read-only secret file, never printed, and destroyed with the scratch directory. The container environment did not contain the password in its config; the wrapper read the secret file inside the disposable container. No `NOTTE_API_KEY` value was read or printed.

## 2. Baseline and repository state

- Confirmed baseline SHA: `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1`.
- Confirmed `backend/availability/migrations/0022_issue97_notte_cohort.py` exists.
- Highest migration in the accessible baseline: `0022_issue97_notte_cohort.py` (followed only by `__init__.py` in that migrations directory).
- Repository layout: `backend/manage.py`, `backend/config/settings.py`, `backend/availability/migrations/`, `backend/availability/services/`. The recheck ran `python3 backend/manage.py` from the repository root, with the repository mounted read-only at `/repo` inside the disposable app container.
- `git status --porcelain=v1` was empty at the start and remained empty except for this new report after the recheck. No checkout, reset, pull, fetch mutation, commit, push, merge, or repository edit was performed.
- No production backend changes were made. The production backend crash-looping state was not modified; production backend logs/processes were not inspected.

## 3. Disposable PostgreSQL setup and safety

A new internal Docker network and new containers were created with unique names. The disposable setup was outside the repository in `/tmp/n0-recheck-20261208`.

| Item | Value |
|---|---|
| Network | `n0recheck20261208-13e955e1-net`, `internal=true`, driver `bridge` |
| Network containers | only the new disposable `...-pg` and `...-app` containers |
| PostgreSQL container | `n0recheck20261208-13e955e1-pg`, image `postgres:16-alpine`, PostgreSQL `16.15` |
| Database / user | `n0_operational_recheck_20261208` / `n0_recheck` |
| Data storage | tmpfs `/var/lib/postgresql/data`, 1 GB, mode 700 |
| Other mounts | `/tmp` tmpfs 64 MB; read-only secret file `/run/secrets/pg_password` |
| Volumes | none (the only bind mount was the read-only secret file) |
| Published ports | none (`HostConfig.PortBindings = {}`) |
| App container | `n0recheck20261208-13e955e1-app`, `qs-ops-n2-backend-test:latest`, Python 3.12.16, current repo read-only at `/repo`, checks script at `/checks`, secret at `/run/secrets/pg_password`, `/tmp` tmpfs 256 MB |
| App published ports | none |
| App network | only the new internal network |
| App environment | disposable `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_HOST=n0-db`, `POSTGRES_PORT=5432`, `DJANGO_SETTINGS_MODULE=config.settings`, inert `DJANGO_DEBUG=0`, inert random `DJANGO_SECRET_KEY` (not printed), `DJANGO_ALLOWED_HOSTS`, `ISSUE97_STAGE_D_DOCS_ROOT=/repo`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`; no password in container config; no Notte/JustWatch keys |
| Pre-migration public user tables | `0` |
| Database identity hash | `dcf91c057d31c4185a5203e31c01fdeb8da63515b8d1666dff479b540420812e` |

The app runtime used the existing disposable-test image only for its Python 3.12/psycopg/Django environment; the current repository code was mounted read-only. The database itself was newly created with tmpfs storage and no retained data. No retained or production container, image, database, or network was used for the recheck. The pre-existing containers and networks were not deleted or modified.

Sanity outputs before migration: the data directory was tmpfs, the database had zero public user tables, and the server reported PostgreSQL 16.15. The secret was generated locally and was not present in the captured logs (`PASSWORD_IN_LOG=no`).

## 4. Commands and sanitized results

Full check-script output was captured to a scratch log with SHA-256 `fb6456977437ec5b7237ec8c69a1ee8d4cac9a73fdc7be1c6f2a795eeaba3496`, 202 lines, 16496 bytes; it was removed during cleanup. The sanitized extract below preserves the results. Several harness-side defects were corrected during setup before the final authoritative run: `batch_policy` import path, model-derived table names, SQL placeholder/lock-column handling, and an overly broad activation-column match. The final run exited `0`; no repository or database state resulted from those harness corrections.

### 4.1 Migration commands

Commands run from the disposable app container, with the repository at `/repo` and the disposable database at `n0-db`:

```text
===== CMD: python3 backend/manage.py migrate --noinput =====
Operations to perform:
  Apply all migrations: admin, auth, availability, contenttypes, sessions, tracker
Running migrations:
  No migrations to apply.
MIGRATE_EXIT=0

===== CMD: python3 backend/manage.py showmigrations availability =====
availability
 [X] 0001_initial
 [X] 0002_seed_ca_country
 [X] 0003_providercontent_contentmapping_content_and_more
 [X] 0004_seed_nl_country
 [X] 0005_seed_phase_e_countries
 [X] 0006_seed_aggregator_sources
 [X] 0007_drop_incorrect_crave_mapping
 [X] 0008_alter_syncrun_status
 [X] 0009_offerprice
 [X] 0010_offerevidence
 [X] 0011_synccursor_progress_at
 [X] 0012_tmdbsearchcache_providercontentcandidate
 [X] 0013_harden_tmdb_search_cache
 [X] 0014_wave2a_verified_mapping_acceptance
 [X] 0015_availability_experiment_ledger
 [X] 0016_contentmapping_match_evidence
 [X] 0017_justwatch_request_budget
 [X] 0019_stage_d_run_ledger
 [X] 0018_offerprice_variants
 [X] 0020_merge_stage_d_offerprice_variants
 [X] 0021_justwatch_diagnostic_start
 [X] 0022_issue97_notte_cohort
SHOWMIGRATIONS_EXIT=0

===== CMD: python3 backend/manage.py makemigrations --check --dry-run =====
No changes detected
MAKEMIGRATIONS_CHECK_EXIT=0

===== CMD: python3 backend/manage.py migrate --check =====
MIGRATE_CHECK_EXIT=0
```

The final authoritative run showed `No migrations to apply` because the database had already been migrated during the recheck setup (the first migration run applied it; subsequent runs showed no pending migrations). `0022_issue97_notte_cohort` is `[X]` in `showmigrations`. `pending_migrations` from the check script was `[]`, `makemigrations --check --dry-run` printed `No changes detected` with exit 0, and `migrate --check` exited 0. Migration 0022 result: APPLIED.

### 4.2 Frozen proposal and policy hashes

```text
proposal_sha256=e6db5f5999eeeaa77e57a6e5b65d1612b133ce36a034d66658deb1ee29f14e72
physical_proposal_sha256=2ea023280fa931cfede589a0cdfc47b909d59eb90e22e949e53019c30e14ffd8
search_document_sha256=997e0b1f6ce3bafba0fd722cf62936762a2dfd5d0c2ad3305ad9a382da373f51
season_document_sha256=1a25d9a644109f471a6a8e3e5c48130339478d9d9967768a7808b6df2b63f859
policy_manifest_sha256=d7308681ae99376352eeedf9d271e63fa2a6e02e63a6e801d7e9b6d749fb8727
inputs_sha256={"cohort":"abcbb06161a5afc5896b507d4f1b1bf1c4fb9831d72973ed2be47487eb17d40b","comparisons":"ac1d37ecf5713e76ef7a146b2f9847e2312050890e769d2fa570ab3e46a4891d","identities":"ae78a757272aecbb9824d9ef3cea4d8f125bd5e150cc6abafcc96e50e2737925"}
batch0_scope_ids=["movie-27205-nl","movie-438631-nl"]
batch0_titles=[["Inception",2010],["Dune",2021]]
batch0_request_hashes=[["movie-27205-nl","ee850ff3a768d81bd83f7a88cccfd09328223e80149fb43a2a76630c0b8845be"],["movie-438631-nl","5084750f4a1423099805b2d99f866dc3578c13a401de1801ebd21f76a211ff81"]]
batch_sizes=[2,5,8]
full_scope_count=15
batch0_exact_two_scope_ids=True
batch0_inception_then_dune=True
inception_request_hash_matches=True
dune_request_hash_matches=True
batch_policy_scope_ids=["movie-27205-nl","movie-438631-nl"]
batch_policy_scope_order_matches=True
```

All expected proposal, physical proposal, search-document, season-document, policy-manifest, cohort, identity, comparison, and per-title hashes matched. The full frozen proposal contains three batches of 2, 5, and 8 scopes (15 total). `batch_policy()` returns exactly the first batch: Inception then Dune, with no extra scope in that batch. The remaining 13 scopes are frozen comparison/season scopes already present in the pinned proposal file; no scope was added. `inspect_target(proposal())` operates on the full frozen 15-scope proposal, so its identity blockers cover all 15 scopes; this is a property of the frozen proposal, not an added scope. The target batch itself is exactly Inception then Dune.

### 4.3 Schema, triggers, constraints, and accounting

```text
row_count:availability_availabilitynottecohortrun=0
row_count:availability_availabilitynottecohortcapture=0
row_count:availability_availabilitynottecohortreconciliation=0
row_count:availability_availabilitynottebrokercall=0
row_count:availability_availabilityexperiment=0
row_count:availability_availabilityexperimentattempt=0
row_count:availability_availabilityexperimentattemptoutcome=0
row_count:availability_availabilityexperimentscope=0
row_count:availability_availabilitystagedrun=0
row_count:availability_availabilitystagedattemptevent=0
row_count:availability_justwatchrequestbudget=0
row_count:availability_syncrun=0
row_count:tracker_refreshrequest=0
row_count:tracker_cataloguerefreshrequest=0
row_count:tracker_refreshrun=0
budget_in_progress=0
budget_denied=0
budget_active_cooldowns=0
lock_check:tracker_extensionhandshakechallenge.denied_at: rows=0 nonnull_or_nonzero=0
lock_check:tracker_cataloguereconciliationrun.cooldown_until: rows=0 nonnull_or_nonzero=0
lock_check:tracker_refreshrequest.blocked_reason: rows=0 nonnull_or_nonzero=0
lock_check:availability_syncrun.offers_deactivated: rows=0 nonnull_or_nonzero=0
```

Schema checks:

- All four 0022 tables exist: `availability_availabilitynottecohortrun`, `availability_availabilitynottecohortcapture`, `availability_availabilitynottecohortreconciliation`, `availability_availabilitynottebrokercall`.
- `request_sha256` exists as a column on `availability_availabilityexperimentattempt`; it is a column, not a separate table. The task’s list includes it among the 0022 artifacts; the migration adds it to the experiment-attempt table.
- The unique constraint `uniq_notte_broker_call_ordinal` exists on `availability_availabilitynottebrokercall` for `(attempt, ordinal)`.
- Immutable triggers `issue97_notte_immutable` exist and are enabled on the three cohort tables: `availability_availabilitynottecohortrun`, `availability_availabilitynottecohortcapture`, `availability_availabilitynottecohortreconciliation`.
- Broker trigger `issue97_notte_broker_call` exists and is enabled on `availability_availabilitynottebrokercall`.
- Functions `issue97_notte_settle_broker_call` and `availability_experiment_ledger_immutable` exist. The settlement function contains the single-settlement guard (`single response settlement`); the immutable ledger function raises `availability experiment ledger is append-only`.
- All accounting/attempt/cohort/broker/budget/sync/refresh tables counted zero rows. Budget `in_progress`, `denied`, and active `blocked_until` counts are zero.

Grant/activation-like columns found in the catalog are the frozen Stage D request-budget ownership/counter fields and unrelated refresh/extension columns: `grant_id` on the cohort run and Stage D run, `initial_grant_attempts` on the Stage D run, `blocked_until`/`denied` on the request budget, `offers_deactivated` on sync runs, `cooldown_until` on catalogue reconciliation runs, `denied_at` on extension handshake challenges, and `blocked_reason` on refresh requests. There are no exact `grant`, `grant_token`, `grant_sha256`, `activation`, `activation_token`, or `activation_sha256` columns. All related rows are zero, and there is no authorization grant/activation row or field. The `grant_id` FKs are the frozen budget-ownership relationships required by the models, not authorization grants.

Source checks:

- `availability_source` columns are `id,slug,name,type,enabled,configuration,created_at,updated_at`; there are no denied/cooldown/blocked/lock/grant/activat columns.
- Rows: `justwatch` enabled with `{"expected_refresh_interval_seconds": 43200}`; `watchmode` enabled with `{"expected_refresh_interval_seconds": 86400}`.
- No `notte` source by slug/name/type.
- The canonical JustWatch source is the baseline seeded aggregator source, present and enabled, with only a refresh interval in its configuration; this was separately reviewed and contains no runtime Notte receipt. `inspect_target` reports `canonical_source_enabled=true`, `canonical_notte_receipt_configured=false`, and `legacy_notte_source_present=false`.
- Advisory locks held: none. Database locks after checks: none.

### 4.4 `inspect_target(proposal())` and rescan

```text
inspect_target_status=blocked_pending_reviewed_cohort_execution
inspect_target_database_identity=dcf91c057d31c4185a5203e31c01fdeb8da63515b8d1666dff479b540420812e
inspect_target_pending_migrations=[]
inspect_target_identity_blockers=<15 entries: all 15 frozen scopes; no Movie rows on the fresh target>
inspect_target_canonical_source_enabled=True
inspect_target_canonical_notte_receipt_configured=False
inspect_target_legacy_notte_source_present=False
inspect_target_locks={"justwatch": false, "title_drain": false}
inspect_target_queue_blockers=[]
inspect_target_runtime_notte_receipt=null
inspect_target_cohort_functions_receipt=null
PASS inspect_target_accounting_all_zero
PASS rescan_status_stable
PASS rescan_accounting_stable
PASS rescan_no_runtime_receipt
post_inspect_advisory_locks=[]
PASS post_inspect_all_accounting_zero
CRITICAL_FAILURES=[]
CHECKS_EXIT=0
```

`inspect_target(proposal())` is a read-only preflight on a fresh target. It returns `blocked_pending_reviewed_cohort_execution` because the fresh database has no typed Movie rows for the 15 frozen scopes and no Notte cohort/runtime receipts. That is expected for this disposable target and is not evidence of authorization or execution. The two target scopes are first and ordered (Inception then Dune); the remaining 13 are the frozen comparison/season scopes in the full proposal. The rescan after `inspect_target` produced the same status and accounting, no runtime receipts, and no advisory locks. Post-inspect row counts for all accounting tables remained zero. No live grant, activation, reservation, broker call, cohort run, attempt, checkpoint, capture, or reconciliation row exists.

### 4.5 Database identity and final check result

- `database_identity_hash=dcf91c057d31c4185a5203e31c01fdeb8da63515b8d1666dff479b540420812e` (SHA-256 of the PostgreSQL backend/actual database identity; no credentials or connection string recorded).
- `CRITICAL_FAILURES=[]`; final check exit code `0`; all checks passed.
- Pending migrations: `[]`.
- Migration 0022: APPLIED, `[X]`, `migration_0022_applied=True`.
- `makemigrations --check --dry-run`: `No changes detected`, exit 0.
- `migrate --check`: exit 0.

## 5. N0 source gap and original claims

| Item | Availability determination | Evidence / handling |
|---|---|---|
| N0 original report `n0-reconciliation-report.md` | NOT AVAILABLE | Not found in the accessible `qs-ops-n0` worktree, main repository, `qs-ops-n1`/`n2`/`n3` worktrees, `/tmp`, or `/var/tmp`. `/tmp/item30.txt` is an N0 item comment/log, not the terminal report. |
| Terminal migration/DB identity artifact | NOT AVAILABLE / UNKNOWN | No N0 terminal migration report or database identity artifact was found. The N5 source-gap packet also records that no such artifact was available. |
| N0 worktree `.git` | AVAILABLE as worktree metadata | It is a gitfile pointing to `/Users/angeloandreaisola/Documents/GitHub/WhereTfDoIWatchIt/.git/worktrees/qs-ops-n0`; the main repository worktree list includes `qs-ops-n0`. This is metadata, not a terminal report or identity artifact. |
| `n0_reconcile_1796641398` | NOT AVAILABLE / NOT FOUND | No matching container, network, directory, or artifact was found. It was not connected to. The N0 item comment mentions it, but the old disposable resource was not accessible or used. |

Existing N0 item comments are not terminal N0 artifacts. `/tmp/item30.txt` was treated only as an item comment/log and was not used as proof of the missing report/identity artifacts. The qs-ops-n3 N5 packet and qs-ops-n2 N6 review independently record the same source gap: no N0 reconciliation artifact, no N0 terminal migration report, and no N0 database identity artifact were available; N1/N2/N3/N4 were not substituted for it.

### N0 item-comment claims (NOT terminal; NOT independently re-verified here)

`/tmp/item30.txt` records an N0 dispatch completion summary: baseline `378b8008` on origin/master and the local worktree; artifacts `f929c4b`, `fccd1fd`, `70ab9c4`, and `8fb5a82` clean; proposal digest `e6db5f59...`; canary SHA256SUMS all OK; migration `0022` applied only on a fresh disposable database named `n0_reconcile_1796641398`; retained tracker DB has zero `0022` rows/experiment/attempt rows and no Notte tables; production backend crash-looping but untouched; no grant/activation/paid spend. It lists outstanding items: local Notte billing/pacing unverified, external handoff path only, and retained DB lacks `0022`.

These are original N0 item-comment claims. They are kept separate from this recheck’s newly verified claims and were not independently re-verified against the old database or retained database. This recheck did not connect to `n0_reconcile_1796641398` or to the retained database.

### Newly verified in this disposable recheck

- New disposable PostgreSQL 16 database created with tmpfs storage; pre-migration public user tables zero.
- Migrations applied only on the disposable target; `0022_issue97_notte_cohort` APPLIED; pending migrations `[]`.
- `makemigrations --check --dry-run` and `migrate --check` pass.
- All four 0022 tables, the `request_sha256` column, the unique `(attempt, ordinal)` constraint, immutable triggers, and the broker settlement/immutable ledger functions are present.
- All cohort/experiment/attempt/outcome/scope/Stage D/budget/sync/refresh accounting tables are zero; no in-progress, denied, or active-cooldown budget; no denied/cooldown/lock records in the checked tables; no legacy Notte source.
- Frozen proposal/physical/search/season/policy/cohort/identity/comparison and per-title hashes match; `batch_policy()` returns exactly Inception then Dune in the first batch.
- `inspect_target(proposal())` is read-only, returns the expected blocked-pending-review status with zero accounting and no receipts, and the rescan is stable.
- Cleanup removed the new containers, network, and scratch files; no matching resources remain; pre-existing resources remain untouched.

## 6. Retained/production safety and no writes

- No production or retained database connection, read, write, migration, rollback, recreation, or inspection was performed. The only PostgreSQL instance contacted was the new disposable container on the new internal network, using only `n0-db` as the host.
- The explicitly constructed disposable app environment contained only the disposable DB host/database/user and required inert Django settings; inherited base-image metadata was limited to PATH/LANG/Python build information. The container config did not contain the password, and it contained no retained/production or Notte/JustWatch credentials. The password was supplied inside the disposable container from a read-only secret file and was never printed. No `NOTTE_API_KEY` or Notte/JustWatch credential was read, printed, or passed.
- Process/env/config inspection found no retained/production credentials in the worker process environment and no retained/production host references in the disposable process configuration. Production/retained containers were not queried or inspected at the database level.
- The repository remained at baseline `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1` with a clean worktree except for this new report. No production backend changes were made. The production backend crash-looping state was not modified, and production backend logs/processes were not inspected.
- Cleanup removed only the new app container, PostgreSQL container, internal network, and `/tmp/n0-recheck-20261208` scratch directory. No matching containers/networks remained afterward; no new build image was created; pre-existing containers and networks remained present. The pre-existing resource list was not modified.

## 7. UNKNOWN / BLOCKED / remaining external blockers

UNKNOWN:

- N0 original report `n0-reconciliation-report.md`, terminal migration report, and N0 database identity artifact were not available.
- `n0_reconcile_1796641398` was not available/accessible and was not connected.
- Retained-database `0022` state is known only from the N0 item comment; it was not independently verified here.
- Remote Notte/JustWatch quota, remote function behavior, provider evidence, owner approvals, operational readiness, paid zero in the actual provider ledger, first-party evidence, and live execution were not verified.

BLOCKED:

- Overall verdict remains `BLOCKED_PENDING_EXTERNAL_EVIDENCE`.
- `inspect_target(proposal())` returns `blocked_pending_reviewed_cohort_execution` on the fresh target because typed Movie rows for the 15 frozen scopes and Notte cohort/runtime receipts are absent. This is a local read-only preflight blocker, not an authorization or an execution result.

Remaining external blockers: remote Notte/JustWatch quota; remote function; provider evidence; owner approvals; operational readiness; paid zero in the actual provider ledger; first-party evidence; live execution; external handoff path; local Notte billing/pacing (per N0 item comment); retained DB lacks `0022` (per N0 item comment). No owner signature or operational authorization was issued.

## 8. Scope note

N0 disposable recheck does not prove remote Notte/JustWatch quota, remote function, provider evidence, owner approvals, operational readiness, paid zero in actual provider ledger, first-party evidence, or live execution. It also does not change the verdict from `BLOCKED_PENDING_EXTERNAL_EVIDENCE`.

## 9. Cleanup and artifact inventory

Cleanup commands and result (UTC):

```text
CLEANUP_START_UTC=2026-12-09T12:08:53Z
docker rm -f n0recheck20261208-13e955e1-app n0recheck20261208-13e955e1-pg
docker network rm n0recheck20261208-13e955e1-net
rm -rf /tmp/n0-recheck-20261208
CLEANUP_END_UTC=2026-12-09T12:08:54Z
remaining matching containers: none
remaining matching networks: none
scratch removed: absent
new build image: none
pre-existing containers still present: wtdwi-p10b-4debee20-db-1, wheretfdoiwatchit-db-1, new-sources-db-1, openmaic-postgres-1 (sample)
```

The disposable database data was tmpfs and disappeared with its container. The secret and scratch log were removed with the scratch directory. The report is the only new file in `qs-ops-n0`; no existing file was modified.

Source references: baseline `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1`; `backend/availability/migrations/0022_issue97_notte_cohort.py`; `backend/availability/services/issue97_notte_admission.py`, `issue97_notte_cohort.py`, `issue97_stage_d_policy.py`, `issue97_stage_d_identity_provisioning.py`, `experiment_runner.py`, `justwatch_client.py`; `docs/audits/issue97/notte-cohort-proposal-20261205.json`; `docs/audits/issue97/stage-d-notte-authorization-package.md`; `docs/audits/stage2b/nl_pilot_cohort_20261122_v2.csv`; `docs/audits/stage2b/identity_manifest_20261122.csv`; `docs/audits/issue97/stage-e-candidate-matrix.csv`; `/tmp/item30.txt` (N0 item comment, not terminal); qs-ops-n3 `docs/audits/issue97/n5-operational-authorization-packet-20261208.md` N0 source-gap section; qs-ops-n2 `docs/audits/issue97/n6-operational-readiness-review-20261208.md` N5 section.