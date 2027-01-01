"""C290-W1: the catalogue source preamble must not leak its lock or orphan a run.

The preamble is everything ``_refresh_one_source`` does between taking the
per-source session advisory lock and entering its protected body: creating the
``RefreshRun`` and linking it to the requesting refreshes. A failure there must
leave no run, no links and no held lock, and must propagate unchanged.

Fixture notes:

- PostgreSQL only, ``TransactionTestCase``, so commits are real and a deferred
  constraint fires at a real ``COMMIT``.
- Lock ownership is always judged from a second psycopg session, never from the
  session under test (session advisory locks are re-entrant).
- Sources are in-process stubs and ``socket.connect`` is blocked in Python.
- Failures are injected with Django model signals and a database
  ``execute_wrapper``; the deferred foreign key failure is a genuine one.
- The test process outlives each command. In a one-shot production process the
  session ends with the process, and ``refresh_worker`` closes its connections
  after every tick; either releases a leaked lock. These tests observe the lock
  while the owning session is still alive.
"""
from __future__ import annotations

import io
import logging
import time
import uuid
from contextlib import contextmanager
from unittest.mock import patch

import psycopg
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.db.models.signals import post_save, pre_save
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from availability.sources import SourceRegistry
from availability.tests.source_stubs import StubSource
from config.test_database import TEST_NAME, require_disposable_database
from tracker.models import (
    AvailabilityRefresh,
    AvailabilityRefreshStatus,
    AvailabilityRefreshType,
    CatalogueSourceWork,
    CatalogueRefreshStatus,
    Movie,
    Provider,
    RefreshRun,
    RefreshRunAvailabilityRefresh,
)
from tracker.services.bulk_refresh import (
    _catalogue_lock_key,
    process_catalogue_refresh,
)
from tracker.services.refresh_requests import request_catalogue_refresh

SOURCE_A = "preamble_a"
SOURCE_B = "preamble_b"
BULK_LOGGER = "tracker.services.bulk_refresh"


class _Injected(Exception):
    """An ordinary failure injected by a test."""


class _UnlockFailure(Exception):
    """A secondary failure raised by the unlock statement itself."""


class _Interrupt(BaseException):
    """An interruption that ``except Exception`` cannot see."""


class _Source(StubSource):
    """A synthetic collector that can observe the database mid-fetch."""

    def __init__(self, slug, *, on_fetch=None, **kwargs):
        super().__init__(slug=slug, **kwargs)
        self.on_fetch = on_fetch

    def fetch(self, content=None, **kwargs):
        if self.on_fetch is not None:
            self.on_fetch()
        return super().fetch(content, **kwargs)


class _Records(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.ERROR)
        self.records = []

    def emit(self, record):
        self.records.append(record)


class CatalogueSourcePreambleTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        require_disposable_database(connection)
        if not str(connection.settings_dict["NAME"]).startswith(TEST_NAME):
            raise RuntimeError("Run only in the runner-created disposable test database")
        super().setUpClass()

    def setUp(self):
        super().setUp()
        blocker = patch("socket.socket.connect", side_effect=AssertionError("network blocked"))
        blocker.start()
        self.addCleanup(blocker.stop)
        # Ending the session releases every advisory lock a failing test leaked.
        self.addCleanup(connection.close)

        config = connection.settings_dict
        self.peer = psycopg.connect(
            dbname=config["NAME"], user=config["USER"], password=config["PASSWORD"],
            host=config["HOST"], port=config["PORT"], autocommit=True,
        )
        self.addCleanup(self.peer.close)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            own_pid = cursor.fetchone()[0]
        self.assertNotEqual(own_pid, self._peer_rows("SELECT pg_backend_pid()")[0][0])

    # -- helpers ----------------------------------------------------------

    def _register(self, *sources):
        registry = SourceRegistry()
        for source in sources:
            registry.register(source.slug, lambda source=source: source)
        patcher = patch(f"{BULK_LOGGER}.source_registry", registry)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _peer_rows(self, sql, params=None):
        with self.peer.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()

    def _lock_free(self, slug):
        key = _catalogue_lock_key(slug)
        acquired = self._peer_rows("SELECT pg_try_advisory_lock(%s)", [key])[0][0]
        if acquired:
            self._peer_rows("SELECT pg_advisory_unlock(%s)", [key])
        return acquired

    def _lock_released(self, slug, timeout=10):
        """PostgreSQL frees a dropped session's locks a moment after it closes."""
        deadline = time.monotonic() + timeout
        while not (free := self._lock_free(slug)) and time.monotonic() < deadline:
            time.sleep(0.02)
        return free

    def _committed_runs(self):
        """``(service, finished, error)`` as another session sees it."""
        return self._peer_rows(
            f"SELECT service, finished_at IS NOT NULL, error "
            f"FROM {RefreshRun._meta.db_table} ORDER BY id"
        )

    def _committed_links(self):
        """``(service, availability_refresh_id)`` as another session sees it."""
        return self._peer_rows(
            f"SELECT run.service, link.availability_refresh_id "
            f"FROM {RefreshRunAvailabilityRefresh._meta.db_table} link "
            f"JOIN {RefreshRun._meta.db_table} run ON run.id = link.refresh_run_id "
            f"ORDER BY link.id"
        )

    def _aftermath(self, source):
        return {
            "fetches": len(source.fetches),
            "runs": self._committed_runs(),
            "links": self._committed_links(),
            "lock_free": self._lock_free(source.slug),
        }

    @staticmethod
    def _clean(**overrides):
        return {"fetches": 0, "runs": [], "links": [], "lock_free": True, **overrides}

    @staticmethod
    def _refresh():
        return AvailabilityRefresh.objects.create(
            run_type=AvailabilityRefreshType.WATCHLIST,
            status=AvailabilityRefreshStatus.QUEUED,
            batch=uuid.uuid4(),
        )

    @contextmanager
    def _on_signal(self, signal, sender, hook):
        def receiver(instance, **kwargs):
            hook(instance)

        signal.connect(receiver, sender=sender, weak=False)
        try:
            yield
        finally:
            signal.disconnect(receiver, sender=sender)

    def _fail_run_creation(self, error, *, service):
        def hook(run):
            if run._state.adding and run.service == service:
                raise error

        return self._on_signal(pre_save, RefreshRun, hook)

    def _fail_after_link_written(self, error, *, service, at_link=1):
        """Raise once ``at_link`` links of ``service`` have really been inserted."""
        written = []

        def hook(link):
            if link.refresh_run.service != service:
                return
            written.append(
                RefreshRunAvailabilityRefresh.objects.filter(pk=link.pk).exists()
            )
            if len(written) == at_link:
                self.assertTrue(all(written), "fixture: the links must exist first")
                raise error

        return self._on_signal(post_save, RefreshRunAvailabilityRefresh, hook)

    @contextmanager
    def _unlock_attempts(self, slug, *, error=None):
        """Record real unlock statements for ``slug``; optionally make them fail."""
        key = _catalogue_lock_key(slug)
        attempts = []

        def wrapper(execute, sql, params, many, context):
            if "pg_advisory_unlock(" in sql and list(params or ()) == [key]:
                attempts.append(slug)
                if error is not None:
                    raise error
            return execute(sql, params, many, context)

        with connection.execute_wrapper(wrapper):
            yield attempts

    def _command(self, *args):
        call_command("refresh_provider_catalogue", *args, stdout=io.StringIO())

    def _worker_tick(self):
        with patch(
            "tracker.management.commands.refresh_worker.process_due_discovery_schedules",
            return_value={"status": "DISABLED"},
        ):
            call_command(
                "refresh_worker", "--once", "--lane", "catalogue", stdout=io.StringIO()
            )

    # -- failures inside the preamble ------------------------------------

    def test_run_create_failure_propagates_original_error_and_frees_lock(self):
        source = _Source(SOURCE_A)
        self._register(source)
        error = _Injected("run insert failed")

        with self._fail_run_creation(error, service=SOURCE_A):
            with self.assertRaises(_Injected) as caught:
                self._command("--source", SOURCE_A)

        self.assertIs(caught.exception, error)
        self.assertEqual(self._aftermath(source), self._clean())

    def test_requester_link_failure_rolls_back_run_and_links_and_frees_lock(self):
        source = _Source(SOURCE_A)
        self._register(source)
        refreshes = [self._refresh(), self._refresh()]
        error = _Injected("second requester link failed")

        with self._fail_after_link_written(error, service=SOURCE_A, at_link=2):
            with self.assertRaises(_Injected) as caught:
                process_catalogue_refresh(
                    source_slug=SOURCE_A, availability_refreshes=refreshes
                )

        self.assertIs(caught.exception, error)
        self.assertEqual(self._aftermath(source), self._clean())

    def test_deferred_foreign_key_failure_at_commit_rolls_back_run_and_frees_lock(self):
        source = _Source(SOURCE_A)
        self._register(source)
        deferral = self._peer_rows(
            "SELECT c.condeferrable, c.condeferred FROM pg_constraint c "
            "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1] "
            "WHERE c.conrelid = %s::regclass AND c.contype = 'f' "
            "AND a.attname = 'availability_refresh_id'",
            [RefreshRunAvailabilityRefresh._meta.db_table],
        )
        self.assertEqual(deferral, [(True, True)], "fixture: FK must be deferred")

        # A requester deleted after it was loaded: the instance keeps its pk.
        stale = self._refresh()
        AvailabilityRefresh.objects.filter(pk=stale.pk).delete()
        inserted = []

        with self._on_signal(post_save, RefreshRunAvailabilityRefresh, inserted.append):
            with self.assertRaises(IntegrityError) as caught:
                process_catalogue_refresh(
                    source_slug=SOURCE_A, availability_refreshes=[stale]
                )

        self.assertIsInstance(caught.exception.__cause__, psycopg.errors.ForeignKeyViolation)
        self.assertEqual(len(inserted), 1, "the INSERT succeeded; COMMIT is what failed")
        self.assertEqual(self._aftermath(source), self._clean())

    def test_worker_marker_continues_to_second_source_without_orphan_or_held_lock(self):
        seen_during_b = []

        def observe():
            seen_during_b.append(
                {
                    "a_lock_free": self._lock_free(SOURCE_A),
                    "b_lock_free": self._lock_free(SOURCE_B),
                    "runs": self._committed_runs(),
                }
            )

        first = _Source(SOURCE_A)
        second = _Source(SOURCE_B, on_fetch=observe)
        self._register(first, second)
        refresh = self._refresh()
        marker = request_catalogue_refresh(
            [SOURCE_A, SOURCE_B], availability_refresh=refresh
        )

        with self._fail_run_creation(_Injected("insert failed"), service=SOURCE_A):
            self._worker_tick()

        marker = CatalogueSourceWork.objects.get(source=SOURCE_A)
        self.assertEqual(
            (marker.status, marker.last_error),
            (CatalogueRefreshStatus.FAILED, 'insert failed'),
        )
        self.assertEqual((len(first.fetches), len(second.fetches)), (0, 1))
        self.assertEqual(
            seen_during_b,
            [{"a_lock_free": True, "b_lock_free": False,
              "runs": [(SOURCE_B, False, "")]}],
        )
        self.assertEqual(self._committed_runs(), [(SOURCE_B, True, "")])
        self.assertEqual(self._committed_links(), [(SOURCE_B, refresh.pk)])
        self.assertTrue(self._lock_free(SOURCE_A))
        self.assertTrue(self._lock_free(SOURCE_B))

    def test_preamble_failure_does_not_mask_prior_failure_in_reports(self):
        # The real "pbs" slug, so the unpatched report registries know it; only
        # the worker's registry is replaced with the synthetic collector.
        source = _Source("pbs", error=RuntimeError("synthetic prior failure"))
        self._register(source)
        Provider.objects.update_or_create(
            slug="pbs",
            defaults={"name": "PBS", "category": "stream", "is_enabled": True},
        )
        movie = Movie.objects.create(
            tmdb_id=990290, content_type="movie", title="Synthetic title",
            canonical_title="Synthetic title", year=2001,
        )
        client = APIClient()

        def reports():
            title = client.get(
                f"/api/availability/report/{movie.tmdb_id}/?current_country=NL"
            )
            providers = client.get("/api/providers/")
            self.assertEqual((title.status_code, providers.status_code), (200, 200))
            [row] = [r for r in title.json()["collectors"] if r["source"] == "pbs"]
            [card] = [p for p in providers.json() if p["slug"] == "pbs"]
            self.assertEqual(card["source_slug"], "pbs")
            return {
                "status": row["status"],
                "error": row["error"],
                "last_attempt": row["last_attempt"],
                "refreshing": card["refreshing"],
                "last_run_error": card["last_run_error"],
            }

        with self.assertRaises(CommandError):
            self._command("--source", "pbs")
        before = reports()
        self.assertEqual(before["status"], "failed")
        self.assertIn("synthetic prior failure", before["error"])
        self.assertFalse(before["refreshing"])

        source.error = None
        marker = request_catalogue_refresh(["pbs"], availability_refresh=self._refresh())
        with self._fail_run_creation(_Injected("insert failed"), service="pbs"):
            self._worker_tick()

        self.assertEqual(
            CatalogueSourceWork.objects.get(pk=marker[0].id).status,
            CatalogueRefreshStatus.FAILED,
        )
        self.assertEqual(reports(), {**before, 'last_run_error': 'insert failed'})

    def test_standalone_first_source_failure_stops_command_with_same_error(self):
        first, second = _Source(SOURCE_A), _Source(SOURCE_B)
        self._register(first, second)
        error = _Injected("run insert failed")

        with self._fail_run_creation(error, service=SOURCE_A):
            with self.assertRaises(_Injected) as caught:
                self._command()

        self.assertIs(caught.exception, error)
        self.assertEqual(len(second.fetches), 0)
        self.assertEqual(self._aftermath(first), self._clean())
        self.assertTrue(self._lock_free(SOURCE_B))

    def test_unlock_failure_is_logged_and_preamble_error_stays_primary(self):
        source = _Source(SOURCE_A)
        self._register(source)
        primary = _Injected("run insert failed")
        secondary = _UnlockFailure("unlock statement failed")
        handler = _Records()
        logger = logging.getLogger(BULK_LOGGER)
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)

        with self._unlock_attempts(SOURCE_A, error=secondary) as attempts:
            with self._fail_run_creation(primary, service=SOURCE_A):
                with self.assertRaises(BaseException) as caught:
                    self._command("--source", SOURCE_A)

        self.assertTrue(self._lock_released(SOURCE_A))
        self.assertIs(caught.exception, primary)
        self.assertEqual(attempts, [SOURCE_A])
        self.assertEqual(
            [
                (record.getMessage(), record.exc_info[1])
                for record in handler.records if record.exc_info
            ],
            [(f"catalogue_refresh_unlock_failed source={SOURCE_A}", secondary)],
        )
        self.assertEqual(self._committed_runs(), [])

    # -- interruptions ----------------------------------------------------

    def test_interrupt_during_preamble_rolls_back_and_attempts_unlock(self):
        source = _Source(SOURCE_A)
        self._register(source)
        interrupt = _Interrupt()

        with self._unlock_attempts(SOURCE_A) as attempts:
            with self._fail_after_link_written(interrupt, service=SOURCE_A):
                with self.assertRaises(_Interrupt) as caught:
                    process_catalogue_refresh(
                        source_slug=SOURCE_A,
                        availability_refreshes=[self._refresh()],
                    )

        self.assertIs(caught.exception, interrupt)
        self.assertEqual(
            {"unlock_attempts": len(attempts), **self._aftermath(source)},
            {"unlock_attempts": 1, **self._clean()},
        )

    def test_interrupt_during_fetch_still_attempts_unlock(self):
        """Unchanged main body: the unfinished run is existing behaviour."""
        interrupt = _Interrupt()

        def interrupted():
            raise interrupt

        source = _Source(SOURCE_A, on_fetch=interrupted)
        self._register(source)

        with self._unlock_attempts(SOURCE_A) as attempts:
            with self.assertRaises(_Interrupt) as caught:
                self._command("--source", SOURCE_A)

        self.assertIs(caught.exception, interrupt)
        self.assertEqual(attempts, [SOURCE_A])
        self.assertEqual(self._committed_runs(), [(SOURCE_A, False, "")])
        self.assertTrue(self._lock_free(SOURCE_A))

    # -- the successful preamble -----------------------------------------

    def test_standalone_fetch_sees_committed_run_while_lock_is_held(self):
        seen = []

        def observe():
            seen.append(
                (self._committed_runs(), self._committed_links(), self._lock_free(SOURCE_A))
            )

        self._register(_Source(SOURCE_A, on_fetch=observe))

        self._command("--source", SOURCE_A)

        self.assertEqual(seen, [([(SOURCE_A, False, "")], [], False)])
        self.assertEqual(self._committed_runs(), [(SOURCE_A, True, "")])
        self.assertTrue(self._lock_free(SOURCE_A))

    def test_worker_fetch_sees_committed_run_linked_only_at_settlement(self):
        seen = []

        def observe():
            seen.append(
                (self._committed_runs(), self._committed_links(), self._lock_free(SOURCE_A))
            )

        self._register(_Source(SOURCE_A, on_fetch=observe))
        refresh = self._refresh()
        request_catalogue_refresh([SOURCE_A], availability_refresh=refresh)

        self._worker_tick()

        self.assertEqual(
            seen,
            [([(SOURCE_A, False, "")], [], False)],
        )
        self.assertEqual(self._committed_links(), [(SOURCE_A, refresh.pk)])
        self.assertEqual(self._committed_runs(), [(SOURCE_A, True, "")])
        self.assertTrue(self._lock_free(SOURCE_A))

    # -- caller-owned transaction ----------------------------------------

    def test_caller_transaction_rolls_back_only_the_preamble(self):
        """Inside a caller's transaction only savepoint rollback is claimed."""
        source = _Source(SOURCE_A)
        self._register(source)
        refresh = self._refresh()
        error = _Injected("attribution failed")

        with transaction.atomic():
            movie = Movie.objects.create(
                tmdb_id=990291, content_type="movie", title="Unrelated write",
                canonical_title="Unrelated write", year=2001,
            )
            with self._fail_after_link_written(error, service=SOURCE_A):
                with self.assertRaises(_Injected) as caught:
                    process_catalogue_refresh(
                        source_slug=SOURCE_A, availability_refreshes=[refresh]
                    )
            inside = {
                "unrelated_kept": Movie.objects.filter(pk=movie.pk).exists(),
                "runs": RefreshRun.objects.count(),
                "links": RefreshRunAvailabilityRefresh.objects.count(),
                "fetches": len(source.fetches),
                # Session locks are not released by any rollback.
                "lock_free": self._lock_free(SOURCE_A),
            }

        self.assertIs(caught.exception, error)
        self.assertEqual(
            inside,
            {"unrelated_kept": True, "runs": 0, "links": 0, "fetches": 0,
             "lock_free": True},
        )
        self.assertTrue(Movie.objects.filter(pk=movie.pk).exists())

    # -- terminal save errors (existing behaviour) ------------------------

    def _fail_terminal_save(self, error):
        def hook(run):
            if run.finished_at is not None:
                raise error

        return self._on_signal(pre_save, RefreshRun, hook)

    def test_terminal_save_error_after_successful_fetch_propagates_and_frees_lock(self):
        source = _Source(SOURCE_A)
        self._register(source)
        error = _Injected("terminal save failed")

        with self._unlock_attempts(SOURCE_A) as attempts:
            with self._fail_terminal_save(error):
                with self.assertRaises(_Injected) as caught:
                    self._command("--source", SOURCE_A)

        self.assertIs(caught.exception, error)
        self.assertEqual(attempts, [SOURCE_A])
        # Existing behaviour, not a goal: the run is left unfinished.
        self.assertEqual(
            self._aftermath(source),
            self._clean(fetches=1, runs=[(SOURCE_A, False, "")]),
        )

    def test_terminal_save_error_while_recording_fetch_failure_frees_lock(self):
        fetch_error = RuntimeError("synthetic fetch failure")
        source = _Source(SOURCE_A, error=fetch_error)
        self._register(source)
        error = _Injected("terminal save failed")

        with self._unlock_attempts(SOURCE_A) as attempts:
            with self._fail_terminal_save(error):
                with self.assertRaises(_Injected) as caught:
                    self._command("--source", SOURCE_A)

        self.assertIs(caught.exception, error)
        self.assertIsNotNone(caught.exception.__context__)
        self.assertEqual(attempts, [SOURCE_A])
        self.assertEqual(
            self._aftermath(source),
            self._clean(fetches=1, runs=[(SOURCE_A, False, "")]),
        )
