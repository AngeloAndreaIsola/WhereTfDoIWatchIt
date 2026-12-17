"""Rehearse both migration boundaries against PostgreSQL, using synthetic history."""

import uuid
from datetime import timedelta
from importlib import import_module
from unittest.mock import patch

from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from availability.sources import DEFAULT_SOURCE_SLUG
from tracker.models import Movie, MovieIdentityRevision, RefreshRequest, TitleAvailabilityCheck
from tracker.services.availability_report import _latest_request_evidence, _permanent_miss_sources
from tracker.services.bulk_refresh import is_stale
from tracker.services.refresh_requests import recently_attempted, request_availability_refresh


BEFORE = ("tracker", "0065_alter_availability_offer_type")
SCHEMA = ("tracker", "0066_movie_identity_revision")
BACKFILLED = ("tracker", "0067_backfill_identity_revisions")


def migrate(target):
    executor = MigrationExecutor(connection)
    executor.migrate([target])
    return executor.loader.project_state([target]).apps


def snapshot(model, fields):
    return list(model.objects.order_by("pk").values_list(*fields))


class RevisionMigrationTests(TransactionTestCase):
    def test_forward_retry_shadow_reads_and_independent_rollback(self):
        heads = MigrationExecutor(connection).loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(heads))
        apps = migrate(BEFORE)
        LegacyMovie = apps.get_model("tracker", "Movie")
        Request = apps.get_model("tracker", "RefreshRequest")
        Check = apps.get_model("tracker", "TitleAvailabilityCheck")
        movie = LegacyMovie.objects.create(tmdb_id=164, title="Movie fixture")
        series = LegacyMovie.objects.create(tmdb_id=164, content_type="series", title="Series fixture")
        unlinked = LegacyMovie.objects.create(tmdb_id=0, title="Unlinked fixture")
        now = timezone.now()
        batch = uuid.uuid4()
        common = dict(movie=movie, requested_at=now, completed_at=now, batch=batch, attempts=2)
        Request.objects.create(**common, source="", country="NL", status="done", outcome="title_not_found")
        Request.objects.create(**common, source=DEFAULT_SOURCE_SLUG, country="US",
                               status="failed", last_error="UpstreamTitleNotFound: fixture")
        Request.objects.create(**common, source="justwatch", country="NL", status="blocked",
                               blocked_reason="superseded", manual=True)
        pending = Request.objects.create(movie=movie, source="watchmode", country="NL", batch=batch)
        Request.objects.create(movie=unlinked, status="failed", last_error="unknown identity")
        Check.objects.create(movie=movie, tmdb_id=164, content_type="movie", source="justwatch",
                             country="NL", last_attempted_at=now, last_succeeded_at=now,
                             successful_run_ids=[7])
        Check.objects.create(movie=movie, tmdb_id=164, content_type="series", source="watchmode",
                             country="NL", last_attempted_at=now, in_progress=True)

        request_fields = [f.attname for f in Request._meta.concrete_fields]
        check_fields = [f.attname for f in Check._meta.concrete_fields]
        original_requests = snapshot(Request, request_fields)
        original_checks = snapshot(Check, check_fields)

        def coverage(*, historical=False):
            return (
                [recently_attempted(movie, DEFAULT_SOURCE_SLUG, country) for country in ("NL", "US")],
                [DEFAULT_SOURCE_SLUG in _permanent_miss_sources([movie.pk], country, batch=batch if historical else None)[movie.pk]
                 for country in ("NL", "US")],
                is_stale(movie, source="justwatch", country="NL", configuration={}, departures={}, now=now),
            )

        def eligible_enqueue_scopes():
            scopes = [(DEFAULT_SOURCE_SLUG, "NL"), (DEFAULT_SOURCE_SLUG, "US"), ("justwatch", "NL")]
            eligible = []
            for source, country in scopes:
                # Exercise the real local enqueue gates and discard the probe insert.
                with transaction.atomic():
                    queued = request_availability_refresh(movie, source=source, country=country,
                                                         source_configuration={}, departures={})
                    if queued:
                        eligible.append((source, country))
                    transaction.set_rollback(True)
            return eligible

        # Use the actual legacy readers. Adapt the model class to the physical schema.
        with patch.object(RefreshRequest, "objects", Request.objects), patch.object(
            TitleAvailabilityCheck, "objects", Check.objects,
        ):
            legacy = coverage(historical=True)
            report = _latest_request_evidence([movie.pk], batch=batch, country="NL")
        self.assertEqual(legacy, ([True, True], [True, True], False))

        migrate(SCHEMA)
        movie = Movie.objects.get(pk=movie.pk)
        self.assertEqual(RefreshRequest.objects.filter(identity_revision__isnull=True).count(), 5)
        migrate(BACKFILLED)
        self.assertEqual(MovieIdentityRevision.objects.filter(origin="baseline").count(), 2)
        self.assertFalse(MovieIdentityRevision.objects.filter(movie_id=unlinked.pk, origin="baseline").exists())
        self.assertEqual(RefreshRequest.objects.filter(identity_revision__origin="unknown").count(), 5)
        self.assertEqual(TitleAvailabilityCheck.objects.filter(identity_revision__origin="unknown").count(), 2)
        self.assertEqual(RefreshRequest.objects.filter(status="pending", identity_revision__origin="unknown")
                         .values_list("pk", flat=True).get(), pending.pk)
        self.assertEqual(snapshot(RefreshRequest, request_fields), original_requests)
        self.assertEqual(snapshot(TitleAvailabilityCheck, check_fields), original_checks)
        # Unknown history remains auditable but is not evidence for the current
        # typed identity's cooldown or freshness state.
        self.assertEqual(coverage(), ([False, False], [False, False], True))
        admitted = eligible_enqueue_scopes()
        self.assertEqual(admitted, [])
        # Shadow comparison: removing only the scheduling hold admits all three.
        with patch("tracker.services.refresh_requests.legacy_scheduling_hold", return_value=False):
            shadow = eligible_enqueue_scopes()
            self.assertEqual(len(shadow), 3)
        print(f"BASELINE_ADMISSION eligible={len(admitted)}/3 current_evidence_only={len(shadow)}/3")
        self.assertEqual(coverage(historical=True)[1], [True, True])
        self.assertEqual(_latest_request_evidence([movie.pk], batch=batch, country="NL"), report)

        baseline = MovieIdentityRevision.objects.get(movie_id=movie.pk, origin="baseline")
        ids = snapshot(MovieIdentityRevision, ["pk", "recorded_at"])
        # Execute the backfill itself a second time, not just migrate to an applied target.
        migration = import_module("tracker.migrations.0067_backfill_identity_revisions")
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(migration.BACKFILL)
        self.assertEqual(snapshot(MovieIdentityRevision, ["pk", "recorded_at"]), ids)
        with patch.object(RefreshRequest, "objects", RefreshRequest.objects.filter(identity_revision=baseline)), patch.object(
            TitleAvailabilityCheck, "objects", TitleAvailabilityCheck.objects.filter(identity_revision=baseline),
        ):
            self.assertEqual(coverage(), ([False, False], [False, False], True))
            self.assertEqual(_latest_request_evidence([movie.pk], country="NL"), {})
            self.assertEqual(eligible_enqueue_scopes(),
                             [(DEFAULT_SOURCE_SLUG, "NL"), (DEFAULT_SOURCE_SLUG, "US"), ("justwatch", "NL")])
        self.assertEqual(RefreshRequest.objects.filter(batch=batch).count(), 4)
        self.assertEqual(RefreshRequest.objects.filter(batch=batch, completed_at__isnull=False).count(), 3)

        migrate(SCHEMA)
        self.assertFalse(MovieIdentityRevision.objects.exists())
        self.assertFalse(RefreshRequest.objects.filter(identity_revision__isnull=False).exists())
        self.assertEqual(snapshot(RefreshRequest, request_fields), original_requests)
        self.assertEqual(snapshot(TitleAvailabilityCheck, check_fields), original_checks)
        migrate(BEFORE)
        self.assertEqual(snapshot(Request, request_fields), original_requests)
        self.assertEqual(snapshot(Check, check_fields), original_checks)
        migrate(BACKFILLED)
        self.assertEqual(coverage(), ([False, False], [False, False], True))
        self.assertEqual(MovieIdentityRevision.objects.get(movie_id=series.pk, origin="baseline").content_type, "series")


class RevisionConstraintsTests(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=164, title="Fixture")
        self.original = self.capture()

    def capture(self):
        return MovieIdentityRevision.objects.create(movie=self.movie, tmdb_id=self.movie.tmdb_id,
                                                   content_type=self.movie.content_type, origin="captured")

    def test_periods_cannot_reopen_and_history_survives_id_and_type_changes(self):
        request = RefreshRequest.objects.create(movie=self.movie, identity_revision=self.original,
                                                source="justwatch", country="NL", status="done", outcome="no_offer",
                                                completed_at=timezone.now(), attempts=2, batch=uuid.uuid4())
        RefreshRequest.objects.create(
            movie=self.movie, identity_revision=self.original, status="failed", last_error="fixture timeout",
            attempts=3, completed_at=timezone.now(), batch=request.batch,
        )
        RefreshRequest.objects.create(
            movie=self.movie, identity_revision=self.original, status="blocked", blocked_reason="superseded",
            completed_at=timezone.now(), batch=request.batch,
        )
        check = TitleAvailabilityCheck.objects.create(movie=self.movie, identity_revision=self.original,
                                                      tmdb_id=164, content_type="movie", source="justwatch",
                                                      country="NL", last_attempted_at=timezone.now())
        rows = list(RefreshRequest.objects.values())
        first = self.original
        current = first
        self.movie.title = "Local display override"
        self.movie.save(update_fields=["title"])
        self.assertEqual(self.movie.identity_revisions.get().pk, first.pk)
        for tmdb_id, kind in [(241, "movie"), (241, "series"), (164, "movie")]:
            MovieIdentityRevision.objects.filter(pk=current.pk).update(retired_at=timezone.now())
            self.movie.tmdb_id, self.movie.content_type = tmdb_id, kind
            self.movie.save(update_fields=["tmdb_id", "content_type"])
            if tmdb_id == 164:
                with self.assertRaises(IntegrityError), transaction.atomic():
                    MovieIdentityRevision.objects.filter(pk=first.pk).update(retired_at=None)
            current = self.capture()
            self.assertFalse(current.refresh_requests.exists())
            self.assertFalse(current.title_checks.exists())
        self.assertNotEqual(first.pk, current.pk)
        self.assertEqual(list(RefreshRequest.objects.values()), rows)
        self.assertEqual(TitleAvailabilityCheck.objects.get(pk=check.pk).identity_revision_id, first.pk)
        self.assertEqual(RefreshRequest.objects.get(pk=request.pk).identity_revision_id, first.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MovieIdentityRevision.objects.filter(pk=current.pk).update(origin="baseline")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Movie.objects.filter(pk=self.movie.pk).update(tmdb_id=241)

    def test_legacy_and_attributed_pending_share_the_transition_uniqueness_rule(self):
        unknown = MovieIdentityRevision.objects.create(movie=self.movie, origin="unknown")
        scope = dict(movie=self.movie, source="justwatch", country="NL")
        pending = RefreshRequest.objects.create(**scope, identity_revision=unknown, batch=uuid.uuid4())
        replacement = RefreshRequest.objects.create(**scope, identity_revision=self.original)
        self.assertNotEqual(pending.pk, replacement.pk)
        self.assertTrue(pending.is_terminal is False)
        self.assertEqual(unknown.refresh_requests.get().batch, pending.batch)

    def test_cross_movie_and_cross_type_attribution_rejected(self):
        series = Movie.objects.create(tmdb_id=164, content_type="series", title="Series")
        with self.assertRaises(IntegrityError), transaction.atomic():
            RefreshRequest.objects.create(movie=series, identity_revision=self.original)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TitleAvailabilityCheck.objects.create(movie=self.movie, tmdb_id=164, content_type="series",
                                                  identity_revision=self.original, last_attempted_at=timezone.now())

    def test_captured_evidence_survives_backfill_and_prevents_destructive_rollback(self):
        now = timezone.now()
        request = RefreshRequest.objects.create(movie=self.movie, identity_revision=self.original,
                                                country="NL", status="done", outcome="title_not_found",
                                                completed_at=now, requested_at=now - timedelta(minutes=1))
        check = TitleAvailabilityCheck.objects.create(
            movie=self.movie, identity_revision=self.original, tmdb_id=164, content_type="movie",
            country="NL", source="justwatch", last_attempted_at=now, last_succeeded_at=now,
        )
        migration = import_module("tracker.migrations.0067_backfill_identity_revisions")
        with connection.cursor() as cursor:
            cursor.execute(migration.BACKFILL)
        with self.assertRaisesMessage(DatabaseError, "Revision-aware history exists"), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(migration.UNDO)
        request.refresh_from_db()
        check.refresh_from_db()
        self.assertEqual(request.identity_revision_id, self.original.pk)
        self.assertEqual(check.identity_revision_id, self.original.pk)
        with patch.object(RefreshRequest, "objects", RefreshRequest.objects.filter(identity_revision=self.original)), patch.object(
            TitleAvailabilityCheck, "objects", TitleAvailabilityCheck.objects.filter(identity_revision=self.original),
        ):
            self.assertTrue(recently_attempted(self.movie, country="NL"))
            self.assertEqual(_permanent_miss_sources([self.movie.pk], "NL")[self.movie.pk], {DEFAULT_SOURCE_SLUG})
            self.assertFalse(is_stale(self.movie, source="justwatch", country="NL", configuration={}, departures={}))

    def test_colliding_legacy_alias_preserves_history_in_callers_transaction(self):
        batch = uuid.uuid4()
        alias = RefreshRequest.objects.create(movie=self.movie, identity_revision=self.original, country="", batch=batch,
                                              attempts=2, last_error="retry detail")
        winner = RefreshRequest.objects.create(movie=self.movie, identity_revision=self.original,
                                              source=DEFAULT_SOURCE_SLUG, country="NL")
        with transaction.atomic():
            selected = request_availability_refresh(self.movie, source=DEFAULT_SOURCE_SLUG, country="NL",
                                                    source_configuration={}, if_stale=False)
        self.assertEqual(selected.pk, winner.pk)
        alias.refresh_from_db()
        self.assertEqual((alias.status, alias.blocked_reason), ("blocked", "superseded"))
        self.assertEqual((alias.country, alias.source, alias.batch, alias.attempts, alias.last_error),
                         ("", "", batch, 2, "retry detail"))
        self.assertIsNotNone(alias.completed_at)
        self.assertEqual(RefreshRequest.objects.filter(status="pending").count(), 1)
