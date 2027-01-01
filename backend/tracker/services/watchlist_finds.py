"""Remember the first watchable verdict for each viewer and title."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from tracker.models import WatchlistFind, WatchlistItem
from tracker.services.display_titles import display_title
from tracker.services.filtering import apply_composable_filters
from tracker.services.preferences import build_preference
from tracker.services.refresh_requests import refresh_states_for
from tracker.services.watchability import WatchabilityStatus


def check_all_watchlists():
    for user_id in WatchlistItem.objects.values_list("user_id", flat=True).distinct():
        check_watchlist(user_id)


def check_watchlist(user_id, *, now=None):
    now = now or timezone.now()
    items = WatchlistItem.objects.filter(
        user_id=user_id, movie__is_quarantined=False,
    ).select_related("movie").order_by("added_at", "pk")
    oldest = {}
    for item in items:
        oldest.setdefault((item.movie.content_type, item.movie.tmdb_id), item)
    if not oldest:
        return 0

    existing = {
        (row.content_type, row.tmdb_id): row
        for row in WatchlistFind.objects.filter(user_id=user_id, tmdb_id__in={k[1] for k in oldest})
    }
    movies = [item.movie for key, item in oldest.items() if key not in existing or not existing[key].found_at]
    if not movies:
        return 0
    preference = build_preference(user_id)
    evaluated, _ = apply_composable_filters(
        movies, {}, preference, current_country=preference.current_country or "US",
        refresh_states=refresh_states_for({movie.pk for movie in movies}),
    )

    new, pending = [], {}
    for result in evaluated:
        movie = result["movie"]
        key = (movie.content_type, movie.tmdb_id)
        row = existing.get(key)
        if row is None:
            row = WatchlistFind(user_id=user_id, content_type=movie.content_type,
                                tmdb_id=movie.tmdb_id, first_checked_at=now)
            new.append(row)
        verdict = result["watchability"]
        if verdict.status not in (WatchabilityStatus.WATCHABLE_HERE, WatchabilityStatus.WATCHABLE_VPN):
            continue
        offer = verdict.best_offer
        row.found_at = now
        row.title = display_title(movie, preference)
        row.poster_path = movie.poster_path
        row.provider_slug = offer.service
        row.provider_name = offer.service_display or offer.service
        row.country = offer.country or ""
        row.access_type = offer.access_type or ""
        row.needs_vpn = verdict.status == WatchabilityStatus.WATCHABLE_VPN
        if row.pk is not None:
            item = oldest[key]
            quiet = timedelta(days=1 if item.source == "manual" else 14)
            row.notify = now >= item.added_at + quiet
            pending[row.pk] = row

    with transaction.atomic():
        # Concurrent first checks insert silent snapshots in the same key order.
        new.sort(key=lambda row: (row.content_type, row.tmdb_id))
        WatchlistFind.objects.bulk_create(new, ignore_conflicts=True)
        # PostgreSQL rechecks found_at after waiting for a competing writer.
        locked = WatchlistFind.objects.select_for_update().filter(
            pk__in=pending, found_at__isnull=True,
        ).order_by("pk").values_list("pk", flat=True)
        updates = [pending[pk] for pk in locked]
        WatchlistFind.objects.bulk_update(updates, [
            "found_at", "notify", "title", "poster_path", "provider_slug",
            "provider_name", "country", "access_type", "needs_vpn",
        ])
    return sum(row.notify for row in updates)
