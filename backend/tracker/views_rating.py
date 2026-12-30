import math

from django.db import transaction
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Movie, UserMovieData
from .serializers import UserMovieDataSerializer
from .services.entitlement_selections import viewer_id
from .services.identity_revisions import current_revision_id, same_current_revision


@api_view(["POST"])
def set_rating(request, tmdb_id: int):
    if not isinstance(request.data, dict) or "rating" not in request.data:
        return Response({"error": "rating is required"}, status=400)
    rating = request.data["rating"]
    if rating is not None:
        # Match mark_movie_watched, including numeric strings but excluding bool.
        try:
            rating = float(rating) if type(rating) in (int, float, str) else math.nan
        except (ValueError, OverflowError):
            rating = math.nan
        if not 1 <= rating <= 10:
            return Response({"error": "rating must be a number from 1 to 10"}, status=400)

    titles = Movie.objects.visible().filter(tmdb_id=tmdb_id)
    content_type = request.query_params.get("content_type")
    if content_type in ("movie", "series"):
        titles = titles.filter(content_type=content_type)
    elif content_type:
        return Response({"error": "content_type must be 'movie' or 'series'"}, status=400)
    user_id = viewer_id(request)
    with transaction.atomic():
        # Resolve under the same Movie lock as mark_movie_watched. No provider
        # work intervenes, so we needn't create a revision to take a snapshot.
        matches = list(titles.order_by("pk").select_for_update()[:2])
        if not matches:
            return Response({"error": "movie not found"}, status=404)
        if len(matches) > 1:
            return Response({
                "error": "content_type is required: multiple titles share this TMDb ID",
                "content_types": sorted(m.content_type for m in matches),
            }, status=409)
        movie = matches[0]
        if movie.identity_revisions.exclude(origin="unknown").exists() and not same_current_revision(
            movie.pk, current_revision_id(movie.pk), tmdb_id, movie.content_type,
        ):
            return Response({
                "error": "Title identity could not be verified",
                "code": "TITLE_IDENTITY_UNVERIFIED", "retryable": False,
            }, status=409)
        row = UserMovieData.objects.filter(user_id=user_id, movie=movie).first()
        if row is None:
            if rating is not None:
                row = UserMovieData.objects.create(user_id=user_id, movie=movie, rating=rating)
        else:
            row.rating = rating
            row.save(update_fields=["rating", "updated_at"])

    return Response({
        "message": "Rating cleared" if rating is None else "Rating saved",
        "user_data": UserMovieDataSerializer(row).data if row else None,
    })
