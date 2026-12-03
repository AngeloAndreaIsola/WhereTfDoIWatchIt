"""Synthetic fixtures for Issue 97 public history security audit tests.

All identifiers in this module are synthetic and do not correspond to any
real credential, bucket, or resource. They exist solely to exercise the
sanitization and classification logic without embedding historical
sensitive values in the test suite.
"""
from __future__ import annotations

# Synthetic AWS access key ID (does not exist; format-valid only)
SYNTHETIC_ACCESS_KEY_ID = "AKIAIOSFODNN7EXAMPLE"

# Synthetic S3 bucket name (AWS documentation example bucket)
SYNTHETIC_BUCKET_NAME = "example-bucket"

# Synthetic UUIDs (RFC 4122 version 4 format, non-existent)
SYNTHETIC_UUID_1 = "123e4567-e89b-12d3-a456-426614174000"
SYNTHETIC_UUID_2 = "987fcdeb-51a2-43f1-9876-543210abcdef"

# Synthetic file digest (64 hex chars, SHA-256 format)
SYNTHETIC_SHA256 = "a" * 64

# Synthetic blob ID prefix (8 hex chars)
SYNTHETIC_BLOB_ID = "deadbeef"