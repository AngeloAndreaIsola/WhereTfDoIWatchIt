"""#112 — scheduling admission parity between master 9d0fbf9 and a candidate.

Copy this file unchanged into each snapshot, run it on its own disposable
PostgreSQL database, and compare the ``PARITY_CELL`` lines:

    python manage.py test tracker.tests.test_identity_scheduling_parity

Every cell builds its own fixture and is rolled back. The assertions cover
safety and fixture validity only. Admission decisions are reported as observed
and are not asserted, so a passing run on one snapshot says nothing about parity.

The only branch in the harness is the capture step: master has
``current_revision``, a candidate has ``capture_publication_snapshot``.
"""
import json
import os
import socket
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import requests
from django.db import transaction
from django.test import TestCase, skipUnlessDBFeature
from django.utils import timezone
from rest_framework.test import APIClient

from availability.models import Source
from availability.services.refresh import AvailabilityRefreshService
from availability.sources import DEFAULT_SOURCE_SLUG
from tracker import views
from tracker.models import (
    Movie, MovieIdentityRevision, Preference, RefreshPriority, RefreshRequest,
    RefreshRequestOutcome, RefreshRequestStatus, TitleAvailabilityCheck,
    TitleRefreshAttempt, WatchlistItem,
)
from tracker.services import bulk_refresh, enrichment, refresh_requests
from tracker.services.identity_revisions import current_revision
from tracker.services.tmdb import TMDbItem

from .availability_factories import reviewed_test_sources

TMDB_ID = 424242
COUNTRY = "NL"
LADDER_ENV_VAR = "AVAILABILITY_CONSULT_METERED_ONLY_WHEN_UNRESOLVED"
AGGREGATOR = "justwatch"

COHORTS = ("unknown_only", "baseline", "attributed")
# (history kind, source scope); title checks exist only for aggregators.
HISTORIES = tuple(
    (kind, source)
    for kind in ("no_history", "recent_completion", "permanent_miss", "pending")
    for source in (DEFAULT_SOURCE_SLUG, AGGREGATOR)
) + (("title_check_fresh", AGGREGATOR),)
PATHS = (
    "direct", "title", "watchlist_add", "watchlist_refresh",
    "worker_history", "worker_probe", "sweep",
)
CAPTURED_ORIGIN = {"unknown_only": "captured", "baseline": "baseline", "attributed": "captured"}
RESPONSE_STATUS = {"title": 200, "watchlist_add": 201, "watchlist_refresh": 202}


def _capture(movie):
    """The snapshot's own first-capture step; returns the captured revision."""
    capture = getattr(enrichment, "capture_publication_snapshot", None)
    if capture is None:
        return current_revision(movie)
    snapshot = capture(movie)
    return None if snapshot is None else MovieIdentityRevision.objects.get(pk=snapshot.revision_id)


def _attribution(revision):
    if revision is None:
        return "none"
    return revision.origin + (":retired" if revision.retired_at else "")


def _request_fields(row):
    return {
        "source": row.source,
        "country": row.country,
        "attribution": _attribution(row.identity_revision),
        "status": row.status,
        "priority": int(row.priority),
        "outcome": row.outcome,
        "blocked_reason": row.blocked_reason,
        "attempts": row.attempts,
        "completed": row.completed_at is not None,
        "has_error": bool(row.last_error),
    }


def _check_fields(row, seeded_at):
    return {
        "source": row.source,
        "country": row.country,
        "attribution": _attribution(row.identity_revision),
        "in_progress": row.in_progress,
        "succeeded": row.last_succeeded_at is not None,
        "attempted_after_seed": row.last_attempted_at >= seeded_at,
    }


def _sorted(items):
    return sorted(items, key=lambda item: json.dumps(item, sort_keys=True))


def _stored(model, pks):
    return list(model.objects.filter(pk__in=pks).order_by("pk").values())


@skipUnlessDBFeature("has_select_for_update")
class SchedulingAdmissionParityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        slugs = [DEFAULT_SOURCE_SLUG, AGGREGATOR]
        reviewed_test_sources(slugs=slugs)
        Source.objects.filter(slug__in=slugs).update(enabled=True)
        Preference.objects.filter(user_id=1).delete()
        Preference.objects.create(user_id=1, current_country=COUNTRY)

    def setUp(self):
        self.external = []
        self.logged_errors = []

        def refuse(*args, **kwargs):
            self.external.append("blocked")
            raise OSError("external requests are not allowed in this probe")

        self.tmdb = MagicMock()
        self.tmdb.return_value.details.return_value = TMDbItem(
            tmdb_id=TMDB_ID, title="Parity fixture", year=2001, content_type="movie",
        )
        self.executor = MagicMock(return_value=SimpleNamespace(sync_runs=[]))

        patches = [
            patch.dict(os.environ, {LADDER_ENV_VAR: "0"}),
            # libpq connects outside Python's socket module, so PostgreSQL is unaffected.
            patch.object(socket.socket, "connect", refuse),
            patch.object(socket.socket, "connect_ex", refuse),
            patch.object(requests.Session, "request", refuse),
            patch.object(AvailabilityRefreshService, "refresh_content", self.executor),
        ]
        patches += [
            patch.object(module, "TMDbClient", self.tmdb)
            for module in (views, enrichment) if hasattr(module, "TMDbClient")
        ]
        # These paths swallow failures, which would otherwise read as "not admitted".
        for module in (refresh_requests, bulk_refresh, views):
            for level in ("error", "exception"):
                patches.append(patch.object(
                    module.logger, level,
                    side_effect=lambda message, *a, **k: self.logged_errors.append(str(message)),
                ))
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def seed(self, cohort, kind, source):
        movie = Movie.objects.create(tmdb_id=TMDB_ID, title="Parity fixture", year=2001)
        identity = {"movie": movie, "tmdb_id": movie.tmdb_id, "content_type": movie.content_type}
        if cohort == "attributed":
            owner = MovieIdentityRevision.objects.create(
                origin=MovieIdentityRevision.Origin.CAPTURED, **identity,
            )
        else:
            owner = MovieIdentityRevision.objects.create(
                movie=movie, origin=MovieIdentityRevision.Origin.UNKNOWN,
            )
            if cohort == "baseline":
                MovieIdentityRevision.objects.create(
                    origin=MovieIdentityRevision.Origin.BASELINE, **identity,
                )

        now = timezone.now()
        scope = {
            "movie": movie, "identity_revision": owner, "source": source,
            "country": COUNTRY, "priority": RefreshPriority.STALE,
        }
        if kind == "recent_completion":
            done_at = now - timedelta(minutes=1)
            RefreshRequest.objects.create(
                **scope, status=RefreshRequestStatus.DONE,
                requested_at=done_at, completed_at=done_at,
            )
        elif kind == "permanent_miss":
            # Older than the cooldown, so only the miss itself can hold the scope.
            done_at = now - timedelta(days=2)
            RefreshRequest.objects.create(
                **scope, status=RefreshRequestStatus.DONE,
                outcome=RefreshRequestOutcome.TITLE_NOT_FOUND,
                requested_at=done_at, completed_at=done_at,
            )
        elif kind == "pending":
            RefreshRequest.objects.create(
                **scope, status=RefreshRequestStatus.PENDING,
                requested_at=now - timedelta(days=1),
            )
        elif kind == "title_check_fresh":
            checked_at = now - timedelta(hours=1)
            TitleAvailabilityCheck.objects.create(
                identity_revision=owner, source=source, country=COUNTRY,
                last_attempted_at=checked_at, last_succeeded_at=checked_at, **identity,
            )
        return movie

    def act(self, path, movie, revision, source):
        """Drive one real admission path; return its HTTP status, if it has one."""
        client = APIClient()
        query = f"?current_country={COUNTRY}"
        if path == "direct":
            refresh_requests.request_availability_refresh(movie, source=source, country=COUNTRY)
        elif path == "title":
            return client.get(f"/api/movie/{movie.pk}/{query}").status_code
        elif path == "watchlist_add":
            return client.post(
                f"/api/watchlist/add/{query}", data={"tmdb_id": TMDB_ID}, format="json",
            ).status_code
        elif path == "watchlist_refresh":
            return client.post(f"/api/watchlist/refresh-explicit/{query}").status_code
        elif path in ("worker_history", "worker_probe"):
            if path == "worker_probe":
                RefreshRequest.objects.get_or_create(
                    movie=movie, identity_revision=revision, source=source, country=COUNTRY,
                    status=RefreshRequestStatus.PENDING,
                    defaults={"priority": RefreshPriority.STALE},
                )
            refresh_requests.process_refresh_queue(budget=10)
        elif path == "sweep":
            bulk_refresh.process_watchlist_refresh(budget=10, user_id=1)
        return None

    def measure(self, cohort, kind, source, path):
        movie = self.seed(cohort, kind, source)
        if path in ("watchlist_refresh", "sweep"):
            WatchlistItem.objects.create(user_id=1, movie=movie, source="manual")
        seeded_at = timezone.now()
        history_pks = list(RefreshRequest.objects.values_list("pk", flat=True))
        check_pks = list(TitleAvailabilityCheck.objects.values_list("pk", flat=True))
        unknown_history = cohort != "attributed"

        def history():
            return {
                "requests": _sorted(
                    _request_fields(row) for row in RefreshRequest.objects.filter(
                        pk__in=history_pks,
                    ).select_related("identity_revision")
                ),
                "title_checks": _sorted(
                    _check_fields(row, seeded_at) for row in TitleAvailabilityCheck.objects.filter(
                        pk__in=check_pks,
                    ).select_related("identity_revision")
                ),
            }

        def calls():
            return len(self.tmdb.return_value.details.mock_calls), self.executor.call_count

        before = history()
        stored_before = (_stored(RefreshRequest, history_pks), _stored(TitleAvailabilityCheck, check_pks))
        external_before, errors_before = len(self.external), len(self.logged_errors)

        tmdb_start, executor_start = calls()
        revision = _capture(movie)
        tmdb_captured, executor_captured = calls()
        capture_calls = (tmdb_captured - tmdb_start) + (executor_captured - executor_start)

        response = None
        if revision is not None:
            response = self.act(path, movie, revision, source)
        tmdb_end, executor_end = calls()

        stored_after = (_stored(RefreshRequest, history_pks), _stored(TitleAvailabilityCheck, check_pks))
        new_requests = _sorted(
            _request_fields(row) for row in RefreshRequest.objects.exclude(
                pk__in=history_pks,
            ).select_related("identity_revision")
        )
        new_checks = _sorted(
            _check_fields(row, seeded_at) for row in TitleAvailabilityCheck.objects.exclude(
                pk__in=check_pks,
            ).select_related("identity_revision")
        )
        new_attempts = _sorted(
            {
                "source": attempt.source,
                "attribution": _attribution(attempt.identity_revision),
                "for_history_request": attempt.request_id in history_pks,
                "settled": attempt.settled_at is not None,
            }
            for attempt in TitleRefreshAttempt.objects.select_related("identity_revision")
        )

        unknown_pending_claimed = None
        if unknown_history and kind == "pending":
            pending = RefreshRequest.objects.get(pk=history_pks[0])
            candidates = refresh_requests._candidate_batch(set(), DEFAULT_SOURCE_SLUG)
            unknown_pending_claimed = int(
                pending.status != RefreshRequestStatus.PENDING
                or pending.attempts != 0
                or pending.pk in [row.pk for row in candidates]
                or TitleRefreshAttempt.objects.filter(request_id=pending.pk).exists()
            )

        cell = {
            "cohort": cohort,
            "history": kind,
            "source": source,
            "path": path,
            "capture": {"origin": _attribution(revision), "provider_calls": capture_calls},
            "response": response,
            "revisions": _sorted(_attribution(row) for row in movie.identity_revisions.all()),
            "counts": {
                "new_requests": len(new_requests),
                "new_pending": sum(row["status"] == "pending" for row in new_requests),
                "new_title_checks": len(new_checks),
                "new_attempts": len(new_attempts),
                "executor_calls": executor_end - executor_captured,
                "metadata_calls": tmdb_end - tmdb_captured,
                "external_requests": len(self.external) - external_before,
                "logged_errors": len(self.logged_errors) - errors_before,
            },
            "new_requests": new_requests,
            "new_title_checks": new_checks,
            "new_attempts": new_attempts,
            "history_before": before,
            "history_after": history(),
            "unknown_pending_claimed": unknown_pending_claimed,
            "unknown_history_unchanged": stored_before == stored_after if unknown_history else None,
        }
        return cell

    def violations(self, cell):
        counts = cell["counts"]
        found = []
        if cell["capture"]["origin"] != CAPTURED_ORIGIN[cell["cohort"]]:
            found.append("capture_origin")
        if cell["capture"]["provider_calls"]:
            found.append("capture_called_a_provider")
        if counts["external_requests"]:
            found.append("external_request")
        if counts["logged_errors"]:
            found.append("logged_error")
        if cell["response"] != RESPONSE_STATUS.get(cell["path"]):
            found.append("unexpected_response")
        if cell["unknown_pending_claimed"]:
            found.append("unknown_pending_claimed")
        if cell["unknown_history_unchanged"] is False:
            found.append("unknown_history_changed")
        # Fixture control: the same pending row is claimable once attributed.
        if (
            (cell["cohort"], cell["history"], cell["path"]) == ("attributed", "pending", "worker_history")
            and counts["executor_calls"] != 1
        ):
            found.append("attributed_pending_not_claimed")
        return found

    def test_admission_matrix(self):
        failures, cells = [], 0
        for cohort in COHORTS:
            for kind, source in HISTORIES:
                for path in PATHS:
                    with transaction.atomic():
                        cell = self.measure(cohort, kind, source, path)
                        transaction.set_rollback(True)
                    cells += 1
                    print("PARITY_CELL " + json.dumps(cell, sort_keys=True))
                    for violation in self.violations(cell):
                        failures.append((violation, cohort, kind, source, path))

        print("PARITY_SUMMARY " + json.dumps({
            "cells": cells,
            "capture_step": (
                "capture_publication_snapshot"
                if hasattr(enrichment, "capture_publication_snapshot") else "current_revision"
            ),
            "metered_gate": "off",
            "external_requests": len(self.external),
            "logged_errors": sorted(set(self.logged_errors)),
            "violations": failures,
        }, sort_keys=True))
        self.assertEqual(failures, [])
