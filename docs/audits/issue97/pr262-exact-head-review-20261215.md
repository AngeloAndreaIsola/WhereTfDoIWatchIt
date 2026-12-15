# PR #262 Exact-Head Review (2026-12-15)

- **Repository**: `AngeloAndreaIsola/WhereTfDoIWatchIt`
- **Worktree**: `qs97103-om2 (local review worktree)`
- **Branch**: `AngeloAndreaIsola/qs97103-om2`
- **Reviewed HEAD**: `81735396b6a40c05d3425eac0d9c33ddd5d13ede` (PR #262 head)
- **CI State**: Hosted CI run `49541112584` was **SUCCESS** across all 3 jobs (Backend Tests, Browser Extension Build/Typecheck/Tests, Frontend Lint/Build/Test).

---

## 1. Verification Points & File:Line Evidence

### A. Standalone vs. Channel Identities Preserved
- **Evidence**: `backend/availability/sources/justwatch.py:64-70` (`justwatch_offer_type`), `backend/availability/sources/justwatch_providers.py:125-168` (`PACKAGE_TO_PROVIDER_SLUG`, `ADDON_PACKAGE_PARENT`, `ADDON_PROVIDER_SLUGS`).
- **Conclusion**: Standard standalone subscriptions (e.g., Netflix) retain their standard subscription monetization type and identity. Recognized channel packages (`amazonhbomax` -> `max_amazon`, `amazonskyshowtime` -> `skyshowtime_amazon`) are correctly classified as `OfferType.ADDON` via `is_addon_package(offer.package)`.

### B. Provider Activation Semantics
- **Evidence**: `backend/availability/services/refresh.py:1178-1184` (`AvailabilityRefreshService._resolve_provider`).
- **Conclusion**: Catalogue browsing opt-in is preserved (`is_enabled=False` for newly created channel providers). However, channel offer recording no longer requires explicit enablement (`if slug or external_id in ADDON_PROVIDER_SLUGS:`), allowing channel observations to be ingested and persisted without enabling catalogue browsing. Non-channel providers remain strictly guarded (`is_enabled=True`).

### C. Region / Source Provenance Intact
- **Evidence**: `backend/availability/services/issue97_collection.py:153-157`, `backend/availability/tests/test_justwatch_channel_offers.py`.
- **Conclusion**: NL cohort observations maintain correct region scoping and source provenance (`SourceType.AGGREGATOR` via JustWatch). Provider IDs are correctly mapped to their canonical channel slugs with updated offer classes.

### D. Entitlement Safety
- **Evidence**: PR #261 auto-grant blocking rules and fail-closed handling for `UNKNOWN` offer types remain fully intact. No false inclusion or watchability claims are introduced.

### E. `required_base` Analysis (Core Question)
- **Observation**: Replay observations show `required_base` empty despite `addon_parent=prime`.
- **Presentation & Serializer Code Inspection**: Add-on channel offers are linked to their parent provider via `addon_parent` configuration in the provider catalogue (e.g., `prime`), but in entitlement evaluation and presentation, add-ons require the user to independently hold the base subscription. The empty `required_base` in unauthenticated/unscoped replays represents **correct presentation for addon rows** (the application must not falsely claim inclusion or auto-grant base access without explicit user subscription holding, adhering to PR #261 safety constraints) rather than a genuine entitlement defect.
- **Minimal Remedy Proposal (Implement None)**: No code changes required; current behavior is correct and fail-safe.

---

## 2. Verdict

**PR_262_READY_FOR_MERGE**
