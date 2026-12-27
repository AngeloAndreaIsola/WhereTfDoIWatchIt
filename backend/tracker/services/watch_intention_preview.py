"""Pure preview of explicitly supplied synthetic manual/editorial title lines.

This module does not resolve identity, fetch sources or persist anything.
"""
from dataclasses import dataclass

SOURCE_FORMAT = "synthetic_manual_editorial_v1"
INTENT_KIND = "watch_intention"
MAX_BYTES = 262_144
MAX_LINES = 2_000
MAX_LINE_CODEPOINTS = 512


@dataclass(frozen=True, slots=True)
class PreviewCandidate:
    line_index: int
    raw_title: str
    display_hint: str
    identity_status: str


@dataclass(frozen=True, slots=True)
class PreviewDiagnostic:
    scope: str
    code: str
    line_index: int | None


@dataclass(frozen=True, slots=True)
class PreviewResult:
    status: str
    source_format: str | None
    intent_kind: str
    candidates: tuple[PreviewCandidate, ...]
    diagnostics: tuple[PreviewDiagnostic, ...]
    candidate_count: int
    skipped_line_count: int
    rejected_line_count: int
    physical_line_count: int


def _fatal(code: str, source_format: str | None, line_index: int | None = None) -> PreviewResult:
    return PreviewResult(
        "rejected", source_format, INTENT_KIND, (),
        (PreviewDiagnostic("input", code, line_index),), 0, 0, 0, 0,
    )


def _forbidden(text: str) -> bool:
    for index, char in enumerate(text):
        codepoint = ord(char)
        if char == "\r":
            if index + 1 == len(text) or text[index + 1] != "\n":
                return True
        elif (codepoint < 32 and char not in ("\t", "\n")) or (
            0x7F <= codepoint <= 0x9F or char in ("\u2028", "\u2029", "\ufeff")
        ):
            return True
    return False


def _physical_lines(text: str) -> list[str]:
    if not text:
        return []
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    # CR is allowed only as part of CRLF, already validated globally.
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def _ascii_prefix(text: str, prefix: str) -> bool:
    actual = text[:len(prefix)]
    return actual.isascii() and actual.lower() == prefix


def _structured_hint(hint: str) -> bool:
    if hint in ("{", "["):
        return True
    for prefix in ("<!doctype html", "<html"):
        if _ascii_prefix(hint, prefix) and (
            len(hint) == len(prefix) or hint[len(prefix)] in " \t>"
        ):
            return True
    return False


def _url_only(hint: str) -> bool:
    return " " not in hint and "\t" not in hint and any(
        _ascii_prefix(hint, prefix) for prefix in ("http://", "https://", "www.")
    )


def preview_manual_editorial(data: bytes, source_format: str) -> PreviewResult:
    """Return a bounded, nonpersistent preview; no source is accessed."""
    if not isinstance(data, bytes) or not isinstance(source_format, str):
        return _fatal("unsupported_input_type", None)
    if source_format != SOURCE_FORMAT:
        return _fatal("unsupported_source_format", None)
    if len(data) > MAX_BYTES:
        return _fatal("input_bytes_exceeded", SOURCE_FORMAT)
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return _fatal("invalid_utf8", SOURCE_FORMAT)
    if text.startswith("\ufeff"):
        text = text[1:]
    if _forbidden(text):
        return _fatal("forbidden_character", SOURCE_FORMAT)
    lines = _physical_lines(text)
    if len(lines) > MAX_LINES:
        return _fatal("physical_line_limit_exceeded", SOURCE_FORMAT)
    for index, raw in enumerate(lines, start=1):
        if len(raw) > MAX_LINE_CODEPOINTS:
            return _fatal("line_codepoint_limit_exceeded", SOURCE_FORMAT, index)
    first_hint = next((hint for raw in lines if (hint := raw.strip(" \t"))), "")
    if _structured_hint(first_hint):
        return _fatal("unsupported_structured_input", SOURCE_FORMAT)

    candidates: list[PreviewCandidate] = []
    diagnostics: list[PreviewDiagnostic] = []
    skipped = rejected = 0
    for index, raw in enumerate(lines, start=1):
        hint = raw.strip(" \t")
        if not hint:
            skipped += 1
            diagnostics.append(PreviewDiagnostic("line", "blank_line", index))
        elif _url_only(hint):
            rejected += 1
            diagnostics.append(PreviewDiagnostic("line", "url_only_unsupported", index))
        else:
            candidates.append(PreviewCandidate(index, raw, hint, "unresolved"))
    return PreviewResult(
        "accepted", SOURCE_FORMAT, INTENT_KIND, tuple(candidates), tuple(diagnostics),
        len(candidates), skipped, rejected, len(lines),
    )
