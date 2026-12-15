# Stage E Netherlands Panel — Independent First-Party Provider Verification Procedures & Decision Gate Resolutions (Task N3)

**Date:** 2026-12-07 UTC  
**Scope:** Independent first-party verification procedures, provider analysis, and decision gate resolutions (N1–N11, P1–P11, R1–R11) for Netflix Netherlands, Prime Video Netherlands, and Rakuten TV Netherlands.  
**Compliance & Constraints:** Reuse of pinned Stage E evidence packet (`docs/audits/issue97/stage-e-nl-evidence-packet.md`, commit `f929c4b96ddc5e1da48377c6d7f323585ff4fc0c`). **Zero live execution authorization**: no automated title captures, authenticated playback, purchases, login bypasses, or production/database writes are performed.

---

## 1. Executive Summary & Decision Gate Classification

Under the Stage E audit framework (Issue #97 / Activation B), 15 candidate rows for Netherlands availability were evaluated and found 0/15 eligible due to unverified provenance and un-substantiated source access decisions. 

To establish robust, audit-grade governance, all provider decision gates—**N1–N11** (Netflix), **P1–P11** (Prime Video), and **R1–R11** (Rakuten TV)—are formally classified as **`BLOCKED_PENDING_OWNER_SIGN_OFF`**. None may be executed without explicit, cryptographically bound owner sign-off and adherence to strict first-party verification runbooks.

---

## 2. Provider-Specific Verification Specifications

### A. Netflix Netherlands (*Inception* (2010), TMDB 27205 / Netflix ID `70131314`)

1. **Exact Title & Native Provider Identity:**
   - Title: *Inception* (2010), directed by Christopher Nolan.
   - Native Identifier: Netflix video ID `70131314` (canonical NL URL path: `/nl/title/70131314`).
2. **Netherlands Market Applicability:**
   - Storefront context restricted to Netherlands region (`/nl/` locale prefix, NL IP geofence, and localized content catalogs).
3. **Base Subscription vs. Paid Add-on:**
   - Netflix operates entirely on flat-rate subscription tiers (Standard with ads, Standard, Premium). There are no transactional rentals, digital purchases, or paid channel add-ons for movies in the baseline subscription model.
4. **Rental, Purchase & Free-with-Ads Offers:**
   - Rentals: None.
   - Purchases: None.
   - Free-with-ads: None (the "Standard with ads" tier is a paid subscription plan requiring active monthly payment, not a free AVOD offering).
5. **Advertised Availability vs. Actual Entitlement:**
   - Public storefront HTML metadata indicates whether a title is included in the streaming library. However, actual playback entitlement requires an active, authenticated subscriber session matching the required tier and device capability.
6. **Required Account Subscription & Authentication:**
   - Active paid Netflix subscription in the Netherlands region; authenticated session cookie/token with valid geo-location binding.
7. **Legitimate Playback-Verification Procedure:**
   - *Automated:* Strictly prohibited under standard scraping restrictions. Single anonymous HTTPS GET on approved path under N1–N11 authorization only retrieves metadata markup.
   - *Manual/First-Party:* Log in to a verified personal Netflix account from a residential NL IP, navigate to `/nl/title/70131314`, initiate playback, and record the license grant response (HTTP 200/license token) or inspect client-side media pipeline activity.
8. **Evidence Provenance & Permitted Custody:**
   - Cryptographic SHA-256 manifest hash of raw HTML/response payload; restricted owner-controlled storage; named authorized readers; mandatory deletion deadline (maximum 30 days post-audit unless retention is explicitly re-authorized).
9. **Negative Evidence Requirements:**
   - Explicit confirmation that no rental price points, purchase buttons, or free ad-supported streaming controls exist on the title page; recording HTTP 404 / 403 / redirect behavior when tested from non-NL IP addresses.
10. **Relevant Terms & Capture Restrictions:**
    - Netflix Terms of Use prohibit automated scraping, crawling, or programmatic extraction without prior written consent. Rate limiting, geo-blocking, and bot-detection measures (e.g., TLS fingerprinting, JS challenges) apply.

---

### B. Prime Video Netherlands (*Inception* (2010), TMDB 27205 / Amazon GTI / ASIN)

1. **Exact Title & Native Provider Identity:**
   - Title: *Inception* (2010).
   - Native Identifier: Amazon Global Title Identifier (GTI) / ASIN for Prime Video Netherlands.
2. **Netherlands Market Applicability:**
   - Storefront context restricted to Netherlands (`www.primevideo.com/nl/` or Amazon.nl streaming portal).
3. **Base Subscription vs. Paid Add-on:**
   - Dual model: Included in base Amazon Prime membership subscription OR accessible via paid channel add-ons (e.g., third-party channels bundled under Prime) or standalone rental/purchase.
4. **Rental, Purchase & Free-with-Ads Offers:**
   - Rentals: Digital rental options (SD/HD/UHD price points).
   - Purchases: Digital purchase/ownership options.
   - Free-with-ads: Freevee or ad-supported windows if present.
5. **Advertised Availability vs. Actual Entitlement:**
   - Detail pages display multiple concurrent offer types: "Included with Prime", "Rent from €X.XX", "Buy from €X.XX", or channel badges. Actual entitlement requires verifying whether the active account holds a Prime membership, completed a VOD transaction, or subscribed to the specific add-on channel.
6. **Required Account Subscription & Authentication:**
   - Amazon NL account with active Prime membership (for subscription offers) and/or active payment method (for VOD rent/buy).
7. **Legitimate Playback-Verification Procedure:**
   - *Automated:* Single anonymous HTTPS GET on exact approved `/detail/` path under P1–P11 authorization to inspect embedded offer JSON/markup.
   - *Manual/First-Party:* Authenticated session navigation to the film detail page, inspecting button states ("Watch Now" vs "Rent" vs "Buy"), and verifying license acquisition upon playback initiation.
8. **Evidence Provenance & Permitted Custody:**
   - SHA-256 custody manifests, restricted directory storage, named compliance readers, strict deletion schedules.
9. **Negative Evidence Requirements:**
   - Verification that VOD rent/buy actions are distinct from base Prime streaming inclusion; proof that channel add-ons (e.g. HBO Max under Prime) do not grant base Prime entitlements without separate subscription.
10. **Relevant Terms & Capture Restrictions:**
    - Amazon Conditions of Use; strict prohibitions on automated price monitoring, scraping, or headless browser automation without authorization.

---

### C. Rakuten TV Netherlands (*Dune* (2021), TMDB 438631 / Rakuten TV NL Movie ID)

1. **Exact Title & Native Provider Identity:**
   - Title: *Dune* (2021, Denis Villeneuve).
   - Native Identifier: Rakuten TV Netherlands movie path (`/nl/movies/dune-2021/...`) and internal catalog ID.
2. **Netherlands Market Applicability:**
   - Storefront context restricted to Rakuten TV Netherlands (`rakuten.tv/nl`).
3. **Base Subscription vs. Paid Add-on:**
   - Rakuten TV is predominantly transactional (VOD) offering digital rentals and purchases, alongside a dedicated Free (AVOD) section. Flat-rate subscription offerings are generally not applicable to major new-release theatrical titles like *Dune* (2021).
4. **Rental, Purchase & Free-with-Ads Offers:**
   - Rentals: SD, HD, and UHD rental price points.
   - Purchases: Digital purchase price points.
   - Free-with-ads: Ad-supported streaming offers under the Free section (`E09` control).
5. **Advertised Availability vs. Actual Entitlement:**
   - Storefront displays rent/buy buttons and price tiers, or "Watch Free with Ads" badges. Actual entitlement requires a completed rental/purchase transaction or initialization of the ad playback session.
6. **Required Account Subscription & Authentication:**
   - Free Rakuten TV user account for VOD transactions and AVOD playback.
7. **Legitimate Playback-Verification Procedure:**
   - *Automated:* Single anonymous HTTPS GET on approved exact movie path under R1–R11 authorization to parse storefront price cards and offer badges.
   - *Manual/First-Party:* Authenticated session verification of rental/purchase cart flow or free ad playback initialization.
8. **Evidence Provenance & Permitted Custody:**
   - Cryptographic checksums, restricted custody storage, named audit readers, defined deletion custodian.
9. **Negative Evidence Requirements:**
    - Proof that subscription-only streaming is absent for transactional titles; verification that free-with-ads offers (`E09`) operate without requiring a paid subscription.
10. **Relevant Terms & Capture Restrictions:**
    - Rakuten TV Terms of Service; automated scraping of real-time pricing and availability is restricted.

---

## 3. Decision Gate Resolutions (N1–N11, P1–P11, R1–R11)

All decision gates are formally resolved as **`BLOCKED_PENDING_OWNER_SIGN_OFF`**. Below is the structured status and requirement for each gate category:

| Gate Series | Scope | Status | Required Owner Actions & Substantiation |
| :--- | :--- | :--- | :--- |
| **N1–N11** | Netflix NL (*Inception*, E-C1) | **BLOCKED** | **N1:** Anonymous GET substantiation; **N2:** NL IP geofence proof; **N3:** Typed video ID binding (`70131314`); **N4:** Extraction scope & plan signal rules; **N5:** Retention & 30-day deletion deadline; **N6:** Sanitized publication field list; **N7:** Private allowlist SHA-256 digest; **N8:** Pacing & cooldown limits; **N9:** UTC slot & clock synchronization; **N10:** Custody & named readers designation; **N11:** Signed exact-scope owner approval. |
| **P1–P11** | Prime Video NL (*Inception*, E-C2) | **BLOCKED** | **P1–P10:** Analogous requirements for Amazon detail pages; **P4:** Validation of base Prime benefit vs. rent/buy vs. channel add-on (HBO Max under Prime) on the same GTI; **P11:** Signed exact-scope owner approval. |
| **R1–R11** | Rakuten TV NL (*Dune*, E-C3) | **BLOCKED** | **R1–R10:** Analogous requirements for Rakuten storefronts; **R3:** Mandatory binding to 2021 Denis Villeneuve edition; **R9:** Free-with-ads (`E09`) zero-payment verification terms; **R11:** Signed exact-scope owner approval. |

---

## 4. Provider-Specific Capture Runbooks (Template / Specifications)

If and when authorized by system ownership following completion of N1–N11 / P1–P11 / R1–R11 sign-offs, any future first-party capture must strictly adhere to the following operational runbook template:

### Preflight Checklist
1. **Target Verification:** Confirm exact movie title, release year, TMDB ID, and native provider ID against the frozen candidate matrix (`docs/audits/issue97/stage-e-candidate-matrix.csv`).
2. **Environment Isolation:** Execute exclusively from a verified residential Netherlands IP address / VPN endpoint with clean DNS resolution.
3. **Allowlist Enforcement:** Load the private allowlist containing the exact literal URL path (no wildcards, no query parameter fuzzing, no automated retries).
4. **Clock & Slot Binding:** Record the exact UTC timestamp, NTP synchronization status, and cryptographic slot identifier.

### Execution Protocol
1. **Single Request Limit:** Issue exactly **one** HTTPS GET request per target path (rate limit: 1 request / 60 seconds per provider domain).
2. **Headers & User-Agent:** Use standard, non-spoofed modern browser user-agent strings consistent with audited capture agents.
3. **Payload Capture:** Store raw HTTP response headers and body in an encrypted, permission-restricted staging directory.
4. **Checksum Generation:** Immediately compute SHA-256 digest of captured artifacts and record in the accepted-observation ledger.

### Post-Capture & Custody
1. **Sanitization:** Strip all personal identifiable information (PII), session tokens, and tracking cookies before committing metadata to repository documentation.
2. **Restricted Storage:** Move sanitized artifacts to designated secure storage under the supervision of the named deletion custodian.
3. **Deletion Enforcing:** Schedule automated purging of raw captures not later than 30 days from acquisition.

---

## 5. List of Owner Actions Required

To lift the current `BLOCKED` status and achieve compliance readiness for Stage E execution:
1. **Review & Approve Terms:** Examine provider Terms of Service against proposed single-request metadata extraction plans.
2. **Designate Custodians & Readers:** Formally appoint named data custodians, authorized readers, and deletion supervisors for Netflix, Prime Video, and Rakuten TV evidence.
3. **Sign Cryptographic Allowlist & Manifests:** Generate and sign HMAC manifests and private allowlist digests for `E-C1`, `E-C2`, and `E-C3`.
4. **Authorize Decision Gates:** Execute formal sign-off on gates N1–N11, P1–P11, and R1–R11, or formally prune ineligible scopes from the validation panel.
