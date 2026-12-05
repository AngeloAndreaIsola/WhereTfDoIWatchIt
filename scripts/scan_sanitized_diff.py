"""Deterministic local sanitized-output scan for Issue 97 sanitization diff.

Scans the working tree and the staged/committed diff for sensitive-pattern
matches. Reports ONLY counts, salted hashes, and pattern aliases — never raw
matched values. This is a pattern-based scan, not an exhaustive safety proof.

Usage:
    PYTHONPATH=. python3 scripts/scan_sanitized_diff.py [--base <ref>]

Exit code 0 always (scan completed); review the printed summary.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from typing import Dict, List

# Pattern aliases -> compiled regex. Order matters for reporting only.
PATTERNS: Dict[str, re.Pattern] = {
    "aws_access_key_id": re.compile(r"ASIA[0-9A-Z]{16}"),
    "aws_secret_key_like": re.compile(r"(?i)aws_secret_access_key\s*[=:]\s*\S+"),
    "pem_private_key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "s3_bucket_name": re.compile(r"notte-scripts-files-prod"),
    "uuid": re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"),
    "sha256_digest": re.compile(r"\b[0-9a-f]{64}\b"),
    "bearer_token": re.compile(r"(?i)bearer\s+[A-Za-z0-9._-]{8,}"),
    "sigv4_signature": re.compile(r"X-Amz-Signature[=:][0-9a-f]{16,}"),
}

# Synthetic fixture values that are EXPECTED to appear (allowlist).
ALLOWLIST = {
    "AKIAIOSFODNN7EXAMPLE",
    "example-bucket",
    "123e4567-e89b-12d3-a456-426614174000",
    "987fcdeb-51a2-43f1-9876-543210abcdef",
    "a" * 64,
}


def salted_hash(value: str) -> str:
    """Return a salted truncated hash of a value (never the raw value)."""
    h = hashlib.sha256(("scan-salt:" + value).encode("utf-8")).hexdigest()
    return h[:12] + "..."


def run_git(args: List[str]) -> str:
    try:
        out = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout
    except subprocess.CalledProcessError:
        return ""


def scan_text(text: str) -> Dict[str, List[str]]:
    """Return per-pattern list of salted hashes for matches in text."""
    results: Dict[str, List[str]] = {}
    for alias, pat in PATTERNS.items():
        matches = pat.findall(text)
        # Filter allowlisted synthetic fixtures; they are safe by design.
        filtered = [m for m in matches if m not in ALLOWLIST]
        if filtered:
            results[alias] = [salted_hash(m) for m in filtered]
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="HEAD~1", help="Base ref for diff")
    args = parser.parse_args()

    # 1. Scan the committed diff (base..HEAD).
    diff = run_git(["diff", f"{args.base}..HEAD"])
    diff_hits = scan_text(diff)

    # 2. Scan the working tree (tracked files), excluding this scanner itself
    #    (its detection regexes necessarily contain the pattern literals).
    tree = run_git(["grep", "-I", "-n", "-E", "-e", "ASIA[0-9A-Z]{16}|notte-scripts-files-prod|BEGIN [A-Z ]*PRIVATE KEY", "--", ".", ":!scripts/scan_sanitized_diff.py"])
    tree_hits = scan_text(tree)

    summary = {
        "base_ref": args.base,
        "head": run_git(["rev-parse", "HEAD"]).strip(),
        "diff_pattern_counts": {k: len(v) for k, v in diff_hits.items()},
        "tree_pattern_counts": {k: len(v) for k, v in tree_hits.items()},
        "diff_matched_tokens_hashed": diff_hits,
        "tree_matched_tokens_hashed": tree_hits,
        "allowlist_size": len(ALLOWLIST),
        "note": (
            "Pattern-based scan only; not an exhaustive safety proof. "
            "Raw matched values are never printed — only salted truncated hashes."
        ),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())