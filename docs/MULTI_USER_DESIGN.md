# Several people, one tracker: design for later

**Status:** proposal for issue #153. Nothing here is built or approved for building.
**Checked against:** master `218f9b5`.

The owner decided that login and account management come last; this is the plan for
then. A few people who know each other use one installation. Each has a private
watchlist and can choose to share it, compare titles, and show their subscriptions.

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
`backend/tracker/tests/test_request_owner.py` cover this with two viewers. Films,
series, offers and provider catalogues are not personal and should stay common.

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

**A trap:** `viewer_id` returns the account's own number, so an account numbered 1
silently receives all existing data. The owner's decision on #96 (2026-11-22) forbids
that without an approved mapping. The profile table below solves it.

## 2. Data model

Five small tables are enough. Names are suggestions.

- **Profile**: one per person, with a display name and an optional link to a login
  account. The existing `user_id` values become profile numbers. The current data
  stays with profile 1, and the owner links an account to it by hand.
- **Household**: a name. A group of friends uses the same table.
- **Membership**: profile, household, role, and the dates of joining and leaving.
- **Sharing choice**: profile, household and what is shared. No row means not shared.
- **Invite**: household, digest of the secret code, expiry, when used or cancelled.

Shared information is always read from the person's own rows at the moment of the
request, never copied. Stopping is immediate because there is no second copy.

"Who has what, and where" comes from `ViewerMarketSelection`, because it has a
billing country. `Subscription` has none, so a person with only that row is shown as
"has the service, country not stated". The country is never guessed from an address
on the network or from preferences.

## 3. Permissions

Everything is private by default. Joining a household shares only your display name.
Three separate switches exist per household, all off: **watchlist**,
**subscriptions and countries**, and **watched titles**. Ratings and reviews are
not part of the watched switch.

| Action | Owner | Member | Outsider |
|---|---|---|---|
| Read what another member chose to share | Yes | Yes | No |
| Change another person's data or switches | No | No | No |
| Invite, cancel an invite, remove a member | Yes | No | No |
| Leave | After handing over or closing | Yes | Not applicable |

Anyone with database or admin access can still read everything; the invite must say so.

**Invite and consent.** The owner creates a single-use link that expires after seven
days. The invited person logs in, sees the household's name and members, and accepts
or declines. Accepting does not switch on any sharing.

**Leaving and revoking.** Both take effect on the next request. Leaving deletes that
person's sharing choices, so joining again starts from private. It never deletes their
own watchlist. What others already saw cannot be taken back.

## 4. Three invented examples of overlap

**A. A film for tonight.** Ana shares *Film One* and *Film Two*. Ben shares *Film Two*
and *Film Three*. The overlap is *Film Two*. Titles are compared by the internal
`Movie` row, not the TMDb number, because films and series can have the same number
(`backend/tracker/models.py:34`).

**B. One person does not share.** Carla also saved *Film Two*, but her watchlist is
private. The page says "2 of 3 members share a watchlist; both saved this". It does
not say that Carla has or lacks the title, and it gives no hidden count. If Ana
also shares watched titles and has seen *Film Two*, the page may say "Ana has seen it".

**C. Same service, different countries.** Ana declares Service X billed in Italy. Ben
declares Service X billed in Canada. *Film Two* is offered on Service X in Canada
only. The page says "Ben's plan covers this in Canada". It does not say that Ana can
watch it, or that Ben's account may be used by the household; the service's own
rules decide that. If Ana has VPN use switched on, the page may add "might be
reachable by VPN, not guaranteed".

**VPN use never counts as guaranteed access.** A title reachable only by VPN is never
counted in "everyone can watch this". The code already keeps `VPN` apart from
`LOCAL` (`backend/tracker/services/access.py:70`), but `reachable()` accepts both
(line 406), so the household page must check the locality itself.

## 5. What is never shared

Passwords, session tokens, extension tokens, streaming-service logins and any future
Plex token are never shared, and the application never asks for a streaming-service
password. Viewing history stays private unless its own switch is on. Ratings, reviews
and extension playback records have no switch at all.

## 6. What could go wrong

| Threat | Answer |
|---|---|
| Someone changes a number in the address to read another list | Take the viewer from the session only. Check membership and the switch on every read. Answer "not found" for both missing and forbidden. |
| An invite link is forwarded | Single use, seven days, cancellable. Store only a digest. The owner sees who joined. |
| A removed member keeps a page open | The next request fails. Shared answers are not cached. |
| Overlap reveals a private list | Calculate only from shared lists, and never show a hidden count. |
| A helper forgets the person and reads user 1 | Remove the default of 1 before login starts, so the mistake is an error. |
| Another website sends a request using a member's session | Keep Django's CSRF protection on every change and test it with a real session. |
| A stolen extension token writes to someone's records | Tie each token to a profile. Until then, switch the extension off for extra profiles. |
| One person uses up the daily provider requests | Keep one shared budget and queue each title once. |
| Someone is pressured into sharing | Switching off sends no notification. The page shows only "not shared". |

## 7. Plan

0. **Finish #96, without login.** Make the watchlist unique per person and title, and
   remove the "user 1" defaults. This needs its own approved migration.
1. **Profiles and login.** Link the owner's account to profile 1 by hand. Stop treating
   anonymous visitors as the owner. Each person sees only their own data.
2. **Smallest useful sharing.** One household, invites, the watchlist switch and the
   simple overlap from example A.
3. **Subscriptions and countries**, as in example C. Watched titles only if asked for.

The phase 2 page is one screen: members, your own switches, and titles in common.

## 8. Tests

- Two profiles, every personal endpoint: neither can read or change the other's data.
- Every combination of role and switch, including "member, but nothing shared".
- Examples A, B and C as fixtures, with the exact wording for VPN and unknown country.
- Leaving, removal and switching off each take effect on the next request.
- An invite that is expired, cancelled, already used, or accepted twice at once.
- The first new account does not receive profile 1's data; anonymous requests fail.

## 9. Open decisions for the owner

1. May a person join more than one household? Suggested: yes, but show one at first.
2. Who may invite, and for how long? Suggested: only the owner, for seven days.
3. Show plan names, or only service and country? Suggested: service and country.
4. Which login? Suggested: Django accounts made by the owner, with no public sign-up.
