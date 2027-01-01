# How series availability is shown

Audited at `66e2d49`, January 2027, for issue #101.

Source paths below are relative to `backend/availability/sources/`. These are
adapter capabilities; live coverage, current rights and enabled markets are unverified.
`backend/availability/domain/enums.py:6-12` distinguishes series, seasons and episodes.
Both ProviderContent and Offer keep optional numbers (`backend/availability/models.py:381-382,450-451`).
Reconciliation groups by type, TMDb ID, both numbers, provider and country
(`backend/availability/services/reconciliation.py:226-233`).

| Source | TV data retained by adapter | Evidence |
|---|---|---|
| Streaming Availability | Show and numbered seasons | `streaming_availability.py:32-33,73-75` |
| JustWatch | Show and season; episode mapping retains episode number but omits parent season in this offer builder | `justwatch.py:165-167,272,635-636` |
| Watchmode | Title only | `watchmode.py:227,262-265` |
| Prime Video | Series, season and episode | `prime_video.py:596,610,631` |
| Tubi | Series, season and episode | `tubi.py:660-699` |
| PBS | Series, season derived from watchable assets, individual episodes; season link goes to show | `pbs.py:493,511-534,550-553` |
| ABC iview | Series, season and episode | `abc_iview.py:441,467,494` |
| BBC iPlayer | Series, season and episode | `bbc_iplayer.py:240-241,497,517` |
| CBC Gem | Series, season and episode | `cbc_gem.py:488,519,548` |
| Pluto TV | Series without numbers | `pluto_tv.py:746-749` |
| RaiPlay | Title only | `rai_play.py:423` |
| Public domain archive | Series or episode metadata with optional numbers; restricted items may lack offers | `public_domain_archive.py:287-312` |
| Mediaset Infinity, YouTube | Movie-only adapters | `mediaset_infinity.py:296`, `youtube.py:259` |

## Detail cases before fixes

P = `frontend/app/tv/[tmdb_id]/page.tsx`, R = `frontend/components/OfferRow.tsx`,
V = `backend/tracker/views.py`, Q = `backend/availability/services/query.py`,
A = `backend/tracker/services/availability_reads.py`. The selector lists metadata
(V:3045-3046,3258-3269; P:753-793). Unfiltered reads request SERIES; a selected
season requests SERIES and SEASON, with EPISODE read separately (A:62-82; Q:138-143,168-190).

| Case | Backend | Page | Evidence |
|---|---|---|---|
| Both known seasons have SEASON rows | Each selection returns its own rows | “All seasons” can miss both; individual selections show offers | Q:138-143,168-174; P:753-793,904-942 |
| Only S1, numbered SERIES row | Unfiltered offers can include S1 | Generic Watch link under All seasons; no scope beside link | Q:138-143; P:913-942; R:112-121 |
| One episode | Selected local EPISODE in episode_offers; numbered SERIES can land in offers | Separate section says full season unconfirmed; ordinary row lacks episode label | V:3183-3197; `test_series_detail_keeps_windows_at_their_season_and_episode_scope`; P:524-537,830-846,978-982 |
| No season information | Show offer; selected season can be empty with a title verdict | Unqualified link or title verdict for a season whose availability is unknown | V:3065,3161-3169; P:801-813,879-883; R:112-121 |
| Other country | Streaming rows retain country; episode query restricted to active country | Country visible on rows; no local episode from foreign query | V:3065-3070,3184-3191; R:218-220,371 |
| Film with same number | Typed series lookup excludes film | TV rows only, but missing URLs can fall back to an untyped watch path | V:3211-3213,3269; Q:168-174; P:913-916; R:112 |
| Rights ended | Out-of-window rows skipped | No current link from that row | A:136-141; P:830,904-905 |

Watchlist and catalogue print a single status label (`frontend/app/watchlist/page.tsx:621-625`,
`frontend/app/catalog/page.tsx:606-610`). Catalogue also links the best offer directly
(V:359-360; `frontend/app/catalog/page.tsx:752-754`). Neither label establishes how
many seasons are covered. A season count or series-wide completion badge would require
stronger evidence: even one asset can generate a season row (`pbs.py:511-529`).

## What changed after the audit

The backend already kept every offer with its own season and episode, which
`test_season_scope.py` and `test_season_availability.py` confirm. The gaps were
on the series page (`frontend/__tests__/season-availability.test.tsx`):

- Every offer of a series now says what it covers: "Season 1", "Season 1,
  Episode 3", or "Seasons unknown" when the source did not say. This includes
  reported, earlier, rent and buy offers.
- A season without any offer is shown as unknown. Before, the page repeated the
  verdict about the whole title, such as "Unavailable".
- An offer without a link no longer falls back to `/watch/<number>`. That path
  knows only the number, which can also belong to a film.

## Known limits

- "All seasons" lists offers for the whole series. Offers that exist only per
  season appear after choosing that season.
- The badges on the watchlist and in the catalogue speak about the title. They
  do not say how many seasons are covered, because most sources do not say it.
