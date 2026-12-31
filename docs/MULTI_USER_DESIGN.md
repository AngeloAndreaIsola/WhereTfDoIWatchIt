# Several people, one tracker: design for later

**Status:** proposal for issue #153. Nothing here is built or approved for building.
**Checked against:** master `218f9b5`.

The owner has decided that login and account management come last. This document
is the plan to pick up at that point. It adds no login, no migration and no
change to the running application.

The goal is modest: a few people who know each other use one installation. Each
has a private watchlist. They can choose to share some of it, see which titles
they have in common, and see who has which subscription in which country.

## 1. Where we are today

### Already separated by person

These tables carry a `user_id`. It is a plain number, not a link to an account.

| Data | Where | What to know |
|---|---|---|
| Subscriptions | `backend/tracker/models.py:707` | Unique per person and provider (line 736). No country. |
| Plans by country | `backend/tracker/models.py:1736` | Unique per person, provider and billing country (line 1751). |
| Preferences | `backend/tracker/models.py:748` | Nothing in the database prevents two rows for one person. |
| Watchlist | `backend/tracker/models.py:783` | The uniqueness rule ignores the person; see below. |
| Watched, rating, review | `backend/tracker/models.py:1510` | Unique per person and title (line 1522). |
| Watch events | `backend/tracker/models.py:1530` | Unique per person, title, date and link (line 1542). |
| Extension playback records | `backend/tracker/models.py:1574` | Has the column, but the writer never sets it. |

Most views already ask one function who the viewer is: `viewer_id`, in
`backend/tracker/services/entitlement_selections.py:17`. It returns the logged-in
account, then the configured `WTDW_LEGACY_OWNER_ID`, then 1. Tests in
`backend/tracker/tests/test_request_owner.py` cover this with two viewers.

Films, series, offers and provider catalogues are shared facts about the world.
They should stay shared.

### Still assumes one person, or user 1

1. **Two people cannot always save the same title.** The watchlist is unique on
   `(movie, source)` (`backend/tracker/models.py:790`). The current failure is
   recorded by `SecondOwnerSameTitleTests`
   (`backend/tracker/tests/test_request_owner.py:457`). Issue #96 owns the fix.
2. **The daily refresh serves only user 1**
   (`backend/tracker/management/commands/refresh_availability.py:34`).
3. **Refresh requests without a country use user 1's country.**
   `resolve_source_country` defaults to user 1
   (`backend/tracker/services/preferences.py:118`) and is called with no person in
   `backend/tracker/services/refresh_requests.py:270`, `:475`, `:611` and `:1247`,
   and in `backend/tracker/services/bulk_refresh.py:1116`.
4. **Many helpers default to user 1**, so a forgotten argument reads the wrong
   person's data without an error. Examples: `services/membership.py:27`,
   `services/access.py:298`, `services/preferences.py:45` and `:96`,
   `services/filtering.py:249` (all under `backend/tracker/`).
5. **The browser extension has no owner.** Its access record holds a token digest,
   an origin and scopes, but no person (`backend/tracker/models.py:1563`). Records
   are created without a `user_id` (`backend/tracker/extension_views.py:269`), so
   they all belong to user 1.
6. **Anonymous visitors are treated as the owner.** That is `viewer_id`'s fallback.
   It is acceptable only because the ports bind to `127.0.0.1`
   (`docs/DEPLOYMENT.md:6`). It must end on the day login starts.

### One trap to close before the first account

`viewer_id` returns the account's own number. If the first account created gets
number 1, it silently becomes the owner of all existing data. The owner's decision
on #96 (2026-11-22) says the opposite: no account inherits those records without an
explicit, approved mapping. The same function means that an administrator with
another number, logged in to Django admin in the same browser, may see an empty
tracker. The profile table below removes both problems.

## 2. Data model

Four new tables are enough. Names are suggestions.

- **Profile**: one per person, with a display name and an optional link to a login
  account. The existing `user_id` values become profile numbers. The current data
  stays with profile 1, and the owner links an account to it by hand.
- **Household**: a name and the profile that created it. A group of friends is the
  same thing, so there is no second concept.
- **Membership**: profile, household, role, and the dates of joining and leaving.
- **Sharing choice**: profile, household, what is shared, and when it was switched
  on. No row means not shared. Stopping deletes the row.

An **invite** also needs storage: household, role, a digest of the secret code, an
expiry, and when it was used or cancelled. It can be a fifth small table or an
unaccepted membership; that is a detail for the building phase.

Shared information is always read from the person's own rows at the moment of the
request. It is never copied into the household. This is what makes stopping
immediate: there is no second copy to clean up.

"Who has what, and where" comes from `ViewerMarketSelection`, because it has a
billing country. `Subscription` has none, so a person with only that row is shown as
"has the service, country not stated". The country is never guessed from an address
on the network or from preferences.
