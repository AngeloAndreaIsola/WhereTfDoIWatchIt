# Which source to use for Prime Video

Research for #165, 1 January 2027, at master `0cbc338`. It reads stored data and public
documentation only. No catalogue request was made and nothing was changed.

## Recommendation

1. **Use Streaming Availability as the main source for every country.** It is the only one
   with Prime data for Italy and the United States, and its terms allow this use.
2. **Keep more of each answer we already receive.** It includes rent and buy offers with
   prices, the name of the paid channel, and the last day to watch. The app discards all
   of these. Keeping them costs no extra request.
3. **Fix Watchmode's provider names before spending more credits on it.** It does report
   Prime Video. The app does not recognise the name and drops the offer.
4. **Use JustWatch as a limited second opinion in the Netherlands**, with a recorded
   permission for each read, as today.
5. **Do not extend the direct Prime Video collector.** It covers one country and permission
   for automated access has not been established.

## What the stored data shows

Titles with a Prime Video offer, by source and kind:

| Country | Source | Included | Paid channel | Free | Rent | Buy |
|---|---|---:|---:|---:|---:|---:|
| Netherlands | Streaming Availability | 27 | 7 | 1 | – | – |
| Netherlands | JustWatch | 21 | – | – | – | – |
| Netherlands | Prime Video directly | 16 | 23 | – | 44 | 46 |
| Italy | Streaming Availability | 25 | 7 | 1 | – | – |
| United States | Streaming Availability | 18 | 15 | 9 | – | – |

Watchmode has no stored Prime offer in any country. Streaming Availability reports Prime in
28 countries. A title can appear in more than one column. These are counts of titles in the
app, not of Prime's catalogue, so a larger number does not mean a better source.

### Do the sources agree?

Only the Netherlands can be compared, and only for titles that both sources were asked about.

| Comparison | Result |
|---|---|
| JustWatch and Streaming Availability | 205 titles asked of both. They agree on "included with Prime" for 201: 17 yes, 184 no. |
| Only JustWatch says included | 2 titles, read 19 and 20 days after the other source. |
| Only Streaming Availability says included | 2 titles, first seen about ten weeks after the JustWatch read. |
| Prime Video directly and Streaming Availability | 7 titles in common. They agree for 6. The seventh changed from included to rent or buy between two reads 13 days apart, or one source was wrong. |

The dates can explain all four JustWatch differences, so none proves a mistake. Agreement
does not prove accuracy either: the two services may share an origin, and nobody checked
the titles in Prime Video itself.

### How old is it?

| Source | Offers | Median age | Seen in the last 30 days |
|---|---:|---:|---:|
| Streaming Availability | 1,033 | 89 days | 363 |
| Prime Video directly | 188 | 77 days | 0 |
| JustWatch | 21 | 69 days | 0 |

In the Netherlands only 2 of Streaming Availability's 27 included titles were confirmed in
the last 30 days. The daily watchlist refresh started on 1 January 2027 and should improve this.

## Problems found in our code

**Watchmode's Prime offers are dropped.** Watchmode names the service `Prime Video` (id 26)
and the store `Amazon` (id 24). `PROVIDER_NAMES` in
`backend/availability/sources/watchmode.py` knows only `amazon prime video` and
`amazon video`. An unknown name is skipped with a debug message, so nobody notices. Passing
both names to the current code returns no provider. In the 14-title Dutch sample of
22 November 2026, 5 titles were included with Prime and 8 could be rented or bought there.
The same gap drops Videoland, SkyShowtime, Apple TV's store, Rakuten TV and HBO Max
through Prime. `scripts/reconcile_watchmode_offline.py` already has the right ids.

**Useful fields are discarded from Streaming Availability.** `_parse_offers` in
`backend/tracker/services/streaming_api.py` skips `rent` and `buy`, and never reads `price`,
`addon` or `expiresOn`. The [official schema][sa-schema] defines all of them. As a result:

- the app cannot say which channel a Prime add-on belongs to;
- none of this source's 5,748 offers has an end date, which the "leaving soon" page needs.

**"Free" on Prime needs a check.** In October, one unreleased film was reported as free in
four countries. The link may lead to a trailer. The other free titles are in the United
States, the United Kingdom and Japan, and may be free with adverts. None was checked.

## Terms, price and limits

Read on 1 January 2027. This is a summary, not legal advice.

| Source | Price | Limit | Countries | What the terms say |
|---|---|---|---|---|
| [Streaming Availability][sa] | Free; $59, $99 or $299 a month | 1,000 a month free; 20,000, 100,000 or 500,000 paid | One request answers for all | Caching for as long as needed and commercial use are allowed on every plan. The full terms page could not be read automatically. |
| [Watchmode][wm] | Free; $349 or $599 a month | 2,500 credits a month free; 40,000 or 100,000 paid | 54 in total; ours are NL, CA and JP | [Free plan][wm-tc]: non-commercial, with attribution, and cached data must be refreshed or deleted after 30 days. Data may not be shared with others. |
| [JustWatch][jw] | No public price | Not published | Many, one per request | Personal, non-commercial use. Automated extraction is not allowed without permission. Partners get access by contract. |
| Prime Video directly | – | – | Only the country of the connection | Terms not verified: the page did not load. See the [earlier decision](audits/issue97/stage-e-prime-video-access-decision.md), which blocks access until permission is shown. |

The daily refresh uses about 870 of the 1,000 free Streaming Availability requests a month.
One request covers every country, so adding Italy or the United States costs nothing.

## The other projects named in the issue

| Project | Finding |
|---|---|
| [`kielni/prime-browse`](https://github.com/kielni/prime-browse) | Last changed in March 2014. No licence. Too old to use. |
| [`DRM-Lab/prime`](https://github.com/DRM-Lab/prime) | Describes itself as a Prime Video scraper. Last changed in May 2025. No licence, so its code cannot be reused. Scraping is outside this issue's limits. |
| `spavan412kalyan/imdb-movie-scraper` | Not found on GitHub. |

Only their public descriptions were read. No code was downloaded or run.

## What no source gives

- **A complete Prime catalogue.** The direct collector stored 740 entries and matched 57 of
  them to titles in the app. Title-by-title sources answer only for titles we ask about.
- **Proof.** No source here confirms that a title plays with a given account.

## Proposed next steps

Each one is a separate change that needs approval.

1. **Done: keep prices, channel names and end dates from Streaming Availability.** The
   owner approved this on 1 January 2027. Paid offers are stored and shown apart, never as
   included, and only for countries somebody has selected. Existing offers fill in as the daily refresh reaches them. The exact hour of
   the end date still needs checking against a real answer.
2. **Done: recognise Watchmode's providers by id**, and log unknown ones as a visible count.
   Its data is now deleted after 28 days; see `docs/CRON.md`.
3. **Do not show "free" for a film that is not released yet.**
4. **Check about ten titles by hand in Prime Video** on the same day as a refresh. This is the
   only step that would measure accuracy.

## How to repeat this

The counts come from `availability_offer` joined to its source, provider (`prime`) and country.
"Asked" means a `tracker_refreshrequest` with status `done` for that source; the empty source
counts as Streaming Availability. Each query ran in a read-only session. Titles are left out
because some source terms restrict sharing.

[sa]: https://www.movieofthenight.com/about/api
[sa-schema]: https://github.com/movieofthenight/streaming-availability-api/blob/main/openapi.yaml
[wm]: https://api.watchmode.com/
[wm-tc]: https://api.watchmode.com/tc
[jw]: https://support.justwatch.com/article/just-watchs-terms-of-use
