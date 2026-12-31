# RaiPlay: legacy scraper versus current collector, offline parity report

**Date:** 2026-12-30. **Issue:** #99. **Code read at:** `cf33c96`.

This report changes no code or data and contacted no provider. It does not
approve a retirement.

## Summary

- **The two paths are not equivalent.** The current collector records more per
  title, including the only RaiPlay offers. The legacy scraper has search and
  listing-page discovery that the collector does not reproduce.
- **The legacy scraper is still live code.** Three HTTP endpoints can start it.
  The per-provider refresh endpoint cannot, because the collector wins there.
- **Native keys do not line up.** Legacy projections are stored as `legacy-<pk>`;
  the collector stores RaiPlay's `uniquename`. The same title can therefore have
  two catalogue rows.
- **Retirement is not supported yet.** The main missing proof is what the 422
  legacy-only rows counted on 2026-10-25 are today, and whether the listing pages
  hold titles the sitemaps lack.

### How to read the evidence

- **Tested**: a named test or module was run for this report (see "Tests run").
- **From reading**: derived from code or fixture files, not executed.
- **Archived**: measured on 2026-10-25 in
  `docs/audits/recovered-local-evidence/phase3/raiplay_legacy_reconciliation.md`,
  which says its numbers are historical (lines 7-10). Called "the archive" below.
- **Unverified**: not established here.

Short paths used in the tables:

| Short name | File |
|---|---|
| `legacy` | `backend/tracker/scrapers/rai_play.py` |
| `collector` | `backend/availability/sources/rai_play.py` |
| `scraped_mapping` | `backend/tracker/services/scraped_mapping.py` |
| `bridge` | `backend/availability/services/legacy_ingest.py` |
| `repositories` | `backend/availability/persistence/repositories.py` |
| `views` | `backend/tracker/views.py` |

## 1. Entry points

### Legacy scraper

| path:line | What starts it | State |
|---|---|---|
| `views:1167-1185`, route `backend/tracker/urls.py:37` | `POST /api/scrapers/run/` through `run_provider_scraper` | **Enabled** while the provider is enabled |
| `views:1105-1122`, route `backend/tracker/urls.py:36` | `POST /api/scrapers/import-url/` with a RaiPlay URL; called at `frontend/app/subscriptions/page.tsx:334` | **Enabled**, same condition |
| `backend/tracker/api_v2.py:255-288`, route `backend/tracker/urls.py:107` | `POST /api/v2/unofficial/scrape/`; called at `frontend/app/catalog/page.tsx:441` | **Enabled**, same condition |
| `views:944-965` | `POST /api/providers/<slug>/refresh/` | **Not reachable for RaiPlay**: `backend/tracker/services/provider_status.py:107-109` returns the catalogue source first |
| `backend/tracker/management/commands/ingest_legacy_scraper_catalogue.py:31-32` | Operator command that re-projects stored legacy rows | **Enabled**, but local only; it does not run the scraper (lines 13-15) |

What controls those entries:

| path:line | Control | Effect on RaiPlay |
|---|---|---|
| `backend/tracker/scrapers/__init__.py:27` | Scraper registry | `raiplay` is registered |
| `backend/tracker/services/scraper_selection.py:65-68` | Selection | The registered scraper is returned before the catalogue map is checked (70-76) |
| `backend/tracker/services/scraper_policy.py:57,70-73` | Execution policy | `raiplay` is exempt from the discovery permission check; only a disabled provider blocks it |
| `backend/tracker/services/scraper_selection.py:29-33` | Denylist | Applies only once the registry entry is gone; prevents the generic adapter taking over |
| `backend/config/settings.py:172-176` | REST framework settings | Only a renderer is set there; no permission class. Protection by a proxy or network is unverified |

`ScraperSelectionUnitTests.test_existing_broadcaster_paths_remain_eligible`
confirms that `raiplay` selects `RaiPlayScraper`.
`test_import_url_rejects_raiplay_without_generic_fallback`
(`backend/tracker/tests/test_scraper_selection.py:191-205`) covers only the case
where the registry entry has been removed. It does not show that the endpoint
rejects RaiPlay today.

The earlier audit's "unreachable via refresh" statement
(`docs/LEGACY_SCRAPER_RETIREMENT_AUDIT.md:236`) agrees with the refresh row
above, but must not be read as "unreachable". That audit also rates the scraper
a conditional **GO** (lines 578 and 624), while noting that retirement freezes
422 titles and is a product decision (line 802). This report is more cautious:
those titles are unresolved, and search and URL subscription would stop working
for RaiPlay. Manual review would also be affected if the legacy rows were removed.

### Current collector

| path:line | What starts it | State |
|---|---|---|
| `backend/tracker/management/commands/refresh_provider_catalogue.py:74-78` | Operator or cron command | **Guarded** by the budget check below |
| `docker-compose.yml:146-151` | `catalogue-worker`, running `refresh_worker --lane catalogue` | **Guarded**; drains queued markers |
| `views:947-959` | Provider refresh endpoint; queues a marker and returns 202 | **Enabled** to queue; the run is guarded |
| `views:2149-2151` and `views:2617-2638` | Refresh-all and watchlist refresh; queue stale catalogue sources | **Enabled** to queue; the run is guarded |
| `backend/availability/management/commands/recover_provider_evidence.py:33-64`, `backend/availability/services/offer_recovery.py:437-440` | Operator recovery of one stored entry | **Guarded**: preview by default; `--apply` needs a finite request limit |
| `docs/CRON.md:98-104` | Documented six-hourly cron | **Unverified**: documentation does not prove it is installed |

A live catalogue run needs finite request and content limits
(`backend/tracker/services/bulk_refresh.py:1246-1283`). The settings come from
`RAIPLAY_MAX_CONTENTS` and `RAIPLAY_MAX_HTTP_REQUESTS` and default to `None`
(`backend/config/settings.py:252-262`). Without limits the run ends as
`not_configured` with zero requests (`bulk_refresh.py:1328-1336`). The deployed
values are unverified, so **it is also unverified that the collector is running
in production**.

## 2. Data written

### Tables

| Table | Legacy | Current | Evidence |
|---|---|---|---|
| `ScrapedContentMapping` | Yes | No write found in the collector path | `scraped_mapping:87-98`; `backend/availability/services/refresh.py:584-595` |
| `ProviderContent` | Yes, through the bridge | Yes | `bridge:235-244`; `refresh.py:584-595` |
| `ContentMapping` | Only when linked to a movie with a TMDb ID | Only when a match is found | `bridge:257-274`; `MappingTests.test_movies_map_by_title_and_year_and_series_by_title_alone` |
| `Offer` | **Never** | Yes, when access is supported and a TMDb match exists | `bridge:16-19`; `EndToEndRefreshTests.test_contents_and_offers_are_persisted` |
| `Movie` | Can be created from a TMDb match | Creation by this path is unverified | `backend/tracker/scrapers/base.py:256-272` |
| `Subscription` | Created by URL import only | None found in the collector | `views:1127-1132` |
| `Provider.last_scraped_at` | Stamped on each HTTP run | None found in the collector | `backend/tracker/services/scraper_runner.py:40-41`; `views:1124-1125`; `api_v2.py:291-292` |

`/api/scrapers/run/` saves every item but matches only the first 30
(`scraper_runner.py:43-44`, `views:1191-1193`). The other two endpoints save
through the matcher.

### Fields

| Field | Legacy | Current | Comparison | Evidence |
|---|---|---|---|---|
| Native key | Legacy row: a listed key such as `id`, otherwise blank; `uniquename` is not listed. Projection: `legacy-<pk>` | RaiPlay `uniquename` | **Different** | `scraped_mapping:17-33`; `bridge:180-188`; `collector:719` |
| Title | Card title | Programme title | **Same meaning**, different page | `legacy:98`; `collector:830` |
| Year | Integer for films and series. In the projection, a linked movie's year wins | Jan 1 date for films only; none for series | **Different** | `legacy:118-124`; `bridge:225-229,241`; `collector:822-825,831-834` |
| Film or series | `typology`, else the listing page | `layout`: `single` is film, `multi` is series; others are rejected | **Different** | `legacy:108-116`; `collector:726-738` |
| Season and episode | No column on the legacy row; not passed by the bridge | Always empty | **Same result**: neither records them | `backend/tracker/models.py:482-512`; `bridge:235-244`; `NumberingTests.test_no_season_or_episode_offers_exist_at_all` |
| TMDb ID | Through the linked `Movie`, then `ContentMapping` | Not supplied by RaiPlay; resolved into `ContentMapping` and `Offer` | **Different route** | `bridge:257-274`; `collector:912`; `test_rai_play_refresh.py:94-97` |
| URL | Card `weblink`, made absolute | Programme `url`, then `relative_url`, then the sitemap URL | **Same kind**, different field | `legacy:102-106`; `collector:1088-1097` |
| Country | Not written: the class says `IT`, but the save path never sets `country_code` | `IT` on each offer | **Missing in legacy** | `legacy:35`; `scraped_mapping:58-63,89-96`; `collector:910` |
| Offer type | None | `free`, from RaiPlay's access category | **Missing in legacy** | `bridge:16-19`; `collector:230,855-857` |
| Last seen | Row `updated_at` and projection `last_seen`. The save path does not set the row's `last_scraped_at` | `last_seen` on content and offer | **Different**: both refresh content, only the collector refreshes an offer | `scraped_mapping:87-98`; `backend/tracker/models.py:510-511`; `repositories:958`; `backend/availability/models.py:469-470` |
| Source label | `legacy_scraper` | `rai_play`, version `rai-play-ssr-v1` | **Different** | `bridge:16-17,232`; `collector:204,841`; `test_rai_play_refresh.py:110,122` |
| Audio language | Assumed Italian in the HTTP response; not stored as a field | Unknown (`None`) | **Different**: the legacy value is a guess | `legacy:133`; `views:1201`; `collector:918-919` |
| Subtitles | Assumed Italian in the HTTP response; not stored as a field | From the film's video page; unknown for series | **Different** | `legacy:134`; `collector:920`; `test_rai_play.py:524,531` |
| Quality | Assumed `1080p` in the HTTP response; not stored as a field | Only from the video page, films only | **Different** | `legacy:135`; `views:1203`; `collector:917` |
| Availability window | None | Start and end dates when stated for a film | **Missing in legacy** | `bridge:235-244`; `collector:921-922`; `test_rai_play_refresh.py:115-117,130-131` |
| Raw source record | Whole listing card in `raw_payload` | Selected metadata only | **Missing in current** | `legacy:136`; `scraped_mapping:55-61`; `refresh.py:594` |

Notes:

- The archive found a bare UUID in `id` and a different, prefixed value in
  `uniquename` on all 457 legacy rows (archive:519-521). A join on `id` matched
  nothing. **Any migration must join on `raw_payload.uniquename`.**
- Neither path treats absence as proof of removal. The collector is
  non-authoritative (`collector:692-693`).

## 3. Fixtures

No fixture is shared by both paths. Legacy tests use small inline listing pages;
the collector uses recorded programme and video pages.

### Recorded collector fixtures

"Current" results are tested. "Legacy on this file" is from reading:
`RaiPlayScraper` was not run on these files.

| Fixture title | Current collector records | Legacy on this file |
|---|---|---|
| Follemente | Film, 2024, `ContentItem-076d295f-...`, free offer in IT | Nothing: no `weblink` |
| Normal People | Series, no release date, `ContentItem-ca69570b-...`, free offer in IT | Nothing: no `weblink` |
| Sul cammino di Francesco - La vita di Biagio Conte | Series, `ContentItem-7ded67bb-...`, **no offer** because its video is missing | Nothing: no `weblink` |
| Settembre | Film, 2022, `ContentItem-299d2015-...`, free offer in IT | Nothing: no `weblink` |
| `programma-ritirato` (404) | Nothing | Nothing: no page |

Evidence: `backend/availability/tests/rai_play_fixtures.py:61-65,83-86`;
`backend/availability/tests/test_rai_play_refresh.py:52-53,82-134`;
`backend/availability/tests/test_rai_play.py:262-269`. The legacy parser skips
cards without `weblink` (`legacy:102-104`). In `fixtures/rai_play/pages/`, that
word appears only in the four video files, not in the programme pages.

These empty legacy results only show that the page types differ. They say
nothing about legacy coverage on real listing pages.

### If a listing page carried the same titles

From reading, and hypothetical: this assumes a listing card with the `typology`
and `year` seen on the programme page, plus a `weblink`.

| Title | Page `typology` / `layout` | Legacy would record | Current records | Difference |
|---|---|---|---|---|
| Follemente | Film / single | Film, 2024, no offer | Film, 2024, free offer | Offer and key |
| Normal People | Serie TV / multi | Series, 2020, no offer | Series, no year, free offer | Year, offer and key |
| Sul cammino di Francesco | Film / multi | **Film**, 2026, no offer | **Series**, no year, no offer | **Type**, year and key |
| Settembre | Film / single | Film, 2022, no offer | Film, 2022, free offer | Offer and key |

Evidence: line 8 of `follemente.html`, `normalpeople.html`, `sul_cammino.html`
and `settembre.html` in `backend/availability/tests/fixtures/rai_play/pages/`.

Sul cammino matters because type is part of the stored identity
(`backend/availability/models.py:400-406`). The archive found the same
`typology`/`layout` disagreement on 4 real rows (archive:792-795).

### Legacy fixtures

| Fixture title | Legacy records | Current on this file |
|---|---|---|
| Il Commissario Montalbano | Film, 1999, `/programmi/montalbano`; tested by `RaiPlayScraperTest.test_parses_washi_context` | From reading: nothing, because the page has no `data_type` of `program` (`collector:716-718`) |
| `Title`, a generated card | Type follows `typology`, with the page as fallback; tested by `RaiPlayClassificationTests` | From reading: nothing, for the same reason |

From reading, the Montalbano card would be saved with a blank native ID: it has
`uniquename` but no key the save path recognises
(`backend/tracker/tests/test_scrapers.py:73-81`, `scraped_mapping:17-20`).

## 4. What only the legacy path records

| Only in legacy | Would it be lost? | Evidence |
|---|---|---|
| On-demand title search on RaiPlay | **Yes.** No equivalent was found among the collector's entry points | `legacy:42-43` |
| Titles found only on `/film/` or `/serieitaliane` | **Unknown**; never measured | `legacy:13-14,41`; archive:25 |
| 422 of 457 stored rows with no collector match | **At risk if data is deleted.** Archived count; current availability unobserved | archive:25,77 |
| Year on series | **Yes** for unmatched series; the collector omits it on purpose | `legacy:118-124`; `collector:831-834` |
| Raw listing card | **Yes** if rows are deleted | `scraped_mapping:55-61` |
| Manual match decisions on legacy rows | **Yes** if rows are deleted; how many exist is unverified | `backend/tracker/models.py:506`; `bridge:262-274` |
| Review list and confirmation | **Yes** if rows are deleted; they read this table. Stopping the scraper alone leaves existing rows reviewable | `views:1292-1294,1329,1353` |
| Subscribe by pasting a RaiPlay URL | **Yes.** Import is rejected before the subscription is created | `views:1117-1132`; `test_scraper_selection.py:201-205` |
| Assumed Italian audio, subtitles and `1080p` | Response values only; not evidence worth preserving | `legacy:133-135`; archive:626-633 |

No offer would be lost, because the legacy path never writes one. Catalogue
entries and matches could be.

**Deletion cascades.** Deleting a legacy row through Django also deletes its
`legacy-<pk>` catalogue row and mapping (`backend/tracker/signals.py:22-24`,
`bridge:305-313`). Dropping the table in SQL would not fire that signal and
would leave orphaned catalogue rows.

## 5. Keep or retire matrix

"Retire later" means a candidate only after every listed proof exists.

| Component | Position | Proof still needed |
|---|---|---|
| Current collector | **Keep** | Evidence of configured limits and a successful bounded run in the deployed environment |
| `RaiPlayScraper` | **Unknown** | Listing-versus-sitemap comparison; decision on losing search; usage of the three endpoints |
| `raiplay` registry entry and policy exemption | **Unknown**, follows the scraper | Same as above, plus endpoint tests for the 409 result on all three routes |
| `raiplay` denylist entry | **Keep** | None to keep it; it is the fail-closed guard after a registry removal |
| Three HTTP endpoints | **Keep** | Not RaiPlay-specific. Before RaiPlay is blocked: a replacement for URL subscription and clear messages in the UI |
| RaiPlay `ScrapedContentMapping` rows | **Keep** | Current counts, disposition of every unmatched row, manual-decision export, tested restore |
| `legacy-<pk>` catalogue rows and mappings | **Keep** | Reviewed `uniquename` map, type-conflict decisions, proof that no reader depends on them |
| Bridge, deletion signal and backfill command | **Keep** | Proof that no provider still writes or needs legacy rows; `nhk_world` is also exempted at `scraper_policy.py:57` |
| Manual review for RaiPlay | **Keep** | A replacement review route and transfer of existing decisions |
| Legacy tests | **Keep** while the scraper exists | Replacement tests for the retired behaviour |

## 6. Plan required before any retirement

This is a plan only. **None of these steps was run**, and each step that touches
a live system or a provider needs its own approval.

### A. Close the evidence gaps

1. Recount RaiPlay legacy rows, collector rows, `uniquename` matches, manual
   decisions and type conflicts, read-only, on the current database.
2. With approval, run one bounded comparison of the two listing pages against
   the sitemap titles.
3. Give every unmatched row a result: matched, still available, gone or unknown.
   Do not treat "not seen" as "gone".
4. Get a product decision on RaiPlay search, URL subscription and series year.

### B. Back up

1. Stop every writer, including `catalogue-worker`. The documented restore
   procedure stops `backend frontend worker` only (`docs/DEPLOYMENT.md:251-254`),
   while the catalogue worker is separate (`docker-compose.yml:146-151`).
2. Take a full PostgreSQL dump (`docs/DEPLOYMENT.md:238-241`). Keep it private
   and out of Git; it contains application data (line 272).
3. Export RaiPlay rows from `ScrapedContentMapping`, plus their `ProviderContent`
   and `ContentMapping` rows. Preserve primary keys: projections are named
   `legacy-<pk>`.
4. Restore into a **new, empty** staging database and compare counts and
   checksums. The documented restore loads the dump but its command does not drop
   existing tables (`docs/DEPLOYMENT.md:256-262`).

### C. Rehearse the migration in staging

1. Join on `raw_payload.uniquename`, never on `raw_payload.id` or title alone.
2. List type conflicts for human review; do not convert them automatically.
3. Carry over manual decisions before automatic matches, and report conflicts.
4. Keep unmatched rows, labelled as legacy observations. Do not create offers
   from them.
5. Run it twice to prove the second run changes nothing, then compare the
   catalogue, review list and title pages before and after.

### D. Retire in reversible stages

1. Block new RaiPlay legacy runs first, keeping all code and data.
2. Test that all three endpoints return 409, make no request and do not fall
   back to the generic adapter.
3. Observe for an agreed period while the collector completes bounded runs.
4. Remove code in a separate change. Consider data deletion last, separately,
   with explicit signoff.

### E. Roll back

| Stage | Rollback |
|---|---|
| Runs blocked | Revert that change; data is untouched |
| Rows migrated | Restore the exported rows with original primary keys, then verify projections and manual decisions |
| Code removed | Revert the commit and redeploy the previous image |
| Data deleted | Restore the verified dump into an empty database, then switch over; later writes need a separate reconciliation |

Set stop conditions beforehand: any lost manual decision, unexplained count
change, new type conflict or missing title halts the work. The rollback must be
rehearsed in staging before stage D begins.

## Tests run

All used `./scripts/test-backend-isolated.sh` and passed.

| Module | Tests |
|---|---|
| `tracker.tests.test_scraper_selection` | 13 |
| `availability.tests.test_rai_play` | 110 |
| `availability.tests.test_rai_play_refresh` | 27 |
| `tracker.tests.test_scrapers` | 17 |
| `tracker.tests.test_scraper_series` | 38 |
| `availability.tests.test_legacy_ingest` | 21 |

They show that each path behaves as its own tests expect. No test compares the
two paths on the same input.

## Still unverified

- Current database counts, including manual decisions on RaiPlay rows.
- Deployed RaiPlay limits, cron installation and recent collector runs.
- Whether anyone uses the three legacy endpoints for RaiPlay.
- Whether listing pages contain titles missing from the sitemaps.
- Whether the 422 archived legacy-only titles are still available.
- Whether a full backup has been restored successfully in staging.
