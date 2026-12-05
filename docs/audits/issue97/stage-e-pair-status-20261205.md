# #97 Stage E pair-level verification status

**2026-12-05 status** — Fifteen planned pairs, zero fresh attempts, zero independent determinations. The frozen panel covers seven of 15 cohort titles through eight historical native document bindings. The other eight cohort titles and all season or episode comparisons are outside the Stage E panel. [Frozen candidate matrix](stage-e-candidate-matrix.csv) · [Evidence protocol](stage-e-evidence-protocol.md)

## Fresh pair dispositions

For each row, JustWatch source-reported availability and first-party advertised availability are unknown in this window. App display retrieval, plan-specific entitlement and playback are untested. There were no captures requiring a recheck. The protocol keeps `needs_recheck` for conflicting or boundary-straddling evidence after capture.

| Pair | Batch / document | Typed title | NL service | Class | Fresh comparison |
| --- | --- | --- | --- | --- | --- |
| E01 | A / E-C1 | Inception (movie 27205) | `netflix` | `subscription` | Unknown, capture pending |
| E02 | A / E-C2 | Inception (movie 27205) | `prime` | `subscription` | Unknown, capture pending |
| E03 | A / E-C2 | Inception (movie 27205) | `prime` | `rent` | Unknown, capture pending |
| E04 | A / E-C2 | Inception (movie 27205) | `prime` | `buy` | Unknown, capture pending |
| E05 | A / E-C2 | Inception (movie 27205) | `max_amazon` | `addon` | Unknown, capture pending |
| E06 | A / E-C3 | Dune (movie 438631) | `rakuten_tv` | `rent` | Unknown, capture pending |
| E07 | A / E-C3 | Dune (movie 438631) | `rakuten_tv` | `buy` | Unknown, capture pending |
| E08 | A / E-C2 | Inception (movie 27205) | `prime` | `free` | Unknown, capture pending |
| E09 | A / E-C3 | Dune (movie 438631) | `rakuten_tv` | `free_with_ads` | Unknown, capture pending |
| E10 | B / E-C4 | Breaking Bad (series 1396) | `netflix` | `subscription` | Unknown, capture pending |
| E11 | B / E-C5 | Dark (series 70523) | `netflix` | `subscription` | Unknown, capture pending |
| E12 | B / E-C6 | Stranger Things (series 66732) | `netflix` | `subscription` | Unknown, capture pending |
| E13 | B / E-C7 | The Platform (movie 619264) | `netflix` | `subscription` | Unknown, capture pending |
| E14 | B / E-C8 | The Holdovers (movie 840430) | `rakuten_tv` | `rent` | Unknown, capture pending |
| E15 | B / E-C8 | The Holdovers (movie 840430) | `rakuten_tv` | `buy` | Unknown, capture pending |

## Access and comparison request

- Reserve E-C1 and E-C2 for Inception and E-C3 for Dune. Each scope proposes one anonymous first-party HTTPS GET, with zero retries, redirects, discovery, sign-in or subrequests, subject to the source-specific decision. Join to the corresponding batch 1 C1 source observation once it exists. Reconcile Inception before Dune.
- Keep E-C4 through E-C8 behind the separate Batch B decision, with corresponding batch 2 C1 observations. The private evidence review must attach the exact native identifiers and allowlist digest, dated permitted access, extraction, retention and publication terms, verified NL context, per-source rate limits, custody and named reviewers. The existing public inventory and document aliases provide offline scope, with zero completed source decisions. [Source review](stage-e-source-review.md) · [Authorization readiness](stage-e-source-authorization-readiness.md)
- Before capture, allocate a half-open 30-minute UTC slot per title and a maximum 10-minute combined span including uncertainty. Record dated clock checks with at most five seconds of per-host uncertainty. Bind original source and provider observation times and app response times separately. Compare the app's typed projections by surface, and label JustWatch-derived app rows `SAME_SOURCE_ECHO` relative to the JustWatch index. Seal the independent first-party decision before revealing index outcomes.
- Preserve unknown on missing, stale, out-of-window or inconclusive evidence. Require explicit scoped negative evidence for a binary absence. Score equivalent rental/purchase variants separately using the existing adjudicator, including conditions and EUR price. Keep any observed product-specific account coverage and playback in separate, separately authorized reports. [Adjudication replay](stage-e-adjudication-replay.md)

## Denominators

| Metric set | Eligible denominator | Result |
| --- | ---: | --- |
| Fresh independently adjudicated binary pairs, JustWatch or current app | 0 | Accuracy, agreement and conflict rates undefined. TP, FP, FN and TN unclassified. |
| Precision, recall, and false-positive or false-negative rate | 0 | Undefined |
| Independently positive completed, eligible app reads | 0 | Display retrieval undefined |
| Matching comparable rent or purchase prices | 0 | Price agreement undefined |

The offline audit verified 15 bindings against eight historic documents. Seven historical comparisons fell outside the window, six had no paired index observation, and two controls had no assigned historical class outcome. The 2030 synthetic replay exercised all 15 scopes and excluded all 15 substitutions of original observation time. These checks support the workflow only. [Historical verification](../stage2b/issue97-independent-verification-report.md)
