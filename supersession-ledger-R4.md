# Supersession Ledger — R4 (#207 Patch-Equivalence Verification)

## Task Summary
Verify whether any unique functionality survives exclusively in PR #207 (whose constituent PRs #198, #205, #192, #206, and #204 were already merged into the integration/verification tree). Produce `supersession-ledger-R4.md` at the worktree root.

## Authority & Constraints
- Read-only task.
- Do NOT push, merge, approve, close, or comment on any PR.
- Do NOT modify #245 / #246.
- Do NOT resurrect the #207 branch.
- Write ONLY `supersession-ledger-R4.md`.

## Methodology & Evidence
- Examined git ancestry, commit history, merge commits, patch IDs, and PR descriptions via `git` and `gh pr view`.
- Verified constituent PRs (#198, #205, #192, #206, #204) against integration branch `integration/97-phase3-final` (commit `2ce0eb7`).
- Cross-checked constituent code changes, migrations (`0018_offerprice_variants`, `0019_stage_d_run_ledger`, `0020_merge_migrations`), domain rules, tests, and documentation files present in the repository worktree.

### Constituent PR Breakdown & Supersession Status
1. **PR #198** (`Guard JustWatch title identity and deduplicate replayed offers`): Merged and integrated. Provides offer price variants, typed identity, and deduplication.
2. **PR #205** (`fix(#203): key season mappings to parent series TMDb id, not child season id`): Merged and integrated. Establishes parent/child season identity invariants.
3. **PR #192** (`Quarantine the misattributed BBC Office programme (#190)`): Merged and integrated. Implements BBC Office identity quarantine and regression tests.
4. **PR #206** (`Add the bounded Stage D NL title runner for Issue #97`): Merged and integrated. Adds bounded runner, HMAC bindings, and migration 0019.
5. **PR #204** (`docs(#97): Stage E independent evidence protocol`): Merged and integrated. Adds Stage E evidence protocols and candidate matrix.

PR #207 represents the final integration umbrella/wrapper PR combining these five constituent PRs for ChatGPT Web review. No unique functionality, code, tests, or docs exist exclusively in #207 that are not already fully present and integrated via #198, #205, #192, #206, and #204.

## Disposition
**READY_FOR_SUPERSESSION**

All constituent changes of PR #207 are fully superseded by the successfully integrated constituent PRs (#198, #205, #192, #206, #204) and their respective integration commits on `integration/97-phase3-final`.
