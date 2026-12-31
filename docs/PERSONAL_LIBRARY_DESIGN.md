# Your own Plex or NAS library: design

**Status:** proposal for issue #154. Nothing here is built or approved for building.
**Checked against:** master `218f9b5`.

The goal is one extra line on a title page: "In my library". It is private, it is
read-only, and it never looks like a streaming offer.

This was written without web access. Statements about Plex marked **[to verify]** come
from general knowledge and must be checked against Plex's own documentation first.
They are listed together in section 11.

## 1. What to support first

**Plex, one server, with an address the owner types in.**

| Option | For | Against |
|---|---|---|
| Plex | Already knows titles, and may hold TMDb numbers **[to verify V1]** | Needs a token |
| Folders on a NAS | No account needed | Only file names, so matching is guesswork; needs access to the disk |
| Jellyfin | Similar idea to Plex | Not investigated here; a possible second choice |

A NAS that runs Plex is covered by the Plex option. Plain folders should wait until
somebody needs them.

The backend must be able to reach the server. At home on the same network this is
simple. If the tracker runs on a rented server, it cannot see a home network without a
private tunnel or remote access. The first version supports only an address the backend
can already reach, and it sets up no tunnel.

## 2. How it fits what exists

Today's sources return offers and never write to the database themselves
(`backend/availability/sources/base.py:11`). They are registered in code
(`backend/availability/sources/__init__.py:38`), created without arguments
(`backend/availability/sources/registry.py:34`), and their results become shared
`Offer` rows. An offer needs a provider and a country
(`backend/availability/models.py:437` and `:440`) and has no owner.

A personal library has an owner and no country. As an offer it would be visible to
everyone and mixed into rankings, exports and "leaving soon". So **Plex should not be
an `AvailabilitySource`**, and it needs no `Provider`, `Country` or `Offer` row.
`docs/SPEC.md:79` once imagined the library as an extra "region"; this design replaces
that idea.

One lesson does carry over from `docs/adr/0001-transport-only-availability-sources.md`:
keep how data is fetched separate from what it means. A small Plex client fetches, and
a separate function matches.

## 3. Connecting

1. The user opens Preferences and chooses "Connect a Plex library". Nothing happens
   before that.
2. They type the server address. The application **never scans the network**, never
   guesses addresses and never uses automatic discovery.
3. They provide a token. For the first version they paste one; Plex's own sign-in
   page could come later **[to verify V2]**.
4. The application makes one test call and shows the server name and its libraries.
5. The user ticks the libraries to include and confirms. Only then is anything saved.

Closing the page before step 5 leaves nothing behind.

## 4. The token

**Nothing is stored until the owner approves this section.** The proof of concept has
no token at all.

- **Storing.** The token must be sent to Plex again, so a one-way digest, as used for
  the browser extension (`backend/tracker/models.py:1564`), is not enough. The smallest
  first step is a secret file or environment variable on the server, like the existing
  API keys (`backend/config/settings.py:230`). With that option, step 3 above becomes
  "the owner sets the token on the server". Saving it from the web page would need
  encryption, a key kept outside the database, and probably a new dependency
  (`backend/requirements.txt` lists no encryption library).
- **Limiting.** Assume a Plex token can do everything its account can, because a
  read-only token may not exist **[to verify V3]**. The limit must therefore be in our
  client: a fixed list of GET calls, one server address, no redirects. A separate Plex
  user that can see only the chosen libraries would be safer **[to verify V4]**.
- **Revoking.** "Disconnect" deletes the library entries, and the token if the
  application holds it. If the token is a server setting, the page says to remove it
  there. It also explains how to revoke it at Plex **[to verify V5]**, because
  deleting our copy does not cancel the token.
- **Never** put the token in a web address, log line, error message, export, Django
  admin page or answer to the browser.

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
item number, title, year, type and outside numbers, and drops file paths unread.
