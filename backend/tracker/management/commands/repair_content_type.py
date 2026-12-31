"""Guarded, dry-run-first repair of titles stored under the wrong media type.

TMDb numbers films and series separately, so a series stored as a film shows
the metadata of an unrelated film with the same number. This moves explicitly
named rows to the other type, keeping their TMDb number, title and user state.

The stored title must be one of the titles TMDb gives the number under the
target type. A row is refused if its title is a user override, if the target
identity already exists, or if availability, a mapping, a suggested match or a
review was recorded under the current type, because those describe the other
work.

The default is a preview that reads TMDb and writes nothing. ``--apply`` needs
the exact ``<database>@<host>`` token. Each row is its own transaction: the
identity revision is retired, all metadata is replaced and an audit is stored.
A refused row does not stop the others; at most it gains the first identity
revision that any refresh would also have created.
"""

import json
from datetime import datetime

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS, IntegrityError, connection, transaction

from tracker.models import Movie, MovieIdentityAudit
from tracker.services.enrichment import (
    apply_display_titles, capture_publication_snapshot, lock_publication_row,
    provider_identity_matches, usable_title,
)
from tracker.services.identity_revisions import (
    DISPLAY_TITLE_FIELDS, capture_current_revision, retire_current_revision,
)
from tracker.services.tmdb import TMDbClient

from .quarantine_fixture_movies import snapshot as row_snapshot

METADATA = ("canonical_title", "year", "overview", "poster_path", "genres", "genre_ids",
            "cast", "director", "seasons_data", "tmdb_rating")
# These belong to the title the user chose, not to the wrong type.
USER_STATE = {"watchlist_items", "user_data", "watch_events", "identity_audits", "refresh_requests"}


class Refused(Exception):
    pass


def _check(movie, target_type):
    if movie.title_is_override:
        raise Refused("the title is a deliberate user override")
    references = row_snapshot(movie, DEFAULT_DB_ALIAS)["references"]
    blocking = sorted(name for name, count in references.items() if name not in USER_STATE and count)
    if blocking:
        raise Refused("recorded under the current type: " + ", ".join(blocking))
    other = Movie.objects.filter(tmdb_id=movie.tmdb_id, content_type=target_type).exclude(pk=movie.pk).first()
    if other is not None:
        raise Refused(f"the target identity already exists as id={other.pk}")


def _titles(details):
    titles = [details.title, details.original_title, details.english_title,
              *(details.translated_titles or {}).values()]
    return {title.strip().casefold() for title in titles if title and title.strip()}


def _json(value):
    return value.isoformat() if isinstance(value, datetime) else value


class Command(BaseCommand):
    help = "Preview or apply a change of media type for explicitly named titles."

    def add_arguments(self, parser):
        parser.add_argument("--movie-id", type=int, nargs="+", required=True)
        parser.add_argument("--to", choices=("movie", "series"), required=True)
        parser.add_argument("--apply", action="store_true", help="Write the change (default: preview).")
        parser.add_argument("--confirm-target", default="", help="Required with --apply: <database>@<host>.")

    def handle(self, *args, **options):
        actual = connection.settings_dict
        token = f"{actual.get('NAME') or ''}@{actual.get('HOST') or ''}"
        if options["apply"] and options["confirm_target"] != token:
            raise CommandError(f"Confirmation must equal the exact target token {token!r}")
        client = TMDbClient(settings.TMDB_API_KEY)
        refused = 0
        for pk in dict.fromkeys(options["movie_id"]):
            try:
                result = self._repair(client, pk, options["to"], options["apply"])
            except (Refused, IntegrityError) as error:
                refused += 1
                reason = str(error) if isinstance(error, Refused) else "another writer changed it at the same time"
                result = {"status": "refused", "reason": reason}
            self.stdout.write(json.dumps({"id": pk, **result}, ensure_ascii=False))
        if refused:
            raise CommandError(f"{refused} refused; those titles were not changed.")

    def _repair(self, client, pk, target_type, apply):
        movie = Movie.objects.visible().filter(pk=pk).first()
        if movie is None:
            raise Refused("no visible title has this id")
        if movie.content_type == target_type:
            return {"status": "already_correct", "title": movie.title}
        _check(movie, target_type)
        # Only --apply may create a missing first revision.
        observed = capture_publication_snapshot(movie) if apply else None
        if apply and observed is None:
            raise Refused("its identity revision could not be verified")
        try:
            details = client.details(movie.tmdb_id, content_type=target_type)
        except (requests.RequestException, AttributeError, KeyError, TypeError, ValueError):
            raise Refused("TMDb gave no usable answer for the target type") from None  # may hold the API key
        if not provider_identity_matches(details, movie.tmdb_id, target_type):
            raise Refused("TMDb answered for another title")
        if not usable_title(details.title):
            raise Refused("TMDb gave no usable title")
        if movie.title.strip().casefold() not in _titles(details):
            raise Refused(f"the stored title is not a TMDb title of this {target_type} ({details.title!r})")
        report = {"tmdb_id": movie.tmdb_id, "title": movie.title, "tmdb_title": details.title,
                  "from": movie.content_type, "to": target_type, "year": [movie.year, details.year]}
        if not apply:
            return {"status": "would_change", **report}

        with transaction.atomic():
            current = lock_publication_row(observed)
            if current is None or current.title != movie.title:
                raise Refused("the title changed during the check; run the preview again")
            _check(current, target_type)
            audited = ("content_type", *METADATA, "runtime_minutes", *DISPLAY_TITLE_FIELDS)
            before = {field: getattr(current, field) for field in audited}
            retire_current_revision(current)
            current.content_type = target_type
            for field in METADATA:
                value = details.title if field == "canonical_title" else getattr(
                    details, "rating" if field == "tmdb_rating" else field)
                default = Movie._meta.get_field(field).get_default()
                setattr(current, field, default if value is None else value)
            current.runtime_minutes = None
            current.save()
            capture_current_revision(current)
            # Titles belong to the new ownership period, so observe that one.
            titles = apply_display_titles(current, details, capture_publication_snapshot(current))
            if titles:
                current.save(update_fields=titles)
            MovieIdentityAudit.objects.create(
                movie=current, movie_pk=current.pk, operation="repair", provenance="content_type_repair",
                changes={field: {"old": _json(old), "new": _json(getattr(current, field))}
                         for field, old in before.items() if old != getattr(current, field)},
            )
        return {"status": "changed", **report}
