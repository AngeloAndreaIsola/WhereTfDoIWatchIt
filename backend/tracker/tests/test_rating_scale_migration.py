from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class RatingMigrationTests(TransactionTestCase):
    before = ("tracker", "0070_title_refresh_attempt")
    after = ("tracker", "0071_rating_out_of_ten")

    def migrate(self, target):
        MigrationExecutor(connection).migrate([target])

    def setUp(self):
        heads = MigrationExecutor(connection).loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(heads))
        self.migrate(self.before)
        apps = MigrationExecutor(connection).loader.project_state([self.before]).apps
        self.Movie, self.UserMovieData, self.MovieWatchEvent = (
            apps.get_model("tracker", name)
            for name in ("Movie", "UserMovieData", "MovieWatchEvent")
        )
        # Invalid fixtures must go before restoring the latest migration.
        self.addCleanup(self.Movie.objects.all().delete)

    def pair(self, key, rating):
        movie = self.Movie.objects.create(tmdb_id=key, title="Private title")
        return (self.UserMovieData.objects.create(movie=movie, rating=rating),
                self.MovieWatchEvent.objects.create(movie=movie, rating=rating))

    def test_round_trip(self):
        pairs = [self.pair(i, value) for i, value in enumerate((None, 0.5, 3.5, 5), 1)]
        timestamps = [data.updated_at for data, _ in pairs]
        for target, expected in ((self.after, [None, 1, 7, 10]), (self.before, [None, 0.5, 3.5, 5])):
            self.migrate(target)
            for model in (self.UserMovieData, self.MovieWatchEvent):
                self.assertEqual(list(model.objects.order_by("pk").values_list("rating", flat=True)), expected)
            self.assertEqual(list(self.UserMovieData.objects.order_by("pk").values_list("updated_at", flat=True)), timestamps)

    def test_forward_refuses_both_tables_and_limits_diagnostics(self):
        valid = self.pair(1, 3)
        bad = [self.pair(i, value) for i, value in enumerate(
            [float("nan"), 0, -1, 6, float("inf")] + [3.25] * 16, 2)]
        with self.assertRaises(RuntimeError) as raised:
            self.migrate(self.after)
        message = str(raised.exception)
        self.assertNotIn("Private title", message)
        for index, model in enumerate((self.UserMovieData, self.MovieWatchEvent)):
            keys = [pair[index].pk for pair in bad[:20]]
            self.assertIn(f"{model._meta.object_name}: 21 invalid ratings; PKs {keys}", message)
            valid[index].refresh_from_db()
            self.assertEqual(valid[index].rating, 3)

    def test_reverse_accepts_halves_and_refuses_invalid_event_atomically(self):
        data, event = self.pair(1, 4)
        self.migrate(self.after)
        for invalid in (0.5, 11, float("nan")):
            self.MovieWatchEvent.objects.update(rating=invalid)
            with self.assertRaisesRegex(RuntimeError, "MovieWatchEvent: 1 invalid"):
                self.migrate(self.before)
            data.refresh_from_db()
            self.assertEqual(data.rating, 8)
        self.MovieWatchEvent.objects.update(rating=7.5)
        self.migrate(self.before)
        event.refresh_from_db()
        self.assertEqual(event.rating, 3.75)
