"""Storage of original, English and translated titles (#156). Offline only."""

from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings

from tracker.models import Movie, MovieIdentityAudit
from tracker.services.enrichment import (
    PublicationOutcome, capture_publication_snapshot, enrich_movie_from_tmdb, sync_movie_fields,
)
from tracker.services.tmdb import TMDbClient, TMDbItem
from tracker.tests.test_identity_guards import _relink

KEY = "0123456789abcdef0123456789abcdef"


def _translation(language, region, **data):
    return {"iso_639_1": language, "iso_3166_1": region, "data": data}


FILM = {
    "id": 129, "title": "Spirited Away", "original_title": "千と千尋の神隠し",
    "original_language": "ja", "release_date": "2001-07-20", "overview": "Bathhouse",
    "translations": {"translations": [
        _translation("ja", "JP", title=""),
        _translation("it", "IT", title="La città incantata", overview="not stored"),
        _translation("nl", "NL", title="Spirited Away"),
    ]},
}
SERIES = {
    "id": 1396, "name": "Breaking Bad", "original_name": "Breaking Bad",
    "original_language": "en", "first_air_date": "2008-01-20",
    "translations": {"translations": [
        _translation("en", "US", name=""),
        _translation("it", "IT", name=""),
        _translation("es", "MX", name="Volviéndose malo"),
    ]},
}


def _response(data):
    response = MagicMock()
    response.json.return_value = data
    return response


@patch("tracker.services.tmdb.requests.get")
class DetailsTitleTests(SimpleTestCase):
    def _details(self, mock_get, data, content_type="movie"):
        mock_get.return_value = _response(data)
        return TMDbClient(api_key=KEY).details(data["id"], content_type=content_type)

    def test_film_titles_come_from_one_request(self, mock_get):
        item = self._details(mock_get, FILM)

        self.assertEqual(mock_get.call_count, 1)
        self.assertEqual(
            mock_get.call_args.kwargs["params"]["append_to_response"], "credits,translations")
        self.assertEqual(item.original_title, "千と千尋の神隠し")
        self.assertEqual(item.original_language, "ja")
        self.assertEqual(item.english_title, "Spirited Away")
        self.assertEqual(
            item.translated_titles, {"it-IT": "La città incantata", "nl-NL": "Spirited Away"})

    def test_series_titles_use_the_name_fields(self, mock_get):
        item = self._details(mock_get, SERIES, "series")

        self.assertEqual(item.original_title, "Breaking Bad")
        self.assertEqual(item.english_title, "Breaking Bad")
        self.assertEqual(item.translated_titles, {"es-MX": "Volviéndose malo"})

    def test_missing_or_malformed_translations_keep_the_rest(self, mock_get):
        for block in (None, [], "x", {}, {"translations": None}, {"translations": {"a": 1}}):
            with self.subTest(block=block):
                item = self._details(mock_get, {**FILM, "translations": block})
                self.assertEqual(item.title, "Spirited Away")
                self.assertEqual(item.overview, "Bathhouse")
                self.assertIsNone(item.translated_titles)

    def test_malformed_entries_are_skipped_one_by_one(self, mock_get):
        entries = [
            None, "x", {}, {"iso_639_1": "it", "iso_3166_1": "IT", "data": None},
            _translation(None, "IT", title="a"), _translation("it", 4, title="b"),
            _translation("de", "DE", title=["c"]), _translation("fr", "FR", title="x" * 256),
            _translation("es", "ES", title="   "), _translation("nl", "BE", title=" Reis "),
        ]
        item = self._details(mock_get, {**FILM, "translations": {"translations": entries}})
        self.assertEqual(item.translated_titles, {"nl-BE": "Reis"})


def _item(**fields):
    return TMDbItem(**{
        "tmdb_id": 129, "title": "Spirited Away", "year": 2001, "original_title": "千と千尋の神隠し",
        "original_language": "ja", "english_title": "Spirited Away",
        "translated_titles": {"it-IT": "La città incantata"}, **fields,
    })


def _sync(movie, details):
    return sync_movie_fields(movie, details, snapshot=capture_publication_snapshot(movie))


class DisplayTitleEnrichmentTests(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=129, title="Stored title", year=2001)

    def test_enrichment_saves_titles_and_leaves_the_stored_title(self):
        self.assertIs(_sync(self.movie, _item()), PublicationOutcome.UPDATED)

        self.movie.refresh_from_db()
        self.assertEqual(self.movie.title, "Stored title")
        self.assertFalse(self.movie.title_is_override)
        self.assertEqual(self.movie.original_title, "千と千尋の神隠し")
        self.assertEqual(self.movie.original_language, "ja")
        self.assertEqual(self.movie.english_title, "Spirited Away")
        self.assertEqual(self.movie.translated_titles, {"it-IT": "La città incantata"})
        self.assertIsNotNone(self.movie.titles_fetched_at)

    def test_same_titles_are_unchanged_and_a_withdrawn_one_is_removed(self):
        _sync(self.movie, _item())
        self.assertIs(_sync(self.movie, _item()), PublicationOutcome.UNCHANGED)

        self.assertIs(_sync(self.movie, _item(translated_titles={})), PublicationOutcome.UPDATED)
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.translated_titles, {})

    def test_unknown_translations_leave_stored_titles_and_still_enrich(self):
        _sync(self.movie, _item())
        _sync(self.movie, _item(translated_titles=None, english_title="", overview="New"))

        self.movie.refresh_from_db()
        self.assertEqual(self.movie.overview, "New")
        self.assertEqual(self.movie.english_title, "Spirited Away")
        self.assertEqual(self.movie.translated_titles, {"it-IT": "La città incantata"})

    def test_titles_stored_during_the_fetch_are_kept_together(self):
        snapshot = capture_publication_snapshot(self.movie)
        _sync(Movie.objects.get(pk=self.movie.pk), _item(english_title="Newer"))
        sync_movie_fields(self.movie, _item(translated_titles={"nl-NL": "Oud"}), snapshot=snapshot)

        self.movie.refresh_from_db()
        self.assertEqual(self.movie.english_title, "Newer")
        self.assertEqual(self.movie.translated_titles, {"it-IT": "La città incantata"})

    @patch("tracker.views.TMDbClient")
    def test_link_audit_does_not_record_display_titles(self, mock_cls):
        mock_cls.return_value.details.return_value = _item()
        response = self.client.post(
            f"/api/movie/{self.movie.pk}/link-tmdb/", {"tmdb_id": 129},
            content_type="application/json")

        self.assertEqual(response.status_code, 200)
        self.movie.refresh_from_db()
        self.assertEqual(self.movie.english_title, "Spirited Away")
        audit = MovieIdentityAudit.objects.get(movie=self.movie, operation="link")
        self.assertEqual(set(audit.changes), {"title", "canonical_title"})


class DisplayTitleIdentityTests(TransactionTestCase):
    def setUp(self):
        self.movie = Movie.objects.create(tmdb_id=129, title="Stored title")

    def assert_cleared(self):
        self.movie.refresh_from_db()
        self.assertEqual(
            (self.movie.original_title, self.movie.original_language, self.movie.english_title,
             self.movie.translated_titles, self.movie.titles_fetched_at),
            ("", "", "", {}, None))

    def test_identity_change_clears_titles(self):
        _sync(self.movie, _item())
        _relink(self.movie.pk, 164)
        self.assert_cleared()
        self.assertEqual(self.movie.title, "Stored title")

    @override_settings(TMDB_API_KEY=KEY)
    @patch("tracker.services.enrichment.TMDbClient")
    def test_titles_fetched_for_a_previous_identity_are_refused(self, mock_cls):
        def fetch(tmdb_id, content_type="movie"):
            _relink(self.movie.pk, 164)
            return _item()
        mock_cls.return_value.details.side_effect = fetch

        self.assertFalse(enrich_movie_from_tmdb(self.movie))
        self.assert_cleared()
