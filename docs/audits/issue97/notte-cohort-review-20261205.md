# #97 Notte cohort execution review request

**Decision requested** — Review the exact search policy and the controls below. The proposal authorizes zero sends. An execution grant requires the completed input packet and a separate ChatGPT Web decision.

The [machine-readable proposal](notte-cohort-proposal-20261205.json) has canonical SHA-256 `e6db5f5999eeeaa77e57a6e5b65d1612b133ce36a034d66658deb1ee29f14e72`. It pins the corrected 15-title CSV, typed identity manifest, Stage E matrix and every search payload. Its base is `a30b66808b566548da3a3ab53d8cd30c9ff1e058`. Generate the proposal offline with `python manage.py issue97_notte_cohort` from `backend/`. Add `--inspect-target` for current migration, identity, lock, queue, ledger and receipt checks against the configured PostgreSQL database.

## Exact scope for review

| Checkpoint | Ordered NL title searches | Proposed source attempts |
| --- | --- | ---: |
| 1 | Inception (movie 27205), Dune (movie 438631) | 2 |
| 2 | Breaking Bad (series 1396), Dark (series 70523), Stranger Things (series 66732), The Platform (movie 619264), The Holdovers (movie 840430) | 5 |
| 3 | The Godfather (movie 238), Parasite (movie 496243), The Matrix (movie 603), The Farewell (movie 565310), Coherence (movie 220289), Paddington (movie 116149), The Office (series 2316), The Wire (series 1438) | 8 |

The first two batches follow the Stage E panels for coordinated comparisons. Coherence uses the typed manifest's 2014 identity. The Office uses series 2316 (2005) and the frozen alias. A contradictory source identity stays unknown. [Frozen cohort](../stage2b/nl_pilot_cohort_20261122_v2.csv) · [Identity manifest](../stage2b/identity_manifest_20261122.csv)

Use one `GetSearchTitles` page per title through the merged Notte transport to `POST https://apis.justwatch.com/graphql`, with NL, the frozen typed search term, a 20-result limit and `bestOnly=true`. No additional pages, automatic retries, fallback routes, redirects or incremental paid spend. One request in flight, burst one, at least five seconds between source sends and any stricter reviewed limits. Each subsequent batch requires reconciliation and its own authorization.

Five season operations are candidates for a later phase, one each for series 1396, 70523, 66732, 2316 and 1438. For each, require a prior successful typed title checkpoint, the exact reviewed native node ID and a new authorization for the pinned `GetTitleNode` season document. The proposed combined ceiling is 20 source reservations. Search authorization allocates zero season attempts. Empty, unmapped, conflicting and incomplete data remain unknown.

## Broker requests and accounting

The current receipt validator expects `https://api.notte.cc/scrape` and the existing Stage D manifest digest for the Notte route. A network-isolated replay with mocked HTTP responses confirmed that SDK 1.10.20 uses the Functions API with a metadata GET, run-creation POST and specific run-start POST for one completed handoff. The source target is still JustWatch. Confirm the effective broker origin, the exact control-plane calls that the route decision covers, the pinned cloud function code and its upstream behavior. The configured receipt field alone cannot establish that scope.

The initial source ceiling of 15 maps to up to 45 expected broker API requests with the retry regression fixed. Five later seasons would add up to 15 broker requests. Obtain separate verified balances and units for the source requests, broker API calls, function executions and credits. If the approval counts all broker calls toward a single cap of 20, this proposal cannot run as written. Confirm the pacing of the broker control-plane calls separately from the source sends. Include version-check and telemetry behavior in the isolated egress review. The SDK attempted a PyPI version check in the offline test environment, and telemetry is supported by its dependency. Require egress limited to the approved broker origin, telemetry disabled, an effective SDK origin check and a reviewed function outbound allowlist. Keep broker and provider credentials and originals in restricted custody.

The draft fixes the SDK's default retry after an offline HTTP 503 regression. The test reproduces four broker run-creation POSTs from one transport handoff on the reviewed base, then verifies one POST after the change. The draft also provides the frozen proposal, a SELECT-only preflight and a capture projector. The live operator entry point and cohort-scoped receipt binding remain review items.

## Inputs required before issuance

| Gate | Exact binding or evidence to attach | Current state |
| --- | --- | --- |
| Route permission | Independently reviewed authorization and receipt for Notte, the actual broker operations and destination, pinned function ID `09303f5b-32b0-4fc3-8ae9-332838cbc53b` and version `v20261201_085723`, exact cohort digest, NL search only, effective dates, reviewer, evidence reference and kill-switch holder | Missing |
| Runtime | Reviewed collector/app revision, verified owner-controlled credential injection, disposable PostgreSQL identity, applied migrations, all 15 exact titles, canonical JustWatch enabled, idle queues, exclusive process and grant ownership, no other workers consuming the grant | Offline target verified for schema and typed identities. Live target and exclusivity pending |
| Operating terms | Timestamped limits, governing quota window, request and credit counters before review, remaining allowances, agreed counter units and strictly zero incremental paid spend, verified pacing, burst and cooldown | Missing |
| Accounting | Rehearsed route-specific preflight on that target, durable pre-send reservation on the existing ledger, one immutable scope checkpoint per reservation, and retained broker run ID with an upstream and broker reconciliation | Tables verified offline. Live reconciliation interface pending |
| Batch execution | Exact ordered search request hashes, proposal hash, target, receipt and quota evidence digests, authorized revisions, UTC window and expiry, prior checkpoint hash, operator and custodian, independently issued batch grant | Missing |
| Custody | Out-of-Git restricted raw location, readers, retention and deletion authorization, timestamps and clock uncertainty, permitted sanitized fields and sealed digests | Missing |

## Proposed execution and stop behavior

Keep the existing signed Stage D command direct-only. Add a separate cohort-specific grant and exact-payload check at the normal reviewed Notte dispatch boundary. Limit admission to the approved policy and batch and validate receipt, expiry, quota and execution grant before reserving each send, including after any pacing delay. Use the existing title-drain and JustWatch source locks and independently attest exclusive use of the target and upstream grant. An ordinary refresh must be unable to spend the cohort grant. Reuse the merged Notte dispatcher and its durable budget ledger. Persist the exact attempted scope before the handoff so restart can distinguish a clean unsent slot from an ambiguous reservation.

Reconcile each reservation against the broker run, outcome and upstream counter before authorizing the next send. Charge denied, throttled and ambiguous attempts and stop on them. Also stop on receipt or evidence expiry, a missed limit or mismatched counter, a failed durable write or custody handoff, unexpected egress, access challenges, or a malformed response. Retain the stop and review the exact attempt before resuming under a new decision. Leave transport selection on Notte throughout. Invalid or missing identity on an otherwise valid scoped response yields unknown and gets its own reviewed checkpoint.

Capture original response time, UTC request bounds and uncertainty, transport and source provenance, typed title, native IDs, market, provider, package, class, prices, variants, language fields and supplied availability windows. The pinned query supplies `availableTo`; a start date remains unreported. The projector preserves valid expiry, unmapped variants and original observation time. Raw responses, private manifests, headers and evidence links remain with the designated custodian outside Git. Reviewed reports contain coverage separately by title, season, provider and class, with unmapped and incomplete outcomes visible. Import into the disposable app dataset only after reconciliation, retaining the original times and source-reported evidence state.

## First decision

Review batch 1 for two search slots only, with the three separately reviewed Stage E Batch A documents and common title windows if their access and custody gates are met. Release a first execution grant only after the missing inputs are attached, the cohort-specific boundary is implemented and tested, and the route and accounting discrepancies above are resolved. Batches 2 and 3, season collection, Activation B, deployments and issue closure require their respective decisions.
