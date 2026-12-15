# Issue #97 representative assessment and metrics

**2026-12-15, provisional. B5 verdict input** `ISSUE_97_ASSESSMENT_INSUFFICIENT` — the minimum missing first-party evidence is a comparable NL offer-class adjudication for Dune on Rakuten TV (rent) and Inception on Netflix (subscription). The issue also calls for fresh application output to be reconciled against eligible independent evidence. The retained replay establishes fixture behavior, and no comparable December application output was supplied. The December collection recovered **15/15 typed NL titles**. The eligible advertised-offer subset contains **6 clean matches and 1 match with an accounted identity variance**, with **0 mismatches in that subset**. Cohort accuracy is **UNDEFINED**.

## Placement and scope

| Check | Startup result |
|---|---|
| Repository | `AngeloAndreaIsola/WhereTfDoIWatchIt` via `https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt.git` |
| Git top level | `local-review-worktree` |
| Branch | `AngeloAndreaIsola/qs97103-b4` |
| HEAD | `0f25c5ffa4b4882af5cf9c5324db2a291927e656` |
| Git status | Clean, including untracked files |

Custody was readable and reviewed in place. The only network action was the task's requested read-only `gh issue view 97` lookup. B4 transmitted zero availability or storefront requests, incurred $0 direct spend, and reran zero tests. The B3 two-row capture packet remains unsigned and unexecuted.

## Accounting

The collection unit is a typed title in NL. The comparison unit is a typed title × NL market × normalized service × advertised offer class. Counts of titles, stored offer rows, panel checks, and transmitted requests use their own denominators.

| Measure | Count or disposition | Evidence and interpretation |
|---|---|---|
| December collection coverage | **15/15 typed NL titles**, 14 with at least one title-level offer | Canary covered Inception and Dune. The reuse18 ledger covers the remaining **13 slots**, with **12 usable title observations** and one lost Breaking Bad search. BB recovery fills that existing slot. Unique recovered title coverage is **2 + 12 + 1**. The two canary entries copied into reuse18 retain their original provenance. |
| Coherence | **1** typed success, **0** offers | Movie `220289` returned a valid typed NL result with `PASSED_EMPTY_OFFERS`. The output is non-authoritative about availability and contributes zero offers, zero independent pairs, and zero confirmed negatives. |
| December title-level offer inventory | **62** rows on 14 titles | reuse18 has **60** usable offers, including **15** reused canary offers. BB recovery adds **2**. The prep checklist reconciles the stale prose count of **53** against all **62** distinct title/service/class rows. Coherence's empty row and the lost-search placeholder contribute zero offer rows. |
| Planned independent panel | **26** checks of 62 rows | Checklist nominates 10 P1, 14 P2 and 2 P3, across 16 of 18 providers and 18 of 20 provider/class groups. The other 36 inventory rows were outside that core plan. The 74 reuse18 season offers and the separate BB season capture are outside this title-level inventory and scoring. |
| Scored independent panel coverage | **7/26** planned checks including the variance, **6/26** clean | Seven distinct titles (**7/15**) have a scored result, all Prime Video Channels add-ons across HBO Max and SkyShowtime. Seven scored panel checks also correspond to seven inventory rows (**7/62** coverage). Nineteen planned checks have no scored result under this rubric, including legs with context-only observations. |
| Clean eligible pairs | **N=6**, **6 MATCH**, **0 MISMATCH** | B1 final reconciliation C02, C03, C04 add-on, C06, C07 and C08. |
| Eligible pairs including accounted variance | **N=7**, **6 MATCH + 1 MATCH-WITH-VARIANCE**, **0 MISMATCH** | B2 adjudicated C05 as `IDENTITY_MATCH_CONFIRMED`. One film and offer, with JustWatch/TMDb 2014 versus the Prime NL display label 2015. The stable identity on the index side plus the provider-side cast and synopsis support the same film. The variance remains visible outside clean `N=6`. |
| JP-run unverifiable | **55/62** original `UNVERIFIABLE` records | These rows hit geographic routing, login, proxy/bot, JavaScript, route or DNS barriers. Both B3 priority legs are in this raw bucket. Some later NL notes offer context, but no row from this bucket was promoted to the seven scored decisions. |
| JP-run manual pending | **7/62** original `MANUAL_ATTESTATION_PENDING` records | Five HBO Max and two SkyShowtime add-on checks were skipped by design in JP. The seven NL outcomes supersede that run's dispositions for those same keys. Both B3 priority legs remain pending first-party adjudication today, separately from the seven historical manual-pending flags. |
| Unknown and needs recheck | **55/62** inventory rows outside the scored subset, including **2** priority legs | Historical statuses remain auditable at 55 + 7 = 62. At B4 there are seven scored upgrades and 55 remaining rows without a formal scored decision. The two priority rows are part of the 55 and add no rows to either denominator. |
| C04 Prime-included contrast (C01) | **Excluded** | The Matrix's `amazonprimevideo` leg is distinct from the eligible HBO Max add-on. The signed-out Prime subscription path is a class cue. The panel held C01 outside the scored denominator because owner inclusion was untested. |
| Other December context and exclusions | Outside the seven-row adjudication | Amazon rent and buy, the separate Rakuten **Inception** rent observation, direct Max/SkyShowtime, and the other P2/P3 legs do not enter the add-on denominator. Store actions are separate class keys and the direct channels remained unjudged after geographic or login barriers. One Wire S1 revisit completes the original series-level add-on row without adding a season or episode pair. |
| Historical November Stage E | **0/15** eligible pairs | Seven overlaps were 23h50m–24h24m apart. The first-party interval was Nov 23, 15:00–16:00 UTC and the JustWatch pulls were Nov 24, 15:05:02 and 15:36:25 UTC. The overlaps fail the approved same-slot and ≤10-minute combined-span criteria. Six other candidates lack a paired historical index observation and two controls lack assigned historical pointers. Preserve the November partition independently of the December count. |
| Confirmed negatives and cohort rates | **0 eligible confirmed negatives. Cohort accuracy, precision, recall and false-negative rate are UNDEFINED.** | The seven matches are selected advertised positives. An empty index result, a page block or a missing search result supplies no affirmative negative. The zero observed mismatches apply only within eligible comparisons. |

### Windows and independence

| Panel check | Typed title and channel add-on | JustWatch observation, Dec 14 (UTC) | Verdict |
|---|---|---|---|
| C02 | Inception (movie `27205`, 2010), HBO Max | 18:08:53.966188 | MATCH |
| C03 | Dune (movie `438631`, 2021), HBO Max | 18:08:58.931380 | MATCH |
| C04 | The Matrix (movie `603`, 1999), HBO Max | 19:02:53.215792 | MATCH |
| C05 | Paddington (movie `116149`, 2014/2015 label), HBO Max | 19:03:08.180823 | MATCH-WITH-VARIANCE |
| C06 | The Wire (series `1438`, 2002), HBO Max | 19:03:23.297611 | MATCH, completed at the follow-up |
| C07 | The Godfather (movie `238`, 1972), SkyShowtime | 19:02:43.263998 | MATCH |
| C08 | The Office (US) (series `2316`, 2005), SkyShowtime | 19:03:13.201541 | MATCH |

| Comparison | Time basis and result |
|---|---|
| December index data | Original UTC observation times are Dec 14 at 18:08:53.966188 for Inception and 18:08:58.931380 for Dune, roughly 19:00–19:03 for the other scored cohort observations, and 19:13:38 for Breaking Bad. Use per-case provenance rather than the shared canary run timestamp or a file mtime. |
| December JP automation | Dec 14 20:56–21:17Z. The time window was satisfied (about 1.9–2.9 hours after the contributing index captures). The observed storefront or access state prevented an eligible NL verdict. |
| December NL panel | Dec 14 about 21:00–23:53Z, plus the Dec 15 08:55Z follow-up batch. The Wire's completed revisit has the follow-up bound because the earlier provider capture was truncated. The retained pairs meet both the ordinary **≤72h** window and **≤24h** fast-churn threshold. The checklist grades same-UTC-day comparisons strong and later in-window observations supporting. Provider notes give session bounds with no exact per-row clocks or separate raw detail captures. |
| B3 packet correction | At the coordinator's Dec 15 ~12:20Z reference, both priority JustWatch observations were about **18.3 hours old**. The 24h threshold was Dec 15 ~18:08Z and the 72h threshold Dec 17 ~18:08Z. The exact seconds are below. The packet's expired label is incorrect at that reference time. Those cutoffs affect new checks. The already captured NL pairs retain their original eligibility. |
| Source independence | The signed-out Prime Video NL storefront on NL egress with the EUR Benelux storefront confirmed is the independent first-party side for the seven scored rows. The NL panel and live notes describe the same provider session. Reused canary observations, multiple JustWatch records of the same capture, and app output sourced from JustWatch are `SAME_SOURCE_ECHO` for offer agreement. |

### Request and cost ledger

| Activity | Observed requests and cost |
|---|---|
| December JustWatch canary | **2** low-level HTTP attempts and **2** reservations, one per movie search. Reuse into the cohort added **0** attempts. |
| December reuse18 | **17** transmitted and **17** reservations per the custody accounting note. This includes the lost Breaking Bad search, the Dark search and seasons, 11 subsequent searches and 3 subsequent season requests. The ledger records a runner crash with a lost result and a later recovery, plus reservation-enforced pacing of at least five seconds. |
| December BB recovery | **2** transmitted and **2** reservations, one search and one seasons request. Across the three December artifacts, the documented aggregate is **21** low-level attempts (**2 + 17 + 2**). This aggregate brings together separate ledgers and does not establish a single-grant quota balance. |
| JP-run verification | **0** JustWatch/Notte requests, **$0** spend per `results.json`. The checklist maps 55 attempted verification records to 50 distinct attempted provider-page URLs plus curl cross-checks. The exact low-level storefront request total is unrecorded. The seven skipped channel records account for zero fetches. |
| NL panel and this assessment | Retained NL checks added **0** documented JustWatch/Notte attempts. The original storefront browsing has no exact request ledger in the supplied summaries. Checklist prep, B4 scoring and the still-unexecuted B3 packet added **0** incremental collection or provider attempts. |
| December direct cost | The reuse18 and BB recovery ledgers record `cost_usd: 0.0`. The canary accounts for its two direct requests without a dollar field. No paid broker use is evidenced by these December collection artifacts. The reviewed custody does not document a `$0.0103` equivalent cost, so no equivalent charge is reported. |
| Historical November invocation ledger | A3 and the sanitized attempt accounting record **3/6 Notte collection invocations**, including the failed first Inception attempt and its successful retry, and **1/3 validation invocations**, which failed before the browser session. **4 total function/probe invocations**, with internal low-level JustWatch HTTP count **UNKNOWN**. These are separate from the December attempt ledger. |

## Five evidence layers

| Layer | Evidence and supported conclusion |
|---|---|
| **1. Collection success** | The December direct custody ledgers record typed NL capture coverage for **15/15** titles after BB recovery. Fourteen titles have offers. Coherence has a typed empty result. The search and season lineage, failed attempt and recovery are preserved. |
| **2. App retrieval and presentation** | A5 reports **88** passing existing offline replay/contract tests on disposable PostgreSQL, including current/last-known partitions and typed read behavior. The issue's fresh application comparison still lacks a sanitized normal read-path output tied to the December audit rows. B1 identifies an additional mapping limitation at this HEAD. The app maps `amazonhbomax` to `max_amazon`, but has no provider alias or add-on parent mapping for `amazonskyshowtime`. |
| **3. Advertised-offer agreement** | Official provider evidence supports six clean add-on matches and Paddington as a seventh match with accounted identity variance. There are zero eligible mismatches in this subset. The evidence covers storefront advertising in NL and uses the separately documented December window. |
| **4. Personal entitlement** | **Untested.** Signed-out badge and subscription cues supply advertised class evidence. There is no eligible account-, tier- or channel-specific grant observation for any scored row. |
| **5. Playback** | **Untested.** No signed-in playback observation exists for the assessed rows. |

## Issue criteria and assessment

Issue #97's body states the completion goal and Phase 5 checklist below, quoted verbatim from the requested `gh issue view 97` read. The assessment treats the issue's Phase 4 requirement to compare fresh application output with eligible independent evidence as part of representative completion. [Issue #97](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/97)

> **Completion goal:** Demonstrate a working, bounded JustWatch collection path and complete the independent accuracy assessment for the representative #97 cohort. A catalogue-wide refresh is a separate operational rollout. Keep #97 open pending review and separate closure authorization.
>
> - [ ] Publish the exact JustWatch scope, available quota/rate evidence, current runtime-gate status, preflight result, attempt ledger totals and stop or retry outcomes. No separate written upstream permission reference is required as a #97 acceptance artifact.
> - [ ] Publish the fresh collection report and sanitized offer snapshot for the 15-title cohort, with coverage, gaps, provenance and UTC timestamps.
> - [ ] Record the exact baseline revision, disposable PostgreSQL environment, reproducible commands and test results with credentials and user data excluded.
> - [ ] Publish the independent reconciliation with pair-level evidence, provenance decisions, comparison window and access/playback limits.
> - [ ] Publish agreement, conflict, unknown and needs-recheck counts, supported accuracy metrics and their limitations.
> - [ ] Publish the confirmed defect list and linked reproductions, fixes and follow-ups. Put code changes in a focused draft PR.
> - [ ] State whether the representative assessment is complete, with any remaining evidence gates and downstream limitations. Keep catalogue rollout separate.

Custody demonstrates bounded collection and records the recovery and December offer inventory. A3 and A5 provide the prior offline environment and test evidence. The collection counters do not on their own establish current operational quota, applicable runtime receipts or a fresh authorized preflight. B1 and B2 support pair-level add-on reconciliation with the counts above. The scored comparisons are concentrated in two channel packages on one first-party storefront, and the broader planned panel includes standalone subscriptions, transactions, ad-supported offers and controls. The app comparison and documented defect/reproduction work remain separate Phase 4 and Phase 5 evidence items. [Open issue and linked follow-ups](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/97)

### Minimum remainder for the provisional verdict

| Priority key | Retained index and current first-party evidence | Minimum comparable provider observation |
|---|---|---|
| **Dune (2021) / Rakuten TV NL / rent** · movie `438631`, `tm305113`, `tt1160419` | `wuaki` → `rakuten_tv`, `RENT`; Dec 14 **18:08:58.931380Z**. The JP provider check hit a VPN/proxy block. The independent NL Rakuten rent note covers Inception. | An official NL Dune detail observation adjudicating **rent** separately from buy and subscription, with typed edition evidence and visible EUR rent price if offered. The retained index cutoffs are Dec 15 **18:08:58.931380Z** for 24h and Dec 17 **18:08:58.931380Z** for 72h. |
| **Inception (2010) / Netflix NL / subscription** · movie `27205`, `tm92641`, `tt1375666` | `netflix / FLATRATE` → subscription; Dec 14 **18:08:53.966188Z**. JP redirected outside NL. The later NL page establishes catalog presence while the offer class remains unobservable. | An official NL Inception page or authorized first-party attestation showing **subscription** as the advertised class, with typed identity and class evidence. The retained index cutoffs are Dec 15 **18:08:53.966188Z** for 24h and Dec 17 **18:08:53.966188Z** for 72h. |

Each needs a timestamped first-party result with verified NL storefront, evidence of the exact offer class or affirmative contradiction, and a restricted capture reference. Reuse the retained index leg inside the applicable window. After expiry, the comparison needs a separately approved fresh index observation. A wall, geo redirect or class-unobservable page leaves the row pending. B2 resolved the identity contingency, so Paddington needs no additional capture for this score.

Two eligible B3 outcomes would add at most two judged rows, bringing the evidence to **9 judged rows across the same 7 titles**, including the accounted variance. They would extend the channel evidence to one standalone subscription and one transactional rent claim, with the recorded verdicts determining agreement or conflict. Cohort rates, eligible negatives, the other unjudged service and class legs, entitlement, and playback would still be unsupported. To meet the app comparison criterion, the smallest accompanying app artifact is the sanitized normal read-path output for the same typed keys on the isolated dataset, with timestamps and linkage to the contributing observations. It tests retrieval and presentation against independently adjudicated offers. It supplies no additional independent storefront observations.

## Evidence references

| Input | Read-only reference |
|---|---|
| December index captures | Restricted `issue97-canary-20261213/evidence.json` (SHA-256 prefix `e4b0c988b36f`), `issue97-cohort-reuse18-20261214/evidence.json` (`5f388729c73d`), and `issue97-bb-recovery-20261214/evidence.json` (`44f4bb05f0a2b`). |
| JP results, panel checklist and later NL checks | Restricted `issue97-verification-20261214/results.json` (`b613dc2cd77d`), `panel-checklist.md` (`cb36150f751a`, §§1.1–1.3, 3, 6), `panel-results-20261215.md` (`9b019a8fe9af`) and `agent-live-results-20261214.md` (`02ae3367b238`). |
| Sibling reconciliation and variance | `qs97103-b1f` / `docs/audits/issue97/final-reconciliation-b1-20261215.md`. `qs97103-b2` / `docs/audits/issue97/paddington-identity-b2-20261215.md`. |
| Pending scope and scoring | `qs97103-b3` / `docs/audits/issue97/paired-capture-packet-b3-20261215.md`, with coordinator's corrected time reference. `qs97103-cons` / `docs/audits/issue97-103/final-acceptance-97-panel-scoring-20261215.md` and `issue97-minimum-paired-capture-packet-20261215.md`. |
| Historical analysis and replay | `qs97103-a3r2` / `docs/audits/issue97/final-acceptance-97-reconciliation-20261215.md`. `qs97103-c` / `docs/audits/issue97-103/external-evidence-gaps-20261215.md`. `qs97103-a5` / `docs/audits/issue97/final-acceptance-97-replay-20261215.md`. [Stage E protocol](stage-e-evidence-protocol.md) · [Stage E rehearsal](stage-e-offline-rehearsal.md) · [November accounting](jw-canary-2026-11-24-evidence/sanitized/attempt_accounting.json) |

## Final placement

Repository, Git top level, branch and HEAD match startup. Final porcelain status contains only `?? docs/audits/issue97/metrics-assessment-b4-20261215.md`. The report is untracked and no commit was made.

## Update — B3 execution on 2026-12-15

**Revised B5 verdict input** `ISSUE_97_ASSESSMENT_INSUFFICIENT`. The Netflix match adds independent evidence for a standalone subscription. #97 Phase 4 still requires fresh application output compared with eligible independent evidence. The supplied B3 results contain two provider observations and no fresh December app read-path output. The issue text calls for a representative panel and disclosure of remaining evidence gates. It does not stipulate a Rakuten check by name.

B3 ran from 11:49:22Z to 11:55:00Z in the authorized NL browser session, reused the retained JustWatch observations, and reported $0 API fees. This section records the executed outcomes. The earlier sections retain the pre-execution assessment.

| B3 check | Evidence and timing | Disposition |
|---|---|---|
| Inception (2010), Netflix NL, subscription | The official page resolved to `/nl/title/70131314` and confirmed the typed film identity and advertised subscription class at **Dec 15 11:53:00Z**. The JustWatch observation was **Dec 14 18:08:53Z**, age **17.75h**, within both 24h and 72h. | **MATCH**. Adds one clean judged advertised pair and reuses an existing scored title. |
| Dune (2021), Rakuten TV NL, rent | The NL storefront returned an anti-bot/proxy access denial at **Dec 15 11:51:00Z**. The JustWatch observation was **Dec 14 18:08:58Z**, age about **17.7h**, within both 24h and 72h. The capture records the access barrier. The provider-side class remains unjudged. | **MANUAL_ATTESTATION_PENDING**. The execution report records that the agent stopped at the denial wall. |

| Updated accounting | Result |
|---|---|
| Tracked panel rows | **9** across the same **7** typed NL titles. |
| Clean eligible and judged | **N=7**, **7 MATCH** (six channel add-ons and Inception/Netflix), **0 MISMATCH**. |
| All eligible and judged | **N=8**, **7 MATCH + 1 MATCH-WITH-VARIANCE** (Paddington), **0 MISMATCH**. |
| Manual pending | **1** of the nine tracked rows (Dune/Rakuten). The time check passed. A first-party offer-class verdict is required for entry into the eligible-pair denominator. |
| Eligible negatives and cohort rates | **0** eligible negatives. Cohort accuracy, precision, recall and false-negative rate remain **UNDEFINED**. Comparisons cover selected advertised positives. |

| Evidence layer | Position after B3 |
|---|---|
| **1. Collection success** | **15/15** typed NL titles, with offers on **14/15**. Coherence retains its typed empty result. B3 reused index evidence. |
| **2. App retrieval and presentation** | The existing offline fixture/replay evidence still applies. The gap remains a timestamped, sanitized normal application read on the isolated December audit dataset, linked to the contributing observations and compared with eligible independent storefront evidence at the typed title, market, service and class level. |
| **3. Advertised-offer agreement** | Eight judged pairs, including the accounted Paddington variance, and one unjudged Rakuten row. The new Netflix result establishes advertised subscription for this title in the observed NL storefront. |
| **4. Personal entitlement** | **Untested.** B3 observed signed-out storefront advertising. |
| **5. Playback** | **Untested.** No playback observation was captured. |

The smallest remaining Rakuten evidence is an owner check in an ordinary browser using their own session before **Dec 17 at 18:08Z** (the exact retained 72-hour cutoff is **18:08:58.931380Z**). Record the typed Dune identity, verified NL storefront, UTC observation time, and whether rent is advertised separately from buy and subscription, with a restricted evidence reference. If that check is unavailable or still blocked, the owner can explicitly accept `MANUAL_ATTESTATION_PENDING` as a limitation of the representative storefront panel. That leaves the transactional rent comparison unjudged. Either treatment still requires the separate December application comparison before B5 can credit Phase 4 completion.

The update uses the execution report in `qs97103-b3x/docs/audits/issue97/b3-execution-results-20261215.md` and the read-only custody records `issue97-paired-20261215/row1_dune_rakuten.json` (SHA-256 prefix `ca3f8801507d`) and `row2_inception_netflix.json` (`ea9a24da3675`). Both full file digests matched the execution report. B4 made zero additional network requests or test runs for this update.

### Update placement

Repository `AngeloAndreaIsola/WhereTfDoIWatchIt` via `https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt.git`, Git top level `local-review-worktree`, branch `AngeloAndreaIsola/qs97103-b4`, and HEAD `0f25c5ffa4b4882af5cf9c5324db2a291927e656` match startup. Porcelain status contains only `?? docs/audits/issue97/metrics-assessment-b4-20261215.md`. This update is append-only and uncommitted.
