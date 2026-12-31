"""Per-source catalogue queue. PostgreSQL partial uniqueness serializes admission."""
from typing import NamedTuple

from django.db import connection, transaction
from django.utils import timezone

from tracker.models import CatalogueWorkRequester


class Admission(NamedTuple):
    source: str
    id: int
    status: str


@transaction.atomic
def enqueue(sources, refresh=None):
    rows = []
    with connection.cursor() as cursor:
        for source in sorted(set(sources)):
            cursor.execute("""
                INSERT INTO tracker_cataloguesourcework
                    (source, status, requested_at, attempts, last_error)
                VALUES (%s, 'pending', %s, 0, '')
                ON CONFLICT (source) WHERE status IN ('pending','running')
                DO UPDATE SET source = EXCLUDED.source RETURNING id, status
            """, [source, timezone.now()])
            rows.append(Admission(source, *cursor.fetchone()))
    if refresh is not None:
        for row in rows:
            CatalogueWorkRequester.objects.get_or_create(work_id=row.id, availability_refresh=refresh)
    return rows
