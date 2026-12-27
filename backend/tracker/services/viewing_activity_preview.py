"""Pure parser for the synthetic Title/Date viewing-observation preview.

This contract deliberately does not resolve titles, infer completed watches,
read files, or establish compatibility with any real provider export.
"""

from dataclasses import dataclass
from datetime import date
import re
from typing import Iterator


SOURCE_FORMAT = "synthetic_title_date_v1"
MAX_INPUT_BYTES = 5_242_880
MAX_DATA_RECORDS = 25_000
MAX_FIELD_CODEPOINTS = 4096
_ASCII_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


@dataclass(frozen=True, slots=True)
class Observation:
    record_index: int
    raw_title: str
    raw_date: str
    normalized_date: str | None
    identity_status: str = "unresolved"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    scope: str
    code: str
    record_index: int | None


@dataclass(frozen=True, slots=True)
class PreviewResult:
    status: str
    source_format: str
    observations: tuple[Observation, ...]
    diagnostics: tuple[Diagnostic, ...]
    observed_count: int
    rejected_row_count: int


@dataclass(frozen=True, slots=True)
class _Record:
    """Only the first two fields are retained; all fields count toward limits."""

    fields: tuple[str, ...]
    arity: int
    oversized: bool


class _MalformedCSV(Exception):
    """Internal sentinel without any raw field content."""


def _records(text: str) -> Iterator[_Record]:
    """Parse one complete logical record before deciding its resource errors.

    Scanning continues after an oversized field so malformed grammar in that
    record takes precedence. Buffers for retained fields never exceed the
    decoded field cap. Extra fields are counted and checked, not stored.
    """

    index = 0
    size = len(text)
    while index < size:
        fields: list[str] = []
        arity = 0
        chars: list[str] = []
        field_size = 0
        oversized = False
        state = "start"

        def append_char(char: str) -> None:
            nonlocal field_size, oversized
            field_size += 1
            if field_size > MAX_FIELD_CODEPOINTS:
                oversized = True
            elif arity < 2:
                chars.append(char)

        def finish_field() -> None:
            nonlocal arity, field_size, state
            if arity < 2:
                fields.append("".join(chars))
            arity += 1
            chars.clear()
            field_size = 0
            state = "start"

        while index < size:
            char = text[index]
            index += 1

            if state == "quoted":
                if char == '"':
                    state = "after_quote"
                else:
                    append_char(char)
                continue

            if state == "after_quote" and char == '"':
                append_char('"')
                state = "quoted"
                continue

            # Commas and record separators are structural outside quotes.
            if char == ",":
                finish_field()
                continue
            if char == "\n" or char == "\r":
                if char == "\r":
                    if index >= size or text[index] != "\n":
                        raise _MalformedCSV
                    index += 1
                finish_field()
                yield _Record(tuple(fields), arity, oversized)
                break

            if state == "after_quote":
                # Only a doubled quote, delimiter, record separator or EOF
                # can follow the closing quote.
                raise _MalformedCSV

            if char == '"':
                if state != "start":
                    raise _MalformedCSV
                state = "quoted"
            else:
                append_char(char)
                state = "unquoted"
        else:
            if state == "quoted":
                raise _MalformedCSV
            finish_field()
            yield _Record(tuple(fields), arity, oversized)


def _rejected(code: str) -> PreviewResult:
    return PreviewResult(
        "rejected", SOURCE_FORMAT, (), (Diagnostic("file", code, None),), 0, 0
    )


def parse_viewing_activity_preview(
    file_bytes: bytes, *, source_format: str
) -> PreviewResult:
    """Return a deterministic immutable preview of explicitly synthetic bytes.

    File-level failures are atomic. Row-level failures have a stable code and
    a logical one-based data-record index; diagnostics contain no raw values.
    """

    if source_format != SOURCE_FORMAT:
        return _rejected("unsupported_format")
    if len(file_bytes) > MAX_INPUT_BYTES:
        return _rejected("byte_limit")

    try:
        # utf-8-sig strips exactly one initial BOM; any remaining BOM is fatal.
        text = file_bytes.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        return _rejected("invalid_utf8")
    if "\x00" in text or "\ufeff" in text:
        return _rejected("forbidden_char")

    observations: list[Observation] = []
    diagnostics: list[Diagnostic] = []
    rejected_row_count = 0

    try:
        records = _records(text)
        header = next(records, None)
        if header is None:
            return _rejected("invalid_header")
        if header.oversized:
            return _rejected("field_limit")
        if header.arity != 2 or header.fields != ("Title", "Date"):
            return _rejected("invalid_header")

        for record_index, record in enumerate(records, start=1):
            # A grammar-valid oversized record is fatal before row admission.
            if record.oversized:
                return _rejected("field_limit")
            if record_index > MAX_DATA_RECORDS:
                return _rejected("row_limit")

            code = None
            if record.arity != 2:
                code = "invalid_column_count"
            else:
                raw_title, raw_date = record.fields
                if not raw_title.strip():
                    code = "blank_title"
                elif not raw_date.strip():
                    code = "blank_date"
                elif _ASCII_ISO_DATE.fullmatch(raw_date):
                    try:
                        date.fromisoformat(raw_date)
                    except ValueError:
                        code = "invalid_iso_date"
                    else:
                        observations.append(
                            Observation(record_index, raw_title, raw_date, raw_date)
                        )
                else:
                    observations.append(
                        Observation(record_index, raw_title, raw_date, None)
                    )
                    diagnostics.append(
                        Diagnostic("row", "date_unresolved", record_index)
                    )
            if code is not None:
                diagnostics.append(Diagnostic("row", code, record_index))
                rejected_row_count += 1
    except _MalformedCSV:
        return _rejected("malformed_csv")

    return PreviewResult(
        "ok",
        SOURCE_FORMAT,
        tuple(observations),
        tuple(diagnostics),
        len(observations),
        rejected_row_count,
    )
