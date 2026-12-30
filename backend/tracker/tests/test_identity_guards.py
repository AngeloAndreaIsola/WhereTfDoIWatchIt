"""Regression tests for #112 — canonical identity guards.

Reproduces the original failure pattern (wrong title persisted on a trusted
TMDb identity, PK 830 / TMDb 164) and pins the preventive semantics:
typed lookups, override labeling, display title preservation, relink conflict
validation, and durable identity audits. Offline fixtures only.
"""

from io import StringIO
from unittest.mock import patch
from types import SimpleNamespace

from django.core.management import call_command
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from tracker.models import (
    Availability, LanguageEntry, LanguageInfo, Movie, MovieIdentityAudit, MovieIdentityRevision, RefreshRequest,
    RefreshRequestOutcome, RefreshRequestStatus, Region, WatchlistItem,
)
from tracker.services.enrichment import (
    MetadataPublicationConflict, PublicationOutcome, capture_publication_snapshot,
    enrich_movie_from_tmdb, resolve_or_create_movie, sync_movie_fields,
)
from tracker.services.identity_revisions import (
    capture_current_revision, current_revision, current_revision_id, retire_current_revision,
)
from tracker.services.refresh_requests import request_availability_refresh
from availability.services.refresh import AvailabilityRefreshService, RefreshIdentityChanged
from tracker.services.tmdb import TMDbItem
from availability.services.candidate_acceptance import safe_enrich_or_create_movie


def _details(tmdb_id, title, year, content_type="movie", overview=""):
    return TMDbItem(
        tmdb_id=tmdb_id, title=title, year=year, content_type=content_type, overview=overview
    )


def _sync(movie, details):
    return sync_movie_fields(movie, details, snapshot=capture_publication_snapshot(movie))


def _state(movie):
    return {field.attname: getattr(movie, field.attname) for field in Movie._meta.concrete_fields}


class EnrichmentIdentityTests(TestCase):
    def test_enrichment_leaves_pk_830_display_title_for_guarded_repair(self):
        # The reported corruption: TMDb 164 (Breakfast at Tiffany's) carrying
        # the title "Natural Born Killers" while other metadata is correct.
        movie = Movie.objects.create(
            pk=830, tmdb_id=164, title="Natural Born Killers", year=1961, content_type="movie",
            overview="Holly Golightly is an eccentric New York City playgirl...",
        )
        outcome = _sync(
            movie, _details(164, "Breakfast at Tiffany's", 1961, overview="Holly Golightly...")
        )
        self.assertIs(outcome, PublicationOutcome.UPDATED)
        movie.refresh_from_db()
        self.assertEqual(movie.title, "Natural Born Killers")
        self.assertEqual(movie.canonical_title, "Breakfast at Tiffany's")
        self.assertFalse(movie.title_is_override)
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_flagged_override_survives_enrichment(self):
        movie = Movie.objects.create(
            tmdb_id=164, title="Mon petit déjeuner chez Tiffany", year=1961,
            title_is_override=True,
        )
        _sync(movie, _details(164, "Breakfast at Tiffany's", 1961))
        movie.refresh_from_db()
        self.assertEqual(movie.title, "Mon petit déjeuner chez Tiffany")
        self.assertEqual(movie.canonical_title, "Breakfast at Tiffany's")
        self.assertTrue(movie.title_is_override)

    def test_sync_idempotent(self):
        movie = Movie.objects.create(tmdb_id=164, title="Breakfast at Tiffany's", year=1961)
        d = _details(164, "Breakfast at Tiffany's", 1961)
        self.assertIs(_sync(movie, d), PublicationOutcome.UPDATED)  # canonical_title first recorded
        self.assertIs(_sync(movie, d), PublicationOutcome.UNCHANGED)

    @patch("tracker.services.enrichment.TMDbClient")
    def test_resolve_or_create_preserves_override(self, mock_cls):
        movie = Movie.objects.create(
            tmdb_id=680, title="My Pulp Fiction", year=1994, title_is_override=True
        )
        mock_cls.return_value.details.return_value = _details(680, "Pulp Fiction", 1994)
        resolved = resolve_or_create_movie(680)
        self.assertEqual(resolved.pk, movie.pk)
        self.assertEqual(resolved.title, "My Pulp Fiction")
        self.assertEqual(resolved.canonical_title, "Pulp Fiction")

    @patch("tracker.services.enrichment.TMDbClient")
    def test_reresolution_preserves_legacy_titles_with_unknown_provenance(self, mock_cls):
        mock_cls.return_value.details.return_value = _details(164, "Breakfast at Tiffany's", 1961)
        for legacy_title in ("My Audrey Hepburn Pick", "Diamants sur canapé"):
            with self.subTest(legacy_title=legacy_title):
                movie, _ = Movie.objects.update_or_create(
                    tmdb_id=164, content_type="movie",
                    defaults={"title": legacy_title, "canonical_title": "", "year": 1961},
                )
                self.assertFalse(movie.title_is_override)
                for _ in range(2):
                    resolved = resolve_or_create_movie(164)
                    resolved.refresh_from_db()
                    self.assertEqual(resolved.pk, movie.pk)
                    self.assertEqual(resolved.title, legacy_title)
                    self.assertEqual(resolved.canonical_title, "Breakfast at Tiffany's")
                    self.assertFalse(resolved.title_is_override)


def _relink(movie_pk, tmdb_id):
    """Change ownership through the revision lifecycle, as a relink would."""
    with transaction.atomic():
        row = Movie.objects.select_for_update().get(pk=movie_pk)
        retire_current_revision(row)
        row.tmdb_id = tmdb_id
        row.save(update_fields=["tmdb_id"])
        capture_current_revision(row)


class MetadataPublicationFenceTests(TransactionTestCase):
    """Delayed TMDb results publish only into the ownership they were fetched for."""

    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=999, title="Placeholder")

    def _fetch(self, *relinks, details=None):
        """A provider fetch during which the Movie is relinked to each id in turn."""
        def fetch(tmdb_id, content_type="movie"):
            # No transaction or row lock may be held across the network.
            self.assertFalse(connection.in_atomic_block)
            for target in relinks:
                _relink(self.movie.pk, target)
            return details or _details(999, "Fetched", 2001, overview="Fetched overview")
        return fetch

    def assert_unpublished(self):
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.overview, "")
        self.assertEqual(self.movie.canonical_title, "")
        self.assertIsNone(self.movie.year)

    @patch("tracker.services.enrichment.TMDbClient")
    def test_unchanged_identity_publishes(self, mock_cls):
        mock_cls.return_value.details.side_effect = self._fetch()

        self.assertTrue(enrich_movie_from_tmdb(self.movie))

        self.movie.refresh_from_db()
        self.assertEqual(self.movie.overview, "Fetched overview")

    @patch("tracker.services.enrichment.TMDbClient")
    def test_relink_during_fetch_rejects_result(self, mock_cls):
        old_revision = current_revision(self.movie)
        mock_cls.return_value.details.side_effect = self._fetch(164)

        self.assertFalse(enrich_movie_from_tmdb(self.movie))

        self.assert_unpublished()
        self.assertEqual(self.movie.tmdb_id, 164)
        old_revision.refresh_from_db()
        self.assertIsNotNone(old_revision.retired_at)

    @patch("tracker.services.enrichment.TMDbClient")
    def test_aba_relink_during_fetch_rejects_result(self, mock_cls):
        old_revision = current_revision(self.movie)
        mock_cls.return_value.details.side_effect = self._fetch(164, 999)

        self.assertFalse(enrich_movie_from_tmdb(self.movie))

        self.assert_unpublished()
        self.assertEqual(self.movie.tmdb_id, 999)
        self.assertNotEqual(current_revision_id(self.movie.pk), old_revision.pk)

    @patch("tracker.services.enrichment.TMDbClient")
    def test_wrong_typed_details_are_rejected(self, mock_cls):
        for details in (
            _details(998, "Other id", 2001, overview="Wrong"),
            _details(999, "Other type", 2001, content_type="series", overview="Wrong"),
        ):
            with self.subTest(tmdb_id=details.tmdb_id, content_type=details.content_type):
                mock_cls.return_value.details.side_effect = self._fetch(details=details)
                self.assertFalse(enrich_movie_from_tmdb(self.movie))
                self.assertIs(_sync(self.movie, details), PublicationOutcome.FAILED)
                self.assert_unpublished()

    @patch("tracker.services.enrichment.TMDbClient")
    def test_retired_ownership_without_successor_fails_closed(self, mock_cls):
        retire_current_revision(self.movie)

        self.assertFalse(enrich_movie_from_tmdb(self.movie))

        mock_cls.return_value.details.assert_not_called()
        self.assertIsNone(current_revision_id(self.movie.pk))
        self.assert_unpublished()

    @patch("tracker.services.enrichment.TMDbClient")
    def test_stale_instance_is_not_fetched_or_published(self, mock_cls):
        snapshot = capture_publication_snapshot(self.movie)
        _relink(self.movie.pk, 164)

        self.assertFalse(enrich_movie_from_tmdb(self.movie))
        details = _details(999, "Fetched", 2001, overview="Old")
        self.assertIs(_sync(self.movie, details), PublicationOutcome.FAILED)
        self.assertIs(
            sync_movie_fields(self.movie, details, snapshot=snapshot), PublicationOutcome.STALE_SKIPPED,
        )

        mock_cls.return_value.details.assert_not_called()
        self.assert_unpublished()

    def test_failed_capture_is_not_treated_as_unfenced(self):
        details = _details(999, "Fetched", 2001, overview="Fetched overview")

        before = _state(self.movie)

        self.assertIs(
            sync_movie_fields(self.movie, details, snapshot=None), PublicationOutcome.FAILED,
        )
        with self.assertRaises(TypeError):
            sync_movie_fields(self.movie, details)
        with self.assertRaises(TypeError):
            bool(PublicationOutcome.STALE_SKIPPED)

        self.assertEqual(_state(self.movie), before)
        self.assert_unpublished()

    def test_stale_snapshot_neither_publishes_nor_mutates_caller(self):
        details = _details(999, "Fetched", 2001, overview="Fetched overview")
        for tmdb_id, targets in ((2000, (2001,)), (3000, (3001, 3000))):  # A->B, ABA
            with self.subTest(targets=targets):
                movie = Movie.objects.create(tmdb_id=tmdb_id, content_type="series", title="Series")
                series = _details(tmdb_id, "Fetched", 2001, content_type="series", overview="Old")
                snapshot = capture_publication_snapshot(movie)
                before = _state(movie)
                for target in targets:
                    _relink(movie.pk, target)

                self.assertIs(
                    sync_movie_fields(movie, series, snapshot=snapshot),
                    PublicationOutcome.STALE_SKIPPED,
                )

                self.assertEqual(_state(movie), before)
                self.assertEqual(Movie.objects.get(pk=movie.pk).overview, "")
        # A snapshot is bound to one row.
        other = Movie.objects.create(tmdb_id=1000, title="Other")
        self.assertIs(
            sync_movie_fields(other, details, snapshot=capture_publication_snapshot(self.movie)),
            PublicationOutcome.FAILED,
        )

    @patch("tracker.services.enrichment.TMDbClient")
    def test_non_default_alias_is_rejected_before_any_access(self, mock_cls):
        snapshot = capture_publication_snapshot(self.movie)
        details = _details(999, "Fetched", 2001, overview="Fetched overview")
        for alias in ("replica", None):
            with self.subTest(alias=alias):
                self.movie._state.db = alias
                with self.assertNumQueries(0):
                    self.assertIsNone(capture_publication_snapshot(self.movie))
                    self.assertFalse(enrich_movie_from_tmdb(self.movie))
                    self.assertIs(
                        sync_movie_fields(self.movie, details, snapshot=snapshot),
                        PublicationOutcome.FAILED,
                    )
        mock_cls.return_value.details.assert_not_called()

    @patch("tracker.services.enrichment.TMDbClient")
    def test_edits_made_during_fetch_are_kept(self, mock_cls):
        def fetch(tmdb_id, content_type="movie"):
            Movie.objects.filter(pk=self.movie.pk).update(
                overview="Edited", poster_path="/custom.jpg",
                title="My title", title_is_override=True,
            )
            return TMDbItem(
                tmdb_id=999, title="Fetched", year=2001, content_type="movie",
                overview="Provider", poster_path="/provider.jpg",
            )
        mock_cls.return_value.details.side_effect = fetch

        self.assertTrue(enrich_movie_from_tmdb(self.movie))

        for movie in (self.movie, Movie.objects.get(pk=self.movie.pk)):
            self.assertEqual(
                (movie.overview, movie.poster_path, movie.title, movie.title_is_override, movie.year),
                ("Edited", "/custom.jpg", "My title", True, 2001),
            )

    def test_existing_poster_is_not_overwritten(self):
        Movie.objects.filter(pk=self.movie.pk).update(poster_path="/custom.jpg")
        details = TMDbItem(
            tmdb_id=999, title="Fetched", year=2001, content_type="movie", poster_path="/provider.jpg",
        )

        self.assertIs(_sync(self.movie, details), PublicationOutcome.UPDATED)

        self.assertEqual(self.movie.poster_path, "/custom.jpg")

    @patch("tracker.services.enrichment.TMDbClient")
    def test_resolve_rejects_wrong_identity_before_creating(self, mock_cls):
        count = Movie.objects.count()
        for tmdb_id, content_type in ((True, "movie"), (0, "movie"), (-1, "movie"), ("5", "movie"), (5, "tv")):
            with self.subTest(tmdb_id=tmdb_id, content_type=content_type):
                with self.assertRaises(ValueError):
                    resolve_or_create_movie(tmdb_id, content_type=content_type)
        mock_cls.return_value.details.assert_not_called()
        for details in (_details(556, "Other id", 2001), _details(555, "Other type", 2001, "series")):
            with self.subTest(details=details):
                mock_cls.return_value.details.return_value = details
                with self.assertRaises(MetadataPublicationConflict):
                    resolve_or_create_movie(555)
        self.assertEqual(Movie.objects.count(), count)

    @patch("tracker.services.enrichment.TMDbClient")
    def test_resolve_does_not_publish_into_row_that_appeared_during_fetch(self, mock_cls):
        def fetch(tmdb_id, content_type="movie"):
            Movie.objects.create(tmdb_id=555, title="Appeared")
            return _details(555, "Fetched", 2001, overview="Fetched overview")
        mock_cls.return_value.details.side_effect = fetch

        movie = resolve_or_create_movie(555)

        movie.refresh_from_db()
        self.assertEqual((movie.title, movie.overview, movie.year), ("Appeared", "", None))
        self.assertFalse(MovieIdentityRevision.objects.filter(movie=movie).exists())

    def test_link_rejects_aba_result(self):
        with patch("tracker.views.TMDbClient") as mock_cls:
            mock_cls.return_value.details.side_effect = self._fetch(164, 999)
            response = APIClient().post(
                f"/api/movie/{self.movie.pk}/link-tmdb/",
                data={"tmdb_id": 999, "title": "My Alias"}, format="json",
            )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "STALE_TITLE_IDENTITY")
        self.assertIs(response.json()["retryable"], True)
        self.assert_unpublished()
        self.assertEqual(self.movie.title, "Placeholder")
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_link_keeps_override_and_poster_set_during_fetch(self):
        def fetch(tmdb_id, content_type="movie"):
            Movie.objects.filter(pk=self.movie.pk).update(
                title="My title", title_is_override=True, poster_path="/custom.jpg",
            )
            return TMDbItem(
                tmdb_id=999, title="Fetched", year=2001, content_type="movie",
                poster_path="/provider.jpg",
            )
        with patch("tracker.views.TMDbClient") as mock_cls:
            mock_cls.return_value.details.side_effect = fetch
            response = APIClient().post(
                f"/api/movie/{self.movie.pk}/link-tmdb/", data={"tmdb_id": 999}, format="json",
            )

        self.assertEqual(response.status_code, 200, response.content)
        self.movie.refresh_from_db()
        self.assertEqual(
            (self.movie.title, self.movie.title_is_override, self.movie.poster_path, self.movie.year),
            ("My title", True, "/custom.jpg", 2001),
        )

    @patch("tracker.services.enrichment.TMDbClient")
    def test_resolve_existing_movie_rejects_aba_result(self, mock_cls):
        for targets in ((164, 999), (164,)):
            with self.subTest(targets=targets):
                mock_cls.return_value.details.side_effect = self._fetch(*targets)

                with self.assertRaises(MetadataPublicationConflict) as caught:
                    resolve_or_create_movie(999)

                self.assertIs(caught.exception.outcome, PublicationOutcome.STALE_SKIPPED)
                self.assertEqual(Movie.objects.count(), 1)
                self.assert_unpublished()

    @patch("tracker.management.commands.backfill_movie_metadata.TMDbClient")
    def test_backfill_rejects_aba_result(self, mock_cls):
        mock_cls.is_configured.return_value = True
        mock_cls.return_value.details.side_effect = self._fetch(164, 999)
        out = StringIO()

        call_command("backfill_movie_metadata", "--delay", "0", stdout=out, stderr=StringIO())

        mock_cls.return_value.details.assert_called_once()
        # failed=0: the relinks ran, rather than erroring inside the command's fetch handler.
        self.assertIn("updated=0 failed=0 stale=1", out.getvalue())
        self.assert_unpublished()


class UpdateMovieGuardTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.movie = Movie.objects.create(tmdb_id=164, title="Breakfast at Tiffany's", year=1961)

    def test_title_edit_flags_override_and_audits(self):
        resp = self.client.patch(
            "/api/movie/164/", data={"title": "Diamond Breakfast"}, content_type="application/json"
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Diamond Breakfast")
        self.assertTrue(self.movie.title_is_override)
        self.assertEqual(self.movie.canonical_title, "")  # manual edit is not canonical evidence
        audit = MovieIdentityAudit.objects.get(movie=self.movie)
        self.assertEqual(audit.operation, "update")
        self.assertEqual(audit.provenance, "manual_api")
        self.assertEqual(audit.changes["title"], {"old": "Breakfast at Tiffany's", "new": "Diamond Breakfast"})
        self.assertIsNotNone(audit.created_at)

    def test_empty_title_rejected(self):
        resp = self.client.patch("/api/movie/164/", data={"title": "   "}, content_type="application/json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(MovieIdentityAudit.objects.count(), 0)

    def test_noop_edit_creates_no_audit(self):
        resp = self.client.patch(
            "/api/movie/164/", data={"title": "Breakfast at Tiffany's"}, content_type="application/json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(MovieIdentityAudit.objects.count(), 0)

    def test_poster_edit_audited(self):
        resp = self.client.patch("/api/movie/164/", data={"poster_path": "/new.jpg"}, content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        audit = MovieIdentityAudit.objects.get()
        self.assertEqual(audit.changes["poster_path"]["new"], "/new.jpg")

    def test_identity_audit_survives_movie_deletion(self):
        response = self.client.patch("/api/movie/164/", data={"title": "Local Alias"}, format="json")
        self.assertEqual(response.status_code, 200)
        movie_pk = self.movie.pk
        audit = MovieIdentityAudit.objects.get(movie=self.movie)
        audit_id = audit.pk
        self.movie.delete()

        retained = MovieIdentityAudit.objects.get(movie_pk=movie_pk)
        self.assertEqual(retained.pk, audit_id)
        self.assertIsNone(retained.movie_id)
        self.assertEqual(retained.operation, "update")
        self.assertEqual(retained.provenance, "manual_api")
        self.assertEqual(retained.changes, audit.changes)
        self.assertEqual(retained.created_at, audit.created_at)

    def test_ambiguous_tmdb_id_requires_content_type(self):
        Movie.objects.create(tmdb_id=164, title="TV Side", content_type="series")
        resp = self.client.patch("/api/movie/164/", data={"title": "X"}, content_type="application/json")
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(sorted(resp.json()["content_types"]), ["movie", "series"])
        self.assertEqual(resp.json()["code"], "CONTENT_TYPE_REQUIRED")
        self.assertIs(resp.json()["retryable"], False)
        resp = self.client.patch(
            "/api/movie/164/?content_type=series", data={"title": "TV Renamed"}, content_type="application/json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Movie.objects.get(content_type="series").title, "TV Renamed")
        self.assertEqual(Movie.objects.get(content_type="movie").title, "Breakfast at Tiffany's")


class LinkTmdbGuardTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_relink_cannot_clobber_existing_identity(self):
        # The genuine Natural Born Killers (TMDb 241) must survive an attempt
        # to relink the corrupted TMDb-164 row onto it.
        genuine = Movie.objects.create(tmdb_id=241, title="Natural Born Killers", year=1994)
        corrupted = Movie.objects.create(tmdb_id=164, title="Natural Born Killers", year=1961)
        with patch("tracker.views.TMDbClient") as mock_cls:
            mock_cls.return_value.details.return_value = _details(241, "Natural Born Killers", 1994)
            resp = self.client.post(
                f"/api/movie/{corrupted.pk}/link-tmdb/",
                data={"tmdb_id": 241}, content_type="application/json",
            )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.json()["existing_movie_id"], genuine.pk)
        self.assertEqual(resp.json()["code"], "TARGET_IDENTITY_CONFLICT")
        self.assertIs(resp.json()["retryable"], False)
        self.assertEqual((resp.json()["tmdb_id"], resp.json()["content_type"]), (241, "movie"))
        corrupted.refresh_from_db()
        genuine.refresh_from_db()
        self.assertEqual(corrupted.tmdb_id, 164)
        self.assertEqual(genuine.title, "Natural Born Killers")
        self.assertEqual(MovieIdentityAudit.objects.count(), 0)

    def test_same_identity_audited_with_override_title(self):
        movie = Movie.objects.create(tmdb_id=164, title="Placeholder", year=None)
        with patch("tracker.views.TMDbClient") as mock_cls:
            mock_cls.return_value.details.return_value = _details(164, "Breakfast at Tiffany's", 1961)
            resp = self.client.post(
                f"/api/movie/{movie.pk}/link-tmdb/",
                data={"tmdb_id": 164, "title": "My Alias"}, content_type="application/json",
            )
        self.assertEqual(resp.status_code, 200, resp.content)
        movie.refresh_from_db()
        self.assertEqual(movie.tmdb_id, 164)
        self.assertEqual(movie.title, "My Alias")
        self.assertTrue(movie.title_is_override)
        self.assertEqual(movie.canonical_title, "Breakfast at Tiffany's")
        audit = MovieIdentityAudit.objects.get(movie=movie)
        self.assertEqual(audit.operation, "link")
        self.assertNotIn("tmdb_id", audit.changes)
        self.assertEqual(audit.changes["title"]["new"], "My Alias")

    def test_sparse_same_identity_override_keeps_canonical_evidence_and_audits_only_changes(self):
        movie = Movie.objects.create(
            tmdb_id=164, title="Original", canonical_title="Known title", overview="Known synopsis",
        )
        with patch("tracker.views.TMDbClient") as mock_cls:
            mock_cls.return_value.details.return_value = _details(164, "", None)
            response = self.client.post(
                f"/api/movie/{movie.pk}/link-tmdb/",
                data={"tmdb_id": 164, "title": "My Alias"}, format="json",
            )
        self.assertEqual(response.status_code, 200, response.content)
        movie.refresh_from_db()
        self.assertEqual(movie.title, "My Alias")
        self.assertTrue(movie.title_is_override)
        self.assertEqual(movie.canonical_title, "Known title")
        self.assertEqual(movie.overview, "Known synopsis")
        self.assertEqual(MovieIdentityAudit.objects.get(movie=movie).changes, {
            "title": {"old": "Original", "new": "My Alias"},
            "title_override": {"old": False, "new": True},
        })

    def test_same_type_and_id_relink_preserves_availability_languages_and_requests(self):
        movie = Movie.objects.create(tmdb_id=164, title="Placeholder")
        region = Region.objects.create(provider="netflix", country="NL")
        offer = Availability.objects.create(movie=movie, region=region, offer_type="subscription")
        info = LanguageInfo.objects.create(movie=movie, region=region)
        audio = LanguageEntry.objects.create(language_info=info, kind="audio", language_code="EN")
        revision = current_revision(movie)
        pending = request_availability_refresh(
            movie, source="justwatch", country="NL", if_stale=False, source_configuration={},
        )
        request_before = RefreshRequest.objects.values().get(pk=pending.pk)
        with patch("tracker.views.TMDbClient") as mock_cls:
            mock_cls.return_value.details.return_value = _details(164, "Updated title", 1961)
            response = self.client.post(
                f"/api/movie/{movie.pk}/link-tmdb/",
                data={"tmdb_id": 164, "content_type": "movie"}, format="json",
            )
        self.assertEqual(response.status_code, 200, response.content)
        movie.refresh_from_db()
        self.assertEqual(movie.title, "Updated title")
        self.assertEqual(current_revision(movie).pk, revision.pk)
        self.assertEqual(Availability.objects.get(movie=movie, region=region), offer)
        self.assertEqual(LanguageInfo.objects.get(movie=movie, region=region), info)
        self.assertEqual(LanguageEntry.objects.get(language_info=info, kind="audio", language_code="EN"), audio)
        self.assertEqual(RefreshRequest.objects.values().get(pk=pending.pk), request_before)
        self.assertEqual(request_before["identity_revision_id"], revision.pk)
        self.assertEqual(request_before["status"], RefreshRequestStatus.PENDING)

    def test_disabled_relink_preserves_identity_and_queue(self):
        movie = Movie.objects.create(tmdb_id=999, title="Placeholder", year=None)
        old_revision = current_revision(movie)
        old_request = request_availability_refresh(
            movie, source="justwatch", country="NL", if_stale=False,
            source_configuration={},
        )
        historical_miss = RefreshRequest.objects.create(
            movie=movie, identity_revision=old_revision, source="justwatch", country="NL",
            status=RefreshRequestStatus.DONE,
            outcome=RefreshRequestOutcome.TITLE_NOT_FOUND,
        )

        with patch("tracker.views.TMDbClient") as mock_cls:
            mock_cls.return_value.details.return_value = _details(164, "Breakfast at Tiffany's", 1961)
            response = self.client.post(
                f"/api/movie/{movie.pk}/link-tmdb/", data={"tmdb_id": 164},
                content_type="application/json",
            )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "IDENTITY_RELINK_DISABLED")
        self.assertIs(response.json()["retryable"], False)
        movie.refresh_from_db()
        old_request.refresh_from_db()
        self.assertEqual(movie.tmdb_id, 999)
        self.assertEqual(old_request.status, RefreshRequestStatus.PENDING)
        self.assertEqual(current_revision(movie).pk, old_revision.pk)
        historical_miss.refresh_from_db()
        self.assertEqual(historical_miss.identity_revision_id, old_revision.pk)
        self.assertFalse(MovieIdentityAudit.objects.filter(movie=movie).exists())

    def test_inflight_old_identity_result_is_discarded_at_publication(self):
        movie = Movie.objects.create(tmdb_id=999, title="Placeholder", year=None)
        old_revision = current_revision(movie)
        old_id = movie.tmdb_id

        # Simulate the relink winning the row lock after fetch and before the
        # availability writer enters its publication transaction.
        old_revision.retired_at = old_revision.recorded_at
        old_revision.save(update_fields=["retired_at"])
        movie.tmdb_id = 164
        movie.save(update_fields=["tmdb_id"])
        current_revision(movie)

        service = AvailabilityRefreshService(source=SimpleNamespace(slug="justwatch"))
        with patch.object(service, "_persist_locked") as publish:
            with self.assertRaises(RefreshIdentityChanged):
                service._persist(
                    object(), tmdb_id=old_id,
                    identity_revision_id=old_revision.pk,
                    movie_id=movie.pk, content_type="movie",
                )
        publish.assert_not_called()

    def test_relink_without_override_uses_canonical_title_and_clears_flag(self):
        movie = Movie.objects.create(tmdb_id=164, title="Old Alias", title_is_override=True)
        with patch("tracker.views.TMDbClient") as mock_cls:
            mock_cls.return_value.details.return_value = _details(164, "Breakfast at Tiffany's", 1961)
            resp = self.client.post(
                f"/api/movie/{movie.pk}/link-tmdb/", data={"tmdb_id": 164}, content_type="application/json"
            )
        self.assertEqual(resp.status_code, 200)
        movie.refresh_from_db()
        self.assertEqual(movie.title, "Breakfast at Tiffany's")
        self.assertFalse(movie.title_is_override)

    def test_type_flip_with_availability_evidence_requires_confirmation(self):
        movie = Movie.objects.create(tmdb_id=164, title="Breakfast at Tiffany's", year=1961)
        region = Region.objects.create(provider="netflix", country="US")
        Availability.objects.create(movie=movie, region=region, offer_type="subscription")
        with patch("tracker.views.TMDbClient") as mock_cls:
            mock_cls.return_value.details.return_value = _details(164, "Some Series", 2020, content_type="series")
            resp = self.client.post(
                f"/api/movie/{movie.pk}/link-tmdb/",
                data={"tmdb_id": 164, "content_type": "series"}, content_type="application/json",
            )
            self.assertEqual(resp.status_code, 409)
            movie.refresh_from_db()
            self.assertEqual(movie.content_type, "movie")
            resp = self.client.post(
                f"/api/movie/{movie.pk}/link-tmdb/",
                data={"tmdb_id": 164, "content_type": "series", "confirm_type_change": True},
                content_type="application/json",
            )
            self.assertEqual(resp.status_code, 409, resp.content)
        movie.refresh_from_db()
        self.assertEqual(movie.content_type, "movie")
        self.assertFalse(MovieIdentityAudit.objects.filter(movie=movie).exists())


class RemoveWatchlistTypedTests(TestCase):
    def test_remove_ambiguous_requires_type(self):
        movie = Movie.objects.create(tmdb_id=100, title="Movie", content_type="movie")
        series = Movie.objects.create(tmdb_id=100, title="Series", content_type="series")
        WatchlistItem.objects.create(user_id=1, movie=movie, source="manual")
        WatchlistItem.objects.create(user_id=1, movie=series, source="manual")
        client = APIClient()
        resp = client.delete("/api/watchlist/remove/100/")
        self.assertEqual(resp.status_code, 409)
        self.assertNotIn("code", resp.json())  # the manual-edit codes stay on PATCH
        resp = client.delete("/api/watchlist/remove/100/?content_type=series")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(WatchlistItem.objects.count(), 1)
        self.assertEqual(WatchlistItem.objects.get().movie_id, movie.pk)


class VerifiedAcceptanceCanonicalTests(TestCase):
    def test_acceptance_records_canonical_title_and_preserves_override(self):
        movie = Movie.objects.create(
            tmdb_id=500, title="My Reservoir Dogs", year=1992, title_is_override=True
        )
        result = safe_enrich_or_create_movie(
            tmdb_id=500, verified_type="movie", details={"title": "Reservoir Dogs", "year": 1992}
        )
        self.assertEqual(result.pk, movie.pk)
        self.assertEqual(result.title, "My Reservoir Dogs")
        self.assertEqual(result.canonical_title, "Reservoir Dogs")

    def test_acceptance_fills_empty_title_only(self):
        movie = Movie.objects.create(tmdb_id=500, title="", year=None)
        result = safe_enrich_or_create_movie(
            tmdb_id=500, verified_type="movie", details={"title": "Reservoir Dogs"}
        )
        self.assertEqual(result.title, "Reservoir Dogs")
        self.assertEqual(result.canonical_title, "Reservoir Dogs")
