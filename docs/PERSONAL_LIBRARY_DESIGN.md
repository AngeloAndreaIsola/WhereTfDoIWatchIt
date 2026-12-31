# Your own Plex or NAS library: design

**Status:** proposal for issue #154. Nothing here is built or approved for building.
**Checked against:** master `218f9b5`.

The goal is one extra line on a title page: "In my library". It is private, it is
read-only, and it never looks like a streaming offer.

This was written without web access. Statements marked **[to verify]** must be checked
against Plex's own documentation first; section 11 lists them.

## 1. What to support first

**Plex, one server, at an address the owner sets.**

| Option | For | Against |
|---|---|---|
| Plex | Already knows titles, and may hold TMDb numbers **[to verify V1]** | Needs a token |
| Folders on a NAS | No account needed | Only file names, so matching is guesswork; needs access to the disk |
| Jellyfin | Similar idea to Plex | Not investigated here; a possible second choice |

A NAS that runs Plex is covered by the Plex option. Plain folders can wait.
The first version supports only a server the backend can already reach. A tracker on a
rented server cannot see a home network without a tunnel, and we do not set one up.

## 2. How it fits what exists

Today's sources return offers and never write to the database themselves
(`backend/availability/sources/base.py:11`). They are registered in code
(`backend/availability/sources/__init__.py:38`), created without arguments
(`backend/availability/sources/registry.py:34`), and their results become shared
`Offer` rows. An offer needs a provider and a country
(`backend/availability/models.py:437` and `:440`) and has no owner.

A personal library has an owner and no country. As an offer it would be visible to
everyone and mixed with streaming results. So **Plex should not be an
`AvailabilitySource`**, and it needs no `Provider`, `Country` or `Offer` row. This
replaces the idea in `docs/SPEC.md:79` of the library as an extra "region".

As in `docs/adr/0001-transport-only-availability-sources.md`, fetching stays separate
from meaning: a small Plex client fetches, and a separate function matches.

## 3. Connecting

1. The owner puts one server address and one token in the server's settings. This alone
   causes no traffic. The application **never scans the network** or guesses addresses.
2. The user opens Preferences and presses "Connect a Plex library".
3. The application reads the server's name and libraries, and shows them.
4. The user ticks the libraries to include and confirms. Only then does it save anything
   in the database; closing the page earlier leaves nothing there.

Plex's own sign-in page could replace the server setting later **[to verify V2]**.

## 4. The token

**No token is stored anywhere until the owner approves this section.**

- **Storing.** The token must be sent to Plex again, so a one-way digest, as used for
  the browser extension (`backend/tracker/models.py:1564`), is not enough. Use a server
  setting, like the existing API keys (`backend/config/settings.py:230`). Saving it from
  the web page would need encryption and a key kept outside the database.
- **Limiting.** Assume a Plex token can do everything its account can, because a
  read-only token may not exist **[to verify V3]**. The limit must therefore be in our
  client: a fixed list of GET calls, one server address, no redirects. A separate Plex
  user that can see only the chosen libraries would be safer **[to verify V4]**.
- **Revoking.** "Disconnect" deletes the library entries and stops all calls. The page
  then says to remove the token from the server settings and to revoke it at Plex
  **[to verify V5]**, because deleting our copy does not cancel it.
- **Never** put the token in a web address, log, error, export, admin page or answer.

## 5. The calls we need

All are GET requests to the one saved address. The paths are from memory
**[to verify V6]**.

| Purpose | Probable call |
|---|---|
| Name and stable number of the server | `/identity` or `/` |
| List of libraries | `/library/sections` |
| Titles in one library, page by page | `/library/sections/{id}/all` |
| Outside numbers, if the list omits them | `/library/metadata/{id}` |

The token should travel in a request header **[to verify V7]**. The client never asks
for video files, playback, viewing history or the server's users. It keeps only the
item number, title, year, type and outside numbers, and discards file paths.

## 6. Matching a library item to a title

1. **TMDb number and type both agree** with a `Movie` row: matched. The type matters
   because films and series can share a number (`backend/tracker/models.py:34`).
2. **Only an IMDb or TVDB number**: unsure, because `Movie` stores neither.
3. **Only title and year**: unsure, even if one title fits. The code already distrusts
   this for some sources (`backend/availability/services/identity_policy.py:15`).
4. **A TMDb number we do not have**: "not in the tracker". The sync creates no films.

Unsure items go to a short list in Preferences where the user picks a title or
"ignore". A later sync never overwrites that choice. Until then the title page says
nothing, because a wrong label is worse than a missing one. Two copies of one film give
one label. A series says "Some episodes in my library", as episodes are not checked.

## 7. Keeping it apart from streaming

**In the data.** Two new tables, once approved:

- **Library connection**: owner, server number, chosen libraries, state, time of the
  last complete sync. No token or address.
- **Library item**: connection, Plex item number, type, title, year, matched `Movie`
  (may be empty), how it was matched, last seen.

Nothing is written to `Offer`, `ProviderContent` or `ContentMapping`. Those tables have
no owner, and `ProviderContent` is unique per provider and item number
(`backend/availability/models.py:420`), so two servers could collide there.

**On the page.** A separate small box sits above "Streaming Availability & Language
Matches" (`frontend/app/movie/[tmdb_id]/page.tsx:581`). It says "In my library", the
server name and "checked 2 days ago". It has no country, price or subscription badge,
does not change the ranking or streaming verdict, and is absent when there is no match.

## 8. When something goes wrong

| Situation | What the application does |
|---|---|
| Server offline or slow | Keep the last list and show "last checked" with the date. Never conclude that titles are gone. |
| Token revoked or refused | Stop syncing, show "Reconnect needed", hide the labels. Do not retry in a loop. |
| Title removed from Plex | Remove it only after a complete read. A read that stops halfway removes nothing. |
| Different server at the same address | The server number differs: stop and ask the user. |

Sync starts when the user presses a button. An automatic daily sync can wait.

## 9. Security review

- **The address is a risk.** If the page accepted one, it could point the backend at its
  own database. The existing guard accepts only public addresses
  (`backend/tracker/services/discovery_http.py:33`), but a home server is usually
  private. So the address comes only from the server settings, never from a request.
- **Token sent to the wrong place.** Refuse redirects. Require HTTPS, or accept plain
  HTTP only for a private address after a clear warning. Never switch off certificate
  checks. How Plex certificates behave with a local address is **[to verify V8]**.
- **No login yet.** Anyone who can open the tracker sees the owner's data. That is
  acceptable only while the ports stay on `127.0.0.1` (`docs/DEPLOYMENT.md:6`).
- **Large or hostile answers.** Set a timeout, a size limit and a page limit. Treat
  titles as plain text.
- **A library is personal.** Keep its titles out of logs, exports and public fixtures.

## 10. Proof of concept and tests

The proof of concept is a test only: no network, token, table or page. An invented
file, `backend/availability/tests/fixtures/plex/library.json`, goes through the parser
and matcher, and the test checks the resulting list. It contains:

- a film and a series with the same TMDb number;
- two different films with the same title, one of them without a year;
- two copies of one film, and an item with only an IMDb number;
- a second version of the list with one title missing.

This proves our logic only. Plex's real answers need one approved check on a server.

Tests for a later version: every row of the table in section 8; no call before the user
presses Connect, and nothing saved before they confirm; only GET calls to the allowed
address; redirects refused; the token absent from logs, errors and answers; a manual
choice surviving a sync; `Offer` rows and streaming results identical before and after;
one owner unable to see another's library.

## 11. Plex claims to verify

- **V1** Items carry TMDb, IMDb or TVDB numbers, and for which library types.
- **V2** Plex offers a sign-in page for other applications, and its conditions.
- **V3** Whether a read-only or limited token exists, and how long tokens last.
- **V4** A second Plex user can be limited to chosen libraries, and whether it costs money.
- **V5** How a user revokes one token, and what the server then answers.
- **V6** The call paths, paging, JSON answers and the stable server number.
- **V7** The token is accepted in a header, and the header's name.
- **V8** Which certificate a server presents on a local address.

## 12. Open decisions for the owner

1. Is Plex the right first choice, and can the backend reach the server?
2. May a token be stored, and where? Suggested: a server setting first.
3. Is plain HTTP acceptable on the home network?
4. May the two tables in section 7 be added? Suggested: only after the proof of concept.
