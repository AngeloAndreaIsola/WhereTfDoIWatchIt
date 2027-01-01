from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Movie, WatchlistFind
from .services.entitlement_selections import viewer_id
from .services.filtering import apply_composable_filters
from .services.preferences import build_preference
from .services.refresh_requests import refresh_states_for
from .services.watchability import WatchabilityStatus

PAGE_SIZE = 20


def _messages(user_id):
    return WatchlistFind.objects.filter(
        user_id=user_id, notify=True, found_at__isnull=False, dismissed_at__isnull=True,
    )


def _entries(rows, user_id):
    if not rows:
        return []
    titles = Q()
    for row in rows:
        titles |= Q(content_type=row.content_type, tmdb_id=row.tmdb_id)
    movies = list(Movie.objects.visible().filter(titles))
    watchable = set()
    if movies:
        preference = build_preference(user_id)
        evaluated, _ = apply_composable_filters(
            movies, {}, preference, current_country=preference.current_country or "US",
            refresh_states=refresh_states_for({movie.pk for movie in movies}),
        )
        for result in evaluated:
            if result["watchability"].status in (WatchabilityStatus.WATCHABLE_HERE,
                                                 WatchabilityStatus.WATCHABLE_VPN):
                movie = result["movie"]
                watchable.add((movie.content_type, movie.tmdb_id))

    return [{
        "id": row.pk, "content_type": row.content_type, "tmdb_id": row.tmdb_id,
        "first_checked_at": row.first_checked_at, "found_at": row.found_at, "notify": row.notify,
        "title": row.title, "poster_path": row.poster_path, "provider_slug": row.provider_slug,
        "provider_name": row.provider_name, "country": row.country, "access_type": row.access_type,
        "needs_vpn": row.needs_vpn, "read_at": row.read_at, "dismissed_at": row.dismissed_at,
        "is_read": row.read_at is not None,
        "watchable_now": (row.content_type, row.tmdb_id) in watchable,
    } for row in rows]


@api_view(["GET"])
def updates(request):
    user_id = viewer_id(request)
    messages = _messages(user_id)
    try:
        page = int(request.query_params.get("page", 1))
    except ValueError:
        page = 0
    if page < 1:
        return Response({"error": "Expected a positive page number"}, status=400)
    count = messages.count()
    start = (page - 1) * PAGE_SIZE
    rows = messages.order_by("-found_at", "-pk")[start:start + PAGE_SIZE] if start < count else []
    return Response({
        "unread_count": messages.filter(read_at__isnull=True).count(), "count": count,
        "has_next": start + PAGE_SIZE < count, "results": _entries(rows, user_id),
    })


@api_view(["PATCH"])
def change_update(request, pk):
    user_id = viewer_id(request)
    messages = _messages(user_id)
    row = get_object_or_404(messages, pk=pk)
    data = request.data
    if isinstance(data, dict) and len(data) == 1 and type(data.get("read")) is bool:
        row.read_at = timezone.now() if data["read"] else None
        row.save(update_fields=["read_at"])
    elif isinstance(data, dict) and len(data) == 1 and data.get("dismissed") is True:
        row.dismissed_at = timezone.now()
        row.save(update_fields=["dismissed_at"])
    else:
        return Response({"error": "Expected read (boolean) or dismissed (true)"}, status=400)
    return Response({
        "entry": _entries([row], user_id)[0],
        "unread_count": messages.filter(read_at__isnull=True).count(),
    })


@api_view(["POST"])
def read_all(request):
    _messages(viewer_id(request)).filter(read_at__isnull=True).update(read_at=timezone.now())
    return Response({"unread_count": 0})
