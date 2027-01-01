"""Daily refresh of everyone's stale watchlist titles within one API budget.

Default budget: 90 calls/day (10 reserve for ad-hoc user-initiated fetches).
"""
from __future__ import annotations

import json
import logging

from django.core.management.base import BaseCommand

from ...models import WatchlistItem
from ...services.bulk_refresh import process_watchlist_refresh
from ...services.owner import legacy_owner_id

logger = logging.getLogger(__name__)

DAILY_BUDGET = 90


class Command(BaseCommand):
    help = "Refresh stalest watchlist Availability rows for movies and series within the daily API budget."

    def add_arguments(self, parser):
        parser.add_argument(
            "--budget",
            type=int,
            default=DAILY_BUDGET,
            help=f"Maximum API calls to make (default {DAILY_BUDGET}).",
        )

    def handle(self, *args, **options):
        remaining = options["budget"]
        # Skip lists the sweep cannot use: for those it would take every title.
        owners = list(
            WatchlistItem.objects.filter(movie__is_quarantined=False, movie__tmdb_id__gt=0)
            .order_by("user_id").values_list("user_id", flat=True).distinct()
        )
        # Nobody has a usable list: sweep every title once, as the owner.
        for user_id in owners or [legacy_owner_id()]:
            summary = process_watchlist_refresh(
                budget=remaining,
                user_id=user_id,
                content_types=["movie", "series"],
            )
            self.report(summary)
            # One budget for everybody: a second watchlist never adds calls.
            remaining = summary.get("remaining_budget", 0)
            if remaining <= 0:
                break

    def report(self, summary):
        summary_str = json.dumps(summary, indent=2)
        if summary.get("rate_limited"):
            self.stdout.write(self.style.WARNING(
                f"Watchlist refresh stopped early due to rate limit.\nSummary:\n{summary_str}"
            ))
        else:
            self.stdout.write(self.style.SUCCESS(
                f"Watchlist refresh completed.\nSummary:\n{summary_str}"
            ))
