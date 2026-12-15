# Historical PR Audit (Task A1)

## PR #207
- **Head SHA:** `2ce0eb7d42068cf686d377271937d7bbe7cdf7f3`
- **Exact Evidence Commands:** 
  `gh pr view 207 --json number,title,headRefOid,mergedAt,body,reviews,comments`
  `git log --grep="207" -n 5`
- **Supersession/Mapping:** Integrated constituent PRs (#198, #205, #192, #206, #204). Superseded by subsequent integration flows and final review merges.
- **Unique Surviving Changes:** Combined final integration report (`docs/audits/issue97/final-integration-report.md`) and regression test suites covering Stage D manifest cases.
- **CI Status at Exact Head:** Historical run reported success across local full backend (3,861 tests), standalone tracker (2,173 tests), and frontend (403 tests), but failed subsequent exact-head hosted checks due to drift.
- **Recommended Disposition:** `READY_FOR_SUPERSESSION`
- **Remaining Closure Conditions:** None; fully integrated into master integration sequences.

## PR #210
- **Head SHA:** `abaf501f8743cc4a48d80e36061e554117e1efac`
- **Exact Evidence Commands:** 
  `gh pr view 210 --json number,title,headRefOid,mergedAt,body,reviews`
- **Supersession/Mapping:** Merged PR #214 explicitly supersedes #210.
- **Unique Surviving Changes:** Useful offline synthetic tests for Batch 1 and corrected operational-readiness language in `backend/availability/tests/test_issue97_stage_d_runner.py` and `docs/audits/issue97/stage-d-offline-verification.md`.
- **CI Status at Exact Head:** Passed local verification gates; synthetic test runs green.
- **Recommended Disposition:** `READY_FOR_SUPERSESSION`
- **Remaining Closure Conditions:** Formal archival.

## PR #218
- **Head SHA:** `20a4fb80d1aee8b3db406cb7868716e4359bb275`
- **Exact Evidence Commands:** 
  `gh pr view 218 --json number,title,headRefOid,mergedAt,body,reviews`
- **Supersession/Mapping:** Independent offline review for #97, mapped historical independent-review findings to subsequent repair PRs (#219, etc.).
- **Unique Surviving Changes:** Independent final review report (`docs/audits/issue97/independent-final-review-f.md`) containing reproduction details and author corrections.
- **CI Status at Exact Head:** Passed review reporting gates.
- **Recommended Disposition:** `READY_FOR_ARCHIVAL`
- **Remaining Closure Conditions:** None.

## PR #219
- **Head SHA:** `ee9ba5c7303a8fb9a553e4f23fa328b08cb248ba`
- **Exact Evidence Commands:** 
  `gh pr view 219 --json number,title,headRefOid,mergedAt,body,reviews`
- **Supersession/Mapping:** Verified Stage E empty HTTP 200 display-denominator defect against merged #216.
- **Unique Surviving Changes:** Regression test and documentation proving that a genuine display miss remains 0/1 instead of disappearing into 0/0 (`docs/audits/issue97/independent-repair-review-e.md`).
- **CI Status at Exact Head:** Verified locally and via hosted actions runs.
- **Recommended Disposition:** `CONDITIONAL_SUPERSESSION`
- **Remaining Closure Conditions:** Confirm denominator semantics in subsequent UI rendering updates.

## PR #226
- **Head SHA:** `c5dbae111431e30665f252f8d8da87d4dcf95d6e`
- **Exact Evidence Commands:** 
  `gh pr view 226 --json number,title,headRefOid,mergedAt,body,reviews`
- **Supersession/Mapping:** Mapped all ten entitlement review findings to merged #225, #229, or later fixes.
- **Unique Surviving Changes:** Independent review document (`docs/audits/issue103-independent-review.md`) detailing cross-package audio borrowing and package visibility bugs.
- **CI Status at Exact Head:** Report-only branch checks passed.
- **Recommended Disposition:** `READY_FOR_ARCHIVAL`
- **Remaining Closure Conditions:** Resolve any lingering edge cases where a later package is blocked.

## PR #243
- **Head SHA:** `cc86b48fa8767e11c362b90e429e25cc8a0eaa9a`
- **Exact Evidence Commands:** 
  `gh pr view 243 --json number,title,headRefOid,mergedAt,body,reviews`
- **Supersession/Mapping:** Compared against #244, #245, and #246.
- **Unique Surviving Changes:** Self-issued observed Notte receipt with fail-closed intermediary guard (`e3756f0`), pinned Notte function run probe evidence (`41dfc9e`), and pure network-free schema v2 contract for global JustWatch results (`cc86b48`).
- **CI Status at Exact Head:** 1,781 passed, 1 skipped on isolated backend suite.
- **Recommended Disposition:** `BLOCKED_WITH_EVIDENCE` (HOLD_ARCHITECTURE_OWNER_DECISION)
- **Remaining Closure Conditions:** Do NOT modify or recommend unconditional closure before the architecture decision. Defer any Notte permission/transport functionality to architecture handoff (B0).

