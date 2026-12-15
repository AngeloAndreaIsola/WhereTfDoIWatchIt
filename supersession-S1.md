# S1 Supersession Verification — PR #243 and PR #245

**Date:** 2026-12-04
**Worktree:** swarm-s1 (isolated from master `16ee85a`)
**Authority:** read-only; no PR/branch modifications, no closures.

## Disposition

- **#243** (`cc86b48`) — `READY_FOR_SUPERSESSION`
- **#245** (`b9e08c8`) — `READY_FOR_SUPERSESSION`

Both are fully subsumed by canonical **#244** (network-free v2 contract, head `4509c3f`) and **#246** (transport + route-bound authorization + durable accounting, head `6e293a3`). No unique necessary work would be discarded by superseding them. This does NOT close either PR — owner/ChatGPT Web retains that authority.

## What #243 actually contains (corrected)

PR #243 title: "feat(availability): Notte brokered egress and v2 global extraction contract". Unique commits over master:
- `cc86b48` "notte expansion" → adds `notte_global_contract.py` (301 lines) + `test_notte_global_contract.py` (132 lines) — the pure, network-free v2 extraction contract. This functionality is now canonical in **#244**, which carries the full hardened contract (561 lines implementation + 582 lines tests, 56 tests passing).
- `e3756f0` "self-issued observed Notte intermediary receipt" → adds the 0021 seed migration, grant command, source-permission intermediary block, and intermediary permission tests.
- `41dfc9e` "use the real Notte function run as probe evidence" → refines the grant command and permission/evidence validation with the real pinned function run.

The intermediary/permission/evidence work from `e3756f0`/`41dfc9e` is now canonically implemented and hardened in **#246** at `277dcb1`: `reviewed_permission(..., intermediary="notte")` with pinned route/destination/manifest, declared bounded authorization, transport evidence that cannot self-authorize, direct/brokered isolation, and durable reservation.

## What #245 contains

PR #245 title: "PR B: Notte source, validator, permission command, and scoped receipt" (head `b9e08c8`). Its permission concepts (intermediary transport separation, declared authorization + evidence blocks, grant command, 0021 seed migration) were selectively incorporated into #246's T2 implementation — not merged wholesale. 

## Intentionally rejected behavior (security)

Early self-issued / observed-evidence receipts (`e3756f0`, and the older probe function id `fe1b97b6…`, version `v20261124_150434`) represented self-authorization and unbounded elevation patterns. These are **NOT** present in canonical #246. The canonical implementation:
- pins the #246 passthrough function id `09303f5b-32b0-4fc3-8ae9-332838cbc53b` / version `v20261201_085723`,
- pins the Stage D manifest digest `d7308681…8727`,
- validates the transport route (`INTERMEDIARIES["notte"]`),
- excludes the probe's own `credit_request_id` from valid evidence (no self-authorization),
- rejects brokered receipts on the direct path and direct receipts on the brokered path,
- enforces durable pre-send reservation, Stage D exclusivity and fail-closed scope.

## Evidence / commands

```
gh pr view 243 / 245            # titles and heads
git log origin/master..cc86b48  # #243 unique commits: cc86b48, 41dfc9e, e3756f0
git show --stat cc86b48 / 41dfc9e / e3756f0
git log origin/master..origin/pr-b-notte-receipt-split
```
Source comparison: #244 contract at `4509c3f` (61 contract tests OK); #246 at `6e293a3` (1,806 availability tests OK, 18 T3b behavioral adversarial tests OK).

## Unique work check

No unique scripts, tests or docs from #243/#245 are absent from #244/#246. The v2 contract survives in #244; the permission/intermediary/evidence/grant concepts survive (hardened) in #246. Historical insecure self-issuance is deliberately NOT carried forward.

## Caveats

`#243`/`#245` remain held (`HOLD_ARCHITECTURE_OWNER_DECISION` context). READY_FOR_SUPERSESSION is an evidence-based disposition only; no PR was closed, merged or commented on. Owner retains final authority.
