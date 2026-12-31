"""A candidate target deleted between preflight and the locked refetch (#288).

Accept and reject both read their target without a lock, then refetch it with
``SELECT ... FOR UPDATE``. A row removed in between must produce the same 404
the preflight produces, not an internal error.

The rows here are really deleted and really committed; no model exception is
fabricated for a missing row. The deletion runs on the request's own
connection at a deterministic seam (it is not a second concurrent actor):

* accept: inside the gateway details lookup, which runs after preflight;
* reject: on entry to the service's barrier, before the real barrier is taken.

``TransactionTestCase`` keeps the request free of an outer test transaction.
"""
from __future__ import annotations

import json
import re
import traceback
from contextlib import contextmanager
from decimal import Decimal
from typing import NamedTuple
from unittest.mock import patch

from django.db import connection
from django.test import TransactionTestCase

from availability import candidate_admin_views
from availability.domain.enums import (
    CandidateResolutionCategory,
    CandidateReviewState,
    ContentType,
    MatchMethod,
    OfferType,
)
from availability.models import (
    CandidateReviewAudit,
    ContentMapping,
    Country,
    Offer,
    OfferEvidence,
    OfferPrice,
    ProviderContent,
    ProviderContentCandidate,
    Source,
    SyncCursor,
    SyncRun,
    TmdbDetailsCache,
    TmdbSearchCache,
)
from availability.services import candidate_acceptance, write_barrier
from availability.services.candidate_acceptance import (
    CandidateAcceptanceError,
    CandidateAcceptanceService,
    CandidateRejectionService,
)
from availability.services.candidate_gateway import TMDbCandidateGateway
from config.test_database import require_disposable_database
from tracker.models import Movie, MovieIdentityRevision, Provider

CONTENT_TABLE = ProviderContent._meta.db_table
CANDIDATE_TABLE = ProviderContentCandidate._meta.db_table
BARRIER_OPERATION = {
    "accept": "verified candidate acceptance",
    "reject": "candidate rejection",
}
INTERNAL_ERROR = {
    "accept": "An internal server error occurred while processing the candidate acceptance.",
    "reject": "An internal server error occurred while processing the candidate rejection.",
}


class _Statement(NamedTuple):
    kind: str
    params: tuple
    atomic: bool
    rowcount: int


def _classify(sql):
    if "pg_try_advisory_lock_shared" in sql:
        return "barrier-acquire"
    if "pg_advisory_unlock_shared" in sql:
        return "barrier-release"
    verb = sql.lstrip().split(None, 1)[0].upper()
    match = re.search(r'(?:FROM|INTO|UPDATE)\s+"([^"]+)"', sql)
    table = match.group(1) if match else "?"
    if verb == "SELECT":
        return f"{'lock' if 'FOR UPDATE' in sql else 'select'}:{table}"
    return f"{verb.lower()}:{table}"


class _SqlTrace:
    """``execute_wrapper`` recording every statement the code under test runs."""

    def __init__(self):
        self.statements = []
        self.paused = False

    def __call__(self, execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        if not self.paused:
            self.statements.append(_Statement(
                _classify(sql),
                tuple(params or ()),
                context["connection"].in_atomic_block,
                context["cursor"].rowcount,
            ))
        return result


class CandidateStaleTargetTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        # Fails, rather than skips, anywhere but the isolated PostgreSQL: row
        # locks and the advisory barrier are part of what is being asserted.
        require_disposable_database(connection)
        super().setUpClass()

    def setUp(self):
        super().setUp()
        self.network = []
        for name in ("connect", "connect_ex"):
            blocker = patch(f"socket.socket.{name}", side_effect=AssertionError("network blocked"))
            self.network.append(blocker.start())
            self.addCleanup(blocker.stop)

        self.assertFalse(connection.settings_dict["ATOMIC_REQUESTS"])
        self.provider, _ = Provider.objects.get_or_create(
            slug="raiplay", defaults={"name": "RaiPlay", "is_enabled": True}
        )
        self.source, _ = Source.objects.get_or_create(
            slug="rai_play", defaults={"name": "RaiPlay Collector", "enabled": True}
        )
        self.content, self.candidate = self._pair("stale-target-101", 693134)
        # Immutable identities captured before anything is deleted.
        self.content_pk = self.content.pk
        self.candidate_pk = self.candidate.pk
        self.tmdb_id = self.candidate.tmdb_id
        self.followup_content, self.followup_candidate = self._pair("followup-303", 888002)
        self._seed_unrelated_rows()

    # -- fixtures ---------------------------------------------------------

    def _pair(self, native_id, tmdb_id):
        content = ProviderContent.objects.create(
            provider=self.provider,
            source=self.source,
            provider_content_id=native_id,
            content_type=ContentType.MOVIE,
            title=f"Synthetic {native_id}",
            provider_url=f"https://synthetic.invalid/{native_id}",
            currently_available=True,
        )
        return content, self._candidate(content, tmdb_id)

    def _candidate(self, content, tmdb_id):
        return ProviderContentCandidate.objects.create(
            provider_content=content,
            tmdb_id=tmdb_id,
            title=f"Synthetic candidate {tmdb_id}",
            year=2024,
            content_type=ContentType.MOVIE,
            confidence_score=0.95,
            review_state=CandidateReviewState.PENDING,
            resolution_category=CandidateResolutionCategory.UNIQUE_CANDIDATE,
        )

    def _seed_unrelated_rows(self):
        """One populated row per table a stray mutation could touch."""
        content, candidate = self._pair("control-202", 777001)
        candidate.review_state = CandidateReviewState.ACCEPTED
        candidate.save()
        ContentMapping.objects.create(
            provider=self.provider, source=self.source, content=content,
            provider_content_id=content.provider_content_id,
            content_type=ContentType.MOVIE, tmdb_id=candidate.tmdb_id,
            match_method=MatchMethod.MANUAL,
        )
        CandidateReviewAudit.objects.create(
            provider_content=content, candidate_tmdb_id=candidate.tmdb_id, action="accept",
            reason="Unrelated control", previous_review_state=CandidateReviewState.PENDING,
            resulting_review_state=CandidateReviewState.ACCEPTED,
        )
        Movie.objects.create(
            tmdb_id=candidate.tmdb_id, content_type=ContentType.MOVIE, title="Unrelated control",
        )
        country, _ = Country.objects.get_or_create(code="IT", defaults={"name": "Italy"})
        run = SyncRun.objects.create(provider=self.provider, source=self.source, country=country)
        SyncCursor.objects.create(
            provider=self.provider, source=self.source, country=country, cursor="control",
        )
        offer = Offer.objects.create(
            provider=self.provider, country=country, source=self.source, sync_run=run,
            content_type=ContentType.MOVIE, tmdb_id=candidate.tmdb_id,
            offer_type=OfferType.RENT, provider_content_id=content.provider_content_id,
        )
        slots = dict(
            source=self.source, offer_identity=offer.identity, provider_slug=self.provider.slug,
            country_code=country.code, content_type=ContentType.MOVIE, tmdb_id=candidate.tmdb_id,
            offer_type=OfferType.RENT, provider_content_id=content.provider_content_id,
        )
        OfferEvidence.objects.create(**slots)
        OfferPrice.objects.create(amount=Decimal("3.99"), currency="EUR", **slots)
        TmdbDetailsCache.objects.create(
            tmdb_id=candidate.tmdb_id, content_type=ContentType.MOVIE, details={"control": True},
        )
        TmdbSearchCache.objects.create(query="control", content_type=ContentType.MOVIE)

    @staticmethod
    def _snapshot():
        return {
            model.__name__: list(model.objects.order_by("pk").values())
            for model in (
                Movie, MovieIdentityRevision, Source, ProviderContent, ProviderContentCandidate,
                ContentMapping, CandidateReviewAudit, Offer, OfferEvidence, OfferPrice,
                SyncRun, SyncCursor, TmdbDetailsCache, TmdbSearchCache,
            )
        }

    # -- calls ------------------------------------------------------------

    @staticmethod
    def _details(tmdb_id):
        return {
            "tmdb_id": tmdb_id, "content_type": ContentType.MOVIE,
            "title": f"Synthetic verified {tmdb_id}", "year": 2024,
        }

    def _service(self, action, content_pk, tmdb_id):
        if action == "accept":
            return CandidateAcceptanceService().accept(
                provider_content_id=content_pk, tmdb_id=tmdb_id, reason="Synthetic review",
                expected_revision=None, has_expected_revision=True,
            )
        return CandidateRejectionService().reject(
            provider_content_id=content_pk, tmdb_id=tmdb_id, reason="Synthetic review",
        )

    def _post(self, action, content_pk, tmdb_id):
        payload = {"reason": "Synthetic review"}
        if action == "accept":
            payload["expected_revision"] = None
        response = self.client.post(
            f"/api/admin/provider-content/{content_pk}/candidates/{tmdb_id}/{action}/",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_OPERATOR_ROLE="admin",
        )
        return response.status_code, response.json()

    def _expected(self, loss):
        if loss == "content":
            return (
                ProviderContent, "PROVIDER_CONTENT_NOT_FOUND",
                f"ProviderContent {self.content_pk} not found",
            )
        return (
            ProviderContentCandidate, "CANDIDATE_NOT_FOUND",
            f"Candidate TMDb {self.tmdb_id} not found for ProviderContent {self.content_pk}",
        )

    # -- the seam ---------------------------------------------------------

    @contextmanager
    def _delete_after_preflight(self, action, loss, *, replace=False):
        """Commit a real deletion between preflight and the original barrier.

        The hooks only record. Assertions happen after the call, because the
        view's catch-all would turn a failing assertion here into a 500.
        """
        trace = _SqlTrace()
        seam = {"trace": trace, "calls": [], "error": None}

        def delete_target(**call):
            seam["calls"].append(call)
            if len(seam["calls"]) > 1:
                return
            seam["mark"] = len(trace.statements)
            seam["autocommit"] = connection.get_autocommit()
            seam["atomic"] = connection.in_atomic_block
            trace.paused = True
            try:
                seam["present_before"] = (
                    ProviderContent.objects.filter(pk=self.content_pk).exists(),
                    ProviderContentCandidate.objects.filter(pk=self.candidate_pk).exists(),
                )
                model, pk = (
                    (ProviderContent, self.content_pk) if loss == "content"
                    else (ProviderContentCandidate, self.candidate_pk)
                )
                _, deleted = model.objects.filter(pk=pk).delete()
                seam["deleted"] = {label: count for label, count in deleted.items() if count}
                if replace:
                    seam["replacement_pk"] = self._candidate(self.content, self.tmdb_id).pk
                seam["snapshot"] = self._snapshot()
            except Exception as exc:
                seam["error"] = exc
                raise
            finally:
                trace.paused = False

        def get_details(gateway, tmdb_id, content_type=None, authorize_network=None):
            delete_target(
                tmdb_id=tmdb_id, content_type=content_type, authorize_network=authorize_network,
            )
            return self._details(tmdb_id)

        original_writer_barrier = candidate_acceptance.writer_barrier

        @contextmanager
        def before_reject_barrier(operation):
            delete_target(operation=operation)
            with original_writer_barrier(operation):
                yield

        if action == "accept":
            seam_patch = patch.object(TMDbCandidateGateway, "get_details", new=get_details)
        else:
            seam_patch = patch.object(candidate_acceptance, "writer_barrier", new=before_reject_barrier)
        with seam_patch, connection.execute_wrapper(trace):
            yield seam

    def _assert_seam(self, action, loss, seam):
        self.assertIsNone(seam["error"])
        self.assertEqual(len(seam["calls"]), 1, "the post-preflight seam must run exactly once")
        expected_call = (
            {"tmdb_id": self.tmdb_id, "content_type": ContentType.MOVIE, "authorize_network": False}
            if action == "accept" else {"operation": BARRIER_OPERATION[action]}
        )
        self.assertEqual(seam["calls"][0], expected_call)
        self.assertEqual((seam["autocommit"], seam["atomic"]), (True, False))
        self.assertEqual(seam["present_before"], (True, True))
        self.assertEqual(
            seam["deleted"],
            {ProviderContent._meta.label: 1, ProviderContentCandidate._meta.label: 1}
            if loss == "content" else {ProviderContentCandidate._meta.label: 1},
        )

        statements = seam["trace"].statements
        preflight, after = statements[:seam["mark"]], statements[seam["mark"]:]
        self.assertEqual(
            [s.kind for s in preflight],
            [f"select:{CONTENT_TABLE}", f"select:{CANDIDATE_TABLE}"],
        )
        # Exact statement list: for accept the movie, which does not exist here,
        # then one locked get per original pk in order, the target row really
        # absent, and no mapping lock, DML or reselection.
        locks = [(f"lock:{CONTENT_TABLE}", (self.content_pk,), 0)]
        if loss == "candidate":
            locks = [
                (f"lock:{CONTENT_TABLE}", (self.content_pk,), 1),
                (f"lock:{CANDIDATE_TABLE}", (self.candidate_pk,), 0),
            ]
        if action == "accept":
            locks.insert(0, (f"lock:{Movie._meta.db_table}", (ContentType.MOVIE, self.tmdb_id), 0))
        self.assertEqual(
            [s.kind for s in after],
            ["barrier-acquire", *[kind for kind, _, _ in locks], "barrier-release"],
        )
        self.assertEqual([(s.kind, s.params, s.rowcount) for s in after[1:-1]], locks)
        self.assertEqual([s.atomic for s in after], [False, *[True] * len(locks), False])

    def _assert_released(self):
        self.assertTrue(connection.get_autocommit())
        self.assertFalse(connection.in_atomic_block)
        self.assertEqual(getattr(write_barrier._barrier_state, "depth", 0), 0)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_locks "
                "WHERE locktype = 'advisory' AND pid = pg_backend_pid()"
            )
            self.assertEqual(cursor.fetchone()[0], 0)

    def _assert_no_network(self):
        for blocker in self.network:
            blocker.assert_not_called()

    def _sequential(self, action, loss, call):
        """Repeat against the now-absent target: preflight only, no gateway."""
        trace = _SqlTrace()
        with patch.object(TMDbCandidateGateway, "get_details") as details:
            with connection.execute_wrapper(trace):
                result = call()
        details.assert_not_called()
        expected = [f"select:{CONTENT_TABLE}"]
        if loss == "candidate":
            expected.append(f"select:{CANDIDATE_TABLE}")
        self.assertEqual([s.kind for s in trace.statements], expected)
        return result

    def _followup(self, action, call):
        """The barrier and connection stay usable for a normal success."""
        tmdb_id = self.followup_candidate.tmdb_id
        with patch.object(TMDbCandidateGateway, "get_details", return_value=self._details(tmdb_id)):
            result = call(action, self.followup_content.pk, tmdb_id)
        self._assert_released()
        return result

    # -- stale target: service --------------------------------------------

    def _check_service(self, action, loss):
        model, code, message = self._expected(loss)
        raised = None
        with self._delete_after_preflight(action, loss) as seam:
            try:
                self._service(action, self.content_pk, self.tmdb_id)
            except Exception as exc:  # classified below
                raised = exc

        self._assert_seam(action, loss, seam)
        self._assert_released()
        self.assertEqual(self._snapshot(), seam["snapshot"])

        # Holds before and after the fix: the underlying failure is the real
        # model exception raised out of the service's locked get.
        original = raised.__cause__ if isinstance(raised, CandidateAcceptanceError) else raised
        self.assertIs(type(original), model.DoesNotExist, repr(raised))
        self.assertIn(
            candidate_acceptance.__file__,
            [frame.filename for frame in traceback.extract_tb(original.__traceback__)],
        )

        def repeat():
            with self.assertRaises(CandidateAcceptanceError) as caught:
                self._service(action, self.content_pk, self.tmdb_id)
            return caught.exception

        sequential = self._sequential(action, loss, repeat)
        self.assertEqual(
            (sequential.code, sequential.status_code, sequential.message, sequential.extra),
            (code, 404, message, {}),
        )
        self.assertEqual(self._snapshot(), seam["snapshot"])
        followup = self._followup(action, self._service)
        self.assertEqual(followup["status"], f"{action}ed")
        self._assert_no_network()

        self.assertIsInstance(
            raised, CandidateAcceptanceError,
            f"expected a controlled 404; service raised {type(original).__qualname__}",
        )
        self.assertEqual(
            (raised.code, raised.status_code, raised.message, raised.extra),
            (code, 404, message, {}),
        )

    def test_service_accept_content_deleted_after_preflight(self):
        self._check_service("accept", "content")

    def test_service_accept_candidate_deleted_after_preflight(self):
        self._check_service("accept", "candidate")

    def test_service_reject_content_deleted_after_preflight(self):
        self._check_service("reject", "content")

    def test_service_reject_candidate_deleted_after_preflight(self):
        self._check_service("reject", "candidate")

    # -- stale target: endpoint -------------------------------------------

    def _check_endpoint(self, action, loss, *, replace=False):
        model, code, message = self._expected(loss)
        expected = (404, {"error": message, "code": code})
        view_logger = candidate_admin_views.logger
        with patch.object(view_logger, "exception", wraps=view_logger.exception) as log:
            with self._delete_after_preflight(action, loss, replace=replace) as seam:
                raced = self._post(action, self.content_pk, self.tmdb_id)

        self._assert_seam(action, loss, seam)
        self._assert_released()
        self.assertEqual(self._snapshot(), seam["snapshot"])
        unexpected = [entry.args[1] for entry in log.call_args_list]
        for exc in unexpected:
            self.assertIs(type(exc), model.DoesNotExist, repr(exc))

        if replace:
            # The same typed identity now exists under a new pk. Snapshot and
            # lock parameters above show it was neither touched nor selected.
            self.assertNotEqual(seam["replacement_pk"], self.candidate_pk)
            self.assertTrue(
                ProviderContentCandidate.objects.filter(pk=seam["replacement_pk"]).exists()
            )
        else:
            sequential = self._sequential(
                action, loss, lambda: self._post(action, self.content_pk, self.tmdb_id),
            )
            self.assertEqual(sequential, expected)
            self.assertEqual(self._snapshot(), seam["snapshot"])

        status, followup = self._followup(action, self._post)
        self.assertEqual((status, followup["status"]), (200, f"{action}ed"))
        self._assert_no_network()

        self.assertEqual(raced, expected)
        self.assertEqual(unexpected, [])

    def test_endpoint_accept_content_deleted_after_preflight(self):
        self._check_endpoint("accept", "content")

    def test_endpoint_accept_candidate_deleted_after_preflight(self):
        self._check_endpoint("accept", "candidate")

    def test_endpoint_reject_content_deleted_after_preflight(self):
        self._check_endpoint("reject", "content")

    def test_endpoint_reject_candidate_deleted_after_preflight(self):
        self._check_endpoint("reject", "candidate")

    def test_endpoint_accept_does_not_reselect_a_replacement_candidate(self):
        self._check_endpoint("accept", "candidate", replace=True)

    def test_endpoint_reject_does_not_reselect_a_replacement_candidate(self):
        self._check_endpoint("reject", "candidate", replace=True)

    # -- later exceptions stay unexpected ----------------------------------

    def _check_later_exceptions(self, action, boundary):
        """``boundary`` patches a helper that runs after the locked reads."""
        for sentinel_type in (
            RuntimeError, ProviderContent.DoesNotExist, ProviderContentCandidate.DoesNotExist,
        ):
            for entry in ("service", "endpoint"):
                with self.subTest(exception=sentinel_type.__qualname__, entry=entry):
                    sentinel = sentinel_type("sensitive-synthetic-sentinel")
                    before = self._snapshot()
                    with patch.object(
                        TMDbCandidateGateway, "get_details",
                        return_value=self._details(self.tmdb_id),
                    ), boundary(sentinel) as observed:
                        if entry == "service":
                            with self.assertRaises(sentinel_type) as caught:
                                self._service(action, self.content_pk, self.tmdb_id)
                            self.assertIs(caught.exception, sentinel)
                        else:
                            self.assertEqual(
                                self._post(action, self.content_pk, self.tmdb_id),
                                (500, {"error": INTERNAL_ERROR[action], "code": "INTERNAL_ERROR"}),
                            )
                    # The mutation was visible in-transaction, then rolled back.
                    self.assertEqual(observed, [(True, True)])
                    self.assertEqual(self._snapshot(), before)
                    self._assert_released()
        self._assert_no_network()

    def test_accept_later_exception_is_not_translated_and_rolls_back(self):
        real_enrich = candidate_acceptance.safe_enrich_or_create_movie

        @contextmanager
        def boundary(sentinel):
            observed = []

            def create_then_fail(**kwargs):
                movie = real_enrich(**kwargs)
                observed.append(
                    (connection.in_atomic_block, Movie.objects.filter(pk=movie.pk).exists())
                )
                raise sentinel

            with patch.object(candidate_acceptance, "safe_enrich_or_create_movie", new=create_then_fail):
                yield observed

        self._check_later_exceptions("accept", boundary)

    def test_reject_later_exception_is_not_translated_and_rolls_back(self):
        @contextmanager
        def boundary(sentinel):
            observed = []

            def fail_after_candidate_update(**kwargs):
                observed.append((
                    connection.in_atomic_block,
                    ProviderContentCandidate.objects.filter(
                        pk=self.candidate_pk, review_state=CandidateReviewState.REJECTED,
                    ).exists(),
                ))
                raise sentinel

            with patch.object(CandidateReviewAudit.objects, "create", new=fail_after_candidate_update):
                yield observed

        self._check_later_exceptions("reject", boundary)

    # -- preserved conflicts ------------------------------------------------

    def _check_conflict(self, action, code, extra):
        before = self._snapshot()
        with patch.object(
            TMDbCandidateGateway, "get_details", return_value=self._details(self.tmdb_id),
        ):
            with self.assertRaises(CandidateAcceptanceError) as caught:
                self._service(action, self.content_pk, self.tmdb_id)
            status, body = self._post(action, self.content_pk, self.tmdb_id)
        error = caught.exception
        self.assertEqual((error.code, error.status_code, error.extra), (code, 409, extra))
        self.assertEqual((status, body), (409, {"error": error.message, "code": code, **extra}))
        self.assertEqual(self._snapshot(), before)
        self._assert_released()
        self._assert_no_network()

    def _map_target(self, match_method):
        ContentMapping.objects.create(
            provider=self.provider, source=self.source, content=self.content,
            provider_content_id=self.content.provider_content_id,
            content_type=ContentType.MOVIE, tmdb_id=self.tmdb_id,
            match_method=match_method, revision=1,
        )

    def test_accept_stale_revision_stays_409(self):
        self._map_target(MatchMethod.TITLE_YEAR)
        self._check_conflict(
            "accept", "STALE_MAPPING_REVISION",
            {"expected_revision": None, "current_revision": 1},
        )

    def test_reject_accepted_candidate_stays_409(self):
        ProviderContentCandidate.objects.filter(pk=self.candidate_pk).update(
            review_state=CandidateReviewState.ACCEPTED,
        )
        self._check_conflict("reject", "CORRECTION_AUTHORIZATION_REQUIRED", {})

    def test_reject_manually_mapped_candidate_stays_409(self):
        self._map_target(MatchMethod.MANUAL)
        self._check_conflict("reject", "CORRECTION_AUTHORIZATION_REQUIRED", {})
