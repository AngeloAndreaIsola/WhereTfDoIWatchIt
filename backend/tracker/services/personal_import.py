"""Import a person's own list of titles: preview, match, confirm and undo.

Nothing is stored before confirmation except a daily count of TMDb requests.
Titles never reach the log: only error types and counts do.
"""
import logging
import re

import requests
from django.conf import settings
from django.core import signing
from django.db import transaction

from ..models import Movie, MovieIdentityRevision, RefreshPriority, UserMovieData, WatchlistItem
from .enrichment import (
    capture_publication_snapshot, lock_publication_row, resolve_movie_for_association,
)
from .letterboxd import _candidate_dict, _exact_title_decision, _normalize_title
from .membership import get_or_create_watchlist_membership
from .rate_limit import RateLimiter, RateLimitExceeded
from .refresh_requests import request_availability_refresh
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
MAX_TMDB_ID = 2_147_483_647
RECEIPT_SALT = "tracker.personal_import.undo"
RECEIPT_MAX_AGE = 7 * 24 * 60 * 60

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
    if year is not None:
        # The year may single out one of a film and a series with the same title,
        # unless another result with that title has no year to compare.
        target = _normalize_title(title)
        same_title = [item for item in results if target in (
            _normalize_title(item.title), _normalize_title(item.original_title))]
        if [item.year for item in same_title].count(year) == 1 and all(
            item.year is not None for item in same_title
        ):
            return "found", "exact_title_unique_year"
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


def _own_title(tmdb_id: int, content_type: str):
    """The verified ownership of a title. Only an unknown title costs a request."""
    movie = Movie.objects.filter(tmdb_id=tmdb_id, content_type=content_type).first()
    if movie is not None:
        return capture_publication_snapshot(movie)
    reserve_tmdb_request()
    return resolve_movie_for_association(tmdb_id, content_type=content_type)[1]


def _add_to_watchlist(item: dict, *, user_id: int, country: str) -> WatchlistItem | None:
    """Add one title completely or not at all. None means it was already there."""
    owned = _own_title(item["tmdb_id"], item["content_type"])
    with transaction.atomic():
        movie = lock_publication_row(owned) if owned is not None else None
        if movie is None:
            raise PersonalImportError("title_unavailable")
        entry, created = get_or_create_watchlist_membership(movie, user_id=user_id, source=SOURCE)
        if not created:
            return None
        request_availability_refresh(
            movie, priority=RefreshPriority.WATCHLIST, country=country,
            expected_revision=MovieIdentityRevision.objects.get(pk=owned.revision_id),
        )
    return entry


def confirm_items(kind, items, *, user_id: int, country: str) -> dict:
    """Add the chosen titles and return a signed receipt for undoing exactly that."""
    if kind != "list":
        raise PersonalImportError("unsupported_kind")
    for item in _group(items):
        tmdb_id = item.get("tmdb_id")
        if type(tmdb_id) is not int or not 0 < tmdb_id <= MAX_TMDB_ID:
            raise PersonalImportError("invalid_tmdb_id")
        if item.get("content_type") not in ("movie", "series"):
            raise PersonalImportError("invalid_content_type")
    results, added = [], []
    for item in items:
        try:
            entry = _add_to_watchlist(item, user_id=user_id, country=country)
        except RateLimitExceeded:
            status = "limit_reached"
        except Exception as exc:  # One failed title must not stop the others or lose the receipt.
            logger.warning("personal_import_confirm_failed error=%s", type(exc).__name__)
            status = "failed"
        else:
            status = "already_there" if entry is None else "added"
            if entry is not None:
                added.append([entry.pk, entry.movie_id])
        results.append({"row": item["row"], "status": status})
    receipt = signing.dumps({"user": user_id, "watchlist": added}, salt=RECEIPT_SALT) if added else None
    return {"results": results, "undo_receipt": receipt}


def undo_import(receipt, *, user_id: int) -> dict:
    """Remove the entries named in a receipt. Repeating it changes nothing."""
    try:
        data = signing.loads(receipt, salt=RECEIPT_SALT, max_age=RECEIPT_MAX_AGE)
    except signing.SignatureExpired:
        raise PersonalImportError("receipt_expired") from None
    except (signing.BadSignature, TypeError, ValueError, AttributeError):
        raise PersonalImportError("invalid_receipt") from None
    if data["user"] != user_id:
        raise PersonalImportError("invalid_receipt")
    entries = WatchlistItem.objects.filter(user_id=user_id)
    with transaction.atomic():
        removed = entries.filter(
            pk__in=[pk for pk, _ in data["watchlist"]], source=SOURCE,
        ).delete()[1].get(WatchlistItem._meta.label, 0)
        # Still listed means the entry was changed, or removed and added again.
        kept = entries.filter(movie_id__in=[movie for _, movie in data["watchlist"]]).count()
    return {"removed_count": removed, "kept_count": kept}
