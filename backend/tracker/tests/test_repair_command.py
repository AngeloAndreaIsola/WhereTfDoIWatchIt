"""Tests for the guarded canonical-title repair command (#112 remediation tooling).

Dry-run default, exact-target confirmation, independent TMDb identity check,
override refusal, idempotency, and audit recording. Offline: TMDb mocked.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from unittest.mock import patch

import requests
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, OperationalError, connections, transaction
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.test.utils import CaptureQueriesContext

from tracker.models import (
    Movie, MovieIdentityAudit, MovieIdentityRevision, RefreshRequest, RefreshRequestStatus,
)
from tracker.services.enrichment import (
    PublicationOutcome, capture_publication_snapshot, sync_movie_fields,
)
from tracker.services.identity_revisions import (
    capture_current_revision, current_revision, retire_current_revision,
)
from tracker.services.tmdb import TMDbItem

CMD = "tracker.management.commands.repair_canonical_title.TMDbClient"


def _target_token(alias="default"):
    target = connections[alias].settings_dict
    return f"{target.get('NAME') or ''}@{target.get('HOST') or ''}"


def _tmdb_details(**overrides):
    return TMDbItem(**{
        "tmdb_id": 164,
        "title": "Breakfast at Tiffany's",
        "year": 1961,
        "content_type": "movie",
        **overrides,
    })


class RepairCanonicalTitleTests(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(
            tmdb_id=164, title="Natural Born Killers", year=1961, content_type="movie",
            overview="Holly Golightly is an eccentric New York City playgirl...",
        )

    def _run(self, *extra, error=None):
        out = StringIO()
        if error:
            with self.assertRaisesMessage(CommandError, error):
                call_command("repair_canonical_title", "--movie-id", str(self.movie.pk), *extra, stdout=out)
            return out.getvalue()
        call_command("repair_canonical_title", "--movie-id", str(self.movie.pk), *extra, stdout=out)
        return out.getvalue()

    def test_dry_run_is_default_and_writes_nothing(self):
        with patch(CMD) as mock_cls:
            payload = json.loads(self._run())
        mock_cls.assert_not_called()  # no live metadata call in dry run
        self.assertEqual(payload["status"], "dry_run")
        self.assertEqual(payload["before"]["title"], "Natural Born Killers")
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Natural Born Killers")
        self.assertEqual(MovieIdentityAudit.objects.count(), 0)

    def test_apply_requires_exact_confirmation(self):
        with patch(CMD) as mock_cls, self.assertNumQueries(0):
            self._run("--apply", "--confirm-target", "wrong@target", error="exact target token")
        mock_cls.assert_not_called()
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Natural Born Killers")

    def test_apply_repairs_title_and_audits(self):
        current_revision(self.movie, lock=True)
        genuine = Movie.objects.create(tmdb_id=241, title="Natural Born Killers", year=1994)
        series = Movie.objects.create(tmdb_id=164, content_type="series", title="Same-ID series")
        history = RefreshRequest.objects.create(movie=self.movie, status=RefreshRequestStatus.DONE)
        old_movie = Movie.objects.values().get(pk=self.movie.pk)
        other_titles = Movie.objects.filter(pk__in=(genuine.pk, series.pk)).order_by("pk").values()
        old_other_titles = list(other_titles)
        old_history = RefreshRequest.objects.values().get(pk=history.pk)
        with patch(CMD) as mock_cls:
            mock_cls.return_value.details.return_value = _tmdb_details()
            payload = json.loads(self._run("--apply", "--confirm-target", _target_token()))
        mock_cls.return_value.details.assert_called_once_with(164, content_type="movie")
        self.assertEqual(payload["status"], "repaired")
        self.assertEqual(payload["before"]["references"]["refresh_requests"], 1)
        self.assertEqual(
            Movie.objects.values().get(pk=self.movie.pk),
            {**old_movie, "title": "Breakfast at Tiffany's", "canonical_title": "Breakfast at Tiffany's"},
        )
        self.assertEqual(list(other_titles.all()), old_other_titles)
        self.assertEqual(RefreshRequest.objects.values().get(pk=history.pk), old_history)
        audit = MovieIdentityAudit.objects.get(movie=self.movie)
        self.assertEqual(audit.operation, "repair")
        self.assertEqual(audit.provenance, "guarded_repair")
        self.assertEqual(audit.changes, {
            "title": {"old": "Natural Born Killers", "new": "Breakfast at Tiffany's"},
            "canonical_title": {"old": "", "new": "Breakfast at Tiffany's"},
        })

    def test_apply_is_idempotent(self):
        current_revision(self.movie, lock=True)
        with patch(CMD) as mock_cls:
            mock_cls.return_value.details.return_value = _tmdb_details()
            self._run("--apply", "--confirm-target", _target_token())
            payload = json.loads(self._run("--apply", "--confirm-target", _target_token()))
        self.assertEqual(payload["status"], "already_correct")
        self.assertEqual(MovieIdentityAudit.objects.count(), 1)

    def test_stale_enrichment_preserves_guarded_repair(self):
        current_revision(self.movie, lock=True)
        snapshot = capture_publication_snapshot(self.movie)  # fetch began before the repair
        with patch(CMD) as mock_cls:
            mock_cls.return_value.details.return_value = _tmdb_details()
            self._run("--apply", "--confirm-target", _target_token())

        self.assertIs(
            sync_movie_fields(self.movie, _tmdb_details(overview="Updated overview"), snapshot=snapshot),
            PublicationOutcome.UPDATED,
        )
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Breakfast at Tiffany's")
        self.assertEqual(self.movie.canonical_title, "Breakfast at Tiffany's")
        self.assertEqual(self.movie.overview, "Updated overview")
        self.assertEqual(MovieIdentityAudit.objects.count(), 1)

    def test_override_row_refused(self):
        self.movie.title_is_override = True
        self.movie.save()
        with patch(CMD) as mock_cls:
            self._run("--apply", "--confirm-target", _target_token(), error="user title override")
        mock_cls.assert_not_called()
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Natural Born Killers")
        self.assertEqual(MovieIdentityAudit.objects.count(), 0)

    def test_identity_mismatch_refused(self):
        current_revision(self.movie, lock=True)
        with patch(CMD) as mock_cls:
            for details in (
                _tmdb_details(tmdb_id=999),
                _tmdb_details(content_type="series"),
                _tmdb_details(content_type=""),
            ):
                with self.subTest(details=details):
                    mock_cls.return_value.details.return_value = details
                    self._run("--apply", "--confirm-target", _target_token(), error="identity check failed")
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Natural Born Killers")
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_unusable_tmdb_title_refused(self):
        current_revision(self.movie, lock=True)
        with patch(CMD) as mock_cls:
            mock_cls.return_value.details.return_value = _tmdb_details(title="   ")
            self._run("--apply", "--confirm-target", _target_token(), error="usable title")
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Natural Born Killers")
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_tmdb_failure_refused(self):
        current_revision(self.movie, lock=True)
        revisions = _revisions()
        with patch(CMD) as mock_cls:
            mock_cls.return_value.details.side_effect = requests.Timeout("request failed")
            self._run("--apply", "--confirm-target", _target_token(), error="Could not verify")
        mock_cls.return_value.details.assert_called_once()
        self.assertEqual(_revisions(), revisions)
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Natural Born Killers")
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_apply_refuses_row_changed_during_verification(self):
        cases = (
            ({"content_type": "series"}, "identity changed"),
            ({"title": "User's title", "title_is_override": True}, "user title override"),
            ({"title": "New evidence"}, "title or year changed"),
        )
        current_revision(self.movie, lock=True)
        original = Movie.objects.values().get(pk=self.movie.pk)
        for updates, message in cases:
            # Each case is rolled back, so all start from the same row and revision.
            with self.subTest(updates=updates), transaction.atomic(), patch(CMD) as mock_cls:
                target = Movie.objects.filter(pk=self.movie.pk)

                def change_row(*args, **kwargs):
                    if "content_type" in updates:
                        _relink(self.movie.pk, **updates)
                    else:
                        target.update(**updates)
                    return _tmdb_details()

                mock_cls.return_value.details.side_effect = change_row
                self._run("--apply", "--confirm-target", _target_token(), error=message)
                self.assertEqual(target.values().get(), {**original, **updates})
                self.assertFalse(MovieIdentityAudit.objects.exists())
                transaction.set_rollback(True)

    def test_failed_audit_rolls_back_title_repair(self):
        current_revision(self.movie, lock=True)
        revisions = _revisions()
        with patch(CMD) as mock_cls, patch.object(MovieIdentityAudit.objects, "using") as audit:
            mock_cls.return_value.details.return_value = _tmdb_details()
            audit.return_value.create.side_effect = IntegrityError("audit insert failed")
            with self.assertRaises(IntegrityError):
                self._run("--apply", "--confirm-target", _target_token())

        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Natural Born Killers")
        self.assertEqual(self.movie.canonical_title, "")
        self.assertFalse(MovieIdentityAudit.objects.exists())
        self.assertEqual(_revisions(), revisions)

    def test_missing_movie_refused(self):
        out = StringIO()
        with self.assertRaises(CommandError):
            call_command("repair_canonical_title", "--movie-id", "999999", stdout=out)


def _relink(movie_pk, tmdb_id=None, content_type=None):
    """Change ownership with the revision lifecycle; the public gate stays shut."""
    with transaction.atomic():
        row = Movie.objects.select_for_update().get(pk=movie_pk)
        retire_current_revision(row)
        row.tmdb_id = tmdb_id or row.tmdb_id
        row.content_type = content_type or row.content_type
        row.save(update_fields=["tmdb_id", "content_type"])
        capture_current_revision(row)


def _revisions():
    return list(MovieIdentityRevision.objects.order_by("pk").values())


class RepairOwnershipFenceTests(TestCase):
    """The repair publishes only into the ownership period read before TMDb."""

    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=164, title="Natural Born Killers", year=1961)

    def _apply(self):
        out = StringIO()
        call_command(
            "repair_canonical_title", "--movie-id", str(self.movie.pk),
            "--apply", "--confirm-target", _target_token(), stdout=out,
        )
        return json.loads(out.getvalue())

    def _refused_after_verification(self, meanwhile):
        """Run meanwhile() during the TMDb call; the repair must then write nothing."""
        left = {}

        def state():
            return list(Movie.objects.filter(pk=self.movie.pk).values()), _revisions()

        def details(*args, **kwargs):
            meanwhile()
            left["state"] = state()
            return _tmdb_details()

        with patch(CMD) as mock_cls:
            mock_cls.return_value.details.side_effect = details
            with self.assertRaisesMessage(CommandError, "identity changed"):
                self._apply()
        mock_cls.return_value.details.assert_called_once()
        self.assertEqual(state(), left["state"])
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def _refused_before_verification(self, meanwhile=None):
        before = list(Movie.objects.values()), _revisions()
        with patch(CMD) as mock_cls, self.assertRaisesMessage(CommandError, "Nothing was written"):
            mock_cls.return_value.details.side_effect = meanwhile
            self._apply()
        mock_cls.assert_not_called()
        self.assertEqual((list(Movie.objects.values()), _revisions()), before)
        self.assertFalse(MovieIdentityAudit.objects.exists())

    def test_relinked_title_is_refused(self):
        current_revision(self.movie, lock=True)
        self._refused_after_verification(lambda: _relink(self.movie.pk, 999))

    def test_relinked_and_restored_title_is_refused(self):
        def there_and_back():
            _relink(self.movie.pk, 999)
            _relink(self.movie.pk, 164)

        original = current_revision(self.movie, lock=True)
        self._refused_after_verification(there_and_back)
        restored = current_revision(Movie.objects.get(pk=self.movie.pk))
        self.assertNotEqual(restored.pk, original.pk)
        self.assertEqual((restored.tmdb_id, restored.content_type), (164, "movie"))

    def test_unversioned_title_is_refused_before_verification(self):
        def raw_there_and_back(*args, **kwargs):
            for tmdb_id in (999, 164):
                Movie.objects.filter(pk=self.movie.pk).update(tmdb_id=tmdb_id)
            return _tmdb_details()

        self._refused_before_verification(raw_there_and_back)
        self.assertEqual(_revisions(), [])

    def test_unknown_history_alone_is_refused_before_verification(self):
        MovieIdentityRevision.objects.create(movie=self.movie, origin=MovieIdentityRevision.Origin.UNKNOWN)
        self._refused_before_verification()

    def test_retired_during_verification_is_refused(self):
        current_revision(self.movie, lock=True)
        self._refused_after_verification(lambda: retire_current_revision(self.movie))

    def test_quarantined_during_verification_is_refused(self):
        current_revision(self.movie, lock=True)
        self._refused_after_verification(
            lambda: Movie.objects.filter(pk=self.movie.pk).update(is_quarantined=True),
        )

    def test_deleted_during_verification_is_refused(self):
        current_revision(self.movie, lock=True)
        self._refused_after_verification(lambda: Movie.objects.filter(pk=self.movie.pk).delete())

    def test_retired_title_is_refused_before_verification(self):
        retire_current_revision(self.movie)
        self._refused_before_verification()

    def test_quarantined_title_is_refused_before_verification(self):
        current_revision(self.movie, lock=True)
        Movie.objects.filter(pk=self.movie.pk).update(is_quarantined=True)
        self._refused_before_verification()

    def test_unknown_database_is_refused_before_verification(self):
        with patch(CMD) as mock_cls, self.assertRaisesMessage(CommandError, "Unknown database alias"):
            call_command(
                "repair_canonical_title", "--movie-id", str(self.movie.pk),
                "--database", "missing", "--apply",
            )
        mock_cls.assert_not_called()

    def test_repair_keeps_the_current_revision(self):
        current_revision(self.movie, lock=True)
        before = _revisions()
        with patch(CMD) as mock_cls:
            mock_cls.return_value.details.return_value = _tmdb_details()
            self.assertEqual(self._apply()["status"], "repaired")
        self.assertEqual(_revisions(), before)

    def test_unversioned_dry_run_writes_nothing(self):
        before = list(Movie.objects.values())
        out = StringIO()
        with patch(CMD) as mock_cls:
            call_command("repair_canonical_title", "--movie-id", str(self.movie.pk), stdout=out)
        mock_cls.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())["status"], "dry_run")
        self.assertEqual(list(Movie.objects.values()), before)
        self.assertEqual(_revisions(), [])
        self.assertFalse(MovieIdentityAudit.objects.exists())


@skipUnlessDBFeature("has_select_for_update_nowait")
class RepairRowLockTests(TransactionTestCase):
    def test_movie_row_is_locked_while_publishing(self):
        movie = Movie.objects.create(tmdb_id=164, title="Wrong title")
        revision = current_revision(movie, lock=True)

        def lock_elsewhere(row):
            try:
                with transaction.atomic():
                    type(row).objects.select_for_update(nowait=True).get(pk=row.pk)
                return "free"
            except OperationalError:
                return "locked"
            finally:
                connections.close_all()

        def probe():
            with ThreadPoolExecutor(max_workers=1) as pool:
                return tuple(
                    pool.submit(lock_elsewhere, row).result(timeout=15) for row in (movie, revision)
                )

        seen = {}

        def details(*args, **kwargs):
            seen["verification"] = probe()
            return _tmdb_details()

        def create(**kwargs):
            seen["audit"] = probe()

        with patch(CMD) as mock_cls, patch.object(MovieIdentityAudit.objects, "using") as audit:
            mock_cls.return_value.details.side_effect = details
            audit.return_value.create.side_effect = create
            call_command(
                "repair_canonical_title", "--movie-id", str(movie.pk),
                "--apply", "--confirm-target", _target_token(), stdout=StringIO(),
            )
        self.assertEqual(seen, {"verification": ("free", "free"), "audit": ("locked", "locked")})


class RepairDatabaseAliasTests(TransactionTestCase):
    def test_dry_run_uses_its_alias_and_apply_is_refused_there(self):
        movie = Movie.objects.create(tmdb_id=164, title="Wrong title")
        current_revision(movie, lock=True)
        revisions = _revisions()
        RefreshRequest.objects.create(movie=movie)
        alias = "repair"
        default = connections["default"]
        # Use a second connection to Django's disposable test database and
        # capture each connection separately to detect accidental routing.
        alias_settings = default.settings_dict.copy()
        with (
            patch.dict(connections.databases, {alias: alias_settings}),
            patch.object(type(self), "databases", self.databases | {alias}),
        ):
            repair = connections[alias]
            try:
                args = ("repair_canonical_title", "--movie-id", str(movie.pk), "--database", alias)
                dry_run = StringIO()
                with patch(CMD) as mock_cls, CaptureQueriesContext(default) as default_queries:
                    call_command(*args, stdout=dry_run)
                    with (
                        CaptureQueriesContext(repair) as apply_queries,
                        self.assertRaisesMessage(CommandError, "only on the default database"),
                    ):
                        call_command(
                            *args, "--apply", "--confirm-target", _target_token(alias), stdout=StringIO(),
                        )

                mock_cls.assert_not_called()
                self.assertEqual(len(default_queries), 0)
                self.assertEqual(len(apply_queries), 0)
                preview = json.loads(dry_run.getvalue())
                self.assertEqual(preview["target"], _target_token(alias))
                self.assertEqual(preview["before"]["references"]["refresh_requests"], 1)
            finally:
                repair.close()
                del connections[alias]
        movie.refresh_from_db()
        self.assertEqual(movie.title, "Wrong title")
        self.assertFalse(MovieIdentityAudit.objects.exists())
        self.assertEqual(_revisions(), revisions)
