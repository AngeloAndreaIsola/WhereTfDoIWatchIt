# Watchlist membership and legacy ownership

## Current write paths

One watchlist membership represents a user and a canonical Movie PK. Movie
and series rows may share a numerical TMDb ID and still represent distinct
memberships. `WatchlistItem.source` records how the first membership was
created. Repeat actions reuse that row and its provenance.

Manual addition and ambiguity resolution already locked the Movie before
looking up a membership. Letterboxd CSV and profile imports, MyAnimeList,
canonical CSV re-import, and Google Interests used independent lookup and
insert paths. A disposable PostgreSQL transaction reproduced an import
inserting a second row while a concurrent manual addition held the Movie
lock. The Django admin could also add a second source or move a membership
without checking the user's destination title under that lock.

All application entry paths now serialize on the same Movie row. API and
import writes reuse the lowest existing PK under the lock. Admin forms
hold that lock from validation to save in the admin POST transaction and
report a duplicate as a form error. The existing schema still constrains
`(movie_id, source)`. Direct database or fixture writes remain outside the
application lock protocol until database uniqueness is established.

## Read-only inventory

The serving snapshot used for the November 20 verification contained 195
memberships, zero duplicate user and movie groups, and no Django auth
accounts. Recheck the intended database immediately before any schema work.

On an approved isolated PostgreSQL restore, run
`python manage.py audit_watchlist_memberships` using an account with read
access to memberships, referencing tables, and watched records. The command
prints JSON from a single repeatable-read, read-only transaction and fails if
row-level security would filter the results.

The manifest lists duplicate groups across historical owners, each
membership's ID, source and timestamp, the lowest-PK survivor proposal, and
the group's watched data and events. It reports direct inbound foreign-key
constraints and matching rows, including composite keys. For referencing
tables without a primary key, matching entries include the foreign-key
values. Store the manifest with the controlled backup and review evidence.
Review logical references in jobs, archives and external systems separately.

The following SQL gives a duplicate-group summary:

```sql
SELECT user_id, movie_id, count(*) AS memberships,
       array_agg(id ORDER BY id) AS member_ids,
       array_agg(source ORDER BY id) AS sources
FROM tracker_watchlistitem
GROUP BY user_id, movie_id
HAVING count(*) > 1
ORDER BY user_id, movie_id;
```

If duplicates already exist, helpers reuse the lowest existing PK for
stable results. They leave all historical rows, membership provenance,
watched state, ratings and watch events available for review.

## Database constraint and reconciliation under #96

Review the authenticated owner contract before deciding whether the
constraint uses the legacy `(user_id, movie_id)` pair or the new authenticated
owner foreign key. Explicitly choose which authenticated account inherits
legacy user 1 and decide how dependent user state, exports and background
jobs resolve that owner. Replacing the current source-based uniqueness
before that decision would change access behavior in the single-user app.

For any duplicate group, prepare a reviewed manifest with each row's ID,
source and timestamp, the exact surviving membership, and all inbound
references. Preserve the provenance of every source in durable review
evidence. Keep `UserMovieData` and `MovieWatchEvent` records separate from
membership reconciliation. Require a fresh PostgreSQL backup with a
verified checksum and successful isolated restore before any approved
live cleanup.

After approval, pause membership writers, repeat the inventory and abort
on manifest or ownership drift. Rehearse reconciled data and the chosen
database constraint in a clone. Verify each owner's memberships, source
history and watched data and exercise concurrent inserts. Commit an
explicitly approved constraint only once there are zero unresolved
duplicate groups. Reopen writes only after the matching application and
worker checks pass. Roll back with the verified pre-change restore and
matching application image while writers remain paused.
