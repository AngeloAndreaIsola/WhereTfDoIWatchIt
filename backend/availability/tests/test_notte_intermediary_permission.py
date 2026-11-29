"""Fail-closed guard tests for the observed Notte function-run receipt."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from availability.services.issue97_stage_d_policy import MANIFEST_SHA256
from availability.services.source_permissions import (
    INTERMEDIARIES,
    PERMISSION_KEY,
    PROBE_FUNCTION_ID,
    PROBE_FUNCTION_VERSION,
    reviewed_permission,
    title_source_is_authorized,
)

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
RUN_ID = "bac363c6-aca3-4877-9c68-ec4b39c9d6bf"
CREDIT_ID = "13c0c011-6de7-45a3-8e33-fac335521646"


def receipt(**overrides):
    value = {
        "status": "authorized",
        "attestation": "observed",
        "intermediary": "notte",
        "endpoint": "https://apis.justwatch.com/graphql",
        "transport_endpoint": "https://api.notte.cc/scrape",
        "probe_run_id": RUN_ID,
        "probe_function_id": PROBE_FUNCTION_ID,
        "probe_function_version": PROBE_FUNCTION_VERSION,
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
    def test_intermediary_route_is_exact(self):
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

    def test_malformed_probe_run_id_fails(self):
        self.assertIsNone(
            reviewed_permission(
                source(receipt(probe_run_id="not-a-uuid")),
                "NL", ("search",), now=NOW, intermediary="notte",
            )
        )

    def test_probe_run_id_equal_to_credit_request_id_fails(self):
        self.assertIsNone(
            reviewed_permission(
                source(receipt(probe_run_id=CREDIT_ID)),
                "NL", ("search",), now=NOW, intermediary="notte",
                credit_request_id=CREDIT_ID,
            )
        )
        self.assertIsNotNone(
            reviewed_permission(
                source(receipt(probe_run_id=CREDIT_ID)),
                "NL", ("search",), now=NOW, intermediary="notte",
                credit_request_id="a-different-credit-request",
            )
        )

    def test_wrong_function_or_version_fails(self):
        for field, value in (
            ("probe_function_id", "00000000-0000-0000-0000-000000000000"),
            ("probe_function_version", "v-old"),
            ("probe_function_version", ""),
        ):
            with self.subTest(field=field, value=value):
                self.assertIsNone(
                    reviewed_permission(
                        source(receipt(**{field: value})),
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

    def test_naive_and_expired_windows_fail(self):
        for value in (
            receipt(valid_from="2026-11-28T11:59:00"),
            receipt(valid_until=(NOW - timedelta(seconds=1)).isoformat()),
        ):
            with self.subTest(valid_until=value["valid_until"]):
                self.assertIsNone(
                    reviewed_permission(
                        source(value), "NL", ("search",), now=NOW, intermediary="notte"
                    )
                )

    def test_series_requires_seasons_scope(self):
        self.assertFalse(
            title_source_is_authorized(
                "notte", "NL", "series", source=source(receipt(operations=["search"]))
            )
        )
        self.assertTrue(
            title_source_is_authorized(
                "notte", "NL", "series",
                source=source(receipt(operations=["search", "seasons"])),
            )
        )

    def test_get_search_titles_maps_to_search(self):
        self.assertTrue(
            title_source_is_authorized(
                "notte", "NL", "GetSearchTitles", source=source(receipt())
            )
        )

    def test_canonical_call_shape(self):
        # Canonical: JustWatch is the provenance slug, Notte is the broker.
        # The guard resolves the receipt from Source(slug="notte").
        with patch("availability.services.source_permissions.Source.objects.filter") as filtered:
            filtered.return_value.first.return_value = source(receipt(), slug="notte")
            self.assertTrue(
                title_source_is_authorized(
                    "justwatch", "NL", "movie",
                    source=source({}, slug="justwatch"), intermediary="notte",
                )
            )
        # Same source without the broker fails closed: no direct receipt exists.
        self.assertFalse(
            title_source_is_authorized(
                "justwatch", "NL", "movie", source=source(receipt(), slug="justwatch")
            )
        )
        # The transport slug is also accepted because it resolves the same
        # receipt from Source(slug="notte").
        self.assertTrue(
            title_source_is_authorized(
                "notte", "NL", "movie", source=source(receipt(), slug="notte")
            )
        )

    def test_direct_justwatch_path_is_unchanged(self):
        direct = receipt()
        for field in (
            "intermediary", "attestation", "transport_endpoint",
            "probe_run_id", "probe_function_id", "probe_function_version",
            "probe_tmdb_id", "manifest_digest",
        ):
            direct.pop(field)
        direct["endpoint"] = "https://apis.justwatch.com/graphql"
        self.assertTrue(
            reviewed_permission(
                source(direct, slug="justwatch"), "NL", ("search",), now=NOW
            )
        )
