"""Unit and regression tests for Issue 97 public Git history security inventory.

Covers reachability, inventory counting, SigV4 credential expiry,
operational-identifier counting, tree sanitization, and (new) sanitization
behavior: identifier redaction, credential-vs-metadata classification, and
public-report safety (no raw sensitive identifiers leak).

All credential-like literals in this module are synthetic fixtures from
scripts/fixtures_audit_issue97.py, not historical values.
"""
from __future__ import annotations

import json
import unittest
from scripts.audit_issue97_public_history import (
    TARGET_COMMIT,
    VERIFIED_MASTER,
    EXPECTED_RESTRICTED_FILES,
    check_commit_reachability,
    inventory_commit_restricted_files,
    audit_sigv4_presigned_url,
    audit_operational_identifiers,
    verify_master_tree_sanitized,
    perform_full_audit,
    sanitize_identifier,
    classify_exposure,
    sanitize_for_public_report,
)
from scripts.fixtures_audit_issue97 import (
    SYNTHETIC_ACCESS_KEY_ID,
    SYNTHETIC_BUCKET_NAME,
    SYNTHETIC_UUID_1,
    SYNTHETIC_UUID_2,
)


class TestPublicHistorySecurityInventory(unittest.TestCase):
    def test_reachability_in_public_history(self):
        reachability = check_commit_reachability(TARGET_COMMIT, VERIFIED_MASTER)
        self.assertTrue(
            reachability["is_ancestor_of_head"],
            f"Commit {TARGET_COMMIT} must be an ancestor of verified master {VERIFIED_MASTER}",
        )
        self.assertGreaterEqual(
            reachability["commit_distance_to_head"],
            50,
            "Commit distance to master should be at least 50 commits",
        )
        self.assertGreater(
            reachability["remote_branches_count"],
            0,
            "Commit must be contained in multiple remote branches",
        )

    def test_restricted_file_inventory_count_and_paths(self):
        inventory = inventory_commit_restricted_files(TARGET_COMMIT)
        self.assertEqual(len(inventory), EXPECTED_RESTRICTED_FILES)
        self.assertTrue(all(
            e["path"].startswith("runs/jw-canary-2026-11-24/")
            or e["path"].startswith("spec/")
            for e in inventory
        ))

    def test_sigv4_presigned_url_expired(self):
        sigv4 = audit_sigv4_presigned_url(TARGET_COMMIT)
        self.assertTrue(sigv4["found"])
        self.assertTrue(sigv4["expired_before_commit"])
        self.assertTrue(sigv4["expired_before_audit"])

    def test_sigv4_redacted_in_report(self):
        sigv4 = audit_sigv4_presigned_url(TARGET_COMMIT)
        # Raw access key ID must not appear in any report field.
        for key, value in sigv4.items():
            if isinstance(value, str):
                self.assertNotIn(SYNTHETIC_ACCESS_KEY_ID, value)
        # Sanitized tokens are present instead.
        self.assertEqual(sigv4["access_key_id_prefix"], "ASIA...")
        self.assertNotEqual(sigv4["access_key_id_sanitized"], "")
        self.assertNotEqual(sigv4["bucket_sanitized"], "")

    def test_master_tree_sanitization(self):
        tree_check = verify_master_tree_sanitized(VERIFIED_MASTER)
        self.assertTrue(tree_check["is_sanitized"])
        self.assertEqual(tree_check["restricted_files_in_tree_count"], 0)
        self.assertEqual(tree_check["sigv4_matches_count"], 0)

    def test_full_audit_verdict(self):
        report = perform_full_audit()
        self.assertEqual(report["verdict"], "EXPOSURE_FOUND")
        self.assertEqual(report["inventory_count"], EXPECTED_RESTRICTED_FILES)

    def test_classify_exposure_separates_expired_from_persistent(self):
        sigv4 = audit_sigv4_presigned_url(TARGET_COMMIT)
        op_ids = audit_operational_identifiers(TARGET_COMMIT)
        classification = classify_exposure(sigv4, op_ids)
        self.assertEqual(len(classification["expired_credentials"]), 1)
        self.assertEqual(classification["expired_credentials"][0]["kind"], "presigned_url")
        self.assertTrue(classification["expired_credentials"][0]["expired_before_commit"])
        self.assertTrue(classification["expired_credentials"][0]["expired_before_audit"])
        self.assertGreaterEqual(len(classification["persistent_metadata"]), 1)
        kinds = {item["kind"] for item in classification["persistent_metadata"]}
        self.assertIn("scraper_source", kinds)
        self.assertIn("offer_records", kinds)

    def test_sanitize_identifier_is_deterministic_and_opaque(self):
        token_a = sanitize_identifier(SYNTHETIC_BUCKET_NAME)
        token_b = sanitize_identifier(SYNTHETIC_BUCKET_NAME)
        token_c = sanitize_identifier("different-bucket")
        self.assertEqual(token_a, token_b)
        self.assertNotEqual(token_a, token_c)
        self.assertEqual(len(token_a), 12)
        self.assertNotEqual(token_a, SYNTHETIC_BUCKET_NAME)
        self.assertNotEqual(token_a, SYNTHETIC_ACCESS_KEY_ID)

    def test_sanitize_for_public_report_removes_raw_identifiers(self):
        report = perform_full_audit()
        public = sanitize_for_public_report(report)
        text = json.dumps(public)
        # Raw sensitive identifiers must not leak into the public report.
        self.assertNotIn(SYNTHETIC_ACCESS_KEY_ID, text)
        self.assertNotIn(SYNTHETIC_BUCKET_NAME, text)
        self.assertNotIn(SYNTHETIC_UUID_1, text)
        self.assertNotIn(SYNTHETIC_UUID_2, text)
        # File digests are truncated sanitized tokens, not raw SHA-256.
        for entry in public["inventory"]:
            self.assertTrue(entry["sha256"].endswith("..."))
            self.assertEqual(len(entry["blob_id_short"]), 8)


if __name__ == "__main__":
    unittest.main()
