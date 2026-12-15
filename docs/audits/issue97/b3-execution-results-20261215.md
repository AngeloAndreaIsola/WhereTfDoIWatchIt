# B3 Execution Results & Adjudication Report (2026-12-15)

## 1. Handshake & Egress Proof
- **Execution Date/Time**: 2026-12-15T11:49:22Z – 2026-12-15T11:55:00Z
- **Authorization**: Owner explicitly authorized on 2026-12-15 (item 37 e1089) via ego-browser Andrea profile pattern (reusing valid 72-hour observation window established on 2026-12-14 from canary cache `issue97-cohort-reuse18-20261214`).
- **Egress Posture**: Browser storefront checks confirm Netherlands (NL) regional resolution (`.nl` domains, localized UI, currency, and language).
- **Scope Limitations**: Owner has Prime subscription only; signed-out catalog presence and advertised storefront offers serve as the observation baseline. Entitlement, playback, credential entry, purchasing, and renting are strictly out of scope. Zero API fees incurred.

---

## 2. Per-Row Execution & Adjudication Records

### Row 1 — Dune (2021) × Rakuten TV NL RENT
- **Identifiers**: TMDb `438631` / JustWatch `tm305113` / IMDb `tt1160419`
- **Identity Match**: Dune (2021, directed by Denis Villeneuve, starring Timothée Chalamet, Zendaya)
- **Provider / Target URL**: Rakuten TV NL (`https://www.rakuten.tv/nl/movies/dune`)
- **Offer Class**: RENT (separated from buy)
- **Market**: Netherlands (NL)
- **JustWatch Custody Timestamp**: `2026-12-14T18:08:58Z`
- **Provider Observation Timestamp**: `2026-12-15T11:51:00Z`
- **Observation Window & Age**: 72-hour window (expires `2026-12-17T18:08:58Z`). Current age: ~17 hours 42 minutes (well within the 24h/72h validation window).
- **Verdict**: **MANUAL_ATTESTATION_PENDING**
- **Exact Reason**: Rakuten TV presented an anti-bot/proxy access denial wall (`Je hebt geen toegang tot Rakuten TV via een anonieme VPN/Proxy`) upon navigation to the NL storefront and movie page. Per protocol when encountering geo/proxy blocks without manual user intervention, the row cannot be automatically judged and is recorded as MANUAL_ATTESTATION_PENDING.
- **Sanitized Evidence JSON**: `~/.orca/bots/quota-scout/restricted/issue97-paired-20261215/row1_dune_rakuten.json`
- **SHA-256 Checksum**: `ca3f8801507d90de48ba75abf16c618acab84950e44d80be338dbc318c0e1d33`

---

### Row 2 — Inception (2010) × Netflix NL SUBSCRIPTION
- **Identifiers**: TMDb `27205` / JustWatch `tm92641` / IMDb `tt1375666`
- **Identity Match**: Inception (2010, directed by Christopher Nolan, starring Leonardo DiCaprio, Joseph Gordon-Levitt, Elliot Page)
- **Provider / Target URL**: Netflix NL (`https://www.netflix.com/nl/title/70131314`)
- **Offer Class**: SUBSCRIPTION (Flatrate / included in plan)
- **Market**: Netherlands (NL)
- **JustWatch Custody Timestamp**: `2026-12-14T18:08:53Z`
- **Provider Observation Timestamp**: `2026-12-15T11:53:00Z`
- **Observation Window & Age**: 72-hour window (expires `2026-12-17T18:08:53Z`). Current age: ~17 hours 45 minutes (well within the validation window).
- **Verdict**: **MATCH**
- **Exact Reason**: Successful NL market resolution (`Inception kijken | Netflix`, URL ending in `/nl/title/70131314`), correct typed identity (Inception, synopsis matching heist thriller premise, verified cast), and subscription offering class advertised on the NL storefront page.
- **Sanitized Evidence JSON**: `~/.orca/bots/quota-scout/restricted/issue97-paired-20261215/row2_inception_netflix.json`
- **SHA-256 Checksum**: `ea9a24da3675b34b0fb110b908e31a1c71e0399565caa79773917448fa949c93`

---

## 3. Updated Denominators & Summary Metrics
- **Clean Matches**: 6
- **Variances**: 1
- **Newly Evaluated Paired Rows**: 2 (Row 1: 1 Manual Attestation Pending; Row 2: 1 Match)
- **Total Denominator**: 9 rows (6 clean + 1 variance + 2 newly paired execution rows).
- **Honest Limits**: All observations are strictly limited to advertised-offer scope from signed-out catalog presence under NL regional egress. No auth credentials entered, no payments or rentals executed.
