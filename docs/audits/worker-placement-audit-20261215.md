# Worker placement audit — Quota Scout dispatches (read-only, 2026-12-15)

Scope: all dispatches in `orca bot work list` (97: 90 completed, 6 stopped, 1 failed,
0 running at inventory time) joined to `worker-show --full`, `task-list`,
`worktree ps --json --limit 500`, `worktree show`, and live `git` state.
No worker was terminated, no branch switched, no worktree deleted, no task duplicated.

## Verdict in one line

The "workers appear under my bot conversation" observation is an **organisational
UI grouping, not an execution-placement defect**: every dispatched worker ran in a
real, correctly-bound WhereTfDoIWatchIt worktree checkout on its intended branch.
There are **zero** repository mismatches and **zero** branch mismatches. The real
residual risks are historical concurrent writes on two shared worktrees, one
temp-path review worktree, and metadata gaps (no `parent_id` swarm links, requested
model often unset). No recovery move is needed for live work; corrective process
changes are listed in §6.

## 1. Project / repo binding (all workers)

- Orca project/repo for WhereTfDoIWatchIt:
  `c7b91310-7cde-4d17-a8f4-75f313207adb` ("WhereTfDoIWatchIt",
  `/Users/angeloandreaisola/Documents/GitHub/WhereTfDoIWatchIt`, origin
  `https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt.git`).
- Every inspected worker's resolved worktree carries that repo id; `git remote
  get-url origin` in sampled and unique-path checkouts is that same origin.
  `git worktree list` path set (42 unique worker paths) contains no other repo.
- Bot home (`/Users/angeloandreaisola/.orca/bots/quota-scout`) is a **folder
  workspace, not a Git repository** (`git rev-parse` fails there). Workers are
  never dispatched into the bot home checkout; they run in sibling Git worktrees
  under `/Users/angeloandreaisola/orca/workspaces/WhereTfDoIWatchIt/<name>`.

## 2. Why they "appear under the bot conversation"

- `worktree ps` shows 53 of 96 worktrees with `bot=Quota Scout` and
  `parentWorktreeId=null`. That null is misleading: `worktree show` reveals a
  second lineage field — `workspaceLineage.parentWorkspaceKey =
  folder:a1b84477-8d92-4508-a90c-ad0a4e97b914` (the Quota Scout bot home),
  `origin=orchestration`, `botOwned=true` for e.g. `tang`, `qs-ops-n3`.
- This is by design in the installed CLI: `worker-start --worktree new-child`
  "nests it under yours"; a Run's workers are children of the coordinator's
  workspace and stay supervised from the coordinator chat. The sidebar grouping
  under "Quota Scout" therefore does **not** imply the worker executed in the
  bot home or in the wrong checkout.
- Dispatch options actually used (97 workers):
  `--worktree id:c7b91310…::<path>` 78× (existing workspace, explicit),
  `name:<workspace>` 10×, `path:<path>` 3×, `new-child` 6× (with explicit
  `--repo c7b91310…` 5× / `id:c7b91310…` 1×, `base` `refs/heads/master` 5× /
  `master` 1×). Effects confirm: `worktree reused` 91×, `worktree created_child` 6×.
  No worker used bare `current` from the bot home.

## 3. Branch / HEAD / dirty state

- For all 42 unique paths, live `git branch --show-current` equals the Orca
  worktree branch (`refs/heads/<branch>`). No branch mismatches.
- HEADs match `worktree show` (e.g. `tang` `3090ffc8…` on
  `feat/97-vertical-slice`; `qs-ops-n3` `378b8008…` on
  `AngeloAndreaIsola/qs-ops-n3`, confirmed by `git rev-parse HEAD`).
- Base: only the 6 `new-child` dispatches recorded a base (`master`); the other
  91 explicitly reused an existing worktree, so base = that worktree's branch at
  dispatch (not separately recorded). Recorded as `PLACEMENT_UNVERIFIED` for
  base-commit provenance only; execution placement itself is verified.
- Dirty trees (live, at audit time): `qs-ops-n3` 26 entries, main checkout
  (`phase17-open-mode-and-notte-egress`) 6, `qs-ops-n2` 6, `swarm-t3` 3, and
  single-file untracked leftovers in `copepod`, `qs-ops-n0`, `swarm-i1`,
  `swarm-r4`, `swarm-s1`. All other sampled worktrees clean. Dirty ≠ misplaced;
  `qs-ops-n3` dirt is the known uncommitted FEASIBILITY patch.

## 4. Concurrency (real overlaps found)

Same-path overlapping dispatch intervals (created→completed):

- **`tang`** (`feat/97-vertical-slice`, item 34): 3 workers overlapped
  2026-12-14 03:43–03:51Z (`ctx_d98c32ed9cb6`, `ctx_02dc1d79726f`,
  `ctx_094af39587c7`). Worktree now has 3 idle/done agents, clean tree.
  Historical `CONCURRENT_WRITE_CONFLICT` risk; no live writer now.
- **`bullhead`** (`review/notte-transport-integration`): a long-lived worker
  `ctx_f16762811a10` (2026-12-12 23:07 → 2026-12-13 21:40) overlapped four
  short workers; plus `ctx_f548c2c7ce6d`/`ctx_c1082356e5dd` overlap.
  Historical concurrent-write risk; no live writer now.
- `lookdown` (3 reviewers, PR #261, sequential), `shovelnose` (PR #252),
  `madtom`, `auth/97-stage-e-b`, `review/notte-transport-config` (2 read-only
  reviewers, clean/`1df33c7`): no overlaps detected; correctly serial/read-only.

## 5. Exceptions worth noting

- **Temp-path worktree (not a mismatch in effect, fragile in retention):**
  `review/notte-transport-config` resolves to
  `/Users/angeloandreaisola/.local/share/opencode/worktree/80f5fa/notte-review-wt`
  (branch `review/notte-transport-config`, HEAD `1df33c71…`, clean). Both
  reviewing workers (`ctx_72985d808e06`, `ctx_cb3a49008b73`, overlapping,
  read-only) ran there correctly. It is outside the Orca workspace tree and has
  `workspaceLineage=null`, `bot=null`; classify `WORKTREE_MISMATCH` (organisational
  placement outside managed workspaces) with no execution harm observed.
- **`issue97/notte-org-recreation-20261213` (`issue97docs`):** `worktree ps`
  lists branch `issue97/notte-org-recreation-20261213` at a private
  `/private/var/folders/…/T/opencode/issue97docs` path; `worktree show` resolves
  it, but the path is **not** a live git checkout (no directory). No worker in
  `bot work list` resolves there. Classify `PLACEMENT_UNVERIFIED` (stale/virtual
  entry, no worker impact). Not touched.
- **Main checkout workers:** 2 completed workers ran in
  `/Users/angeloandreaisola/Documents/GitHub/WhereTfDoIWatchIt`
  (`phase17-open-mode-and-notte-egress`, `isMainWorktree=true`, 6 dirty entries).
  Correct repo/branch, but writes to the main checkout — flag as
  `ORGANIZATIONAL_MISMATCH` (should prefer isolated worktrees for new writes).
- **Missing workspace label:** `ctx_bb6d86f19a31` ("Retry backend restart-loop
  diagnosis") shows `workspace=null` in `bot work list`, but `worker-show`
  resolves it to `phase10-b-backend-startup` (`--worktree id:…`) with model
  `opencode/hy4-flash-free`. UI metadata gap only; execution placement verified.
- **Swarm/parent association:** all 143 tasks across both Runs have
  `parent_id=null`; 49 dispatches link via `retryOf/followUpOf` only. Parallel
  "swarm" work (e.g. `swarm-t3/s1/i1/r4`, slice tasks) is coordinated by Run +
  item, not by task-graph parentage. No swarm parent to verify against;
  `PLACEMENT_UNVERIFIED` for swarm lineage, verified for Run/item linkage.
- **Model:** requested = effective for all 97 (0 mismatches) where recorded;
  59 have no explicit model (harness default), 21 `oz-free-hy4-flash-free`,
  10 `ag-gemini-3.5-flash-lite`, 4 `seaglass-alpha-free`, 2 `hy4-flash-free`,
  1 `ag-claude-sonnet-4-6-medium`. Agents: `opencode` 77, `pi` 20.
  Unset model is a routing gap, not a placement defect.

## 6. Classification summary

| Class | Workers | Detail |
|---|---|---|
| CORRECTLY_PLACED | 89 (of 97) | Right repo, right worktree path, right branch, verified HEAD where sampled; includes 78 explicit-`id:` + 10 `name:` + 3 `path:` dispatches and 6 `new-child`. |
| ORGANIZATIONAL_MISMATCH | 2 | Main-checkout writers (`phase17-open-mode-and-notte-egress`); UI workspace label missing on `ctx_bb6d86f19a31` (execution verified in `phase10-b-backend-startup`). |
| WORKTREE_MISMATCH | 2 | Temp-path `notte-review-wt` reviewers (correct branch/HEAD, outside managed tree). |
| BRANCH_MISMATCH | 0 | Live git branch = Orca branch on all 42 paths. |
| REPOSITORY_MISMATCH | 0 | All resolve to `c7b91310…` / `github.com/AngeloAndreaIsola/WhereTfDoIWatchIt`. |
| CONCURRENT_WRITE_CONFLICT | 10 overlapping pairs | `tang` (3-way, 2026-12-14) and `bullhead` (long-lived + 4 short, 2026-12-12/13). All settled; no live writer at audit time. |
| PLACEMENT_UNVERIFIED | 91 (base commit) + swarm lineage (143 tasks) | Existing-worktree dispatches don't record a base commit; tasks carry no `parent_id`. Execution placement is verified; provenance fields are absent, not wrong. |

Item linkage: item 30 (46 workers), item 33 (1, now `ctx_193d41698988`),
item 34 (39 workers, incl. `tang`/`lookdown` PR #261/#252 workers) all resolve
through `--item` + Run; `bot work list` PR links match `worktree ps` linked PRs.

## 7. Can workers be dispatched directly into project entries?

Yes — this is already the dominant mode and is supported by the installed CLI:

```text
# existing project worktree entry (preferred; used by 78 workers):
orca orchestration worker-start --worktree 'id:c7b91310-7cde-4d17-a8f4-75f313207adb::<abs-path>' --agent opencode --item <n>
# or by display name / path:
orca orchestration worker-start --worktree name:<workspace> --agent opencode
orca orchestration worker-start --worktree path:<abs-path> --agent opencode
# fresh isolated child in the same project:
orca orchestration worker-start --worktree new-child --repo id:c7b91310-7cde-4d17-a8f4-75f313207adb --base-branch master --name <short> --agent opencode
```

Verified against `orchestration worker-show --full` `startOptions` records and
`skills get orchestration` + `placement-and-remote` reference: `new-child` nests
under the caller and stays in the caller's project; `--repo` targets another
project; `--item` links the Bot Item; `--parent` exists for task-graph parenting
but was never populated. There is **no** supported mode that removes bot-ownership
grouping while keeping supervision — `botOwned`/lineage is how Orca records
"coordinated by this bot". `worktree set --parent-worktree` can re-parent
organisation after the fact if the owner wants a workspace shown elsewhere;
that changes sidebar organisation only, not execution.

## 8. Recovery plan (no live work to move)

Nothing live to relocate: 0 running dispatches, 2 `opencode acp` processes are
the coordinator + this audit chat (not workers). No termination, branch switch,
deletion, or duplication performed or recommended for completed work.

Process fixes for future dispatches (apply SOUL.md §3.1):

1. Always dispatch with an explicit placement manifest: `--worktree id:<repoId>::<abs-path>`
   (existing entry) or `--worktree new-child --repo id:<repoId> --base-branch <ref> --name <short>`;
   never bare `current` from the bot home, never the main checkout for writes.
2. Require a startup handshake (worker reports `rev-parse --show-toplevel`,
   `branch --show-current`, `rev-parse HEAD`, `status --porcelain`) before any
   write; verify against the manifest. This closes the `session`/`base` provenance gap.
3. One writing owner per worktree/branch: serialize or use separate worktrees for
   parallel writers (the `tang`/`bullhead` overlaps are the pattern to avoid).
   Read-only reviewers may share an exact-commit snapshot.
4. Record `--model` explicitly on every dispatch (59 unset today) and populate
   task `parent_id`/`--parent` for swarms so lineage is auditable.
5. Keep review snapshots inside managed workspaces (avoid temp-path worktrees);
   remove or re-create the stale `issue97docs` virtual entry only on owner instruction.
6. Optional organisation-only cleanup: `orca worktree set --worktree <sel> --parent-worktree <project-entry>`
   if the owner wants specific workspaces shown under project entries instead of
   the bot. This is cosmetic; do not conflate with execution placement.

## 9. Method / evidence

`bot work list --json` (97 items, 52 workspaces), `bot item show 30/33`,
`orchestration worker-show --full` (all 97), `orchestration task-list --full`
(both Runs), `worktree ps --json --limit 500` (96 rows), `worktree show`
(`tang`, `qs-ops-n3`, `issue97docs`), `repo list`, live `git rev-parse /
branch / status / remote` on all 42 unique paths, plus installed references
(`skills get orca-cli`, `skills get orchestration`, `placement-and-remote`,
`bots`). Read-only throughout.
King