"""Observe current identities once. Historical caches know a pair, not its ownership period."""

from django.db import migrations


# The forward/reverse operations are each one transaction. Quiesce legacy writers
# before application. These locks also fence a late legacy write during the scan.
LOCK = """
LOCK TABLE tracker_movie, tracker_movieidentityrevision, tracker_refreshrequest,
    tracker_titleavailabilitycheck IN SHARE ROW EXCLUSIVE MODE;
"""

BACKFILL = LOCK + """
INSERT INTO tracker_movieidentityrevision (movie_id, origin, tmdb_id, content_type, recorded_at)
SELECT m.id, 'baseline', m.tmdb_id, m.content_type, statement_timestamp()
FROM tracker_movie m
WHERE m.tmdb_id > 0 AND m.content_type IN ('movie', 'series')
  AND NOT EXISTS (SELECT 1 FROM tracker_movieidentityrevision r
                  WHERE r.movie_id = m.id AND r.origin <> 'unknown');

INSERT INTO tracker_movieidentityrevision (movie_id, origin, recorded_at)
SELECT history.movie_id, 'unknown', statement_timestamp() FROM (
    SELECT movie_id FROM tracker_refreshrequest WHERE identity_revision_id IS NULL
    UNION
    SELECT movie_id FROM tracker_titleavailabilitycheck WHERE identity_revision_id IS NULL
) history
ON CONFLICT (movie_id) WHERE origin = 'unknown' DO NOTHING;

UPDATE tracker_refreshrequest h SET identity_revision_id = r.id
FROM tracker_movieidentityrevision r
WHERE h.identity_revision_id IS NULL AND r.movie_id = h.movie_id AND r.origin = 'unknown';
UPDATE tracker_titleavailabilitycheck h SET identity_revision_id = r.id
FROM tracker_movieidentityrevision r
WHERE h.identity_revision_id IS NULL AND r.movie_id = h.movie_id AND r.origin = 'unknown';
"""

UNDO = LOCK + """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM tracker_movieidentityrevision WHERE origin = 'captured' OR retired_at IS NOT NULL)
       OR EXISTS (SELECT 1 FROM tracker_refreshrequest h JOIN tracker_movieidentityrevision r
                  ON r.id = h.identity_revision_id WHERE r.origin <> 'unknown')
       OR EXISTS (SELECT 1 FROM tracker_titleavailabilitycheck h JOIN tracker_movieidentityrevision r
                  ON r.id = h.identity_revision_id WHERE r.origin <> 'unknown') THEN
        RAISE EXCEPTION 'Revision-aware history exists. Preserve it and roll back readers instead.';
    END IF;
END $$;
UPDATE tracker_refreshrequest SET identity_revision_id = NULL WHERE identity_revision_id IS NOT NULL;
UPDATE tracker_titleavailabilitycheck SET identity_revision_id = NULL WHERE identity_revision_id IS NOT NULL;
DELETE FROM tracker_movieidentityrevision WHERE origin IN ('baseline', 'unknown');
"""


class Migration(migrations.Migration):
    dependencies = [("tracker", "0066_movie_identity_revision")]
    operations = [migrations.RunSQL(BACKFILL, UNDO)]
