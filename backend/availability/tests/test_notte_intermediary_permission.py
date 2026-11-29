"""Fail-closed guard tests for the declared + evidenced Notte receipt."""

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


def authorization(**overrides):
    value = {
        "declared": True,
        "basis": "observed_notte_function_run",
        "posture": "brokered_egress",
        "scope": {"source": "justwatch", "intermediary": "notte", "countries": ["NL"]},
        "stop_conditions": ["digest_mismatch", "authorization_expired"],
        "kill_switch_holder": "operator",
        "granted_by": "stage-d-provisioning",
        "valid_from": (NOW - timedelta(minutes=1)).isoformat(),
        "valid_until": (NOW + timedelta(days=7)).isoformat(),
    }
    value.update(overrides)
    return value


def evidence(**overrides):
    value = {
        "probe_runs": [
            {
                "run_id": RUN_ID,
                "function_id": PROBE_FUNCTION_ID,
                "function_version": PROBE_FUNCTION_VERSION,
                "probe_tmdb_id": "603",
                "countries": ["NL"],
                "payload": "nl_offers",
            }
        ],
        "request_count_delta": {"before": 17, "after": 18, "delta": 1},
        "function_version": PROBE_FUNCTION_VERSION,
    }
    value.update(overrides)
    return value


def receipt(**overrides):
    value = {
        "status": "authorized",
        "intermediary": "notte",
        "endpoint": "https://apis.justwatch.com/graphql",
        "transport_endpoint": "https://api.notte.cc/scrape",
        "countries": ["NL"],
        "operations": ["search"],
        "maximum_requests": 2,
        "minimum_interval_seconds": 1.0,
        "manifest_digest": MANIFEST_SHA256,
        "evidence_reference": "stage-d:notte:nl:getsearchtitles:" + MANIFEST_SHA256[:16],
        "authorization": authorization(),
        "evidence": evidence(),
    }
    value.update(overrides)
    return value


def source(value=None, *, slug="notte", enabled=True):
    configuration = {} if value is None else {PERMISSION_KEY: value}
    return SimpleNamespace(slug=slug, enabled=enabled, configuration=configuration)


class NotteIntermediaryGuardTests(SimpleTestCase):
    def test_intermediary_route_is_exact(self):
        self.assertEqual(INTERMEDIARIES["notte"]["destination"], "https://apis.justwatch.com/graphql")
        self.assertEqual(INTERMEDIARIES["notte"]["transport_endpoint"], "https://api.notte.cc/scrape")

    def test_valid_declared_and_evidenced_receipt_passes(self):
        value = receipt()
        self.assertIs(
            reviewed_permission(source(value), "NL", ("search",), now=NOW, intermediary="notte"),
            value,
        )

    def test_missing_intermediary_fails_closed(self):
        self.assertIsNone(reviewed_permission(source(receipt()), "NL", ("search",), now=NOW))

    def test_digest_endpoint_and_transport_mismatches_fail(self):
        for value in (
            receipt(manifest_digest="0" * 64),
            receipt(endpoint="https://example.test/graphql"),
            receipt(transport_endpoint="https://example.test/scrape"),
        ):
            with self.subTest():
                self.assertIsNone(
                    reviewed_permission(
                        source(value), "NL", ("search",), now=NOW, intermediary="notte"
                    )
                )

    def test_missing_authorization_or_evidence_block_fails(self):
        for value in (
            receipt(authorization=None),
            receipt(evidence=None),
        ):
            with self.subTest():
                value = dict(value)
                for key in ("authorization", "evidence"):
                    if value[key] is None:
                        value.pop(key)
                self.assertIsNone(
                    reviewed_permission(
                        source(value), "NL", ("search",), now=NOW, intermediary="notte"
                    )
                )

    def test_undeclared_or_incomplete_authorization_fails(self):
        for auth in (
            authorization(declared=False),
            authorization(granted_by=""),
            authorization(scope={}),
            authorization(stop_conditions=[]),
        ):
            with self.subTest():
                self.assertIsNone(
                    reviewed_permission(
                        source(receipt(authorization=auth)),
                        "NL", ("search",), now=NOW, intermediary="notte",
                    )
                )

    def test_naive_and_expired_authorization_windows_fail(self):
        for auth in (
            authorization(valid_from="2026-11-28T11:59:00"),
            authorization(valid_until=(NOW - timedelta(seconds=1)).isoformat()),
        ):
            with self.subTest():
                self.assertIsNone(
                    reviewed_permission(
                        source(receipt(authorization=auth)),
                        "NL", ("search",), now=NOW, intermediary="notte",
                    )
                )

    def test_malformed_probe_run_id_fails(self):
        runs = evidence()["probe_runs"]
        runs[0]["run_id"] = "not-a-uuid"
        self.assertIsNone(
            reviewed_permission(
                source(receipt(evidence=evidence(probe_runs=runs))),
                "NL", ("search",), now=NOW, intermediary="notte",
            )
        )

    def test_run_id_equal_to_credit_request_id_fails(self):
        runs = evidence()["probe_runs"]
        runs[0]["run_id"] = CREDIT_ID
        self.assertIsNone(
            reviewed_permission(
                source(receipt(evidence=evidence(probe_runs=runs))),
                "NL", ("search",), now=NOW, intermediary="notte",
                credit_request_id=CREDIT_ID,
            )
        )

    def test_wrong_function_or_version_fails(self):
        for value in (
            evidence(probe_runs=[{**evidence()["probe_runs"][0], "function_id": "00000000-0000-0000-0000-000000000000"}]),
            evidence(probe_runs=[{**evidence()["probe_runs"][0], "function_version": "v-old"}]),
            evidence(function_version="v-old"),
            evidence(request_count_delta={"before": 1, "after": 2}),
        ):
            with self.subTest():
                self.assertIsNone(
                    reviewed_permission(
                        source(receipt(evidence=value)),
                        "NL", ("search",), now=NOW, intermediary="notte",
                    )
                )

    def test_missing_limits_fail(self):
        for field in ("maximum_requests", "minimum_interval_seconds"):
            value = receipt()
            value.pop(field)
            with self.subTest(field=field):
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

    def test_canonical_call_shape(self):
        with patch("availability.services.source_permissions.Source.objects.filter") as filtered:
            filtered.return_value.first.return_value = source(receipt(), slug="notte")
            self.assertTrue(
                title_source_is_authorized(
                    "justwatch", "NL", "movie",
                    source=source({}, slug="justwatch"), intermediary="notte",
                )
            )
        self.assertFalse(
            title_source_is_authorized(
                "justwatch", "NL", "movie", source=source(receipt(), slug="justwatch")
            )
        )
        self.assertTrue(
            title_source_is_authorized("notte", "NL", "movie", source=source(receipt(), slug="notte"))
        )

    def test_direct_justwatch_path_is_unchanged(self):
        direct = {
            "status": "authorized",
            "endpoint": "https://apis.justwatch.com/graphql",
            "evidence_reference": "direct",
            "reviewed_by": "reviewer",
            "countries": ["NL"],
            "operations": ["search"],
            "valid_from": (NOW - timedelta(minutes=1)).isoformat(),
            "valid_until": (NOW + timedelta(days=7)).isoformat(),
            "maximum_requests": 2,
            "minimum_interval_seconds": 1.0,
        }
        self.assertTrue(
            reviewed_permission(source(direct, slug="justwatch"), "NL", ("search",), now=NOW)
        )
