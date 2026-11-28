"""Fail-closed guard tests for the observed Notte transport receipt."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from django.test import SimpleTestCase

from availability.services.issue97_stage_d_policy import MANIFEST_SHA256
from availability.services.source_permissions import (
    INTERMEDIARIES,
    PERMISSION_KEY,
    reviewed_permission,
    title_source_is_authorized,
)

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)


def receipt(**overrides):
    value = {
        "status": "authorized",
        "attestation": "observed",
        "intermediary": "notte",
        "endpoint": "https://apis.justwatch.com/graphql",
        "transport_endpoint": "https://api.notte.cc/scrape",
        "probe_request_id": "probe-1234",
        "probe_tmdb_id": "603",
        "manifest_digest": MANIFEST_SHA256,
        "evidence_reference": "stage-d:notte:nl:getsearchtitles:" + MANIFEST_SHA256[:16],
        "reviewed_by": "stage-d-provisioning",
        "countries": ["NL"],
        "operations": ["search"],
        "maximum_requests": 2,
        "minimum_interval_seconds": 1.0,
        "valid_from": (NOW - timedelta(minutes=1)).isoformat(),
        "valid_until": (NOW + timedelta(days=7)).isoformat(),
    }
    value.update(overrides)
    return value


def source(value=None, *, slug="notte", enabled=True):
    configuration = {} if value is None else {PERMISSION_KEY: value}
    return SimpleNamespace(slug=slug, enabled=enabled, configuration=configuration)


class NotteIntermediaryGuardTests(SimpleTestCase):
    def test_pinned_digest_is_shared_with_stage_d_policy(self):
        self.assertEqual(
            INTERMEDIARIES["notte"]["destination"],
            "https://apis.justwatch.com/graphql",
        )
        self.assertEqual(
            INTERMEDIARIES["notte"]["transport_endpoint"],
            "https://api.notte.cc/scrape",
        )

    def test_valid_observed_notte_receipt_passes(self):
        value = receipt()
        self.assertIs(
            reviewed_permission(
                source(value), "NL", ("search",), now=NOW, intermediary="notte"
            ),
            value,
        )

    def test_missing_intermediary_fails_closed(self):
        self.assertIsNone(
            reviewed_permission(source(receipt()), "NL", ("search",), now=NOW)
        )

    def test_digest_mismatch_fails(self):
        self.assertIsNone(
            reviewed_permission(
                source(receipt(manifest_digest="0" * 64)),
                "NL", ("search",), now=NOW, intermediary="notte",
            )
        )

    def test_endpoint_mismatch_fails(self):
        self.assertIsNone(
            reviewed_permission(
                source(receipt(endpoint="https://example.test/graphql")),
                "NL", ("search",), now=NOW, intermediary="notte",
            )
        )

    def test_transport_mismatch_fails(self):
        self.assertIsNone(
            reviewed_permission(
                source(receipt(transport_endpoint="https://example.test/scrape")),
                "NL", ("search",), now=NOW, intermediary="notte",
            )
        )

    def test_missing_probe_request_id_fails(self):
        self.assertIsNone(
            reviewed_permission(
                source(receipt(probe_request_id="")),
                "NL", ("search",), now=NOW, intermediary="notte",
            )
        )

    def test_declared_attestation_fails(self):
        self.assertIsNone(
            reviewed_permission(
                source(receipt(attestation="declared")),
                "NL", ("search",), now=NOW, intermediary="notte",
            )
        )

    def test_missing_limits_fail(self):
        for field in ("maximum_requests", "minimum_interval_seconds"):
            with self.subTest(field=field):
                value = receipt()
                value.pop(field)
                self.assertIsNone(
                    reviewed_permission(
                        source(value), "NL", ("search",), now=NOW, intermediary="notte"
                    )
                )

    def test_naive_window_fails(self):
        self.assertIsNone(
            reviewed_permission(
                source(receipt(valid_from="2026-11-28T11:59:00")),
                "NL", ("search",), now=NOW, intermediary="notte",
            )
        )

    def test_expired_window_fails(self):
        value = receipt(valid_until=(NOW - timedelta(seconds=1)).isoformat())
        self.assertIsNone(
            reviewed_permission(
                source(value), "NL", ("search",), now=NOW, intermediary="notte"
            )
        )

    def test_series_requires_seasons_scope(self):
        value = receipt(operations=["search"])
        self.assertFalse(
            title_source_is_authorized(
                "notte", "NL", "series", source=source(value)
            )
        )
        self.assertTrue(
            title_source_is_authorized(
                "notte", "NL", "series", source=source(receipt(operations=["search", "seasons"]))
            )
        )

    def test_get_search_titles_maps_to_search(self):
        self.assertTrue(
            title_source_is_authorized(
                "notte", "NL", "GetSearchTitles", source=source(receipt())
            )
        )

    def test_direct_justwatch_path_is_unchanged(self):
        direct = receipt()
        direct.pop("intermediary")
        direct.pop("attestation")
        direct.pop("transport_endpoint")
        direct.pop("probe_request_id")
        direct.pop("manifest_digest")
        direct["endpoint"] = "https://apis.justwatch.com/graphql"
        self.assertTrue(
            reviewed_permission(
                source(direct, slug="justwatch"), "NL", ("search",), now=NOW
            )
        )
