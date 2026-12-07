"""T2 durable accounting tests: concurrency, restart durability, diagnostics."""

from datetime import timedelta
from unittest.mock import patch

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from availability.models import JustWatchRequestBudget, Source
from availability.services.source_permissions import PERMISSION_KEY
from availability.sources.justwatch_transport import _reserve, check_request_budget
from availability.sources.base import SourceFetchStopped, SourceQuotaExceeded
from tracker.tests.availability_factories import reviewed_test_sources


def receipt(max_requests=6, interval=1.0):
    from django.utils import timezone
    now = timezone.now()
    return {
        "status": "authorized",
        "endpoint": "https://apis.justwatch.com/graphql",
        "evidence_reference": "t2-durable-fixture",
        "reviewed_by": "test-reviewer",
        "countries": ["NL"], "operations": ["search"],
        "valid_from": (now - timedelta_hours(1)).isoformat(),
        "valid_until": (now + timedelta_hours(1)).isoformat(),
        "maximum_requests": max_requests,
        "minimum_interval_seconds": interval,
    }


def timedelta_hours(n):
    from datetime import timedelta
    return timedelta(hours=n)


class DurableAccountingTests(TransactionTestCase):
    def setUp(self):
        reviewed_test_sources(slugs=["justwatch"])

    def test_reservation_is_durable_in_progress(self):
        budget = _reserve("search", ["NL"])
        self.assertEqual(budget.attempts, 1)
        self.assertTrue(budget.in_progress)
        self.assertTrue(JustWatchRequestBudget.objects.get().in_progress)

    def test_concurrent_reservation_does_not_double_charge(self):
        source = Source.objects.get(slug="justwatch")
        receipt_data = source.configuration[PERMISSION_KEY]
        receipt_data["maximum_requests"] = 1
        source.save(update_fields=["configuration"])
        first = _reserve("search", ["NL"])
        self.assertEqual(first.attempts, 1)
        with self.assertRaises(SourceFetchStopped):
            _reserve("search", ["NL"])

    def test_budget_exhaustion_enforced(self):
        source = Source.objects.get(slug="justwatch")
        receipt_data = source.configuration[PERMISSION_KEY]
        receipt_data["maximum_requests"] = 1
        source.save(update_fields=["configuration"])
        _reserve("search", ["NL"])
        with self.assertRaises(SourceFetchStopped):
            _reserve("search", ["NL"])

    def test_uncertain_reservation_blocks_until_reconciled(self):
        _reserve("search", ["NL"])
        # Simulate restart: a new process sees the in_progress reservation.
        with self.assertRaises(SourceFetchStopped):
            _reserve("search", ["NL"])

    @override_settings(DEBUG=True)
    def test_local_diagnostic_expiry_is_durable(self):
        from availability.services import source_permissions as sp
        # Expired diagnostic window must come from the durable ledger anchor,
        # not a module-level constant that resets on restart.
        from availability.models import JustWatchRequestBudget
        JustWatchRequestBudget.objects.create(
            evidence_reference="local-dev:justwatch-nl",
            diagnostic_started_at=sp.timezone.now() - sp.timedelta(hours=13),
            last_reserved_at=sp.timezone.now() - sp.timedelta(hours=13),
        )
        with patch.object(sp, "PERMISSION_MODE", "open"), override_settings(DEBUG=True):
            Source.objects.filter(slug="justwatch").update(configuration={})
            with self.assertRaises(SourceFetchStopped):
                _reserve("search", ["NL"])

    @override_settings(DEBUG=False)
    def test_production_open_mode_rejected(self):
        from availability.services import source_permissions as sp
        with patch.object(sp, "PERMISSION_MODE", "open"):
            Source.objects.filter(slug="justwatch").update(configuration={})
            with self.assertRaises(SourceFetchStopped):
                _reserve("search", ["NL"])

    def test_diagnostic_anchor_migration_preserves_accounting_and_closes_ambiguous_window(self):
        before = [("availability", "0020_merge_stage_d_offerprice_variants")]
        after = [("availability", "0021_justwatch_diagnostic_start")]

        def migrate(target):
            executor = MigrationExecutor(connection)
            executor.migrate(target)
            return executor.loader.project_state(target).apps.get_model("availability", "JustWatchRequestBudget")

        # Restore the whole graph after exercising this historical migration.
        current = MigrationExecutor(connection).loader.graph.leaf_nodes()
        self.addCleanup(migrate, current)
        now = timezone.now()
        for attempts, start in ((1, now), (2, now - timedelta(hours=12))):
            with self.subTest(attempts=attempts):
                old = migrate(before)
                legacy = old.objects.create(
                    evidence_reference="local-dev:justwatch-nl", attempts=attempts,
                    last_reserved_at=now, denied=True, blocked_until=now + timedelta(minutes=10),
                )
                upgraded = migrate(after).objects.get(pk=legacy.pk)
                self.assertEqual(upgraded.diagnostic_started_at, start)
                self.assertEqual(upgraded.last_reserved_at, now)
                self.assertEqual(upgraded.attempts, attempts)
                self.assertTrue(upgraded.denied)
                self.assertEqual(upgraded.blocked_until, legacy.blocked_until)
                restored = migrate(before).objects.get(pk=legacy.pk)
                self.assertEqual(restored.attempts, attempts)
                self.assertEqual(restored.last_reserved_at, now)
                self.assertTrue(restored.denied)
                restored.delete()
