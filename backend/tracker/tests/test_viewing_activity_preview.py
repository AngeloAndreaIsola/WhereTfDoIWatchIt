"""Synthetic observation-preview contract only. No Django or real exports.

Missing implementation is the intended RED baseline. All T01-T26 bodies remain
unexecuted until the future parser exists. No behavioral RED claim is made.
"""
import csv
import importlib
import unittest


FORMAT = "synthetic_title_date_v1"
HEADER = b"Title,Date\n"
LIMIT = 5_242_880
DAY = "2026-01-15"
ROW = b"Example,2026-01-15\n"


class ViewingActivityPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        module = importlib.import_module("tracker.services.viewing_activity_preview")
        cls.parse = staticmethod(module.parse_viewing_activity_preview)

    def preview(self, content, source_format=FORMAT):
        return self.parse(content, source_format=source_format)

    def assert_preview(self, result, observations=(), diagnostics=(), rejected=0,
                       status="ok"):
        self.assertEqual(result.status, status)
        self.assertEqual(result.source_format, FORMAT)
        self.assertIsInstance(result.observations, tuple)
        self.assertIsInstance(result.diagnostics, tuple)
        self.assertEqual(result.observed_count, len(observations))
        self.assertEqual(result.rejected_row_count, rejected)
        self.assertEqual(
            tuple((item.record_index, item.raw_title, item.raw_date,
                   item.normalized_date, item.identity_status)
                  for item in result.observations),
            observations,
        )
        self.assertEqual(
            tuple((item.scope, item.code, item.record_index)
                  for item in result.diagnostics), diagnostics,
        )

    def assert_fatal(self, result, code):
        self.assert_preview(result, diagnostics=(("file", code, None),),
                            status="rejected")

    @staticmethod
    def observation(index, title, raw_date=DAY, normalized=DAY):
        return (index, title, raw_date, normalized, "unresolved")

    def test_t01_explicit_format(self):
        self.assert_preview(self.preview(HEADER + ROW),
                            (self.observation(1, "Example"),))

    def test_t02_unsupported_format(self):
        with self.assertRaises(TypeError):
            self.parse(HEADER + ROW)
        for unsupported in ("", "netflix", "watchlist", "arbitrary-sensitive-marker"):
            with self.subTest(format=unsupported):
                self.assert_fatal(self.preview(HEADER + ROW, unsupported),
                                  "unsupported_format")
        # F4: format check precedes byte/encoding checks.
        self.assert_fatal(self.preview(b"\xff" * (LIMIT + 1), "unknown"),
                          "unsupported_format")

    def test_t03_bom_utf8_crlf(self):
        content = "\ufeffTitle,Date\r\ncafé,2026-01-15\r\n".encode("utf-8")
        self.assert_preview(self.preview(content),
                            (self.observation(1, "café"),))

    def test_t04_quoted_comma(self):
        result = self.preview(HEADER + b'"Example, The",2026-01-15\n')
        self.assert_preview(result, (self.observation(1, "Example, The"),))

    def test_t05_doubled_quote(self):
        result = self.preview(HEADER + b'"A ""quote""",2026-01-15\n')
        self.assert_preview(result, (self.observation(1, 'A "quote"'),))

    def test_t06_quoted_multiline(self):
        result = self.preview(HEADER + b'"First\nSecond",2026-01-15\n' + ROW)
        self.assert_preview(result, (self.observation(1, "First\nSecond"),
                                    self.observation(2, "Example")))

    def test_t07_invalid_utf8_atomic(self):
        self.assert_fatal(self.preview(HEADER + ROW + b"\xff,2026-01-15\n"),
                          "invalid_utf8")
        # Invalid UTF-8 before forbidden character inspection (F4).
        self.assert_fatal(self.preview(HEADER + b"\x00\xff,2026-01-15\n"),
                          "invalid_utf8")

    def test_t08_forbidden_character(self):
        for suffix in (b"\x00,2026-01-15\n", b"\xef\xbb\xbf,2026-01-15\n"):
            with self.subTest(suffix=suffix):
                self.assert_fatal(self.preview(HEADER + ROW + suffix),
                                  "forbidden_char")
        self.assert_fatal(self.preview(b"\xef\xbb\xbf\xef\xbb\xbf" + HEADER),
                          "forbidden_char")

    def test_t09_empty_or_missing_header(self):
        for content in (b"", ROW):
            with self.subTest(content=content):
                self.assert_fatal(self.preview(content), "invalid_header")

    def test_t10_duplicate_header(self):
        self.assert_fatal(self.preview(b"Title,Title\n" + ROW), "invalid_header")

    def test_t11_exact_header(self):
        for header in (b"Date,Title\n", b"title,Date\n", b"Title, Date\n",
                       b"Title,Date,Extra\n", b"Title\n"):
            with self.subTest(header=header):
                self.assert_fatal(self.preview(header + ROW), "invalid_header")
        # F4: validly parsed but invalid header before data structural errors.
        self.assert_fatal(self.preview(b"title,Date\n" + b'"unclosed'),
                          "invalid_header")

    def test_t12_header_only(self):
        for content in (b"Title,Date", HEADER, b"Title,Date\r\n"):
            with self.subTest(content=content):
                self.assert_preview(self.preview(content))

    def test_t13_unclosed_quote_atomic(self):
        self.assert_fatal(self.preview(HEADER + ROW + b'"unclosed,2026-01-15'),
                          "malformed_csv")
        # Same-record precedence: malformed record grammar before decoded
        # field resource checks; no complete valid field exists for this row.
        self.assert_fatal(self.preview(HEADER + ROW + b'"' + b"x" * 4097),
                          "malformed_csv")

    def test_t14_strict_quote_grammar(self):
        for row in (b'A"B,2026-01-15\n', b'"A"x,2026-01-15\n',
                    b"A\rB,2026-01-15\n"):
            with self.subTest(row=row):
                self.assert_fatal(self.preview(HEADER + ROW + row),
                                  "malformed_csv")

    def test_t15_wrong_arity(self):
        result = self.preview(HEADER + ROW + b"Extra,2026-01-15,\n"
                              + b"TooFew\n" + b"Last,2026-01-15\n")
        self.assert_preview(result, (self.observation(1, "Example"),
                                    self.observation(4, "Last")),
                            (("row", "invalid_column_count", 2),
                             ("row", "invalid_column_count", 3)), rejected=2)

    def test_t16_blank_records_and_termination(self):
        for ending in (b"\n", b"\r\n"):
            with self.subTest(ending=ending):
                result = self.preview(HEADER + ROW + ending
                                      + b"Last,2026-01-15" + ending)
                self.assert_preview(result, (self.observation(1, "Example"),
                                            self.observation(3, "Last")),
                                    (("row", "invalid_column_count", 2),), rejected=1)
                self.assert_preview(self.preview(HEADER + ROW.rstrip(b"\n") + ending),
                                    (self.observation(1, "Example"),))

    def test_t17_blank_fields(self):
        result = self.preview(HEADER + b"   ,2026-01-15\nA,\nB,  \n ,\n")
        self.assert_preview(result, diagnostics=(("row", "blank_title", 1),
                           ("row", "blank_date", 2), ("row", "blank_date", 3),
                           ("row", "blank_title", 4)), rejected=4)

    def test_t18_raw_title_preserved(self):
        self.assert_preview(self.preview(HEADER + b"  Example  ,2026-01-15\n"),
                            (self.observation(1, "  Example  "),))

    def test_t19_iso_calendar_validation(self):
        result = self.preview(HEADER + b"A,2024-02-29\nB,2026-02-29\nC,0000-01-01\n")
        self.assert_preview(result, (self.observation(1, "A", "2024-02-29",
                                                         "2024-02-29"),),
                            (("row", "invalid_iso_date", 2),
                             ("row", "invalid_iso_date", 3)), rejected=2)

    def test_t20_unresolved_date_observations(self):
        dates = ("01/02/2026", "2/20/2026", "2026-1-2", "not-a-date")
        content = HEADER + "".join(f"A,{date}\n" for date in dates).encode("ascii")
        expected = tuple(self.observation(i, "A", date, None)
                         for i, date in enumerate(dates, 1))
        diagnostics = tuple(("row", "date_unresolved", i) for i in range(1, 5))
        self.assert_preview(self.preview(content), expected, diagnostics, rejected=0)

    def test_t21_no_identity_association(self):
        result = self.preview(HEADER + b"Example Series: Episode 2,2026-01-15\n"
                              + b"Example Series,2026-01-15\n")
        self.assert_preview(result, (self.observation(1, "Example Series: Episode 2"),
                                    self.observation(2, "Example Series")))
        for item in result.observations:
            for field in ("title_id", "canonical_id", "movie_id", "series_id",
                          "media_type", "episode", "season", "imdb_id", "tmdb_id"):
                with self.subTest(field=field):
                    self.assertFalse(hasattr(item, field))

    def test_t22_duplicate_observations(self):
        result = self.preview(HEADER + ROW + ROW + b"Example,2026-01-16\n")
        self.assert_preview(result, (self.observation(1, "Example"),
                                    self.observation(2, "Example"),
                                    self.observation(3, "Example", "2026-01-16",
                                                     "2026-01-16")))
        for item in result.observations:
            for field in ("watched", "is_watched", "watchlist", "progress",
                          "event_id", "watch_event_id"):
                with self.subTest(field=field):
                    self.assertFalse(hasattr(item, field))

    def test_t23_determinism_and_immutability(self):
        content = HEADER + ROW + b"Other,unknown\n"
        first = self.preview(content)
        second = self.preview(content)
        self.assertEqual(first, second)
        self.assert_preview(self.preview(HEADER + b"Different,2026-01-15\n"),
                            (self.observation(1, "Different"),))
        self.assert_preview(first, (self.observation(1, "Example"),
                                   self.observation(2, "Other", "unknown", None)),
                            (("row", "date_unresolved", 2),))
        for obj, field, value in ((first, "status", "rejected"),
                                  (first.observations[0], "raw_title", "Changed"),
                                  (first.diagnostics[0], "code", "Changed")):
            with self.subTest(field=field):
                with self.assertRaises((AttributeError, TypeError)):
                    setattr(obj, field, value)
        self.assertEqual(first, second)

    def test_t24_exact_byte_limit(self):
        # Build valid independent rows, each 4080 bytes + 12 ASCII suffix,
        # filling the remainder via a final valid title. No parser logic here.
        suffix = b",2026-01-15\n"
        full_row = b"x" * 4080 + suffix
        count, remaining = divmod(LIMIT - len(HEADER), len(full_row))
        self.assertGreater(remaining, len(suffix))
        last_title = "z" * (remaining - len(suffix))
        content = HEADER + full_row * count + last_title.encode("ascii") + suffix
        self.assertEqual(len(content), LIMIT)
        expected = tuple(self.observation(i, "x" * 4080)
                         for i in range(1, count + 1)) + (
                         self.observation(count + 1, last_title),)
        self.assert_preview(self.preview(content), expected)
        self.assert_fatal(self.preview(content + b"\xff"), "byte_limit")

    def test_t25_logical_record_limit(self):
        short = b"A,2026-01-15\n"
        valid = HEADER + short * 25_000
        self.assert_preview(self.preview(valid), tuple(
            self.observation(i, "A") for i in range(1, 25_001)))
        self.assert_fatal(self.preview(valid + b"Invalid\n"), "row_limit")
        # Invalid logical rows count even at the inclusive limit.
        almost = HEADER + short * 24_999 + b"Invalid\n"
        self.assert_preview(self.preview(almost), tuple(
            self.observation(i, "A") for i in range(1, 25_000)),
            (("row", "invalid_column_count", 25_000),), rejected=1)
        # Grammar-valid oversized field takes precedence over row-count cap
        # in the same logical record (field checks before row admission).
        self.assert_fatal(self.preview(valid + b"x" * 4097 + b",2026-01-15\n"),
                          "field_limit")

    def test_t26_unicode_field_limits(self):
        before = csv.field_size_limit()
        exact = "é" * 4096
        self.assert_preview(self.preview(HEADER + exact.encode("utf-8")
                                        + b",2026-01-15\n"),
                            (self.observation(1, exact),))
        oversized = ("é" * 4097).encode("utf-8")
        for content in (HEADER + ROW + oversized + b",2026-01-15\n",
                        HEADER + ROW + b"A," + oversized + b"\n",
                        oversized + b",Date\n" + ROW,
                        HEADER + ROW + b"A,2026-01-15," + oversized + b"\n"):
            with self.subTest(size=len(content)):
                result = self.preview(content)
                self.assert_fatal(result, "field_limit")
                self.assertNotIn("é" * 10, repr(result.diagnostics))
                self.assertNotIn(DAY, repr(result.diagnostics))
                for diagnostic in result.diagnostics:
                    self.assertFalse(hasattr(diagnostic, "raw_title"))
                    self.assertFalse(hasattr(diagnostic, "raw_date"))
        self.assertEqual(csv.field_size_limit(), before)
