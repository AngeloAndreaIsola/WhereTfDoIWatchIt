# Owner-Reported First-Party Evidence Reconciliation — Inception + Dune Current Experiment

**Artifact:** `docs/audits/issue97/owner-reported-first-party-20261208.md`
**Artifact date:** 2026-12-08
**Status:** Owner-reported reconciliation only. Not independent verification, not authorization, not a capture report, and not a release or acceptance decision.
**Current scope:** C02 Inception (movie, 2010, TMDb 27205) and C05 Dune (movie, 2021, TMDb 438631), NL only. No other title is in the current experiment.
**Evidence basis:** Owner attachment containing initial statements and a detailed provider table for 13 of 15 titles, plus two unconfirmed titles. Six owner-supplied screenshots were processed locally with Tesseract OCR by the coordinator; this model did not view images. The OCR text is treated as OCR-extracted owner-supplied evidence, not visual verification or independent verification.
**Hard limits:** No live provider checks; no authenticated playback; no purchase, rental, or paid add-on; no screenshots creation; no production or retained writes; no paid spend; no scope expansion; no independent review; no invented facts. No observation timestamps, source URLs, digests, raw/sanitized digests, or legal terms are invented or reproduced.

> **Evidence status:** Every owner-reported provider-presence row is owner-reported only. The 13 presence rows are not independently verified. The 2 unconfirmed rows are not provider-presence claims. No row is independently verified, playback-verified, entitlement-verified, offer-type-verified, or timestamp-verified.

## 1. Summary counts

### 1.1 Required count fields

```text
owner_reported_provider_presence=13
unconfirmed=2
independently_verified=0
playback_verified=0
entitlement_verified=0
offer_type_verified=0
timestamp_verified=0
current_fresh_title_coverage=0/15
eligible_independent_stage_e=0/15
accuracy=UNDEFINED
#103=UNKNOWN
```

### 1.2 Reconciliation

| Category | Rows | Count | Meaning |
|---|---:|---:|---|
| Owner-reported Prime Video NL presence | C01, C02, C03, C04, C05, C07, C08, C09, C10 | 9 | Detailed-table owner statement; not verified |
| Owner-reported Netflix NL presence | C06, C11, C12, C13 | 4 | Detailed-table owner statement; not verified |
| Owner-reported provider presence total | 13 | 13 | 9 Prime + 4 Netflix |
| Owner-reported unconfirmed | C14, C15 | 2 | No provider claim |
| All owner-reported rows (presence + unconfirmed) | 15 | 15 | 13 presence + 2 unconfirmed |
| Independently verified (any field) | 0 | 0 | No independent review or fresh capture |
| Playback-verified | 0 | 0 | No authenticated playback |
| Entitlement-verified | 0 | 0 | No entitlement check |
| Offer-type-verified | 0 | 0 | No verified offer class |
| Timestamp-verified | 0 | 0 | No observation time |
| Current fresh title coverage | 0/15 | 0/15 | No fresh title-level observation |
| Eligible independent Stage E | 0/15 | 0/15 | Frozen Stage E remains 0 eligible |
| Accuracy | UNDEFINED | — | Zero denominators |
| Issue #103 mappings | UNKNOWN | — | #103 remains on hold/UNKNOWN |

**Separation rule:** The 13 owner-reported provider-presence rows and the 2 unconfirmed rows are owner-reported categories. They are not independently verified rows. Do not add `owner_reported_provider_presence=13` to `independently_verified=0` or treat the 13 as 13 verified positives. The 2 unconfirmed rows are not provider-presence counts. No row is both owner-reported and independently verified in this artifact.

### 1.3 What the counts do not mean

- `owner_reported_provider_presence=13` is a count of owner statements about provider presence, not a count of verified availability, offers, entitlements, or playback.
- `unconfirmed=2` is a count of owner-observed gaps, not a count of unavailable titles and not a negative finding.
- `independently_verified=0` applies to every field in this artifact, including provider presence, offer type, entitlement, playback, and timestamp.
- `current_fresh_title_coverage=0/15` means no fresh title-level observation was collected; it does not mean 15 titles were checked and found unavailable.
- `eligible_independent_stage_e=0/15` is the frozen Stage E eligibility result, not a result of this artifact.
- `accuracy=UNDEFINED` is the correct zero-denominator result; no percentage or rate is calculated.
- `#103=UNKNOWN` is the issue status, not a finding about these titles.

## 2. Title/provider matrix — all 15

### 2.1 Frozen identity and owner provider observation

The frozen cohort `docs/audits/stage2b/nl_pilot_cohort_20261122_v2.csv` contains exactly these 15 typed titles. Its title, media type, year, and TMDb ID fields are preserved without correction. The cohort CSV itself has no provider column; provider attribution comes from the owner attachment. The frozen Stage E candidate matrix supplies proposed provider/offer-class rows and panel IDs, not proof of current availability.

| # | Title | Type | Year | TMDb | Owner provider observation | Owner provider list | Both providers claimed? | Frozen N4 row(s)/scope | Current scope |
|---:|---|---|---|---:|---:|---|---|---|---|---|
| C01 | The Godfather | movie | 1972 | 238 | Prime Video NL (owner) | Prime | No — Prime only per owner; no Netflix claim | No panel row (out-of-panel cohort) | Outside initial scope; out-of-panel review-only |
| C02 | Inception | movie | 2010 | 27205 | Prime Video NL (owner); owner says not Netflix | Prime | No — Prime only per owner; Netflix absence not stated or inferred | E01–E05, E08 / E-C1, E-C2 | Initial only C02/C05 |
| C03 | Parasite | movie | 2019 | 496243 | Prime Video NL (owner) | Prime | No — Prime only per owner; no Netflix claim | No panel row (out-of-panel cohort) | Outside initial scope; out-of-panel review-only |
| C04 | The Matrix | movie | 1999 | 603 | Prime Video NL (owner) | Prime | No — Prime only per owner; no Netflix claim | No panel row (out-of-panel cohort) | Outside initial scope; out-of-panel review-only |
| C05 | Dune | movie | 2021 | 438631 | Prime Video NL (owner) | Prime | No — Prime only per owner; N4 E-C3 Rakuten is separate, not owner-reported | E06, E07, E09 / E-C3 | Initial only C02/C05 |
| C06 | The Platform | movie | 2019 | 619264 | Netflix NL (owner) | Netflix | No — Netflix only per owner; Prime absence not stated or inferred; frozen type movie is consistent | E13 / E-C7 | Outside initial scope; proposed Batch B |
| C07 | The Holdovers | movie | 2023 | 840430 | Prime Video NL (owner) | Prime | No — Prime only per owner; no Netflix claim | E14, E15 / E-C8 | Outside initial scope; proposed Batch B |
| C08 | The Farewell | movie | 2019 | 565310 | Prime Video NL (owner) | Prime | No — Prime only per owner; no Netflix claim | No panel row (out-of-panel cohort) | Outside initial scope; out-of-panel review-only |
| C09 | Coherence | movie | 2013 | 220289 | Prime Video NL (owner) | Prime | No — Prime only per owner; no Netflix claim | No panel row (out-of-panel cohort) | Outside initial scope; out-of-panel review-only |
| C10 | Paddington | movie | 2014 | 116149 | Prime Video NL (owner) | Prime | No — Prime only per owner; no Netflix claim | No panel row (out-of-panel cohort) | Outside initial scope; out-of-panel review-only |
| C11 | Breaking Bad | series | 2008 | 1396 | Netflix NL (owner) | Netflix | No — Netflix only per owner; Prime absence not stated or inferred | E10 / E-C4 | Outside initial scope; proposed Batch B |
| C12 | Dark | series | 2017 | 70523 | Netflix NL (owner) | Netflix | No — Netflix only per owner; Prime absence not stated or inferred | E11 / E-C5 | Outside initial scope; proposed Batch B |
| C13 | Stranger Things | series | 2016 | 66732 | Netflix NL (owner) | Netflix | No — Netflix only per owner; Prime absence not stated or inferred | E12 / E-C6 | Outside initial scope; proposed Batch B |
| C14 | The Office US | series | 2005 | 2316 | Unconfirmed (owner) | Unconfirmed | No provider claim; no inference | No panel row (out-of-panel cohort) | Outside initial scope; out-of-panel review-only |
| C15 | The Wire | series | 2002 | 1438 | Unconfirmed (owner) | Unconfirmed | No provider claim; no inference | No panel row (out-of-panel cohort) | Outside initial scope; out-of-panel review-only |

**Frozen cross-check notes:**

- C06 The Platform is a movie in the frozen cohort. The attachment says Netflix; that is a provider statement, not a type contradiction. C06 is the movie in the Netflix list.
- C12 Dark is a series in the frozen cohort. The attachment says Netflix; that is a provider statement, not a type contradiction. C12 is one of the three Netflix-listed series.
- C11 Breaking Bad and C13 Stranger Things are also series and are in the Netflix list. The Netflix list therefore contains one movie (C06) and three series (C11, C12, C13). The two unconfirmed series are C14 The Office US and C15 The Wire.
- **Correction:** an earlier summary phrase said the Netflix list contained two series. That is not used. The attachment table is authoritative: the Netflix list contains three series plus one movie. The “two series” in the owner’s clarification refers to the two unconfirmed series, C14 and C15.
- The initial statement “all movies are available on Amazon Prime except listed on Netflix” applies to the movie population: there are 10 movies (C01–C10), of which 9 are owner-reported Prime and C06 The Platform is the Netflix exception. The initial statement does not by itself cover series. The three Netflix-listed series (C11, C12, C13) are additional detailed-table exceptions; the two unconfirmed series (C14, C15) are not claimed Prime. The detailed table resolves every row: 9 Prime + 4 Netflix + 2 unconfirmed = 15. No row is in both provider lists.
- “All movies available on Prime” does not imply series. No provider inference is made for C14 or C15. The owner’s clarification that remaining movies were interpreted on Prime, not necessarily the two TV series, is consistent with C14/C15 remaining unconfirmed.

### 2.2 Owner-reported vs independently verified status matrix

All 15 rows are shown. “Owner-reported provider presence” is the owner attachment’s detailed-table claim. “Independently verified” is zero for every row. Offer type, actual playback, observation time, source, evidence form, and current scope are stated exactly as known; unknown values are not inferred.

| # | Title (type/year/TMDb) | Owner-reported provider presence? | Independently verified? | Offer type | Actual playback | Observation time | Source | Evidence form | Current scope |
|---:|---|---|---|---|---|---|---|---|---|
| C01 | The Godfather (movie/1972/238) | Yes — Prime Video NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; out-of-panel review-only |
| C02 | Inception (movie/2010/27205) | Yes — Prime Video NL; owner says not Netflix | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Initial only C02/C05 |
| C03 | Parasite (movie/2019/496243) | Yes — Prime Video NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; out-of-panel review-only |
| C04 | The Matrix (movie/1999/603) | Yes — Prime Video NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; out-of-panel review-only |
| C05 | Dune (movie/2021/438631) | Yes — Prime Video NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Initial only C02/C05 |
| C06 | The Platform (movie/2019/619264) | Yes — Netflix NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; proposed Batch B |
| C07 | The Holdovers (movie/2023/840430) | Yes — Prime Video NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; proposed Batch B |
| C08 | The Farewell (movie/2019/565310) | Yes — Prime Video NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; out-of-panel review-only |
| C09 | Coherence (movie/2013/220289) | Yes — Prime Video NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; out-of-panel review-only |
| C10 | Paddington (movie/2014/116149) | Yes — Prime Video NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; out-of-panel review-only |
| C11 | Breaking Bad (series/2008/1396) | Yes — Netflix NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; proposed Batch B |
| C12 | Dark (series/2017/70523) | Yes — Netflix NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; proposed Batch B |
| C13 | Stranger Things (series/2016/66732) | Yes — Netflix NL | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; proposed Batch B |
| C14 | The Office US (series/2005/2316) | No — unconfirmed | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; out-of-panel review-only |
| C15 | The Wire (series/2002/1438) | No — unconfirmed | No (0/15) | UNKNOWN | UNKNOWN | UNKNOWN | Owner attachment | Owner statement | Outside initial scope; out-of-panel review-only |

**Provider check:** The frozen cohort CSV contains no provider column, and the owner attachment is not independent verification. Every row remains a provider check. C06 and C12 are the two rows the task text explicitly names as Netflix; they are also consistent with the frozen Stage E matrix. The other 13 rows still require provider verification; the owner’s 9 Prime and 4 Netflix statements are not substitutes for that check.

### 2.3 Frozen Stage E candidate-panel mapping

The frozen candidate matrix has 15 rows: seven Stage C comparison pairs, two unassigned free-class controls, and six Batch B historical first-party-only rows without an index pair. The N4 manifest preserves all 15 rows. The table below is a reconciliation aid; it is not a finding that any row is eligible or captured.

| Row | Batch | Scope | Typed title | Provider | Offer class | Row class | Frozen eligibility | Slot |
|---:|---|---|---|---:|---|---|---|---|
| E01 | A | E-C1 | Inception (movie 27205, 2010) | `netflix` | `subscription` | Stage C comparison pair | `ineligible_outside_window` | `N4-S1` |
| E02 | A | E-C2 | Inception (movie 27205, 2010) | `prime` | `subscription` | Stage C comparison pair | `ineligible_outside_window` | `N4-S1` |
| E03 | A | E-C2 | Inception (movie 27205, 2010) | `prime` | `rent` | Stage C comparison pair | `ineligible_outside_window` | `N4-S1` |
| E04 | A | E-C2 | Inception (movie 27205, 2010) | `prime` | `buy` | Stage C comparison pair | `ineligible_outside_window` | `N4-S1` |
| E05 | A | E-C2 | Inception (movie 27205, 2010) | `max_amazon` | `addon` | Stage C comparison pair | `ineligible_outside_window` | `N4-S1` |
| E06 | A | E-C3 | Dune (movie 438631, 2021) | `rakuten_tv` | `rent` | Stage C comparison pair | `ineligible_outside_window` | `N4-S2` |
| E07 | A | E-C3 | Dune (movie 438631, 2021) | `rakuten_tv` | `buy` | Stage C comparison pair | `ineligible_outside_window` | `N4-S2` |
| E08 | A | E-C2 | Inception (movie 27205, 2010) | `prime` | `free` | Unassigned free-class control | `unassigned_control` | `N4-S1` |
| E09 | A | E-C3 | Dune (movie 438631, 2021) | `rakuten_tv` | `free_with_ads` | Unassigned free-class control | `unassigned_control` | `N4-S2` |
| E10 | B | E-C4 | Breaking Bad (series 1396, 2008) | `netflix` | `subscription` | Historical first-party-only, no index pair | `no_historical_index_pair` | `N4-S3` |
| E11 | B | E-C5 | Dark (series 70523, 2017) | `netflix` | `subscription` | Historical first-party-only, no index pair | `no_historical_index_pair` | `N4-S4` |
| E12 | B | E-C6 | Stranger Things (series 66732, 2016) | `netflix` | `subscription` | Historical first-party-only, no index pair | `no_historical_index_pair` | `N4-S5` |
| E13 | B | E-C7 | The Platform (movie 619264, 2019) | `netflix` | `subscription` | Historical first-party-only, no index pair | `no_historical_index_pair` | `N4-S6` |
| E14 | B | E-C8 | The Holdovers (movie 840430, 2023) | `rakuten_tv` | `rent` | Historical first-party-only, no index pair | `no_historical_index_pair` | `N4-S7` |
| E15 | B | E-C8 | The Holdovers (movie 840430, 2023) | `rakuten_tv` | `buy` | Historical first-party-only, no index pair | `no_historical_index_pair` | `N4-S7` |

**N4 scope map:** E-C1 Netflix Inception (E01); E-C2 Prime Inception (E02–E05, E08); E-C3 Rakuten TV Dune (E06, E07, E09); E-C4 Netflix Breaking Bad (E10); E-C5 Netflix Dark (E11); E-C6 Netflix Stranger Things (E12); E-C7 Netflix The Platform (E13); E-C8 Rakuten TV The Holdovers (E14, E15).

**C06/C12 note:** C06 The Platform is a movie and is mapped to Netflix E-C7/E13; C12 Dark is a series and is mapped to Netflix E-C5/E11. The frozen types are consistent with the owner’s Netflix statements. The remaining rows’ provider/offer-class values are proposed N4 values, not owner-verified facts.

## 3. Conflicts reconciliation

### 3.1 Initial blanket statement vs detailed table

The owner’s initial statement — “all movies are available on Amazon Prime except listed on Netflix” — and the detailed table are reconcilable when the movie/series distinction is applied:

- The cohort contains 10 movies (C01–C10) and 5 series (C11–C15).
- The initial “all movies” statement covers the 10 movies. Nine are owner-reported Prime: C01, C02, C03, C04, C05, C07, C08, C09, C10. The exception is C06 The Platform, which the owner places on Netflix. That accounts for all 10 movies.
- The Netflix list contains one movie (C06 The Platform) and three series (C11 Breaking Bad, C12 Dark, C13 Stranger Things). The initial “all movies” statement does not cover series; the three series are detailed-table exceptions beyond the movie rule.
- The two remaining series, C14 The Office US and C15 The Wire, are unconfirmed. The owner’s clarification that remaining movies were interpreted on Prime, not necessarily the two TV series, means these two series were not claimed Prime. They remain unconfirmed and outside the initial capture scope.
- The detailed table resolves every row: 9 Prime movies + 4 Netflix titles (1 movie + 3 series) + 2 unconfirmed series = 15. No row is in both provider lists. The initial statement’s “except listed on Netflix” is therefore consistent for movies, while the three Netflix series are an additional series-level exception that the initial movie-only wording did not address.
- **Correction:** an earlier summary said the Netflix list contained two series. The attachment table shows three series plus one movie. The “two series” refers to the unconfirmed C14/C15 pair, not to the Netflix list. The detailed table is authoritative.

**No inference for C14/C15.** “All movies Prime” does not imply anything about series. The owner’s statement is not evidence that C14 or C15 are Prime, and the absence of a Netflix listing is not evidence that they are Prime. They remain unconfirmed.

### 3.2 Inception: owner Prime vs N4 Netflix + Prime scopes

- Owner statement: Inception is Prime Video NL, and the owner says not Netflix. The detailed table lists Inception only under Prime. This is an owner-reported provider-presence statement, not an independent negative for Netflix.
- N4 current initial scope proposes two first-party documents for Inception: E-C1 Netflix subscription (E01) and E-C2 Prime subscription/rent/buy/add-on/free control (E02–E05, E08). The user has not pruned Netflix for Inception. E-C1 therefore remains a proposed scope; its provider-gate status is still blocked, and this report neither resolves nor prunes it.
- The owner’s “not Netflix” cannot be used to infer that Netflix lacks Inception. Absence of a listing, a screenshot, or an owner statement is not a negative finding. Conversely, the owner’s Prime statement does not prove Prime subscription inclusion, an offer type, or playback.
- The OCR screenshots show a Prime page with “Available to rent or buy,” “More purchase options,” and rental terms. That is consistent with owner-reported Prime presence and with the E03/E04 rent/buy UI labels. It does not evidence E02 subscription, E05 `max_amazon` add-on, E08 free control, E-C1 Netflix, entitlement, or playback. The OCR excerpt also does not show “Included with Prime”; absence from the OCR excerpt is not proof of absence on a full page.
- Offer type is not established by “Prime.” N4 separates subscription (`E02`), rent (`E03`), buy (`E04`), `max_amazon` add-on (`E05`), and the free control (`E08`). The screenshots show rent/buy, not subscription and not entitlement. `offer_type_verified=0`.

### 3.3 Dune: owner Prime vs N4 Rakuten TV scope

- Owner statement: Dune is Prime Video NL. The detailed table lists Dune only under Prime. This is owner-reported provider presence, not independent verification.
- N4 current initial scope proposes E-C3 Rakuten TV rent/buy/free-with-ads control for Dune (E06, E07, E09). This is a separate provider scope, not a contradiction of the owner’s Prime statement. N4 is a proposed verification plan, not a claim that Prime is unavailable. The owner’s Prime statement does not prove Rakuten availability, and the Prime screenshots do not test Rakuten.
- The OCR screenshots show a Prime page for Dune with “Available to rent or buy,” “More purchase options,” rental terms, a “Dune 2-Film Collection” label, and an uncertain “Dune #6 movie in subscriptions” reading. The Prime rent/buy observation is outside E-C3; it does not replace, satisfy, or invalidate the Rakuten scope. No Rakuten absence/presence conclusion is drawn from Prime. No Prime absence/presence conclusion is drawn from N4.
- The “Dune #6 movie in subscriptions” OCR reading is uncertain (“possibly shown”). It is not used as a subscription offer, entitlement, or playback finding. “Dune 2-Film Collection” is a collection label, not an offer class. Rent/buy price values appear in the OCR text but are deliberately not reproduced or used.
- The owner’s “all movies Prime” statement supports owner-reported Prime presence for Dune, but not subscription inclusion, offer type, entitlement, or playback. E-C3 remains proposed; no formal pruning is performed or implied.

### 3.4 Provider presence is not offer type, entitlement, or playback

- `Prime` or `Netflix` is a provider/market presence claim. It is not an offer class. A Prime subscription does not prove `Included with Prime` versus rent, buy, a paid channel add-on, or a free/ad-supported window. A Netflix subscription page does not prove an available subscription tier, entitlement, or playback.
- `Available to rent or buy` is an advertised transactional UI observation. It is not a subscription finding, not an entitlement finding, and not playback. It also does not prove that a rental or purchase was performed, that a price is current, or that the market is NL.
- The OCR screenshots do not show `Included with Prime`, `Add Prime`, or a paid add-on. They show rent/buy and “More purchase options.” Absence of those strings in an OCR excerpt is not proof that they are absent from the full page; it only means they were not captured in the excerpt.
- The OCR screenshots do not show an authenticated playback session, account login, payment, order, or playback success. They are owner-supplied UI text, not visual verification by this model and not independent verification.
- Prime Video NL title/detail presence is not restricted playback. The owner’s statement and the OCR UI text do not establish entitlement, post-login territory access, or playback.

### 3.5 Corrections to prior statements

| Prior statement | Correction | Basis |
|---|---|---|
| “Prime” means “Included with Prime” or subscription | Prime is provider presence only. The OCR shows rent/buy, not included-with-Prime. Subscription, add-on, and free rows remain separate N4 classes. | Owner attachment; N4 E-C2 offer classes; OCR excerpt |
| “Inception is not Netflix” as a verified negative | The owner says not Netflix. N4 E-C1 Netflix remains proposed; Netflix absence/presence is not inferred. | Owner attachment; N4 E-C1; N5/N4 status |
| “Dune is Prime, so the N4 Rakuten scope is wrong or irrelevant” | Owner Prime and N4 Rakuten are separate provider scopes. There is no contradiction; neither provider’s presence/absence is inferred from the other. | Owner attachment; N4 E-C3 |
| “The Netflix list contains two series” | The Netflix list contains one movie (C06) and three series (C11, C12, C13). The two unconfirmed series are C14/C15. | Owner attachment detailed table |
| “The screenshots independently verify rent/buy” | The screenshots are OCR-extracted owner-supplied text, not visual or independent verification. Rent/buy remains owner-reported/OCR-only. | Coordinator OCR brief |
| “Dune #6 movie in subscriptions is a subscription offer” | The OCR reading is “possibly shown” and uncertain. It is not used as an offer or entitlement observation. | Coordinator OCR brief |
| “The Office US / The Wire are Prime” | They are unconfirmed. No provider claim or inference is made. | Owner attachment |

## 4. What remains for Inception + Dune current experiment

### 4.1 Current N4 scope, rows, and ceilings

The current experiment is only the initial two-title batch: C02 Inception first, then C05 Dune after the Inception slot is reconciled and accepted. It is not authorized. N4 is proposed only; N5 is an unsigned operational-readiness packet. No live request, capture, purchase, rental, paid add-on, playback, production write, or retained write has occurred.

| Scope | Title | Panel rows | Provider | Offer classes in scope | First-party GET ceiling | JustWatch attempt ceiling | Status |
|---|---|---|---|---:|---:|---|
| E-C1 | Inception | E01 | `netflix` | `subscription` | 1 | 1 (per title) | `proposed_not_authorized` |
| E-C2 | Inception | E02, E03, E04, E05, E08 | `prime` | `subscription`, `rent`, `buy`, `addon`, `free` control | 1 | 1 (per title) | `proposed_not_authorized` |
| E-C3 | Dune | E06, E07, E09 | `rakuten_tv` | `rent`, `buy`, `free_with_ads` control | 1 | 1 (per title) | `proposed_not_authorized` |

**Totals:** 9 panel rows; 7 Stage C comparison pairs; 2 unassigned controls; 3 first-party GET ceilings; 2 JustWatch attempt ceilings. One exact HTTPS GET is per capture scope, not per row. E-C2 may serve E02–E05 and E08 only if the document contains the exact title and each exact offer class; otherwise affected rows are row-specific `unknown` or an affirmative negative under their evidence rule, not an extra GET. E-C3 likewise serves E06, E07, and E09 only if the exact title and classes are present. A reused eligible, separately authorized observation adds zero Stage E requests and retains its original ledger entry.

**Order and blockers:** N5 orders Inception (slot `N4-S1`, scope `movie-27205-nl`) before Dune (slot `N4-S2`, scope `movie-438631-nl`). Dune must not begin until Inception is reconciled and accepted (X7). N4 X1–X9 remain blocked; N1–N11/P1–P11/R1–R11 are 33 provider gates, all `BLOCKED_PENDING_OWNER_SIGN_OFF`; T0 is not bound; several unknowns remain; N4 `overall.execution_ready=false`; N4 released gates are empty; N5 verdict is `BLOCKED_PENDING_EXTERNAL_EVIDENCE`. No execution authority is granted by this report or by either artifact.

### 4.2 Prime screenshot checklist and OCR findings

The owner asked for Inception + Dune screenshots. The owner-supplied OCR extract is recorded here. It does not create new screenshots and is not independent verification. The checklist below states what a Prime screenshot would need to show to support each claim; the OCR column states what the extract actually shows.

| Required evidence item | Why it matters | Inception OCR | Dune OCR | Confidence / limitation |
|---|---|---|---|---|
| Prime Video NL title/detail page, exact typed title + year/identity | Establishes provider/market and prevents wrong title/edition | Owner context: Prime Video NL; title shown. Year/identity not explicitly stated in the OCR excerpt. | Owner context: Prime Video NL; title shown. “Dune 2-Film Collection” and “Dune #6 movie” appear; year 2021 not explicitly stated in the OCR excerpt. | Market is owner context only; OCR does not explicitly prove storefront/market. Year/identity not fully evidenced; do not infer year/edition. |
| `Included with Prime` | Distinguishes base Prime inclusion from rent/buy/add-on/free | Not shown in the OCR excerpt | Not shown in the OCR excerpt | Absence in the OCR excerpt; not proof of absence on a full page. |
| `Available to rent` / `Available to buy` | Transaction offer presence | “Available to rent or buy” shown | “Available to rent or buy” shown | High-confidence OCR text; still owner-reported/OCR, not independently verified. |
| `Add Prime` / paid add-on | Paid add-on presence | Not shown in the OCR excerpt | Not shown in the OCR excerpt | Absence in the OCR excerpt; not proof of absence. |
| No separate `Rent`/`Buy` if truly included | Included-with-Prime presentation | OCR shows rent/buy, so not an included-only presentation | OCR shows rent/buy, so not an included-only presentation | OCR excerpt shows separate rent/buy language; full-page determination not possible. |
| `Prime` logo | Provider branding | Not mentioned in the OCR excerpt | Not mentioned in the OCR excerpt | Not evidenced; do not infer. |
| NL storefront/market evidence if visible | NL market attribution | Not explicit in the OCR excerpt; owner context says Prime Video NL | Not explicit in the OCR excerpt; owner context says Prime Video NL; Dune market explicitly not explicit in OCR | Owner context only; OCR does not prove NL market. |
| Observation time | Freshness/provenance | Not provided | Not provided | UNKNOWN; not invented. |
| Source URL sans query tokens/personalization | Provenance without secrets/PII | Not provided | Not provided | UNKNOWN/withheld; not invented. |
| Redactions: account name/email/profile, payment, order history, address, private offers, IP, cookies, session/auth tokens, keys, PII | Privacy and custody | No such values copied | No such values copied | Redaction checklist; no secrets/PII included in this artifact. |
| Do not purchase/rent or unlock a paid add-on | Prohibition | No purchase, rental, or add-on performed | No purchase, rental, or add-on performed | This report performed none. |

**What the OCR supports:** owner-reported UI text that Inception and Dune pages showed “Available to rent or buy,” “More purchase options,” and rental terms; that the Inception and Dune titles were shown; and, for Dune, a “Dune 2-Film Collection” label and an uncertain “Dune #6 movie in subscriptions” reading.

**What the OCR does not support:** `Included with Prime`, subscription or entitlement, playback, NL market, observation time, source URL, verified offer class, provider absence/presence beyond the owner statement, or current prices. Rent/buy price values were present in the OCR text but are intentionally not reproduced or used. The “Dune #6 movie in subscriptions” reading is uncertain and is not used as a subscription offer or entitlement finding.

### 4.3 What remains, and what does not

- **No execution or acceptance:** N4/N5 remain proposed/unsigned; X1–X9 and the 33 provider gates are blocked; T0/clock are not bound; no live preflight, credentials, or separate signed exact-scope authorization exist. This report changes none of that.
- **Inception:** E-C1 Netflix subscription and E-C2 Prime subscription/rent/buy/add-on/free control remain proposed. The OCR only partially covers Prime rent/buy; it does not cover Netflix, subscription, add-on, free control, entitlement, or playback. Independent evidence is still required for each relevant scope/class.
- **Dune:** E-C3 Rakuten rent/buy/free-with-ads control remains proposed. The Prime OCR is outside E-C3 and does not test Rakuten. The uncertain “Dune #6 subscriptions” reading is not a substitute for E-C3 evidence. Independent E-C3 evidence is still required.
- **Owner screenshot request:** The request is recorded through the owner-supplied OCR extract. No screenshots were created or captured for this report. Any new screenshot or capture would be a separate authorized act, not performed here.
- **Full experiment prerequisites:** A separate owner authorization and a new signed scope would be required, including exact private allowlist binding, T0/clock binding, NL egress, disposable database identity, integrated preflight, one GET per scope, sanitized artifacts, custody/deletion controls, independent review, adjudication, and a defensible negative control. None of those prerequisites is satisfied by this artifact.
- **No scope expansion:** The Prime Dune OCR is recorded as owner-reported context only. It is not a new N4 scope and does not expand E-C3. This report does not add, remove, or retarget any N4 scope or provider.

### 4.4 Formal pruning vs inference

**What can formally be pruned** — only by a separate, explicit owner decision, never by this report and never inferred from a blocked gate or owner narrative:

1. An entire provider scope — E-C1, E-C2, or E-C3 — from the validation panel, only if the owner explicitly names the exact scope ID, the reason, and the effective scope, and records that decision in a signed/revised scope. A blocked N/P/R gate is not itself a pruning instruction; the owner must resolve the gate or prune the scope.
2. Batch B rows/scopes E10–E15 / E-C4–E-C8, only by a separate Batch B decision. Batch B is outside the initial two-title experiment and requires its own review and decision.
3. Control rows E08/E09 from a comparison panel, only by a separate panel decision. They are controls, not comparison pairs; removing them is not “pruning for lack of a pair.”
4. Out-of-panel titles are already outside the panel; no pruning is needed. Any future collection would require a separate scope and decision.

**What this report cannot prune or infer:**

| Item | Can this report formally prune it? | Exact condition | Cannot infer |
|---|---|---|---|
| E-C1 Netflix Inception | No | Only a separate explicit owner decision naming E-C1 and its reason; blocked gate is not a pruning instruction | Netflix absence/presence; “Inception not Netflix”; E-C1 status; any negative |
| E-C2 Prime Inception | No | Only a separate explicit owner decision naming E-C2; rent/buy OCR does not prune subscription/add-on/free rows | Offer class; subscription/add-on/free; entitlement/playback; Prime presence/absence |
| E-C3 Rakuten Dune | No | Only a separate explicit owner decision naming E-C3; owner Prime or Prime OCR does not prune | Rakuten absence/presence; Prime/Rakuten equivalence; any negative |
| E10–E15 / E-C4–E-C8 Batch B | No | Separate Batch B decision required; only an explicit separate decision may prune/drop rows/scopes | No offer; no negative; Batch B eligibility; pruning is not evidence |
| E08/E09 controls | No | Controls, not comparison pairs; any panel removal is a separate panel decision | Free-with-ads/subscription offer; negative; pair eligibility |
| E01–E07 | No | Candidate Stage C pairs; temporal outside-window status is not a scope-invalidity basis for pruning by this report | Fresh eligibility; negative; pair validity; absence |
| Out-of-panel C01/C03/C04/C08/C09/C10/C14/C15 | No | Already outside panel; future collection requires separate scope/decision | Absence/offer/provider; cohort coverage |
| All rows | No | Pruning is not evidence; a pruned row remains unverified/uncaptured | Absence, accuracy, eligibility, or provider presence |

**Bottom line:** The owner’s “not Netflix” for Inception and “Prime” for Dune are statements, not pruning instructions or negatives. The N4 E-C1/E-C2/E-C3 scopes remain proposed. A future separate owner decision may prune an exact scope; this report neither does so nor treats pruning as evidence of absence.

## 5. Full-15 milestone vs initial experiment vs Batch B/out-of-panel

| Population | Titles / rows | N4 status | Relation to the current experiment |
|---|---|---|---|
| Initial two-title experiment | C02 Inception, C05 Dune; 9 rows (E01–E05, E08; E06, E07, E09); 7 comparison pairs, 2 controls; 3 first-party GET ceilings, 2 JustWatch attempts | `proposed_not_authorized`; N4-S1 then N4-S2 | This is the only current experiment. It is not full-15 and does not require full-15. |
| Full-15 milestone | All 15 cohort titles; 15-row panel; 7 titles with rows, 8 out-of-panel titles; 7 comparison pairs, 2 controls, 6 no-pair rows; 8 first-party documents/scopes; 7 slots; 13 remaining schedule entries (5 proposed Batch B + 8 review-only) | Proposed only; no capture authorized; Batch B separate | A later milestone, not a prerequisite for the initial two. Full-15 cohort coverage is not full-15 eligibility; the frozen result remains 0/15 eligible. |
| Batch B | C11 Breaking Bad, C12 Dark, C13 Stranger Things, C06 The Platform, C07 The Holdovers; E10–E15; 6 rows; 0 comparison pairs; 5 first-party GET ceilings, 5 JustWatch attempts | `proposed_batch_b_pending_separate_decision` | Separate from initial experiment; requires its own review/decision. No capture authorized. |
| Out-of-panel | C01, C03, C04, C08, C09, C10, C14, C15; 8 titles; review-only windows; no capture | `out_of_panel_cohort_review_only` | Separate from initial experiment; no capture; no provider/offer inference. |

**No full-15 requirement for the initial two:** The initial two-title experiment can proceed, if separately authorized, without completing full-15. Full-15 is a later milestone and does not convert initial results into a full-15 result. Conversely, full-15 coverage does not make any initial row eligible or verified.

**Batch B/out-of-panel are separate:** Batch B requires a separate decision after Batch A review. Out-of-panel titles are review-only and have no capture. Neither is a prerequisite for the initial two, and neither can be inferred from the initial results.

**No Netflix/Rakuten conclusions for Inception/Dune from Prime:** The Prime OCR for C02/C05 is not a Netflix or Rakuten test. E-C1 Netflix and E-C3 Rakuten remain proposed scopes. No conclusion about Netflix or Rakuten presence/absence is drawn from Prime. Conversely, the proposed Netflix/Rakuten scopes are not Prime conclusions.

## 6. Acceptance, hard boundaries, and verdict

### 6.1 Owner-reported vs independently verified acceptance

Owner-reported provider presence is a claim, not evidence. The original acceptance standard requires exact typed identity, exact provider/market/offer-class identity, fresh temporally eligible evidence, independent binary adjudication, named reviewer/provenance, custody, and a defensible negative control. None is present for any row. The OCR screenshots are owner-supplied and OCR-extracted; they are not visual verification by this model, not independent review, and not playback/entitlement evidence. The 13 owner-reported presence rows are not counted as independent; the 2 unconfirmed rows are not provider-presence counts. `independently_verified=0`.

The original acceptance criteria remain as follows: reproducible command/environment/baseline/sanitized evidence is a historical PASS for the offline audit; distinguishing catalogue presence, advertised availability, entitlement, and playback is a design PASS but the current data cannot fill those distinctions; publishing metrics/limitations is PARTIAL with accuracy `UNDEFINED`; no unapproved outbound probes or metered usage was PARTIAL with zero paid calls; and readiness remains `BLOCKED_ON_SPECIFIC_ACCEPTANCE_GATE`. There is still no fresh, independent, permissioned observation pair and no defensible negative control. #97 remains OPEN and #103 remains ON HOLD/UNKNOWN.

### 6.2 Original hard boundaries (unchanged)

- No live provider checks, authenticated playback, purchase, rental, paid add-on, screenshots creation, production/retained writes, paid spend, scope expansion, or invented facts.
- No independent review, observation timestamps, source URLs, digests, raw/sanitized digests, or legal terms are invented or reproduced. No secrets/PII are copied.
- The authorization package’s boundaries also remain: no live Notte/JustWatch/provider/TMDb/playback request, no HMAC grant, no quota/permission/runtime change, no production database write, no deployment/merge/close/issue closure, and no credential rotation/revocation.
- The owner’s no-expansion instruction is respected: no new scope was added. The separate formal-pruning option is also not exercised; it requires an explicit owner decision. Blocked gates are not pruned by this report.
- This artifact is a documentation reconciliation, not a substitute for N4/N5 authorization, independent review, or any capture.

### 6.3 Verdict and status

```text
owner_reported_provider_presence=13
unconfirmed=2
independently_verified=0
playback_verified=0
entitlement_verified=0
offer_type_verified=0
timestamp_verified=0
current_fresh_title_coverage=0/15
eligible_independent_stage_e=0/15
accuracy=UNDEFINED
#103=UNKNOWN
```

N4 remains `PROPOSED_ONLY_NOT_AUTHORIZED`; N5 remains `BLOCKED_PENDING_EXTERNAL_EVIDENCE` and unsigned. N4 released gates are empty; X1–X9 are blocked; 33 provider gates are `BLOCKED_PENDING_OWNER_SIGN_OFF`; 0 evidence was collected; 0 live requests were executed; 0 paid spend; 0 production/retained writes; 0 screenshots were created; 0 scopes were expanded or pruned.

Issue #97 remains OPEN and #103 remains ON HOLD/UNKNOWN. The owner-reported reconciliation and OCR recording do not change the verdict. The only change is that the owner attachment is explicitly reconciled and the six OCR screenshots are recorded with confidence and limitations; no verification, acceptance, or authorization is created.

### 6.4 Source register

| Source | Role | Status |
|---|---|---|
| Owner attachment: initial statements, detailed provider table (13 presence + 2 unconfirmed), and six owner-supplied screenshots processed by Tesseract OCR | Owner-reported evidence; OCR-extracted text only | Not independently verified; not visual verification by this model |
| N4 runbook `n4-fresh-capture-runbook-20261208.md` and manifest `n4-fresh-capture-manifest-20261208.json` | Proposed scopes, rows, offer classes, ceilings, gates, blockers, pruning procedure | Proposed only / not authorized; 0 evidence |
| N3 runbooks `stage-e-nl-provider-verification-runbooks.md` | N1–N11/P1–P11/R1–R11 gate classifications and formal-pruning option | Procedure, not a release; all gates blocked |
| Pinned Stage E evidence packet `stage-e-nl-evidence-packet.md` | Frozen 0/15 eligible result, `UNDEFINED` accuracy, historical captures not current | Pinned/reuse, not repeated |
| Frozen cohort `docs/audits/stage2b/nl_pilot_cohort_20261122_v2.csv` | 15 exact titles/types/years/TMDb IDs | Frozen input; no provider column |
| Supporting: frozen Stage E candidate matrix, N5 operational authorization packet, #97 acceptance checklist | Row/scope mapping, current experiment order/status, original acceptance criteria and hard boundaries | Supporting only; not independent verification |

No hashes, URLs, observation timestamps, or digests are reproduced in this artifact.

### 6.5 Limitations and non-claims

- This report does not verify provider availability, offer type, entitlement, playback, market, or timestamps.
- This report does not confirm or deny Netflix or Rakuten availability for Inception or Dune.
- This report does not confirm or deny Prime inclusion, subscription, rent/buy, add-on, or free status for any title.
- This report does not use Prime rental/purchase prices, and it does not treat the Notte credit/usage text as current quota or spend evidence.
- This report does not create screenshots, perform live checks, or write production/retained data.
- This report does not add or remove N4 scopes, providers, rows, or offer classes.
- OCR uncertainty is preserved: “possibly shown,” “perhaps 0/5,” and items not explicitly present are not upgraded to facts. Absence from an OCR excerpt is not proof of absence from a full page.
- No PII, secrets, account identifiers, payment data, order history, or session/auth tokens are copied.

## Appendix A — OCR intake of six owner-supplied screenshots

**Confidence tiers:** High = direct, unhedged OCR text in the brief. Medium = OCR reading with minor ambiguity or context dependence. Low/uncertain = the brief itself hedges (“possibly,” “perhaps”) or the item is not stated; such text is not used for counts or inferences.

| # | Screenshot | OCR findings | Confidence | Treatment / non-claims |
|---:|---|---|---|---|
| 1 | Notte — Limits Free plan | Free plan; $5.92 available/total credits; credits never expire; parallel sessions 0/5; advanced stealth/paused not enabled; vaults/personas perhaps 0/5; no paid card shown | High for stated items; Low/uncertain for “vaults/personas perhaps 0/5” | Notte plan/quota UI context only; not availability evidence; not current quota proof; no live Notte request; not used in #97 counts; no PII |
| 2 | Notte — Usage | Displayed spend/function-runs/etc as $0.00 in shown periods; not current cohort quota | High for text; “shown periods” boundaries not provided | Period display only; not current quota; no spend assertion; not used in counts |
| 3 | Notte — Wallet Free plan | $5.92 credits; auto-recharge off/no card; proposed when balance below $5 but not active | High for stated; “proposed” not active | Wallet/plan context only; no payment/card data; no spend; not current account state |
| 4 | Notte — App access connect options | Connect options; no secrets in the excerpt | High for absence of secrets in the excerpt | No credentials/secrets copied; not availability evidence |
| 5 | Prime Video NL — Inception | Title shown; “Available to rent or buy”; rent/buy price values present but not used; “More purchase options”; rental terms; not shown included-with-Prime or authenticated playback; owner context Prime Video NL | High for stated; market/identity/year not explicit in OCR | Owner-reported advertised UI text only; not visual/independent/playback/entitlement; no price use; no scope expansion |
| 6 | Prime Video NL — Dune | Title shown; “Available to rent or buy”; rent/buy price values present but not used; “Dune 2-Film Collection”; “More purchase options”; “Dune #6 movie in subscriptions possibly shown”; rental terms; not shown included-with-Prime or NL market explicitly in OCR; owner context Prime Video NL | High for stated; Low/uncertain for “possibly shown” and market/identity/year | Owner-reported advertised UI text only; not visual/independent/playback/entitlement; subscription mention uncertain and not used; no price use; no Rakuten inference; no scope expansion |

No screenshot images were created or captured for this report. This appendix is text only. No timestamps, source URLs, digests, or secrets/PII are included.
