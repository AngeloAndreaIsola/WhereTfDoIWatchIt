from contextlib import contextmanager
from datetime import timedelta
from threading import Event, Thread
from unittest.mock import MagicMock

from django.db import IntegrityError, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from tracker.models import Movie, Provider

from ..domain.enums import CandidateResolutionCategory, CandidateReviewState, ContentType, MatchMethod
from ..models import (
    CandidateReviewAudit,
    ContentMapping,
    ProviderContent,
    ProviderContentCandidate,
    Source,
)
from ..persistence.repositories import MappingRepository
from ..services.candidate_acceptance import CandidateAcceptanceError, CandidateAcceptanceService

MAPPING_KEY = "uniq_contentmapping_provider_content"


class MappingRaceTestCase(TransactionTestCase):
    def setUp(self):
        self.provider = Provider.objects.create(slug="race", name="Race")
        self.source = Source.objects.create(slug="race-api", name="Race API", type="api")
        self.now = timezone.now()
        # Two catalogue rows, one native id: both resolve to the same mapping key.
        self.content, self.other_content = (
            ProviderContent.objects.create(
                provider=self.provider, source=self.source, provider_content_id="pid-1",
                content_type=ContentType.SERIES, title="Synthetic", season_number=season,
            )
            for season in (1, 2)
        )

    def _record(self, target, confidence, now, *, method=MatchMethod.EXTERNAL_ID,
                content=None, content_type=ContentType.SERIES):
        return MappingRepository().record(
            provider=self.provider, source=self.source, provider_content_id="pid-1",
            content_type=content_type, tmdb_id=target, confidence=confidence,
            match_method=method, content=content, now=now,
        )

    @contextmanager
    def _competitor(self, write, *, rollback=False):
        """Hold ``write()`` uncommitted until the block sends its own mapping INSERT."""
        inserted = Event()
        competing_insert = Event()
        errors = []

        def first_writer():
            try:
                with transaction.atomic():
                    write()
                    inserted.set()
                    self.assertTrue(competing_insert.wait(10))
                    transaction.set_rollback(rollback)
            except Exception as exc:
                errors.append(exc)
            finally:
                connection.close()

        def release_writer(execute, sql, params, many, context):
            # The second lookup has already missed the uncommitted row.
            if sql.startswith('INSERT INTO "availability_contentmapping"'):
                competing_insert.set()
            return execute(sql, params, many, context)

        worker = Thread(target=first_writer, daemon=True)
        worker.start()
        try:
            self.assertTrue(inserted.wait(10))
            with connection.cursor() as cursor:
                cursor.execute("SET statement_timeout = '15s'")
            with connection.execute_wrapper(release_writer):
                yield
            self.assertTrue(competing_insert.is_set(), "The block never raced the insert")
        finally:
            competing_insert.set()
            worker.join(15)
            with connection.cursor() as cursor:
                cursor.execute("RESET statement_timeout")
            self.assertFalse(worker.is_alive())
            if errors:
                raise errors[0]


class MappingInsertRaceTests(MappingRaceTestCase):
    def _race(self, target, confidence, *, rollback=False, method=MatchMethod.EXTERNAL_ID,
              winner_method=MatchMethod.EXTERNAL_ID, content=None, winner_content=None):
        def write():
            self._record(100, 0.8, self.now - timedelta(days=1),
                         method=winner_method, content=winner_content)

        with self._competitor(write, rollback=rollback):
            try:
                with transaction.atomic():
                    marker = Source.objects.create(slug="earlier", name="Earlier", type="api")
                    mapping, changed = self._record(
                        target, confidence, self.now, method=method, content=content)
                    self.assertTrue(Source.objects.filter(pk=marker.pk).exists())
            except IntegrityError as exc:
                self.fail(f"Unexpected SQLSTATE {exc.__cause__.sqlstate}: {exc}")
        self.assertTrue(Source.objects.filter(pk=marker.pk).exists())
        stored = ContentMapping.objects.get(provider=self.provider, provider_content_id="pid-1")
        self.assertEqual(mapping.pk, stored.pk)
        return stored, changed

    def test_same_target_refreshes_verification(self):
        row, changed = self._race(100, 0.8)
        self.assertTrue(changed)
        self.assertEqual(row.last_verified, self.now)
        self.assertEqual(row.revision, 1)

    def test_higher_confidence_replaces_winner(self):
        row, changed = self._race(200, 0.9)
        self.assertTrue(changed)
        self.assertEqual((row.tmdb_id, row.confidence, row.revision), (200, 0.9, 2))

    def test_lower_confidence_preserves_winner(self):
        row, changed = self._race(200, 0.7)
        self.assertFalse(changed)
        self.assertEqual((row.tmdb_id, row.confidence, row.revision), (100, 0.8, 1))

    def test_equal_confidence_different_target_preserves_winner(self):
        row, changed = self._race(200, 0.8)
        self.assertFalse(changed)
        self.assertEqual((row.tmdb_id, row.confidence, row.revision), (100, 0.8, 1))
        self.assertEqual(row.last_verified, self.now - timedelta(days=1))

    def test_manual_winner_survives_higher_confidence_automatic_match(self):
        row, changed = self._race(200, 0.95, winner_method=MatchMethod.MANUAL)
        self.assertFalse(changed)
        self.assertEqual(
            (row.tmdb_id, row.confidence, row.match_method, row.revision),
            (100, 0.8, MatchMethod.MANUAL, 1),
        )

    def test_manual_match_replaces_automatic_winner(self):
        row, changed = self._race(200, 1.0, method=MatchMethod.MANUAL)
        self.assertTrue(changed)
        self.assertEqual(
            (row.tmdb_id, row.confidence, row.match_method, row.revision),
            (200, 1.0, MatchMethod.MANUAL, 2),
        )

    def _race_content(self, target, confidence, expected_content):
        row, _changed = self._race(
            target, confidence, content=self.content, winner_content=self.other_content)
        self.assertEqual(row.content_id, expected_content.pk)
        return row

    def test_lower_confidence_loser_preserves_winner_link(self):
        self.assertEqual(self._race_content(200, 0.7, self.other_content).tmdb_id, 100)

    def test_same_target_loser_preserves_winner_link(self):
        self.assertEqual(self._race_content(100, 0.8, self.other_content).tmdb_id, 100)

    def test_overwriting_loser_links_its_content(self):
        self.assertEqual(self._race_content(200, 0.9, self.content).tmdb_id, 200)

    def test_rollback_allows_competing_insert(self):
        row, changed = self._race(200, 0.7, rollback=True)
        self.assertTrue(changed)
        self.assertEqual((row.tmdb_id, row.confidence, row.revision), (200, 0.7, 1))

    def test_unrelated_not_null_violation_propagates(self):
        with transaction.atomic():
            with self.assertRaises(IntegrityError) as caught:
                self._record(None, 0.8, self.now)
            self.assertEqual(caught.exception.__cause__.sqlstate, "23502")
            self.assertFalse(ContentMapping.objects.filter(provider=self.provider).exists())

    def test_unrelated_unique_violation_propagates(self):
        winners = []

        def use_free_mapping_key(execute, sql, params, many, context):
            if sql.startswith('INSERT INTO "availability_contentmapping"'):
                params = tuple("pid-free" if value == "pid-1" else value for value in params)
            return execute(sql, params, many, context)

        # The insert collides on the primary key only, while a winner for the
        # looked-up mapping key exists: a filter on SQLSTATE alone would return it.
        with self._competitor(lambda: winners.append(self._record(100, 0.8, self.now)[0])):
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT setval(pg_get_serial_sequence('availability_contentmapping', 'id'), %s, false)",
                    [winners[0].pk],
                )
            with self.assertRaises(IntegrityError) as caught, connection.execute_wrapper(use_free_mapping_key):
                self._record(200, 0.9, self.now)
        cause = caught.exception.__cause__
        self.assertEqual(cause.sqlstate, "23505")
        self.assertNotEqual(cause.diag.constraint_name, MAPPING_KEY)
        self.assertEqual(ContentMapping.objects.get().tmdb_id, 100)

    def test_winner_hidden_by_fixed_snapshot_raises_original_error(self):
        statements = []
        insert_errors = []

        def observe(execute, sql, params, many, context):
            if '"availability_contentmapping"' in sql:
                statements.append(sql.split(" ", 1)[0])
            try:
                return execute(sql, params, many, context)
            except IntegrityError as exc:
                insert_errors.append(exc)
                raise

        with self._competitor(lambda: self._record(100, 0.8, self.now)):
            with self.assertRaises(IntegrityError) as caught, transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                with connection.execute_wrapper(observe):
                    self._record(200, 0.9, self.now)
        self.assertEqual(statements, ["SELECT", "INSERT", "SELECT"])
        self.assertEqual(len(insert_errors), 1)
        self.assertIs(caught.exception, insert_errors[0])
        cause = caught.exception.__cause__
        self.assertEqual((cause.sqlstate, cause.diag.constraint_name), ("23505", MAPPING_KEY))
        self.assertEqual(ContentMapping.objects.get().tmdb_id, 100)


class AcceptanceInsertRaceTests(MappingRaceTestCase):
    def setUp(self):
        super().setUp()
        self.candidate = ProviderContentCandidate.objects.create(
            provider_content=self.content, tmdb_id=200, title="Synthetic",
            content_type=ContentType.SERIES, review_state=CandidateReviewState.PENDING,
            resolution_category=CandidateResolutionCategory.UNIQUE_CANDIDATE,
        )

    def _accept(self, expected_revision=None):
        gateway = MagicMock()
        gateway.get_details.return_value = {
            "tmdb_id": 200, "title": "Synthetic", "content_type": ContentType.SERIES,
        }
        return CandidateAcceptanceService(gateway=gateway).accept(
            provider_content_id=self.content.pk, tmdb_id=200, reason="Synthetic review",
            expected_revision=expected_revision, has_expected_revision=True,
        )

    def _winner(self, target, confidence, method, content_type=ContentType.SERIES):
        return lambda: self._record(target, confidence, self.now, method=method,
                                    content=self.other_content, content_type=content_type)

    def _check_rejected(self, target, confidence, method, content_type=ContentType.SERIES):
        error = None
        with self._competitor(self._winner(target, confidence, method, content_type)):
            try:
                self._accept()
            except CandidateAcceptanceError as exc:
                error = exc
        row = ContentMapping.objects.get()
        self.candidate.refresh_from_db()
        self.assertEqual(
            {
                "error": error and (error.code, error.status_code, error.extra),
                "mapping": (row.tmdb_id, row.content_type, row.confidence, row.match_method,
                            row.revision, row.content_id),
                "review_state": self.candidate.review_state,
                "audits": CandidateReviewAudit.objects.count(),
                "movies": Movie.objects.filter(tmdb_id=200).count(),
            },
            {
                "error": ("STALE_MAPPING_REVISION", 409,
                          {"expected_revision": None, "current_revision": 1}),
                "mapping": (target, content_type, confidence, method, 1, self.other_content.pk),
                "review_state": CandidateReviewState.PENDING,
                "audits": 0,
                "movies": 0,
            },
        )

    def _check_accepted(self, revision, *, created=False):
        row = ContentMapping.objects.get()
        self.candidate.refresh_from_db()
        self.assertEqual(
            (row.tmdb_id, row.content_type, row.confidence, row.match_method, row.revision, row.content_id),
            (200, ContentType.SERIES, 1.0, MatchMethod.MANUAL, revision,
             self.content.pk if created else self.other_content.pk),
        )
        self.assertGreater(row.last_verified, self.now)
        self.assertEqual(self.candidate.review_state, CandidateReviewState.ACCEPTED)
        audit = CandidateReviewAudit.objects.get()
        self.assertEqual(
            (audit.verified_tmdb_id, audit.verified_content_type, audit.resulting_revision),
            (200, ContentType.SERIES, revision),
        )

    def test_manual_winner_with_different_target_rejects_acceptance(self):
        self._check_rejected(100, 1.0, MatchMethod.MANUAL)

    def test_automatic_winner_with_different_target_is_not_overwritten(self):
        self._check_rejected(100, 0.95, MatchMethod.EXTERNAL_ID)

    def test_winner_with_same_id_but_different_type_rejects_acceptance(self):
        self._check_rejected(200, 1.0, MatchMethod.MANUAL, ContentType.MOVIE)

    def test_manual_winner_with_same_target_is_accepted(self):
        with self._competitor(self._winner(200, 1.0, MatchMethod.MANUAL)):
            self.assertEqual(self._accept()["status"], "accepted")
        self._check_accepted(revision=1)

    def test_automatic_winner_with_same_target_is_accepted(self):
        with self._competitor(self._winner(200, 0.8, MatchMethod.EXTERNAL_ID)):
            self.assertEqual(self._accept()["status"], "accepted")
        self._check_accepted(revision=2)

    def test_existing_mapping_with_same_target_is_accepted(self):
        self._winner(200, 0.8, MatchMethod.EXTERNAL_ID)()
        self.assertEqual(self._accept(expected_revision=1)["status"], "accepted")
        self._check_accepted(revision=2)

    def test_acceptance_without_a_race_creates_the_mapping(self):
        self.assertEqual(self._accept()["status"], "accepted")
        self._check_accepted(revision=1, created=True)

    def test_revised_automatic_winner_with_same_target_is_accepted(self):
        def write():
            self._winner(200, 0.7, MatchMethod.EXTERNAL_ID)()
            self._winner(200, 0.8, MatchMethod.EXTERNAL_ID)()

        with self._competitor(write):
            self.assertEqual(self._accept()["status"], "accepted")
        self._check_accepted(revision=3)

    def test_revised_manual_winner_with_same_target_is_accepted(self):
        def write():
            self._winner(200, 0.8, MatchMethod.EXTERNAL_ID)()
            self._winner(200, 1.0, MatchMethod.MANUAL)()

        with self._competitor(write):
            self.assertEqual(self._accept()["status"], "accepted")
        self._check_accepted(revision=2)

    def test_winner_deleted_before_the_locked_read_rejects_acceptance(self):
        deleted = []

        def delete_winner():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '5s'")
                deleted.append(ContentMapping.objects.all().delete()[0])
            finally:
                connection.close()

        def delete_after_lost_insert(execute, sql, params, many, context):
            try:
                return execute(sql, params, many, context)
            except IntegrityError:
                worker = Thread(target=delete_winner, daemon=True)
                worker.start()
                worker.join(10)
                raise

        with self._competitor(self._winner(200, 0.8, MatchMethod.EXTERNAL_ID)):
            with self.assertRaises(CandidateAcceptanceError) as caught:
                with connection.execute_wrapper(delete_after_lost_insert):
                    self._accept()
        self.assertEqual(deleted, [1])
        error = caught.exception
        self.assertEqual(
            (error.code, error.status_code, error.extra),
            ("STALE_MAPPING_REVISION", 409, {"expected_revision": None, "current_revision": None}),
        )
        self.candidate.refresh_from_db()
        self.assertEqual(self.candidate.review_state, CandidateReviewState.PENDING)
        for model in (ContentMapping, CandidateReviewAudit, Movie):
            self.assertFalse(model.objects.exists())

    def _steps_to_first_movie_write(self, expected_revision=None):
        """Accept, returning the row locks and writes up to the first movie write."""
        steps = []

        def observe(execute, sql, params, many, context):
            verb = sql.split(" ", 1)[0]
            if verb in ("INSERT", "UPDATE") or sql.endswith("FOR UPDATE"):
                for table, name in (("availability_contentmapping", "mapping"), ("tracker_movie", "movie")):
                    if f'"{table}"' in sql and steps[-1:] not in (["INSERT movie"], ["UPDATE movie"]):
                        steps.append(f"{verb} {name}")
            return execute(sql, params, many, context)

        with connection.execute_wrapper(observe):
            self.assertEqual(self._accept(expected_revision)["status"], "accepted")
        return steps

    def _movie_needing_enrichment(self):
        Movie.objects.create(tmdb_id=200, content_type=ContentType.SERIES, title="Old")

    def test_new_mapping_is_inserted_before_the_movie_write(self):
        self.assertEqual(self._steps_to_first_movie_write(),
                         ["SELECT movie", "SELECT mapping", "INSERT mapping", "INSERT movie"])

    def test_race_winner_is_locked_before_the_movie_write(self):
        self._movie_needing_enrichment()
        with self._competitor(self._winner(200, 0.8, MatchMethod.EXTERNAL_ID)):
            steps = self._steps_to_first_movie_write()
        self.assertEqual(steps, ["SELECT movie", "SELECT mapping", "INSERT mapping",
                                 "SELECT mapping", "SELECT mapping", "UPDATE mapping", "UPDATE movie"])

    def test_existing_mapping_is_updated_before_the_movie_write(self):
        self._movie_needing_enrichment()
        self._winner(200, 0.8, MatchMethod.EXTERNAL_ID)()
        self.assertEqual(self._steps_to_first_movie_write(expected_revision=1),
                         ["SELECT movie", "SELECT mapping", "SELECT mapping",
                          "UPDATE mapping", "UPDATE movie"])
