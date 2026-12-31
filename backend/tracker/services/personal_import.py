"""Import a person's own list of titles: preview, match, confirm and undo.

Nothing is stored before confirmation except a daily count of TMDb requests.
Titles never reach the log: only error types and counts do.
"""
import logging
import re

import requests
from django.conf import settings

from ..models import UserMovieData, WatchlistItem
from .letterboxd import _candidate_dict, _exact_title_decision, _normalize_title
from .rate_limit import RateLimiter, RateLimitExceeded
from .tmdb import TMDbClient
from .watch_intention_preview import SOURCE_FORMAT, _url_only, preview_manual_editorial

logger = logging.getLogger(__name__)

SOURCE = "personal_import"
TMDB_BUDGET = "tmdb_personal_import"
TMDB_DAILY_LIMIT = 2_000
GROUP_SIZE = 10
MAX_TITLE_LENGTH = 200
MAX_CANDIDATES = 5
MIN_YEAR, MAX_YEAR = 1870, 2100

_LIST_NUMBER = re.compile(r"[0-9]{1,4}[.)](?:\s+|$)")
_FINAL_YEAR = re.compile(r"(.*?)\s*\(([0-9]{4})\)")


class PersonalImportError(Exception):
    """Refused input. ``code`` is safe to show and to log."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def reserve_tmdb_request() -> None:
    """Count one TMDb request before it is made, or raise RateLimitExceeded."""
    RateLimiter(TMDB_BUDGET, daily_limit=TMDB_DAILY_LIMIT).acquire()


def valid_year(year) -> bool:
    return year is None or (type(year) is int and MIN_YEAR <= year <= MAX_YEAR)


def _split_year(text: str) -> tuple[str, int | None]:
    match = _FINAL_YEAR.fullmatch(text)
    if match and valid_year(int(match[2])):
        return match[1], int(match[2])
    return text, None


def _title_problem(title: str) -> str | None:
    if not _normalize_title(title):
        return "blank_title"
    if len(title) > MAX_TITLE_LENGTH:
        return "title_too_long"
    return "url_only_unsupported" if _url_only(title) else None


def preview_list(data: bytes) -> dict:
    """Read one title per line. Looks nothing up and stores nothing."""
    preview = preview_manual_editorial(data, SOURCE_FORMAT)
    if preview.status == "rejected":
        raise PersonalImportError(preview.diagnostics[0].code)
    hints = [(item.line_index, item.display_hint) for item in preview.candidates]
    if hints and all(_LIST_NUMBER.match(hint) for _, hint in hints):
        hints = [(line, _LIST_NUMBER.sub("", hint, count=1)) for line, hint in hints]

    rejected = [
        {"line": item.line_index, "reason": item.code}
        for item in preview.diagnostics if item.code != "blank_line"
    ]
    rows: dict[tuple[str, int | None], dict] = {}
    for line, hint in hints:
        title, year = _split_year(hint)
        if problem := _title_problem(title):
            rejected.append({"line": line, "reason": problem})
            continue
        row = rows.setdefault(
            (_normalize_title(title), year),
            {"row": len(rows) + 1, "lines": [], "title": title, "year": year},
        )
        row["lines"].append(line)
    return {
        "rows": list(rows.values()),
        "rejected": sorted(rejected, key=lambda item: item["line"]),
        "duplicate_count": sum(len(row["lines"]) - 1 for row in rows.values()),
    }


def _decide(results: list, title: str, year: int | None) -> tuple[str, str]:
    if not results:
        return "not_found", "no_results"
    pick, reason = _exact_title_decision(results, year, title)
    if pick is None:
        return "choose", reason
    # The shared decision accepts a result without a year; here that is a choice.
    if year is not None and pick.year != year:
        return "choose", "result_year_missing"
    return "found", reason


def _candidates(results: list, title: str, year: int | None, user_id: int) -> list[dict]:
    """The best few results, exact titles first, with what the viewer already has."""
    target = _normalize_title(title)
    best = sorted(results, key=lambda item: (
        target not in (_normalize_title(item.title), _normalize_title(item.original_title)),
        year is not None and item.year != year,
    ))[:MAX_CANDIDATES]
    ids = [item.tmdb_id for item in best]

    def owned(rows):
        # TMDb numbers films and series separately, so the type is part of the key.
        return set(rows.filter(user_id=user_id, movie__tmdb_id__in=ids).values_list(
            "movie__tmdb_id", "movie__content_type",
        ))

    listed = owned(WatchlistItem.objects)
    watched = owned(UserMovieData.objects.filter(is_watched=True))
    return [
        {
            **_candidate_dict(item),
            "in_watchlist": (item.tmdb_id, item.content_type) in listed,
            "is_watched": (item.tmdb_id, item.content_type) in watched,
        }
        for item in best
    ]


def _group(items) -> list[dict]:
    """Validate the shape shared by lookup rows and confirmed items."""
    if not isinstance(items, list) or not 1 <= len(items) <= GROUP_SIZE:
        raise PersonalImportError("invalid_group")
    if not all(isinstance(item, dict) and type(item.get("row")) is int for item in items):
        raise PersonalImportError("invalid_row")
    return items


def match_rows(rows, content_type, *, user_id: int) -> dict:
    """Look up each row on TMDb, counting every request before it is made."""
    if content_type not in ("movie", "series", "all"):
        raise PersonalImportError("invalid_content_type")
    for row in _group(rows):
        if not isinstance(row.get("title"), str) or not valid_year(row.get("year")):
            raise PersonalImportError("invalid_row")
    types = ("movie", "series") if content_type == "all" else (content_type,)
    # Ten rows of two searches must finish within the server's request timeout.
    client = TMDbClient(settings.TMDB_API_KEY, timeout=5)
    results, stopped, limit_reached = [], None, False
    for row in rows:
        title, year = row["title"].strip(), row.get("year")
        status, reason, candidates = "not_looked_up", stopped, []
        if problem := _title_problem(title):
            status, reason = "not_found", problem
        elif stopped is None:
            try:
                found = []
                for kind in types:
                    reserve_tmdb_request()
                    # No year filter: TMDb would hide results whose year differs.
                    found += client.search(title, content_type=kind)
            except RateLimitExceeded:
                reason = stopped = "limit_reached"
                limit_reached = True
            except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as exc:
                # The error text can hold the address, with the title and the key.
                logger.warning("personal_import_lookup_failed error=%s", type(exc).__name__)
                reason = stopped = "lookup_failed"
            else:
                status, reason = _decide(found, title, year)
                candidates = _candidates(found, title, year, user_id)
        results.append({
            "row": row["row"], "status": status, "reason": reason, "candidates": candidates,
        })
    return {"results": results, "limit_reached": limit_reached}
