from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class WatchlistOwnerMigrationTests(TransactionTestCase):
    before = ("tracker", "0074_watchlist_find")
    after = ("tracker", "0075_watchlist_unique_owner_title")

    def migrate(self, target):
        MigrationExecutor(connection).migrate([target])

    def setUp(self):
        heads = MigrationExecutor(connection).loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(heads))
        self.migrate(self.before)
        apps = MigrationExecutor(connection).loader.project_state([self.before]).apps
        self.Movie, self.Item = (apps.get_model("tracker", n) for n in ("Movie", "WatchlistItem"))
        # Duplicate fixtures must go before restoring the latest migration.
        self.addCleanup(self.Movie.objects.all().delete)
        self.movie = self.Movie.objects.create(tmdb_id=1, title="Private title")

    def rows(self):
        return list(self.Item.objects.order_by("pk").values_list(
            "pk", "user_id", "movie_id", "source", "added_at",
        ))

    def constraints(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT conname FROM pg_constraint WHERE contype = 'u' "
                "AND conrelid = 'tracker_watchlistitem'::regclass"
            )
            return [name for name, in cursor.fetchall()]

    def test_round_trip_keeps_every_row(self):
        other = self.Movie.objects.create(tmdb_id=2, title="Other")
        self.Item.objects.create(movie=self.movie, source="letterboxd")
        self.Item.objects.create(movie=other, source="manual")
        self.Item.objects.create(user_id=97, movie=other, source="letterboxd")
        rows = self.rows()
        self.migrate(self.after)
        self.assertEqual(self.rows(), rows)
        self.assertEqual(self.constraints(), ["uniq_watchlistitem_user_movie"])
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.Item.objects.create(movie=self.movie, source="manual")
        self.migrate(self.before)
        self.assertEqual(self.rows(), rows)
        self.assertEqual(self.constraints(), ["uniq_watchlistitem_movie_source"])

    def test_forward_refuses_one_owner_with_the_title_twice(self):
        self.Item.objects.create(movie=self.movie, source="letterboxd")
        self.Item.objects.create(movie=self.movie, source="manual")
        rows = self.rows()
        with self.assertRaisesRegex(RuntimeError, "forward refused, nothing changed: 1 groups") as raised:
            self.migrate(self.after)
        self.assertIn(str((1, self.movie.pk)), str(raised.exception))
        self.assertNotIn("Private title", str(raised.exception))
        self.assertEqual(self.rows(), rows)
        self.assertEqual(self.constraints(), ["uniq_watchlistitem_movie_source"])

    def test_reverse_refuses_two_owners_with_the_same_title_and_source(self):
        self.migrate(self.after)
        self.Item.objects.create(movie=self.movie, source="manual")
        self.Item.objects.create(user_id=97, movie=self.movie, source="manual")
        rows = self.rows()
        with self.assertRaisesRegex(RuntimeError, "reverse refused, nothing changed: 1 groups"):
            self.migrate(self.before)
        self.assertEqual(self.rows(), rows)
        self.assertEqual(self.constraints(), ["uniq_watchlistitem_user_movie"])
