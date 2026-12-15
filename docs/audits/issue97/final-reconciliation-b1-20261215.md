# Issue #97 final independent evidence reconciliation

## Placement and scope

| Check | Startup result |
|---|---|
| Repository | `AngeloAndreaIsola/WhereTfDoIWatchIt` (`origin` resolved to `https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt.git`) |
| Git top level | `local-review-worktree` |
| Branch | `AngeloAndreaIsola/qs97103-b1f` |
| HEAD | `0f25c5ffa4b4882af5cf9c5324db2a291927e656` |
| Git status | Clean, including untracked files |

The placement matched the dispatch manifest. This review used local files and read-only Git commands. Live requests and external fees were both zero. Custody was readable and opened read-only. The report records structured claims, source locations and digests.

## December advertised-offer evidence

JW means JustWatch. The typed identity comes from its retained record, in TMDB / JW / IMDb / object type / release year order. The first-party notes identify the corresponding Prime detail pages by title or variant and record the displayed offer path. The provider notes are summaries. They lack per-row exact timestamps, separately retained detail-page captures and a full set of provider-side external IDs. `CONFIRMED` below applies to the advertised offer as documented by those first-party summaries and checked against the JW records.

The first-party observations came from signed-out Prime Video catalog detail pages in an NL VPN session with the EUR Benelux storefront confirmed (Live lines 1–2 and Panel lines 1–4). That storefront observation is independent of the JW index for all six rows. Panel and Live describe the same provider session and supply one provider side per row. The checklist is a plan. The earlier JP-egress results have no confirmable first-party result for these rows.

All six rows use the ordinary **72-hour** window. The **24-hour** window applies to fast-churn checks such as the Holdovers control mentioned in the checklist. The six rows also pass the stricter 24-hour test, including Dune if classified as fast-churn. The evening interval is approximately `2026-12-14T21:00Z–23:53Z`. Panel line 1 also records a `2026-12-15T08:55Z` follow-up batch without mapping exact times to individual checks. The provider time column keeps the precision available in those notes. The exact JW fields below are per-case `provenance.recorded_at` values. At the December 15 review around 11:30Z the underlying JW observations were approximately 16–17.5 hours old. At +24h on December 15 and +72h on December 17, between 18:08:53Z and 19:03:23Z depending on the row, the same JW observations age out for a new comparison under the respective window. The original pairs remain within window at capture time.

| Check and typed identity | Market / normalized service / class | JW observation UTC | Independent provider observation UTC | Source and row verdict | Denominator check |
|---|---|---|---|---|---|
| **C02 Inception** · `27205 / tm92641 / tt1375666 / MOVIE / 2010` | NL · HBO Max via Prime Video Channels (`amazonhbomax` → `max_amazon`) · **addon** | `2026-12-14T18:08:53.966188Z` | Dec 14 evening, ~21:00–23:53Z · ≤72h and ≤24h | **CONFIRMED.** Prime NL names HBO Max as a subscription option. JW carries `amazonhbomax / FLATRATE → subscription` for the channel. Canary `cases[0].offers[3]` (lines 52–55, 99), identical in Cohort `cases[0].offers[3]`. Panel line 5, Live line 3, Checklist line 126. | One addon. Canary and Cohort are the same JW observation. Prime rent and buy are separate classes. |
| **C03 Dune** · `438631 / tm305113 / tt1160419 / MOVIE / 2021` | NL · HBO Max via Prime Video Channels (`amazonhbomax` → `max_amazon`) · **addon** | `2026-12-14T18:08:58.931380Z` | Dec 14 evening, ~21:00–23:53Z · ≤72h and ≤24h | **CONFIRMED.** The Prime NL summary identifies the HBO Max option under more ways to watch. JW carries `amazonhbomax / FLATRATE → subscription`. Canary `cases[1].offers[2]` (lines 151–154, 199), identical in Cohort `cases[1].offers[2]`. Panel line 6, Live line 4, Checklist line 127. | One addon. The two JW copies share provenance. Rakuten and Amazon store actions are separate legs. |
| **C04 The Matrix** · `603 / tm10 / tt0133093 / MOVIE / 1999` | NL · HBO Max via Prime Video Channels (`amazonhbomax` → `max_amazon`) · **addon** | `2026-12-14T19:02:53.215792Z` | Dec 14 evening, ~21:00–23:53Z · ≤72h and ≤24h | **CONFIRMED.** Prime NL names HBO Max in the title subscription path. JW carries `amazonhbomax / FLATRATE → subscription`. Cohort `cases[9].offers[2]` (lines 775–778, 828). Panel line 7, Live line 5, Checklist line 128. | One addon. Exclude the C01 Prime-included contrast. Direct Max and Amazon rent are separate legs. |
| **C06 The Wire** · `1438 / ts22047 / tt0306414 / SHOW / 2002` | NL · HBO Max via Prime Video Channels (`amazonhbomax` → `max_amazon`) · **addon** | `2026-12-14T19:03:23.297611Z` | Initial Dec 14 capture incomplete. Completed S1 revisit retained by the Dec 15 08:55Z follow-up batch, with exact revisit time unassigned · ≤72h and ≤24h even at the follow-up bound | **CONFIRMED.** The completed first-party note records the S1 monthly channel subscription and per-episode Subscribe. The initial text was truncated. JW carries `amazonhbomax / FLATRATE → subscription`. Cohort `cases[14].offers[1]` (lines 1228–1231, 1250). Panel lines 1 and 9, Live line 9, Checklist line 130. | One series addon. The revisit completes the original row. S1 provides the display cue, with no additional season or episode comparisons counted. Direct Max is separate. |
| **C07 The Godfather** · `238 / tm155580 / tt0068646 / MOVIE / 1972` | NL · SkyShowtime via Prime Video Channels (`amazonskyshowtime`) · **addon** | `2026-12-14T19:02:43.263998Z` | Dec 14 evening, ~21:00–23:53Z · ≤72h and ≤24h | **CONFIRMED.** Prime NL explicitly names SkyShowtime as a subscription option. JW carries `amazonskyshowtime / FLATRATE → subscription`. Cohort `cases[7].offers[2]` (lines 579–582, 614). Panel line 10, Live line 7, Checklist line 131. | One addon. Direct SkyShowtime and Amazon rent are separate legs. |
| **C08 The Office (US)** · `2316 / ts22138 / tt0386676 / SHOW / 2005` | NL · SkyShowtime via Prime Video Channels (`amazonskyshowtime`) · **addon** | `2026-12-14T19:03:13.201541Z` | Dec 14 evening, ~21:00–23:53Z · ≤72h and ≤24h | **CONFIRMED.** The US series detail names SkyShowtime as an alternative to Prime or purchase. JW carries `amazonskyshowtime / FLATRATE → subscription`. Cohort `cases[13].offers[4]` (lines 1138–1141, 1173). Panel line 11, Live line 8, Checklist line 132. | One series addon. Episode purchases and repeated season records add zero rows. Direct SkyShowtime is separate. |

The six included keys are distinct by `(typed identity, market, service, advertised class)`. JW's generic `subscription` normalization describes `FLATRATE`. The channel package and the first-party Prime subscription cue make the advertised class `addon` in this review. `max_amazon` is the repository's mapping for `amazonhbomax`. The SkyShowtime rows retain the exact service ID `amazonskyshowtime` and the displayed channel name. The provider mapping and parent table at this HEAD do not include that ID, so the two advertised channel matches establish no application mapping or entitlement behavior. [Provider aliases and add-on parents](../../../backend/availability/sources/justwatch_providers.py#L100-L164)

### Excluded legs and variance

- **C05 Paddington, PARTIAL.** `116149 / tm140389 / tt1109624 / MOVIE / 2014`, NL HBO Max via Prime, `amazonhbomax / FLATRATE → subscription`, assessed `addon`. JW `2026-12-14T19:03:08.180823Z` (Cohort `cases[12].offers[4]`, lines 1044–1047 and 1067). Prime NL showed the monthly option during the Dec 14 evening session within both windows. The provider page year was 2015. The matching synopsis and cast support a year-label variance, which remains unadjudicated. Record one match with variance outside the clean denominator and zero mismatches from this row (Panel line 8, Live line 6, Checklist line 129).
- **C01 Prime-included contrast on C04, excluded.** The Matrix at `2026-12-14T19:02:53.215792Z` has a distinct JW `amazonprimevideo / FLATRATE` (Cohort `cases[9].offers[0]`). Prime's signed-out NL page advertised a Prime subscription path. This remains an advertised-class note outside the included denominator. Owner inclusion and playback were untested (Panel line 7, Checklist lines 147 and 232).
- Amazon rent, Amazon buy, Rakuten Inception rent and the other P2 legs are outside the six-row addon denominator. The Rakuten rent observed in Panel line 12 and Live line 10 is for **Inception**. The first-party direct Max / SkyShowtime checks remain unjudged after the geographic redirect or login wall (Panel lines 14–17).
- The November Stage-E pairs remain temporally ineligible because the Nov 24 JW observations fall outside the Nov 23 provider observation bounds and the Stage-E ≤10-minute comparison span. [Stage-E rehearsal](stage-e-offline-rehearsal.md) [Stage-E protocol](stage-e-evidence-protocol.md)

## Priority rows for B3 and B4

| Priority key | Exact retained JW observation | First-party status |
|---|---|---|
| **Dune / Rakuten TV NL / rent** · `438631 / tm305113 / tt1160419 / MOVIE / 2021` | **Present.** `wuaki` → `rakuten_tv`, verbatim `RENT`, normalized `rent`, `_4K`, `2026-12-14T18:08:58.931380Z`. Canary `cases[1].offers[5]`, lines 127–135, 168–173 and 191–201. Cohort duplicate `cases[1].offers[5]`, lines 142–150, 183–188 and 206–216. Both carry source output SHA-256 `6c4eed7eb9b6cde7ba00abd0d157a20acdaee31f5987934b4ec52a2c8fe1190f`. One Rakuten rent and no Rakuten buy in this retained case. | **PARTIAL** as a paired check. JP-run Results lines 290–310 report a Rakuten VPN/proxy block and no observable class. The later NL notes document Inception on Rakuten. No independent Dune/Rakuten NL rent observation is retained. The original JW time gives cutoffs on Dec 15 at `18:08:58.931380Z` (24h) and Dec 17 at `18:08:58.931380Z` (72h). |
| **Inception / Netflix NL / subscription** · `27205 / tm92641 / tt1375666 / MOVIE / 2010` | **Present.** `netflix / FLATRATE → subscription`, `HD`, `2026-12-14T18:08:53.966188Z`. Canary `cases[0].offers[0]`, lines 22–37 and 99, duplicated in Cohort. | **PARTIAL** as a paired check. JP-run Results lines 15–35 report a non-NL redirect. The later signed-out NL detail confirms catalog presence with the class unobservable (Panel line 15). The original JW time gives cutoffs on Dec 15 at `18:08:53.966188Z` (24h) and Dec 17 at `18:08:53.966188Z` (72h). |

## Custody and comparison inputs

The restricted root and all four evidence directories had mode `0700`. All seven requested files were readable and had mode `0600`. The UTC filesystem mtimes describe the retained files. The preceding sections use the source's capture fields and session times for comparability.

| Reference | Path relative to restricted custody | Bytes | UTC mtime | SHA-256 |
|---|---|---:|---|---|
| Panel | `issue97-verification-20261214/panel-results-20261215.md` | 4252 | `2026-12-15T08:56:49Z` | `9b019a8fe9af9748a2c65702dbcf41d07d53c5b08e3deef9866f5f7cc08960f7` |
| Results | `issue97-verification-20261214/results.json` | 73907 | `2026-12-14T21:19:20Z` | `b613dc2cd77d91cc07581e26dd5dd6bbaaad55a36d5b2baeb13aa95634e3158e` |
| Checklist | `issue97-verification-20261214/panel-checklist.md` | 31297 | `2026-12-14T21:59:06Z` | `cb36150f751ab15bd642991b80a830179fdcb9f8a46935efe865b34f9d160de2` |
| Live | `issue97-verification-20261214/agent-live-results-20261214.md` | 1575 | `2026-12-14T23:53:52Z` | `02ae3367b2387a6010d73ed4509ec1391d2f2c2fd3c291af49e6be43789551ff` |
| Cohort | `issue97-cohort-reuse18-20261214/evidence.json` | 91993 | `2026-12-14T19:04:10Z` | `5f388729c73deae02297c5e63b891816ffdaf93e6fb034a10d76001648b27bbf` |
| Canary | `issue97-canary-20261213/evidence.json` | 7391 | `2026-12-14T18:40:49Z` | `e4b0c988b36f3dfe31e1771c2f513e29180927c8e8db380b8a24963359090ee5` |
| BB | `issue97-bb-recovery-20261214/evidence.json` | 12333 | `2026-12-14T19:14:19Z` | `44f4bb05f0a2b5bf71c779864e656303c4a1f79c6206a69a62351798038b47e2` |

Canary and Cohort have equal identities, markets, offers and provenance for Inception and Dune. BB belongs to Breaking Bad (`1396 / ts4 / tt0903747 / SHOW / 2008`). It contributes zero rows to this review. Results has 55 `UNVERIFIABLE` and 7 `MANUAL_ATTESTATION_PENDING` records from the JP run. Its digest matches the prefix in coordinator scoring. The six rows use the later NL observations for the independent side.

| Sibling input reviewed | UTC mtime | SHA-256 |
|---|---|---|
| `qs97103-cons/docs/audits/issue97-103/final-acceptance-97-panel-scoring-20261215.md` | `2026-12-15T11:16:23Z` | `f9e1f97df3627cfcced99181f7dd747d63b4b3c3efd182c9114c058639d068b0` |
| `qs97103-a3r2/docs/audits/issue97/final-acceptance-97-reconciliation-20261215.md` | `2026-12-15T10:34:24Z` | `791dd94198642364ec0ad8a4e619e8216c519d5c173e07a8eadb43fac9611f94` |
| `qs97103-c/docs/audits/issue97-103/external-evidence-gaps-20261215.md` | `2026-12-15T10:27:24Z` | `961c497691d21b886c094eb1615bb940b63eb75137e4414916b01a1f028a2e3e` |
| `qs97103-cons/docs/audits/issue97-103/issue97-minimum-paired-capture-packet-20261215.md` | `2026-12-15T11:16:23Z` | `986f3384d6b0ef310669c8332036dcfc205d6b36a8c9933871d432d2d4ca0da3` |

## Discrepancies and verdict input for B4

- Coordinator scoring lines 10–20 agree with the **six clean addon matches**, C05 variance and C01 exclusion. The retained panel's broader 8/8 wording at line 26 combines scopes. Use six matches and zero mismatches for the clean advertised-addon subset.
- The shared `canary_recorded_at` metadata is `2026-12-14T18:08:53.794527Z` on both reused titles. Dune's own JW event is `2026-12-14T18:08:58.931380Z`. The JP results' later cohort batch range for Dune and the coordinator's shared canary timestamp both lose that distinction. Use per-case provenance for C02/C03, Rakuten and Netflix and the exact per-case December records for C04–C08. This correction changes no row eligibility. For C06 retain the follow-up bound because the early provider capture was incomplete.
- Scoring line 25 correctly leaves the two priority first-party legs unjudged. Dune/Rakuten specifically hit a VPN/proxy block in the JP run. Inception/Netflix remained class-unverifiable after catalog presence in NL. The minimum paired-capture packet's line 19 describes eight possible **rows** as eight identities. The two priority rows reuse the already scored Dune and Inception identities, so any eventual eight-row total would still span six identities.
- A3 lines 60–64 and the gap analysis lines 11–19 establish zero eligible **November** comparisons. The December addon observations have a different comparison window and a distinct denominator. Precision, recall, and cohort-wide accuracy remain unestablished. The six findings cover catalog advertisement, with no evidence of personal entitlement or playback.

**B4 verdict input.** `ISSUE_97_BLOCKED_ON_SPECIFIC_EVIDENCE` under the coordinator's priority-row gate. December clean addon subset `N=6`, `MATCH=6`, `MISMATCH=0`, plus one C05 year variance outside the clean denominator. November contributes zero eligible rows. Dune/Rakuten NL rent and Inception/Netflix NL subscription both have retained JW evidence and still need independently adjudicated first-party NL offer-class evidence within the applicable comparison window.

## Final placement

Repository, Git top level, branch and HEAD match the startup placement above. Final porcelain status contains only `?? docs/audits/issue97/final-reconciliation-b1-20261215.md`. The report is untracked and no commit was made.
