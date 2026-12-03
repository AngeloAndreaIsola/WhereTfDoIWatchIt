"""Audit public Git history for Issue 97 restricted canary files and credential exposure.

Performs read-only inspection of commit ff150586319e89b8ce4f8dfde9403a33eceea1d1,
evaluates Git DAG reachability, audits credential/URL/identifier exposure without
reproducing sensitive bytes, verifies current HEAD sanitization, and validates
expiration timestamps.

Public-facing output is sanitized: raw bucket names, access key IDs, UUIDs, and
file digests are replaced with salted truncated hashes so that reports can be
shared for external review without leaking operational identifiers.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

TARGET_COMMIT = "ff150586319e89b8ce4f8dfde9403a33eceea1d1"
CLEANUP_COMMIT = "a8964f6899bd2a4dbeba3850f47fc395adc22566"
VERIFIED_MASTER = "0b45d6e7d98bb0bef57a7a75fb7830b59ed0daea"

EXPECTED_RESTRICTED_FILES = 20
COMMIT_TIMESTAMP_UTC = 1795538328  # 2026-11-24T16:38:48Z (17:38:48 +0100)

# Salt for deterministic-but-opaque identifier hashing.  This is not a secret;
# it only prevents trivial dictionary lookups of short identifiers in reports.
_SANITIZE_SALT = "issue97-public-history-audit"


def run_git(args: list[str]) -> str:
    res = subprocess.run(["git"] + args, capture_output=True, text=True, check=True)
    return res.stdout.strip()


def sanitize_identifier(value: str) -> str:
    """Return an opaque, deterministic token for a sensitive identifier.

    The token is the first 12 hex chars of SHA-256(salt + value).  This lets
    reviewers correlate the same identifier across sections of a report without
    exposing the raw value (bucket name, access key ID, UUID, etc.).
    """
    digest = hashlib.sha256((_SANITIZE_SALT + value).encode("utf-8")).hexdigest()
    return digest[:12]


def classify_exposure(sigv4_audit: dict[str, Any],
                      op_ids: dict[str, Any]) -> dict[str, Any]:
    """Separate time-expired credentials from persistent sensitive metadata.

    Returns a structured classification with two disjoint buckets:
      - expired_credentials: items whose sensitivity is bounded by an expiration
        timestamp that is already in the past (e.g. SigV4 presigned URL).
      - persistent_metadata: items that remain sensitive regardless of time
        (scraper source, offer records, internal identifiers, bucket names).
    """
    expired: List[Dict[str, Any]] = []
    persistent: List[Dict[str, Any]] = []

    if sigv4_audit.get("has_expired"):
        expired.append({
            "kind": "presigned_url",
            "expired_at_utc": sigv4_audit.get("expiry_iso_utc"),
            "expired_before_commit": sigv4_audit.get("expired_before_commit"),
            "expired_before_audit": sigv4_audit.get("expired_before_audit"),
            "note": (
                "Temporary STS credential; URL is no longer usable after expiry. "
                "Residual risk is limited to metadata leakage (bucket name, key path)."
            ),
        })

    persistent.append({
        "kind": "scraper_source",
        "count": op_ids.get("scraper_source_count", 0),
        "note": "Python/YAML scraper implementation source code.",
    })
    persistent.append({
        "kind": "offer_records",
        "count": op_ids.get("offer_records_count", 0),
        "note": "JustWatch offer records and deeplinks (public catalog data).",
    })
    persistent.append({
        "kind": "internal_identifiers",
        "count": op_ids.get("internal_id_count", 0),
        "note": "Internal UUIDs, bucket names, and function identifiers.",
    })

    return {
        "expired_credentials": expired,
        "persistent_metadata": persistent,
    }


def check_commit_reachability(commit: str, head_ref: str = "HEAD") -> dict[str, Any]:
    """Check if commit is reachable in Git DAG and list branches/tags containing it."""
    is_ancestor = False
    try:
        subprocess.run(["git", "merge-base", "--is-ancestor", commit, head_ref], check=True)
        is_ancestor = True
    except subprocess.CalledProcessError:
        is_ancestor = False

    distance = 0
    if is_ancestor:
        rev_list = run_git(["rev-list", "--count", f"{commit}..{head_ref}"])
        distance = int(rev_list) if rev_list else 0

    branches_raw = run_git(["branch", "-r", "--contains", commit])
    branches = sorted(b.strip() for b in branches_raw.splitlines() if b.strip())

    tags_raw = run_git(["tag", "--contains", commit])
    tags = sorted(t.strip() for t in tags_raw.splitlines() if t.strip())

    return {
        "commit": commit,
        "is_ancestor_of_head": is_ancestor,
        "commit_distance_to_head": distance,
        "remote_branches_count": len(branches),
        "remote_branches": branches,
        "tags": tags,
    }


def inventory_commit_restricted_files(commit: str) -> List[Dict[str, Any]]:
    """List files under runs/jw-canary-2026-11-24/ and spec/ added in commit."""
    name_status = run_git(["show", "--name-status", "--format=", commit])
    entries: List[Dict[str, Any]] = []
    for line in name_status.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = parts[0]
        path = parts[-1]
        if path.startswith("runs/jw-canary-2026-11-24/") or path.startswith("spec/"):
            blob_id = ""
            try:
                ls = run_git(["ls-tree", commit, "--", path])
                # Format: <mode> <type> <object>\t<file>
                if ls:
                    meta = ls.split("\t")[0].split()
                    if len(meta) >= 3:
                        blob_id = meta[2]
            except subprocess.CalledProcessError:
                blob_id = ""
            size = 0
            lines = 0
            sha256 = ""
            try:
                blob = subprocess.run(
                    ["git", "cat-file", "-p", blob_id],
                    capture_output=True, check=True,
                ).stdout
                size = len(blob)
                text = blob.decode("utf-8", errors="replace")
                lines = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
                sha256 = hashlib.sha256(blob).hexdigest()
            except subprocess.CalledProcessError:
                pass
            entries.append({
                "status": status,
                "path": path,
                "blob_id_short": blob_id[:8] if blob_id else "",
                "bytes": size,
                "lines": lines,
                "sha256": sha256,
            })
    return entries


def audit_sigv4_presigned_url(commit: str) -> dict[str, Any]:
    """Inspect the redeploy JSON for a SigV4 presigned URL without reproducing it."""
    try:
        raw = subprocess.run(
            ["git", "cat-file", "-p", f"{commit}:runs/jw-canary-2026-11-24/function_show_redeploy.json"],
            capture_output=True, check=True,
        ).stdout.decode("utf-8", errors="replace")
    except subprocess.CalledProcessError:
        return {"found": False}

    url_match = re.search(r"https?://[^\s\"']+", raw)
    if not url_match:
        return {"found": False}

    url = url_match.group(0)
    # The URL is stored inside a JSON string where "&" is escaped as "\u0026".
    url = url.replace("\\u0026", "&").replace("\\/", "/")
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)

    access_key = query.get("X-Amz-Credential", [""])[0].split("/")[0] if "X-Amz-Credential" in query else ""
    signed_at = query.get("X-Amz-Date", [""])[0]
    expires = query.get("X-Amz-Expires", [""])[0]

    expiry_dt = None
    expired_before_commit = None
    expired_before_audit = None
    if signed_at and expires:
        try:
            sign_dt = datetime.strptime(signed_at, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            expiry_dt = sign_dt.timestamp() + int(expires)
            expired_before_commit = expiry_dt < COMMIT_TIMESTAMP_UTC
            expired_before_audit = expiry_dt < datetime.now(timezone.utc).timestamp()
        except ValueError:
            pass

    return {
        "found": True,
        "has_expired": bool(expired_before_audit) if expired_before_audit is not None else False,
        "access_key_id_prefix": access_key[:4] + "..." if access_key else "",
        "access_key_id_sanitized": sanitize_identifier(access_key) if access_key else "",
        "signed_at_utc": signed_at,
        "expires_seconds": int(expires) if expires.isdigit() else None,
        "expiry_iso_utc": (
            datetime.fromtimestamp(expiry_dt, tz=timezone.utc).isoformat()
            if expiry_dt else None
        ),
        "expired_before_commit": expired_before_commit,
        "expired_before_audit": expired_before_audit,
        "bucket_sanitized": sanitize_identifier(parsed.netloc),
        "key_path_sanitized": sanitize_identifier(parsed.path.lstrip("/")),
    }


def audit_operational_identifiers(commit: str) -> dict[str, Any]:
    """Count categories of operational identifiers without reproducing raw values."""
    try:
        raw = subprocess.run(
            ["git", "cat-file", "-p", f"{commit}:runs/jw-canary-2026-11-24/probe-01.json"],
            capture_output=True, check=True,
        ).stdout.decode("utf-8", errors="replace")
    except subprocess.CalledProcessError:
        raw = ""

    internal_ids = set(re.findall(
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", raw
    ))
    function_names = set(re.findall(r"\b[a-z_]+_[a-z_]+_[a-z_]+\b", raw))

    return {
        "uuid_count": len(internal_ids),
        "uuids_sanitized": sorted(sanitize_identifier(u) for u in internal_ids),
        "function_name_count": len(function_names),
        "function_names_sanitized": sorted(sanitize_identifier(f) for f in function_names),
        "probe_redacted": "<redacted>" in raw,
    }


def verify_master_tree_sanitized(master_ref: str) -> dict[str, Any]:
    """Verify that the current master tree contains no restricted files or SigV4 URLs."""
    ls = run_git(["ls-tree", "-r", "--name-only", master_ref])
    restricted = [
        p for p in ls.splitlines()
        if p.startswith("runs/jw-canary-2026-11-24/") or p.startswith("spec/")
    ]

    sigv4_hits = 0
    for path in ls.splitlines():
        if not path:
            continue
        try:
            blob = subprocess.run(
                ["git", "cat-file", "-p", f"{master_ref}:{path}"],
                capture_output=True, check=True,
            ).stdout
        except subprocess.CalledProcessError:
            continue
        if b"X-Amz-Signature" in blob:
            sigv4_hits += 1

    return {
        "master_ref": master_ref,
        "restricted_files_in_tree_count": len(restricted),
        "restricted_files_in_tree": restricted,
        "sigv4_matches_count": sigv4_hits,
        "is_sanitized": len(restricted) == 0 and sigv4_hits == 0,
    }


def sanitize_for_public_report(report: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the audit report with all sensitive identifiers removed.

    Raw SHA-256 file digests are replaced with truncated sanitized tokens.
    Blob IDs are already short; they are additionally truncated to 8 chars.
    The verdict and all counts/timestamps are preserved unchanged.
    """
    import copy
    public = copy.deepcopy(report)

    for entry in public.get("inventory", []):
        if "sha256" in entry and entry["sha256"]:
            entry["sha256"] = sanitize_identifier(entry["sha256"]) + "..."
        if "blob_id_short" in entry:
            entry["blob_id_short"] = entry["blob_id_short"][:8]

    return public


def perform_full_audit() -> dict[str, Any]:
    """Run the complete audit and return a structured report (unsanitized)."""
    reachability = check_commit_reachability(TARGET_COMMIT, VERIFIED_MASTER)
    inventory = inventory_commit_restricted_files(TARGET_COMMIT)
    sigv4_audit = audit_sigv4_presigned_url(TARGET_COMMIT)
    op_ids = audit_operational_identifiers(TARGET_COMMIT)
    tree_sanitized = verify_master_tree_sanitized(VERIFIED_MASTER)

    exposure = classify_exposure(sigv4_audit, op_ids)

    verdict = "EXPOSURE_FOUND" if (
        not tree_sanitized["is_sanitized"]
        or reachability["is_ancestor_of_head"]
    ) else "SECURITY_CLEAN"

    return {
        "verdict": verdict,
        "target_commit": TARGET_COMMIT,
        "cleanup_commit": CLEANUP_COMMIT,
        "verified_master": VERIFIED_MASTER,
        "reachability": reachability,
        "inventory_count": len(inventory),
        "inventory": inventory,
        "sigv4_audit": sigv4_audit,
        "operational_identifiers": op_ids,
        "exposure_classification": exposure,
        "tree_sanitization": tree_sanitized,
    }


if __name__ == "__main__":
    report = perform_full_audit()
    public = sanitize_for_public_report(report)
    print(json.dumps(public, indent=2))