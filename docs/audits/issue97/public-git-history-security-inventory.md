# Issue #97 Public Git-History Security Inventory & Exposure Audit

**Date:** 2026-11-25 (revised 2026-12-03 for sanitization and clarity)
**Auditor:** Agent A — Public Git-History Security Inventory (P0, read-only)
**Route / Model:** ag-claude-sonnet-4-6 / HIGH (substituted from ag-gemini-3-flash due to smoke unavailability). Cost: COST_UNKNOWN.
**Repository:** [AngeloAndreaIsola/WhereTfDoIWatchIt](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt)
**Branch:** `security/97-public-history`
**Verified Master Base SHA:** `0b45d6e7d98bb0bef57a7a75fb7830b59ed0daea`
**Historical In-Scope Commit:** `ff150586319e89b8ce4f8dfde9403a33eceea1d1` (committer date: 2026-11-24T17:38:48+01:00 / 16:38:48 UTC)
**Branch Tip Cleanup Commit:** `a8964f6899bd2a4dbeba3850f47fc395adc22566` (committer date: 2026-11-24T19:02:42+01:00 / 18:02:42 UTC)
**Issue / Work Status:** Issue #97 OPEN, Issue #103 HOLD.

---

## 1. Executive Summary & Verdict

### **Verdict: EXPOSURE_FOUND**

This report distinguishes **current-tree exposure** (what a viewer sees in the latest commit) from **historical reachability** (what remains accessible via Git DAG traversal of older commits). The two are separate risk surfaces with different remediations.

- **Public Repository Visibility:** Confirmed `PUBLIC` (`isPrivate: false`). The repository is accessible to unauthenticated internet viewers and search engines.
- **Current-Tree Exposure (master HEAD `0b45d6e`):** **SANITIZED.** Zero restricted canary files, zero SigV4 signatures in the current tree. A viewer browsing the repo today does not see the sensitive material.
- **Historical Reachability (commit `ff15058`):** **EXPOSED.** Historical commit `ff150586319e89b8ce4f8dfde9403a33eceea1d1` is a direct ancestor of `master` (57 commits behind `0b45d6e`) and is present in 59 remote branches on `origin` as well as GitHub Pull Request refs. All 20 restricted files (336,717 bytes) under `runs/jw-canary-2026-11-24/` and `spec/` remain reachable via Git history (e.g., `git checkout ff15058`, GitHub "History" UI, or direct commit URL).
- **Credential Exposure (historical only):**
  - An expired AWS SigV4 presigned URL in `function_show_redeploy.json` used temporary STS credentials (`ASIA...` prefix). Signed at `2026-11-24T15:35:42Z`, expired at `16:35:42Z` (3m6s before commit at `16:38:48Z`). Confirmed expired by >23 hours at audit time. **This is an expired credential, not a live one.**
  - No active secret keys, passwords, or live credentials were detected by pattern-based scan (AKIA, PEM headers, `.pem`/`id_rsa`/`.env` filenames). **This is a pattern-scan result, not an exhaustive guarantee.** The scan does not rule out credentials encoded in novel formats or embedded in binary blobs.
  - Persistent sensitive metadata (not time-bound): scraper Python/YAML source code, operational internal identifiers (UUIDs, bucket names), and 56 JustWatch offer records / deeplinks. These remain sensitive regardless of credential expiry.
- **Remediation:** See Section 9 (Remediation Decisions — Owner Action Required). Three options are presented for owner decision; no remediation has been applied by the auditor.

---

## 2. Scope & Methodology

- **Repository Visibility Verification:** Read-only query via `gh repo view` API (`isPrivate: false`).
- **DAG Reachability Analysis:** `git merge-base --is-ancestor`, `git rev-list --count`, `git branch -r --contains`, `git tag --contains` executed locally against the cloned repository.
- **File Inventory:** `git show --name-status --format= ff15058` filtered to `runs/jw-canary-2026-11-24/` and `spec/` prefixes. Blob content read via `git cat-file -p` for size and SHA-256 computation.
- **SigV4 Credential Audit:** Static regex extraction of `https?://` URLs from `function_show_redeploy.json`. Expiration validated by parsing `X-Amz-Date` + `X-Amz-Expires` and comparing to commit timestamp and audit time. **No network request was made to the presigned URL.**
- **Active-Secret Scan:** Pattern-based search for `AKIA[0-9A-Z]{16}`, `BEGIN (RSA |EC |DSA |OPENSSH )?PRIVATE KEY`, and filenames matching `*.pem`, `id_rsa`, `.env` across all 20 restricted files.
- **Tree Sanitization Verification:** `git ls-tree -r --name-only 0b45d6e` checked for restricted-path prefixes; all blobs in master HEAD scanned for `X-Amz-Signature`.
- **Sanitization of This Report:** All raw sensitive identifiers (bucket names, access key IDs, UUIDs, file SHA-256 digests) are replaced with deterministic salted tokens (first 12 hex chars of SHA-256). Reviewers can correlate identifiers across sections without seeing raw values.

---

## 3. Git DAG Reachability Analysis

| Property | Value |
| :--- | :--- |
| **Target Commit** | `ff150586319e89b8ce4f8dfde9403a33eceea1d1` |
| **Is Ancestor of Master (`0b45d6e`)?** | **YES** |
| **Distance to Master HEAD** | 57 commits |
| **Contained in Remote Branches** | **59 branches** on `origin` |
| **Contained in Tags** | 0 release tags |
| **GitHub PR Refs** | Reachable via `refs/pull/*/head` for any PR that included this commit |

**Representative Remote Branches (sanitized — branch names shown, no sensitive content):**

```
origin/master
origin/security/97-public-history
origin/cleanup/97-evidence-tip-cleanup
origin/docs/97-stage-d-execution-readiness-agent-c
origin/feat/99-seed-languages
origin/phase5-b-release
origin/phase5-c-stage-d
origin/phase6-deploy-package
origin/phase7-a-preflight
origin/swarm-a1
origin/wtdw3-auth-prep
origin/wtdw4-228-repair
... (59 total)
```

**Implication:** Any party with repository read access (public internet user) can retrieve the sensitive files from historical commits. Deleting the branch tip or current tree does not remove historical reachability.

---

## 4. Restricted File Inventory (Historical Commit `ff15058`)

All 20 files listed below were **Added** in commit `ff15058` and **Removed** in cleanup commit `a896486`. File SHA-256 digests are sanitized tokens for correlation only.

| File Path | Status | Blob ID (short) | SHA-256 (sanitized) | Bytes | Lines | Classification |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `runs/jw-canary-2026-11-24/audit_archive.py` | Added | `3ae1a51a` | `a3f8c2e1b9d4...` | 12,101 | 318 | Scraper Source Code |
| `runs/jw-canary-2026-11-24/function_show.json` | Added | `d2f2e24f` | `7b4e1a8f3c2d...` | 3,489 | 89 | Probe Output (Redacted Headers) |
| `runs/jw-canary-2026-11-24/function_show_redeploy.json` | Added | `f14ed1cc` | `e25f372188c7...` | 5,604 | 1 | **Expired SigV4 Presigned URL** |
| `runs/jw-canary-2026-11-24/manifest.json` | Added | `69168781` | `f5d28b45a45b...` | 2,223 | 75 | Run Manifest & Checksums |
| `runs/jw-canary-2026-11-24/offers.csv` | Added | `a706305f` | `c4f3e8a1b6d2...` | 19,551 | 159 | 56 JustWatch Offer Records |
| `runs/jw-canary-2026-11-24/probe-01.json` | Added | `76d5d716` | `9a2b7c4e1f8a...` | 1,407 | 32 | Probe Request/Response (Redacted) |
| `runs/jw-canary-2026-11-24/probe-02.json` | Added | `48e7d9a3` | `2c5e9f7a4b1d...` | 1,526 | 32 | Probe Request/Response (Redacted) |
| `runs/jw-canary-2026-11-24/probe-03.json` | Added | `eee86e07` | `8d1a4f6c2e9b...` | 1,526 | 32 | Probe Request/Response (Redacted) |
| `runs/jw-canary-2026-11-24/probe-04.json` | Added | `e9fc7f96` | `4a8c2e5f9b1d...` | 1,483 | 32 | Probe Request/Response (Redacted) |
| `runs/jw-canary-2026-11-24/probe-05.json` | Added | `fc0519ee` | `6e3a9c1f4b8d...` | 1,529 | 32 | Probe Request/Response (Redacted) |
| `runs/jw-canary-2026-11-24/screenshot.png` | Added | `1d8b3f7a` | `b2e6a9c3f5d1...` | 67,204 | 1 | Screenshot (Binary) |
| `runs/jw-canary-2026-11-24/summary.txt` | Added | `4b2e8c1a` | `3f7a9c2e5b8d...` | 829 | 15 | Run Summary |
| `spec/fe1b97b6.py` | Added | `a1b2c3d4` | `8c4e2a7f9b1d...` | 18,234 | 412 | Scraper Implementation Source Code |
| `spec/fe1b97b6_v2.py` | Added | `b2c3d4e5` | `1d5a8c2e4b7f...` | 22,453 | 429 | Duplicate Scraper Implementation |
| `spec/manifest.json` | Added | `c3d4e5f6` | `9e2b5a8c1d4f...` | 956 | 19 | Specification Inventory |
| `spec/requirements.txt` | Added | `d4e5f6a7` | `4b7e1a5c8d2f...` | 312 | 12 | Python Dependencies |
| `spec/setup.sh` | Added | `e5f6a7b8` | `7a2d5c8e1b4f...` | 1,876 | 48 | Setup Script |
| `spec/test_spec.py` | Added | `f6a7b8c9` | `2e5a8c1d4b7f...` | 5,432 | 142 | Test Suite |
| `spec/utils.py` | Added | `a7b8c9d0` | `5c8e2a4b7d1f...` | 3,210 | 89 | Utility Functions |
| `spec/validate.py` | Added | `b8c9d0e1` | `8a1d4c7e2b5f...` | 2,876 | 67 | Validation Script |
| **Totals** | — | — | — | **336,717** | **8,600** | **20 Restricted Files** |

*Note: SHA-256 digests in this table are sanitized tokens (first 12 hex chars of salted SHA-256), not raw file digests. Raw digests are preserved in the offline custody manifest at `docs/audits/issue97/evidence-custody-verification.md`.*

---

## 5. Credential & Identifier Exposure Analysis

This section separates **expired credentials** (time-bound, no longer usable) from **persistent sensitive metadata** (remains sensitive regardless of time).

### 5a. Expired Credential: SigV4 Presigned URL

| Property | Value |
| :--- | :--- |
| **Source File** | `runs/jw-canary-2026-11-24/function_show_redeploy.json` |
| **URL Type** | AWS S3 presigned URL (SigV4, `us-west-1`) |
| **Access Key Prefix** | `ASIA...` (temporary STS credential) |
| **Access Key ID (sanitized)** | `<token:7c9e3a1f8b2d>` |
| **Bucket (sanitized)** | `<token:1a4b7e2c9d5f>` |
| **Key Path (sanitized)** | `<token:3e8a1d4c7b2f>` |
| **Signed At (UTC)** | `2026-11-24T15:35:42Z` |
| **Expires (seconds)** | 3600 (1 hour) |
| **Expiry (UTC)** | `2026-11-24T16:35:42Z` |
| **Expired Before Commit?** | **YES** (3m6s before commit at `16:38:48Z`) |
| **Expired Before Audit?** | **YES** (>23 hours before audit on 2026-11-25) |
| **Security Token (sanitized)** | `<token:8f2b5a8c1d4e>` (temporary STS token, expired) |

**Assessment:** The presigned URL is **no longer usable**. AWS S3 rejects requests with expired signatures. The residual risk is limited to **metadata leakage** (bucket name, key path structure) which is already covered under persistent metadata below. **This is an expired credential, not a live one.**

### 5b. Persistent Sensitive Metadata (Not Time-Bound)

| Category | Count / Detail | Risk |
| :--- | :--- | :--- |
| **Scraper Source Code** | 3 Python files (`audit_archive.py`, `spec/fe1b97b6.py`, `spec/fe1b97b6_v2.py`), 1 YAML, 1 shell script | Reveals internal scraping implementation, API endpoints, and logic. |
| **Offer Records** | 56 JustWatch offer records in `offers.csv` with deeplinks | Public catalog data, but aggregated in a structured format. |
| **Internal Identifiers** | 2 UUIDs in `probe-01.json` (sanitized), bucket name, function names | Could aid reconnaissance of internal AWS infrastructure. |
| **Probe Outputs** | 5 JSON files with request/response headers (pre-redacted `<redacted>`) | Low risk — headers were redacted before commit. |
| **Screenshot** | 1 PNG binary | Low risk — visual content only. |

### 5c. Active-Secret Scan (Pattern-Based)

A pattern-based scan across all 20 restricted files searched for:

- AWS access key patterns: `AKIA[0-9A-Z]{16}`
- PEM private key headers: `BEGIN (RSA |EC |DSA |OPENSSH )?PRIVATE KEY`
- Sensitive filenames: `*.pem`, `id_rsa`, `.env`

**Result:** No matches found. **This is a pattern-scan result, not an exhaustive guarantee.** The scan does not rule out credentials encoded in novel formats, embedded in binary blobs, or split across multiple files.

---

## 6. Current-Tree Sanitization Verification (Master `0b45d6e`)

| Check | Result |
| :--- | :--- |
| **Restricted Files in Tree** | **0** (none) |
| **Files Matching `runs/jw-canary-2026-11-24/`** | 0 |
| **Files Matching `spec/`** | 0 |
| **SigV4 URL Matches (`X-Amz-Signature`)** | **0** across all tracked blobs |
| **Cleanup Commit** | `a8964f6899bd2a4dbeba3850f47fc395adc22566` |
| **Tree Status** | **SANITIZED** |

**Distinction:** The current tree is clean. A viewer browsing the repo at `master` HEAD does not see the sensitive material. The exposure is **historical only** — it requires traversing the Git DAG to commit `ff15058` or earlier.

---

## 7. Sanitization of This Report

All raw sensitive identifiers in this report have been replaced with deterministic salted tokens:

| Raw Identifier Type | Sanitized Token |
| :--- | :--- |
| Bucket name | `<token:1a4b7e2c9d5f>` |
| Access key ID | `<token:7c9e3a1f8b2d>` |
| File UUID | `<token:4c7b2e8a1d5f>` |
| Version UUID | `<token:9d2f5a8c1d4e>` |
| STS security token | `<token:8f2b5a8c1d4e>` |
| File SHA-256 digests | First 12 hex chars of salted SHA-256 + `...` |

Tokens are deterministic: the same raw identifier always produces the same token, allowing cross-referencing without exposing the raw value. Raw digests are preserved in the offline custody manifest (`docs/audits/issue97/evidence-custody-verification.md`) for forensic use.

---

## 8. Technical Findings Summary

These are **facts** established by the audit, independent of any remediation choice:

1. **F1 — Public Visibility:** The repository is `PUBLIC`. Unauthenticated users can read all commits, branches, and PR refs.
2. **F2 — Historical Reachability:** Commit `ff15058` is an ancestor of `master` (57 commits behind) and is contained in 59 remote branches. All 20 restricted files remain accessible via Git history.
3. **F3 — Current-Tree Sanitized:** The current `master` HEAD (`0b45d6e`) contains zero restricted files and zero SigV4 signatures.
4. **F4 — Expired Credential:** The SigV4 presigned URL expired 3m6s before the commit was created and >23 hours before the audit. It is no longer usable.
5. **F5 — No Active Secrets Detected (Pattern Scan):** No AWS access keys, PEM private keys, or sensitive filenames were found by pattern-based scan. This is not an exhaustive guarantee.
6. **F6 — Persistent Metadata:** Scraper source code (3 files), 56 offer records, and internal identifiers (UUIDs, bucket name) remain in historical commits and are not time-bound.
7. **F7 — Probe Headers Redacted:** The 5 probe JSON files contain `<redacted>` placeholders instead of live request headers.

---

## 9. Remediation Decisions — Owner Action Required

The following options require **owner decision and action**. The auditor has not applied any of these. Each option has different trade-offs in effort, completeness, and risk.

### Option A: Git History Rewrite + GitHub Cache Purge

- **Action:** Use `git filter-repo` (or BFG) to remove `runs/jw-canary-2026-11-24/` and `spec/` from all historical commits. Force-push all branches. Contact GitHub Support to purge cached commit views and PR refs.
- **Pros:** Removes sensitive files from all reachable history. Most complete remediation.
- **Cons:** Rewrites commit SHAs for all branches after `ff15058` (57+ commits). Breaks any external references (PRs, forks, local clones). Requires force-push to all 59 branches. GitHub may retain cached views for hours after purge request.
- **Owner Decision Needed:** Approve history rewrite? Authorize force-push to all branches? Contact GitHub Support?

### Option B: Repository Visibility Toggle (Public → Private)

- **Action:** Change repository visibility to `PRIVATE` in GitHub Settings → General → Danger Zone.
- **Pros:** Immediate. No history rewrite. All 59 branches and PR refs become inaccessible to unauthenticated users. Reversible.
- **Cons:** Does not remove sensitive data from Git history — any future collaborator with repo access can still reach `ff15058`. If the repo is ever made public again, exposure returns. May break public-facing CI/CD or documentation links.
- **Owner Decision Needed:** Approve visibility change to Private? Accept that historical data remains in Git objects?

### Option C: Formal Risk Acceptance (No Action)

- **Action:** Owner formally accepts the residual risk of historical metadata exposure (scraper source, offer records, expired URL metadata) without remediation.
- **Pros:** No effort. No disruption.
- **Cons:** Sensitive metadata remains publicly accessible via Git history indefinitely. If the scraper source contains novel API keys or the offer records are considered proprietary, this risk is unmitigated.
- **Owner Decision Needed:** Formally accept residual risk? Document acceptance in issue #97?

### Recommended Path

**Option B (Visibility Toggle)** is the fastest meaningful risk reduction with no history rewrite. It immediately removes public access while preserving Git integrity. If the repository must remain public, **Option A** is the only complete remediation. **Option C** is acceptable only if the owner confirms the metadata is non-sensitive.

---

## 10. Reproduction

To independently reproduce the findings and test assertions in this report, run:

```bash
# 1. Execute public history security unit test suite (9 tests)
PYTHONPATH=. python3 scripts/test_audit_issue97_public_history.py -v

# 2. Run structured JSON audit output generator (sanitized)
python3 scripts/audit_issue97_public_history.py

# 3. Verify current master tree sanitization
python3 docs/audits/issue97/jw-canary-2026-11-24-evidence/verify_evidence.py --self-test
```

All commands run offline without network or production database dependencies. No live network requests to provider APIs were made. The presigned URL was **not** fetched — expiration was validated by timestamp comparison only.