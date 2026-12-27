"""Synthetic-only contract tests for #157, T01–T16.

T17 is a later static implementation review obligation. No fixtures from real
exports, Django setup, persistence, network, or filesystem operations.
"""
import importlib
import unittest

FORMAT = "synthetic_manual_editorial_v1"
URL = "https://example.invalid/title"
MARKDOWN = "[https://example.invalid/title](https://example.invalid/title)"
BOM = b"\xef\xbb\xbf"


class WatchIntentionPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        module = importlib.import_module("tracker.services.watch_intention_preview")
        cls.preview = staticmethod(module.preview_manual_editorial)

    def accepted(self, data, p, c, s=0, r=0, *, candidates=None, diagnostics=()):
        result = self.preview(data, FORMAT)
        self.assertEqual((result.status, result.source_format, result.intent_kind),
                         ("accepted", FORMAT, "watch_intention"))
        self.assertEqual((result.physical_line_count, result.candidate_count,
                          result.skipped_line_count, result.rejected_line_count),
                         (p, c, s, r))
        self.assertEqual(p, c + s + r)
        self.assertEqual(len(result.candidates), c)
        self.assertEqual(len(result.diagnostics), s + r)
        self.assertEqual(tuple((d.scope, d.code, d.line_index)
                               for d in result.diagnostics),
                         tuple(("line", code, idx) for idx, code in diagnostics))
        self.assertEqual(tuple(x.identity_status for x in result.candidates),
                         ("unresolved",) * c)
        if candidates is not None:
            self.assertEqual(tuple((x.line_index, x.raw_title, x.display_hint)
                                   for x in result.candidates), tuple(candidates))
        return result

    def fatal(self, data, code, *, fmt=FORMAT, reported=FORMAT, index=None):
        result = self.preview(data, fmt)
        self.assertEqual((result.status, result.source_format, result.intent_kind),
                         ("rejected", reported, "watch_intention"))
        self.assertEqual((result.physical_line_count, result.candidate_count,
                          result.skipped_line_count, result.rejected_line_count),
                         (0, 0, 0, 0))
        self.assertEqual(tuple(result.candidates), ())
        self.assertEqual(len(result.diagnostics), 1)
        d = result.diagnostics[0]
        self.assertEqual((d.scope, d.code, d.line_index), ("input", code, index))
        self.assertFalse(hasattr(d, "raw_title"))
        return result

    def test_t01_selector_and_types(self):
        self.accepted(b"Example", 1, 1, candidates=((1, "Example", "Example"),))
        for fmt in ("", FORMAT.upper(), "unknown"):
            with self.subTest(fmt=fmt):
                self.fatal(b"Example", "unsupported_source_format", fmt=fmt,
                           reported=None)
        for data, fmt in (("Example", FORMAT), (bytearray(b"Example"), FORMAT),
                          (None, FORMAT), (b"Example", None), (b"Example", 3),
                          (b"Example", b"synthetic_manual_editorial_v1"),
                          ("Example", "unknown")):
            with self.subTest(data_type=type(data), fmt=fmt):
                self.fatal(data, "unsupported_input_type", fmt=fmt, reported=None)
        with self.assertRaises(TypeError):
            self.preview(b"Example")
        with self.assertRaises(TypeError):
            self.preview(source_format=FORMAT)

    def test_t02_empty_and_initial_bom(self):
        for data in (b"", BOM):
            with self.subTest(data=data):
                self.accepted(data, 0, 0, candidates=())
        self.accepted(BOM + b"Example\n", 1, 1,
                      candidates=((1, "Example", "Example"),))

    def test_t03_physical_separators(self):
        triples = ((1, "Example", "Example"), (2, "Next", "Next"),
                   (3, "Last", "Last"))
        for end in (b"", b"\n", b"\r\n"):
            with self.subTest(end=end):
                self.accepted(b"Example\nNext\r\nLast" + end, 3, 3,
                              candidates=triples)
        for data in (b"\n", b"\r\n"):
            self.accepted(data, 1, 0, 1, diagnostics=((1, "blank_line"),))
        self.accepted(b"\n\n", 2, 0, 2,
                      diagnostics=((1, "blank_line"), (2, "blank_line")))
        self.accepted(b"Example\n\n", 2, 1, 1,
                      candidates=((1, "Example", "Example"),),
                      diagnostics=((2, "blank_line"),))

    def test_t04_trim_only_and_unicode(self):
        rows = (" Example Film\t", " \t ", "\u00a0", "é", "e\u0301",
                "\u00a0Example\u00a0")
        self.accepted("\n".join(rows).encode(), 6, 5, 1,
                      candidates=((1, rows[0], "Example Film"),
                                  (3, rows[2], rows[2]), (4, rows[3], rows[3]),
                                  (5, rows[4], rows[4]), (6, rows[5], rows[5])),
                      diagnostics=((2, "blank_line"),))

    def test_t05_literal_titles_duplicates_and_provenance(self):
        rows = ("Example Film", "Another Example (2020)", "", "Example Film",
                "example film", "3. Example Series")
        result = self.accepted("\n".join(rows).encode(), 6, 5, 1,
                               candidates=tuple((idx, row, row)
                                                for idx, row in enumerate(rows, 1)
                                                if row),
                               diagnostics=((3, "blank_line"),))
        for item in result.candidates:
            for field in ("year", "media_type", "canonical_id", "watched", "user_id"):
                self.assertFalse(hasattr(item, field))

    def test_t06_url_only_finite_rule(self):
        for raw in (URL, "HTTPS://example.invalid/title", "http://",
                    "www.example.invalid", "www.", " \t" + URL + "\t ",
                    URL + "\u00a0next"):
            with self.subTest(raw=raw):
                result = self.accepted(raw.encode(), 1, 0, 0, 1,
                                       diagnostics=((1, "url_only_unsupported"),))
                self.assertNotIn(raw, repr(result.diagnostics))
                self.assertFalse(hasattr(result.diagnostics[0], "raw_title"))

    def test_t07_literal_markdown_mixed_text_and_nonmatching_scheme(self):
        for raw in (MARKDOWN, "Example " + URL, URL + " extra", URL + "\tmore",
                    "ftp://example.invalid/title", 'Movie, "Example" (2020)',
                    "\u00a0" + URL):
            with self.subTest(raw=raw):
                self.accepted(raw.encode(), 1, 1, candidates=((1, raw, raw),))

    def test_t08_recoverable_diagnostics_and_counts(self):
        self.accepted(("\nExample\n" + URL + "\n\t\nAnother").encode(), 5, 2, 2, 1,
                      candidates=((2, "Example", "Example"),
                                  (5, "Another", "Another")),
                      diagnostics=((1, "blank_line"), (3, "url_only_unsupported"),
                                   (4, "blank_line")))
        self.accepted(URL.encode(), 1, 0, 0, 1,
                      diagnostics=((1, "url_only_unsupported"),))
        self.accepted(b" \t", 1, 0, 1, diagnostics=((1, "blank_line"),))

    def test_t09_structured_signature_exact_boundary(self):
        for marker in ("{", "[", " \t{\t ", "<html", "<HTML>", "<html attr",
                       "<html\tattr", "<!doctype html", "<!DOCTYPE HTML>",
                       "<!doctype html attr", "<!doctype html\tattr"):
            with self.subTest(marker=marker):
                self.fatal(("\n \t\n" + marker + "\nExample").encode(),
                           "unsupported_structured_input")
        for raw in ("<htmlish>", "<!doctype htmlish>", "<!doctype  html>",
                    '{"title":"Example"}', "[Example]", "Movie [2]", "Example, Title",
                    "<html\u00a0>", "<!doctype html\u00a0>"):
            with self.subTest(raw=raw):
                self.accepted(raw.encode(), 1, 1, candidates=((1, raw, raw),))
        for marker in ("{", "[", "<html>", "<!doctype html>"):
            self.accepted(("Example\n" + marker).encode(), 2, 2,
                          candidates=((1, "Example", "Example"),
                                      (2, marker, marker)))

    def test_t10_utf8_and_bom_atomic(self):
        for data in (b"\xff", b"\xe2\x82", b"\xc0\xaf"):
            with self.subTest(data=data):
                self.fatal(b"Example\n" + data, "invalid_utf8")
        raw = "映画 café 🎬"
        self.accepted(raw.encode(), 1, 1, candidates=((1, raw, raw),))
        for data in (BOM + BOM + b"Example", b"Example\n" + BOM + b"Next"):
            self.fatal(data, "forbidden_character")

    def test_t11_forbidden_characters_atomic(self):
        forbidden = [chr(i) for i in range(32) if i not in (9, 10, 13)]
        forbidden += [chr(i) for i in range(0x7f, 0xa0)] + ["\u2028", "\u2029"]
        for char in forbidden:
            with self.subTest(codepoint=ord(char)):
                self.fatal(("Example\n" + URL + "\nA" + char + "B").encode(),
                           "forbidden_character")
        for data in (b"Example\r", b"Example\rNext", b"Example\r\r\nNext"):
            with self.subTest(data=data):
                self.fatal(data, "forbidden_character")
        self.accepted(b" A\tB \r\nNext", 2, 2,
                      candidates=((1, " A\tB ", "A\tB"), (2, "Next", "Next")))

    def test_t12_exact_byte_limits_including_bom(self):
        base = (b"a" * 512 + b"\n") * 511
        self.assertEqual(len(base), 262143)
        self.accepted(base, 511, 511)
        self.assertEqual(len(base + b"a"), 262144)
        self.accepted(base + b"a", 512, 512)
        self.assertEqual(len(base + b"aa"), 262145)
        self.fatal(base + b"aa", "input_bytes_exceeded")
        bom_base = BOM + (b"a" * 512 + b"\n") * 510 + b"a" * 511
        self.assertEqual(len(bom_base), 262144)
        self.accepted(bom_base, 511, 511)
        self.assertEqual(len(bom_base + b"a"), 262145)
        self.fatal(bom_base + b"a", "input_bytes_exceeded")

    def test_t13_physical_line_limit_includes_all_rows(self):
        self.accepted(b"\n" * 2000, 2000, 0, 2000,
                      diagnostics=tuple((i, "blank_line") for i in range(1, 2001)))
        self.fatal(b"\n" * 2001, "physical_line_limit_exceeded")
        mixed = ((b"\n" * 1998) + b"Example\n" + URL.encode() + b"\n")
        self.accepted(mixed, 2000, 1, 1998, 1,
                      candidates=((1999, "Example", "Example"),),
                      diagnostics=tuple((i, "blank_line") for i in range(1, 1999))
                      + ((2000, "url_only_unsupported"),))
        self.fatal(mixed + b"\n", "physical_line_limit_exceeded")

    def test_t14_raw_unicode_codepoint_limit(self):
        for scalar in ("a", "🎬"):
            raw = scalar * 512
            self.accepted((raw + "\r\n").encode(), 1, 1,
                          candidates=((1, raw, raw),))
            self.fatal((scalar * 513).encode(), "line_codepoint_limit_exceeded",
                       index=1)
        self.accepted(b" " * 512, 1, 0, 1, diagnostics=((1, "blank_line"),))
        self.fatal(b" " * 513, "line_codepoint_limit_exceeded", index=1)
        self.fatal(b"Example\n" + b"a" * 513 + b"\n" + b"b" * 514,
                   "line_codepoint_limit_exceeded", index=2)

    def test_t15_competing_fatal_precedence(self):
        self.fatal("synthetic", "unsupported_input_type", fmt="bad", reported=None)
        large_invalid = b"a" * 262144 + b"\xff"
        self.fatal(large_invalid, "unsupported_source_format", fmt="bad",
                   reported=None)
        self.fatal(large_invalid, "input_bytes_exceeded")
        self.fatal(b"\x00\xff", "invalid_utf8")
        long_and_many = b"a" * 513 + b"\n" * 2001
        self.fatal(b"\x00" + long_and_many, "forbidden_character")
        self.fatal(long_and_many, "physical_line_limit_exceeded")
        self.fatal(b"{\n" + b"a" * 513, "line_codepoint_limit_exceeded", index=2)

    def test_t16_determinism_immutability_no_state(self):
        data = ("Example\n" + URL + "\nExample").encode()
        candidates = ((1, "Example", "Example"), (3, "Example", "Example"))
        diagnostics = ((2, "url_only_unsupported"),)
        first = self.accepted(data, 3, 2, 0, 1, candidates=candidates,
                              diagnostics=diagnostics)
        self.accepted(b"Other", 1, 1, candidates=((1, "Other", "Other"),))
        second = self.accepted(data, 3, 2, 0, 1, candidates=candidates,
                               diagnostics=diagnostics)
        self.assertEqual(first, second)
        for obj, field, replacement in ((first, "status", "rejected"),
                                         (first.candidates[0], "raw_title", "Other"),
                                         (first.diagnostics[0], "code", "blank_line")):
            with self.assertRaises((AttributeError, TypeError)):
                setattr(obj, field, replacement)
        for seq in (first.candidates, first.diagnostics):
            with self.assertRaises((AttributeError, TypeError)):
                seq[0] = seq[0]
            self.assertFalse(hasattr(seq, "append"))
        for obj, expected in (
            (first, {"status", "source_format", "intent_kind", "candidates",
                     "diagnostics", "candidate_count", "skipped_line_count",
                     "rejected_line_count", "physical_line_count"}),
            (first.candidates[0], {"line_index", "raw_title", "display_hint",
                                   "identity_status"}),
            (first.diagnostics[0], {"scope", "code", "line_index"}),
        ):
            actual = {name for name in dir(obj) if not name.startswith("_")
                      and not callable(getattr(obj, name))}
            self.assertEqual(actual, expected)
        self.assertNotIn(URL, repr(first.diagnostics))
        self.assertEqual(first, second)
