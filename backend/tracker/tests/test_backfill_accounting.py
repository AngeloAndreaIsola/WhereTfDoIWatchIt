"""Outcome accounting for backfill_movie_metadata (#112). Offline only."""

from io import StringIO
from unittest.mock import call, patch

from django.core.management import call_command
from django.test import TransactionTestCase

from tracker.models import Movie
from tracker.services.identity_revisions import retire_current_revision
from tracker.services.tmdb import TMDbItem
from tracker.tests.test_identity_guards import _relink

COMMAND = "tracker.management.commands.backfill_movie_metadata"


def _item(tmdb_id, title="Same", **fields):
    return TMDbItem(tmdb_id=tmdb_id, title=title, year=2001, content_type="movie", **fields)


def _movie(tmdb_id, **fields):
    return Movie.objects.create(tmdb_id=tmdb_id, title=f"Movie {tmdb_id}", **fields)


@patch(f"{COMMAND}.time.sleep")
@patch(f"{COMMAND}.TMDbClient")
class BackfillAccountingTests(TransactionTestCase):
    def _run(self, *args):
        out, err = StringIO(), StringIO()
        call_command("backfill_movie_metadata", *args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def _summary(self, out):
        line = out.strip().splitlines()[-1]
        counts = {k: int(v) for k, v in (part.split("=") for part in line.split()[1:])}
        self.assertEqual(
            counts["processed"],
            sum(counts[k] for k in ("updated", "unchanged", "stale_skipped", "failed")),
        )
        self.assertEqual(counts["stale"], counts["stale_skipped"])
        return line

    def test_mixed_outcomes_reconcile(self, client_cls, sleep):
        _movie(101)  # updated
        _movie(102, canonical_title="Same", year=2001, director=[])  # unchanged
        _movie(103)  # stale: A -> B
        _movie(104)  # stale: A -> B -> A
        _movie(105)  # provider exception
        _movie(106)  # wrong identity in the result
        retire_current_revision(_movie(107))  # no receipt

        def details(tmdb_id, content_type):
            movie_pk = Movie.objects.get(tmdb_id=tmdb_id).pk
            if tmdb_id == 101:
                return _item(101, overview="Fetched")
            if tmdb_id == 103:
                _relink(movie_pk, 203)
            if tmdb_id == 104:
                _relink(movie_pk, 204)
                _relink(movie_pk, 104)
            if tmdb_id == 105:
                raise RuntimeError("provider down")
            return _item(999 if tmdb_id == 106 else tmdb_id)

        client_cls.return_value.details.side_effect = details

        out, err = self._run("--delay", "0.5")

        self.assertEqual(
            self._summary(out),
            "Done. processed=7 updated=1 failed=3 stale=2 unchanged=1 stale_skipped=2",
        )
        self.assertEqual(
            client_cls.return_value.details.call_args_list,
            [call(tmdb_id, content_type="movie") for tmdb_id in range(101, 107)],
        )
        # Unchanged behaviour: a fetch exception or a missing receipt skips the delay.
        self.assertEqual(sleep.call_args_list, [call(0.5)] * 5)
        self.assertEqual(err.count("identity changed during fetch"), 2)
        self.assertIn("provider down", err)
        self.assertIn("provider result not verified", err)
        self.assertIn("identity not verified", err)

    def test_limit_counts_only_processed_rows(self, client_cls, sleep):
        for tmdb_id in (101, 102, 103):
            _movie(tmdb_id)
        client_cls.return_value.details.side_effect = (
            lambda tmdb_id, content_type: _item(tmdb_id, overview="Fetched")
        )

        out, _ = self._run("--limit", "2", "--delay", "0")

        self.assertEqual(
            self._summary(out),
            "Done. processed=2 updated=2 failed=0 stale=0 unchanged=0 stale_skipped=0",
        )
        self.assertEqual(client_cls.return_value.details.call_count, 2)
        sleep.assert_not_called()

    def test_dry_run_makes_no_calls(self, client_cls, sleep):
        _movie(101)

        out, _ = self._run("--dry-run")

        self.assertNotIn("Done.", out)
        client_cls.assert_not_called()

    def test_unexpected_publication_error_propagates(self, client_cls, sleep):
        _movie(101)
        client_cls.return_value.details.return_value = _item(101)

        with patch(f"{COMMAND}.sync_movie_fields", side_effect=RuntimeError("boom")):
            with self.assertRaisesMessage(RuntimeError, "boom"):
                self._run("--delay", "0")
