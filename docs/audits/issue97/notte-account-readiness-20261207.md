# N1 — Notte configuration and account readiness

**Observed:** 2026-12-07 19:08 UTC  
**Repository baseline:** `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1`  
**Inspection scope:** local read-only inspection; no Notte function execution, browser session, API probe, or remote collection.

## Readiness matrix

| Area | Finding | Evidence and observation time | Freshness / status |
|---|---|---|---|
| Installed SDK and core packages | `notte`, `notte-sdk`, and `notte-core` are all version `1.10.20` in the host Python 3.15 site-packages. | `python3` package metadata and imports, observed 2026-12-07 19:08 UTC. | Current local installation. |
| Authentication configuration | No `NOTTE`-named environment variables were present in the inspection shell. The worktree has only `.env.example`, which has no Notte credential variable. `~/.notte/cli` contains only `update_check.json`; no auth/config file was found in the inspected Notte CLI directory. | Environment key-name scan, `.env.example` key-name scan, and file-name/permission inventory, observed 2026-12-07 19:08 UTC. | No usable local credential reference found; account authentication remains **UNKNOWN**. No values were read. |
| Credential custody | The only file found under `~/.notte/cli` was `update_check.json` (`0600`). `~/.notte/.cache` contained telemetry metadata filenames only; their contents were not read. No Notte credential was identified in the inspected locations. | `find` and metadata-only `stat`, observed 2026-12-07 19:08 UTC. | Custody and any credentials outside these inspected locations remain **UNKNOWN**. |
| Pinned function identity/version | The 2026-12-05 cohort proposal pins function ID `09303f5b-32b0-4fc3-8ae9-332838cbc53b`, version `v20261201_085723`, and Notte API origin `https://api.notte.cc`. It names the JustWatch target origin separately as `https://apis.justwatch.com`. | `docs/audits/issue97/notte-cohort-proposal-20261205.json`, read 2026-12-07 19:08 UTC. | Recent local proposal, but not a live account verification. |
| Function alias and observed remote state | The sanitized function-show record names alias `stage-a-notte-function`, latest version `v20261124_150434`, status `active`, and `published: false`. Its observation/update time is 2026-11-24 15:04 UTC. | `docs/audits/issue97/jw-canary-2026-11-24-evidence/sanitized/function_show.json`, read 2026-12-07 19:08 UTC. | 13 days old and conflicts with the proposal’s later pinned version. Current remote identity, publication state, and version are **UNVERIFIED**. |
| Function inputs | The sanitized function-show record lists `title`, `markets`, `reference_market`, `object_type`, and `release_year`; these are input names, not credentials. | Same sanitized function-show record, observed 2026-11-24. | Historical; no live schema query performed. |
| API origin configuration | The proposal records `https://api.notte.cc` for the Notte transport. No current host environment/configuration setting was found to verify that this is the account’s active origin. | Proposal file plus environment/configuration inventory, observed 2026-12-07 19:08 UTC. | Pinned value is known; active account configuration is **UNKNOWN**. |
| Subscription/free tier | No account-authenticated tier information was present in the inspected local configuration. | Local configuration inventory, observed 2026-12-07 19:08 UTC. | **UNKNOWN**. |
| Quota and usage | No current account quota or usage observation was found. The proposal’s run limits and the historical canary invocation counters are project-level execution counters, not account quota measurements. | Proposal and historical canary manifest, observed 2026-12-07 19:08 UTC; canary run dated 2026-11-24. | Numeric account quota and current usage **UNKNOWN**. |
| Billing and execution history | Local evidence includes the 2026-11-24 canary package and its sanitized function-show history. No account billing ledger, credits balance, or current function-execution history was available locally. Historical invocation counts do not establish billing units or current account usage. | `docs/audits/issue97/jw-canary-2026-11-24-evidence/manifest.json` and `sanitized/function_show.json`, observed 2026-12-07 19:08 UTC. | Historical operational evidence only; current billing and execution history **UNKNOWN**. |

## Worker/model routing record

N1 was requested as HY4 Flash / Medium. The Pi attempt used `omniroute/nousfree/tencent/hy4-flash:free` / Medium and failed twice with a 404 stating that its free period had ended; no paid route was used. The OpenCode fallback `opencode/deepseek-v4.1-flash-free` started but was stopped at the owner's request to complete this inspection directly. OpenCode effort controls were unsupported, so that attempt had model-default reasoning. The final inspection was performed directly by Quota Scout in the current Codex chat; Orca did not expose a canonical model ID or reasoning level for that chat.

## Result and blockers

Local package readiness is confirmed, but the account is not ready for a live operation based on available local evidence. Authentication, subscription tier, current quota/usage, billing history, active API-origin configuration, and the current remote function version remain unknown or unverified. Resolve these through existing authorized account information before any future live collection. This report does not authorize execution.
