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
report a duplicate as a form error. Since migration `0075` the database also
refuses a second row for the same user and title, including from direct
database or fixture writes, which do not take the application lock.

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

On a database that has not been migrated yet, helpers reuse the lowest
existing PK for stable results. They leave all historical rows, membership
provenance, watched state, ratings and watch events available for review.

## Database constraint under #96

Migration `0075_watchlist_unique_owner_title` replaces the unique constraint on
`(movie_id, source)` with one on `(user_id, movie_id)`, as the owner approved on
#96 on 2026-11-22. Two people can now save the same title from the same source,
and one person cannot hold it twice. `user_id` stays the existing number; no
login account inherits legacy user 1. The migration changes no rows.

Both directions lock the table, look for rows that break the constraint about
to be added, and stop with nothing changed if there are any:

- **Forward** refuses when one user has a title more than once. Run the
  inventory above and prepare a reviewed manifest with each row's ID, source and
  timestamp, the surviving membership, and all inbound references. Keep
  `UserMovieData` and `MovieWatchEvent` records separate. Do not delete rows
  without approval.
- **Reverse** refuses when two users saved the same title from the same source,
  because the old constraint cannot hold both. Restore the backup instead.

The previous application version also works with the new constraint, so an
application rollback does not need the migration reversed.

Before migrating a live database: take a backup and check that it restores, stop
the workers and the web application, and repeat the inventory. Reopen after the
page and worker checks pass.
