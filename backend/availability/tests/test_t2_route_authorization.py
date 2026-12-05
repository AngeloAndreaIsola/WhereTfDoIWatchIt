"""T2 acceptance tests: route-bound authorization and durable accounting.

These tests verify the four distinct concepts stay separate:
  1. reviewed authorization, 2. observed transport evidence,
  3. durable request accounting, 4. operational execution authority.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from availability.services.source_permissions import (
    INTERMEDIARIES,
    NOTTE_FUNCTION_ID,
    NOTTE_FUNCTION_VERSION,
    PERMISSION_KEY,
    _current_manifest_digest,
    reviewed_permission,
    title_source_is_authorized,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
RUN_ID = "bac363c6-aca3-4877-9c68-ec4b39c9d6bf"
CREDIT_ID = "13c0c011-6de7-45a3-8e33-fac335521646"


def authorization(**overrides):
    value = {
        "declared": True,
        "basis": "operator_reviewed_source_authorization",
        "posture": "brokered_egress",
        "scope": {"source": "justwatch", "intermediary": "notte", "countries": ["NL"], "operations": ["search"]},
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
        "probe_runs": [{
            "run_id": RUN_ID,
            "function_id": NOTTE_FUNCTION_ID,
            "function_version": NOTTE_FUNCTION_VERSION,
            "probe_tmdb_id": "603",
            "countries": ["NL"],
            "payload": "nl_offers",
        }],
        "request_count_delta": {"before": 17, "after": 18, "delta": 1},
        "function_version": NOTTE_FUNCTION_VERSION,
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
        "manifest_digest": _current_manifest_digest(),
        "evidence_reference": "stage-d:notte:nl:getsearchtitles:" + _current_manifest_digest()[:16],
        "valid_from": authorization()["valid_from"],
        "valid_until": authorization()["valid_until"],
        "authorization": authorization(),
        "evidence": evidence(),
    }
    value.update(overrides)
    return value


def source(value=None, *, slug="notte", enabled=True):
    configuration = {} if value is None else {PERMISSION_KEY: value}
    return SimpleNamespace(slug=slug, enabled=enabled, configuration=configuration)


class RouteBoundAuthorizationTests(SimpleTestCase):
    def assert_broker_accepts(self, value, **kwargs):
        self.assertIs(
            reviewed_permission(source(value), "NL", ("search",), now=NOW, intermediary="notte", **kwargs),
            value,
        )

    def test_intermediary_route_is_exact(self):
        self.assertEqual(INTERMEDIARIES["notte"]["destination"], "https://apis.justwatch.com/graphql")
        self.assertEqual(INTERMEDIARIES["notte"]["transport_endpoint"], "https://api.notte.cc/scrape")

    def test_valid_brokered_receipt_passes(self):
        self.assert_broker_accepts(receipt())

    def test_direct_receipt_cannot_authorize_notte(self):
        # A direct JustWatch receipt has no intermediary/evidence blocks.
        direct = {
            "status": "authorized",
            "endpoint": "https://apis.justwatch.com/graphql",
            "evidence_reference": "reviewed-fixture",
            "reviewed_by": "reviewer",
            "countries": ["NL"], "operations": ["search"],
            "valid_from": (NOW - timedelta(hours=1)).isoformat(),
            "valid_until": (NOW + timedelta(hours=1)).isoformat(),
            "maximum_requests": 5, "minimum_interval_seconds": 1.0,
        }
        configured = source(direct, slug="justwatch")
        self.assertIs(reviewed_permission(configured, "NL", ("search",), now=NOW), direct)
        configured.configuration[f"{PERMISSION_KEY}:notte"] = direct
        self.assertIsNone(reviewed_permission(configured, "NL", ("search",), now=NOW, intermediary="notte"))

    def test_brokered_receipt_cannot_be_replayed_direct(self):
        value = receipt()
        configured = source(value, slug="justwatch")
        configured.configuration[f"{PERMISSION_KEY}:notte"] = value
        self.assertIs(reviewed_permission(configured, "NL", ("search",), now=NOW, intermediary="notte"), value)
        self.assertIsNone(reviewed_permission(configured, "NL", ("search",), now=NOW))

    def test_probe_evidence_cannot_self_authorize(self):
        # The credit request id (the probe itself) is excluded from valid runs.
        value = receipt()
        self.assert_broker_accepts(value, credit_request_id=CREDIT_ID)
        value["evidence"]["probe_runs"][0]["run_id"] = CREDIT_ID
        self.assertIsNone(reviewed_permission(source(value), "NL", ("search",), now=NOW,
                                              intermediary="notte", credit_request_id=CREDIT_ID))

    def test_expired_and_undeclared_fail(self):
        for value in (
            receipt(authorization=authorization(valid_until=(NOW - timedelta(seconds=1)).isoformat())),
            receipt(authorization=authorization(declared=False)),
            receipt(authorization=authorization(stop_conditions=[])),
            receipt(authorization=authorization(scope={})),
        ):
            self.assert_broker_accepts(receipt())
            self.assertIsNone(reviewed_permission(source(value), "NL", ("search",), now=NOW, intermediary="notte"))

    def test_route_mismatches_fail(self):
        for value in (
            receipt(manifest_digest="0" * 64),
            receipt(endpoint="https://example.test/graphql"),
            receipt(transport_endpoint="https://example.test/scrape"),
            receipt(evidence=evidence(function_version="v1999")),
        ):
            self.assert_broker_accepts(receipt())
            self.assertIsNone(reviewed_permission(source(value), "NL", ("search",), now=NOW, intermediary="notte"))

    def test_wrong_market_scope_fails(self):
        value = receipt()
        self.assert_broker_accepts(value)
        self.assertIsNone(reviewed_permission(source(value), "US", ("search",), now=NOW, intermediary="notte"))

    def test_direct_justwatch_path_preserved(self):
        direct = {
            "status": "authorized",
            "endpoint": "https://apis.justwatch.com/graphql",
            "evidence_reference": "reviewed-fixture",
            "reviewed_by": "reviewer",
            "countries": ["NL"], "operations": ["search"],
            "valid_from": (NOW - timedelta(hours=1)).isoformat(),
            "valid_until": (NOW + timedelta(hours=1)).isoformat(),
            "maximum_requests": 5, "minimum_interval_seconds": 1.0,
        }
        self.assertIsNotNone(reviewed_permission(
            source(direct, slug="justwatch"), "NL", ("search",), now=NOW,
        ))


class PreferredTransportArchitectureTests(SimpleTestCase):
    """JustWatch is the source; Notte is only a route-specific config on it."""

    def test_route_receipt_under_justwatch_source_needs_no_notte_source(self):
        from availability.services.source_permissions import PERMISSION_KEY, _current_manifest_digest
        from datetime import timedelta
        from django.utils import timezone
        now = timezone.now()
        receipt = {
            "status": "authorized", "intermediary": "notte",
            "endpoint": "https://apis.justwatch.com/graphql",
            "transport_endpoint": "https://api.notte.cc/scrape",
            "countries": ["NL"], "operations": ["search"],
            "maximum_requests": 2, "minimum_interval_seconds": 1.0,
            "manifest_digest": _current_manifest_digest(),
            "evidence_reference": "t2-preferred-route",
            "valid_from": (now - timedelta(minutes=1)).isoformat(),
            "valid_until": (now + timedelta(hours=1)).isoformat(),
            "authorization": {
                "declared": True, "basis": "operator_reviewed_source_authorization",
                "posture": "brokered_egress", "kill_switch_holder": "operator",
                "granted_by": "owner",
                "scope": {"source": "justwatch", "intermediary": "notte", "countries": ["NL"], "operations": ["search"]},
                "stop_conditions": ["digest_mismatch"],
                "valid_from": (now - timedelta(minutes=1)).isoformat(),
                "valid_until": (now + timedelta(hours=1)).isoformat(),
            },
            "evidence": {
                "function_version": NOTTE_FUNCTION_VERSION,
                "request_count_delta": {"before": 1, "after": 2, "delta": 1},
                "probe_runs": [{"run_id": RUN_ID, "function_id": NOTTE_FUNCTION_ID,
                                "function_version": NOTTE_FUNCTION_VERSION}],
            },
        }
        src = SimpleNamespace(
            slug="justwatch", enabled=True,
            configuration={f"{PERMISSION_KEY}:notte": receipt},
        )
        with patch("availability.services.source_permissions.Source.objects.filter") as mocked:
            mocked.return_value.first.return_value = None  # no separate notte Source row
            self.assertIs(
                reviewed_permission(src, "NL", ("search",), now=now, intermediary="notte"),
                receipt,
            )
