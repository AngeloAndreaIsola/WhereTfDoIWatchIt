# #101 — Season and episode coverage, existing-evidence audit (B5-C)

**Baseline:** `cfcf73b535ffcd6c3b363ab868889f240cecde01` (PR #282 merged); integrated master `51af2f82334ca93b7f92e94f25b5e4bf8e270a3d` (PR #281 merged, no serving migration). **Scope:** source code, existing fixture evidence and the reviewed API/UI behavior. No live queries, serving inventory, account entitlement checks, or claim of current provider catalogue coverage. Keep #101 open pending review and any separately authorized representative serving cohort.

## Source capability versus proven coverage

These are adapters, not a census of streaming services or territories. A declared capability means the adapter has a corresponding input/output contract; it does not mean every title, season, or episode has evidence. Paths below are relative to `backend/availability/`.

| Source adapter | Declared season / episode | Existing code and fixture evidence; limitation |
|---|---|---|
| JustWatch | yes / yes | `sources/justwatch.py`, `tests/test_justwatch_season_identity.py`; exact matched series can enrich explicit numbered seasons, including specials. Native child discoveries alone do not prove parent canonical mappings or watch offers. Targeted series fetch requests seasons, not an exhaustive episode walk. See `docs/audits/issue97/justwatch-season-identity.md`. |
| Streaming Availability | yes / no | `sources/streaming_availability.py`, `tests/test_source_streaming_availability.py`; resolves season number against metadata, skips unresolved numbers; emits no episode offers. Title-targeted, non-authoritative. |
| Prime Video (direct adapter) | yes / yes | `sources/prime_video.py`, `tests/test_prime_video.py`; observed season page and numbered episode paths, with page-level offer types inherited. This does not independently prove individual episode entitlement; no blanket completion and no inferred seasons. |
| BBC iPlayer | yes / yes | `sources/bbc_iplayer.py`, `tests/test_bbc_iplayer.py`; numbered season slices and explicit episode positions with version-end windows; non-season slices and missing ordinals cannot establish a slot. |
| ABC iview | yes / yes | `sources/abc_iview.py`, `tests/test_abc_iview.py`; watchable non-live episodes, distinct season ordinals and episode URLs. A season/show offer can be derived from one playable episode; it is not every episode. |
| CBC Gem | yes / yes | `sources/cbc_gem.py`, `tests/test_cbc_gem_source.py`; numbered playable lineup items, explicit tiers and paths, skips trailers and missing numbering; missing path may remain empty. |
| PBS | yes / yes | `sources/pbs.py`, `tests/test_pbs.py`; watchable ordinal assets, per-episode membership tier, expiration and landing link; grouped season evidence is not complete coverage. |
| Tubi | yes / yes | `sources/tubi.py`, `tests/test_tubi.py`; episode records with wrapper/position evidence and observed URL where present; unparseable numbering is skipped; no observable playable episode means content-only, not a positive offer. |
| Public domain archive | yes / yes (declared) | `sources/public_domain_archive.py`, `tests/test_public_domain_archive.py`; explicit metadata may identify episodes, but rights and country authorization gate offers. No exhaustive season walk or claim of canonical mapping/playable URL from a metadata landing page. |
| RaiPlay, Mediaset Infinity, Pluto TV, Watchmode, YouTube | no / no | Corresponding adapter capability declarations and emitted offers use null season and episode numbers. Their title-level entries must not be promoted to season or episode coverage. |
| Other/legacy/unofficial sources | unknown here | Not included in this narrow adapter inspection. `docs/CAPABILITY_MATRIX.md` records three unofficial providers with no implemented season/episode granularity; it is a historical separate scope, not a live check. |

## API/UI contract after #282

- A season selector selects a typed series, exact country and explicit season. Series and season offer surfaces remain separate from `episode_offers`; a movie sharing a numeric TMDb ID cannot contribute an episode.
- Episode-link candidates require a current, typed episode-scoped offer record for the selected season/country and a nonempty provider-supplied URL. The URL is associated with that record; its actual destination (including whether it opens the episode rather than a series/season landing page) and playback have not been independently visited or verified. Episode ordinal alone, missing evidence, and presence elsewhere are insufficient. Paid rental/purchase remain separately labelled; provider metadata does not establish a user's subscription or viewing rights.
- The API selects reconciled, currently available, recently verified episode evidence within the exact typed title, season and country; expired, stale, not-yet-started, deactivated or uncorroborated rows and known typed identity mismatches do not qualify. Reconciliation may withhold offers when a conflict invalidates their mapping/window/availability evidence, while other conflicts (for example differing quality or language facts) can remain recorded on effective offers; not every conflict excludes a row. A current row does not prove every episode or even complete provider coverage.
- Changing season/country invalidates older responses and their links; background polls cannot invalidate a pending authoritative load. The frontend distinguishes unknown coverage from explicit scoped availability.

## Representative deterministic fixture, not serving census

Source: `backend/tracker/tests/test_season_availability.py::test_selected_season_returns_only_current_episode_offers_without_upstream_calls`. Six explicit episode rows plus one movie collision, using synthetic URLs and a shared numeric TMDb ID:

| Synthetic row | Scope / type | S1 US response | S1 GB response |
|---|---|---|---|
| Prime | US S1E2 subscription | included | excluded |
| Netflix | US S2E2 subscription | excluded (season) | excluded |
| Hulu | GB S1E2 subscription | excluded (market) | included |
| Hulu | US S1E3 expired | excluded (expiry) | excluded |
| Hulu | US S1E4 rent | included, rent | excluded |
| Hulu | US S1E4 buy | included, buy | excluded |
| Hulu (movie collision) | US movie with S1E2 fields | excluded (typed identity) | excluded |

Expected S1 US: three episode rows, no show-level offers or purchase offers masquerading as season data. GB: one episode row. These are **six synthetic episode offers**, not six surveyed provider/title pairs. No evidence is supplied for all episodes in a season.

Evidence: #282 hosted CI run [51092896595](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/actions/runs/51092896595) passed Backend, Frontend and Extension; North Pole accepted 25 season-selector tests and 78 broader frontend tests, including the four polling/market regressions. Local combined #281/#282 disposable run on `d7d8a2dd1abf771d362d32236964118422b718b6` passed 202 tests, including season availability and reconciliation queries. No adapter-specific suite is newly claimed as executed in B5-C; named tests are existing code references.

## Remaining acceptance

- Adapter-level implementation/limitation matrix: documented, review requested.
- Synthetic granularity, scope, expiry, link/offer-type and typed-collision behavior: fixture evidence accepted for #282.
- Representative real serving cohort/provider coverage and completeness: **not verified**. No live collection authorized. Missing metadata stays unknown. If later authorized, use a bounded, read-only existing evidence cohort with explicit series/season/episode denominators, provider/country, dated provenance and unknown/conflict counts. No production mutations, refresh requests or external provider calls are part of this audit.
