"""Which stored title a viewer is shown (#156). Display only, never identity."""
from __future__ import annotations

from django.db.models import F, Func, Q, TextField
from django.db.models.lookups import IContains

from tracker.models import Movie, Preference


def display_title(movie: Movie, preference: Preference | None) -> str:
    """The title for this viewer; ``Movie.title`` when nothing better is stored."""
    if preference is None or movie.title_is_override or movie.titles_fetched_at is None:
        return movie.title
    if preference.title_mode == "original":
        candidates = [movie.original_title]
    elif preference.title_mode == "local":
        candidates = _local_titles(movie, preference.title_locale)
    else:
        candidates = []
    return next(filter(None, [*candidates, movie.english_title]), movie.title)


def _local_titles(movie: Movie, locale: str) -> list[str]:
    translated = movie.translated_titles or {}
    language = locale.split("-")[0]
    titles = [translated.get(locale, "")]
    if language == "en":
        titles.append(movie.english_title)
    titles += [translated[key] for key in sorted(translated) if key.split("-")[0] == language]
    if movie.original_language == language:
        titles.append(movie.original_title)
    return titles


def tracked_display_titles(tmdb_ids, preference: Preference) -> dict[tuple[int, str], str]:
    """Shown titles of tracked rows by typed identity, in one query.

    For TMDb result lists: a title without fetched titles or a manual override
    is absent, so the caller keeps the title TMDb returned.
    """
    movies = Movie.objects.visible().filter(
        Q(titles_fetched_at__isnull=False) | Q(title_is_override=True), tmdb_id__in=tmdb_ids,
    )
    return {(m.tmdb_id, m.content_type): display_title(m, preference) for m in movies}


def title_search(text: str, prefix: str = "") -> Q:
    """Match any stored title variant; ``prefix`` is the path to the movie."""
    # Only the values: matching the raw JSON would also match locale keys.
    translations = Func(
        F(f"{prefix}translated_titles"),
        template="array_to_string(ARRAY(SELECT value FROM jsonb_each_text(%(expressions)s)), E'\\n')",
        output_field=TextField(),
    )
    return (
        Q(**{f"{prefix}title__icontains": text})
        | Q(**{f"{prefix}original_title__icontains": text})
        | Q(**{f"{prefix}english_title__icontains": text})
        | Q(IContains(translations, text))
    )


def title_matches(movie: Movie, text: str) -> bool:
    """:func:`title_search` for an already loaded movie."""
    titles = (
        movie.title, movie.original_title, movie.english_title,
        *(movie.translated_titles or {}).values(),
    )
    return any(text.lower() in (title or "").lower() for title in titles)
