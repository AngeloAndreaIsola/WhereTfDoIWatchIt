"""Fetch the original, English and translated titles of titles that have none.

Previews by default; ``--apply`` makes one TMDb request per title and stores
only the display titles, under the same ownership fence as other TMDb writes.
A fetched title is never requested again, so an interrupted or limited run
continues where it ended. ``processed = updated + unchanged + skipped + failed``.
"""
from __future__ import annotations

import time

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS, transaction

from availability.services.candidate_gateway import TMDbCandidateGateway

from ...models import Movie
from ...services.enrichment import (
    apply_display_titles, capture_publication_snapshot, lock_publication_row,
    provider_identity_matches,
)
from ...services.tmdb import TMDbClient

REQUEST_INTERVAL = 0.25  # seconds before every request: at most 4 per second
MAX_ATTEMPTS = 3  # per title, when rate limited
DEFAULT_RETRY_AFTER = 60
MAX_RETRY_AFTER = 300
MAX_CONSECUTIVE_FAILURES = 5


class _RateLimited(Exception):
    pass


class Command(BaseCommand):
    help = "Fetch original, English and translated titles from TMDb. Previews unless --apply is given."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Request and store the titles.")
        parser.add_argument("--limit", type=int, help="Process at most this many titles.")

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit is not None and limit < 1:
            raise CommandError("--limit must be at least 1.")
        pending = Movie.objects.visible().filter(tmdb_id__gt=0, titles_fetched_at=None).order_by("pk")
        total = pending.count()
        selected = total if limit is None else min(limit, total)
        self.stdout.write(f"pending={total} selected={selected}")
        if not options["apply"]:
            self.stdout.write("Preview only: no requests made, nothing written. Use --apply to run.")
            return
        if not TMDbClient.is_configured():
            raise CommandError("TMDB_API_KEY is not configured.")

        client = TMDbClient(settings.TMDB_API_KEY)
        counts = dict.fromkeys(("updated", "unchanged", "skipped", "failed"), 0)
        failures_in_a_row = 0
        stopped = None
        for pk in list(pending.values_list("pk", flat=True)[:selected]):
            movie = Movie.objects.visible().filter(pk=pk).first()
            try:
                outcome, problem = self._process(client, movie) if movie else ("skipped", None)
            except _RateLimited as error:
                outcome, problem, stopped = "failed", "HTTP 429", str(error)
            counts[outcome] += 1
            if problem:
                self.stderr.write(f"failed {movie.content_type} tmdb_id={movie.tmdb_id}: {problem}")
            # A title TMDb does not have says nothing about the next one.
            if outcome != "failed":
                failures_in_a_row = 0
            elif problem != "HTTP 404":
                failures_in_a_row += 1
            if failures_in_a_row >= MAX_CONSECUTIVE_FAILURES:
                stopped = f"{failures_in_a_row} failures in a row"
            if stopped:
                break

        self.stdout.write(
            f"processed={sum(counts.values())} "
            + " ".join(f"{name}={count}" for name, count in counts.items())
            + f" pending={pending.count()}"
        )
        if stopped:
            raise CommandError(f"Stopped early: {stopped}. Run again later to continue.")

    def _process(self, client, movie) -> tuple[str, str | None]:
        """Return the outcome and, for a failure, a reason that is safe to print."""
        snapshot = capture_publication_snapshot(movie)
        if snapshot is None or snapshot.observed["titles_fetched_at"] is not None:
            return "skipped", None
        try:
            details = self._fetch(client, snapshot)
        except requests.RequestException as error:
            # The message can contain the request URL, and so the API key.
            status = getattr(error.response, "status_code", None)
            return "failed", f"HTTP {status}" if status else type(error).__name__
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            return "failed", f"unusable answer ({type(error).__name__})"
        if not provider_identity_matches(details, snapshot.tmdb_id, snapshot.content_type):
            return "failed", "answer is for another title"
        if details.translated_titles is None:
            return "failed", "answer has no translations list"
        with transaction.atomic(using=DEFAULT_DB_ALIAS):
            persisted = lock_publication_row(snapshot)
            if persisted is None:
                return "skipped", None
            changed = apply_display_titles(persisted, details, snapshot)
            if changed:
                persisted.save(using=DEFAULT_DB_ALIAS, update_fields=changed)
        return ("updated" if changed else "unchanged"), None

    def _fetch(self, client, snapshot):
        for attempt in range(1, MAX_ATTEMPTS + 1):
            time.sleep(REQUEST_INTERVAL)
            try:
                return client.details(snapshot.tmdb_id, content_type=snapshot.content_type)
            except requests.HTTPError as error:
                if error.response is None or error.response.status_code != 429:
                    raise
                wait = TMDbCandidateGateway._parse_retry_after(error.response.headers.get("Retry-After"))
            wait = DEFAULT_RETRY_AFTER if wait is None else wait
            if wait > MAX_RETRY_AFTER:
                raise _RateLimited(f"TMDb rate limit asks to wait {wait:.0f} seconds")
            if attempt < MAX_ATTEMPTS:
                self.stderr.write(f"rate limited, waiting {wait:.0f} seconds")
                time.sleep(wait)
        raise _RateLimited(f"TMDb rate limit still active after {MAX_ATTEMPTS} attempts")
