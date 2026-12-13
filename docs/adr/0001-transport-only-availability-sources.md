# ADR 0001 — Transport-only availability sources (Phase B)

**Status:** Accepted (corrected)
**Author:** architectural dossier
**Scope:** #247 implements Notte as a replaceable transport now. #248 future Notte-backed extraction collectors explicitly deferred.
**Related tickets:** #243, #244, #245, #246

---

## 1. Context / problem statement

The availability domain currently supports two transport families:

1. **First-party collectors** — provider-specific, geographically narrow collectors (e.g. BBC iPlayer → GB, CBC Gem → CA, Tubi → US, Prime Video → US). Implemented as `AvailabilitySource` subclasses in `backend/availability/sources/`.

2. **Aggregators** — broad coverage sources reporting availability across any market and any provider in one request. The only aggregator implemented is **JustWatch** (`backend/availability/sources/justwatch.py`), backed by its unofficial GraphQL endpoint `https://apis.justwatch.com/graphql` (`backend/availability/sources/justwatch_client.py`).

There is **an existing working Notte passthrough transport** in `#246` (`backend/availability/sources/justwatch_transport.py`), implemented as the default JustWatch POST transport with `EGRESS_MODE = os.environ.get("AVAILABILITY_EGRESS", "direct")`. It is not a separate availability source; it is a replaceable transport beneath the JustWatch collector. #247 implements Notte as that replaceable transport now; #248 (future Notte-backed extraction collectors) is explicitly deferred. JustWatch remains the availability source; Notte is transport provenance.

## 2. Current master vs feature-branch implementations

- **Master 16ee85a** — baseline availability pipeline; direct HTTP JustWatch transport.
- **#246 4b12d8e** — adds the Notte passthrough transport (`justwatch_transport.py`), the pinned GraphQL passthrough function, durable `JustWatchRequestBudget`, Stage D runner/manifest/HMAC/execution-token validation, and `probe_justwatch_passthrough`.
- **#245 b9e08c8** — adds `grant_notte_stage_d_permission` management command.
- **#243 cc86b48** — contract/permission groundwork.

## 3. Existing Notte passthrough transport

`backend/availability/sources/justwatch_transport.py`:
- Pinned function: `NOTTE_GQL_PASSTHROUGH_FUNCTION_ID = "0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963"`, version `v20261213_135620` (organization re-creation; supersedes legacy `09303f5b-32b0-4fc3-8ae9-332838cbc53b` / `v20261201_085723` — see `docs/audits/issue97/notte-org-recreation-20261213.md`).
- `EGRESS_MODE` switches between `direct` (HTTP) and Notte passthrough.
- `_invoke_notte_gql_passthrough(search_titles_query, variables, ...)` returns `{status, body}` with body = raw GraphQL JSON untouched.
- Fails closed if deployed function differs.

## 4. Narrow transport interface beneath the JustWatch collector

`JustWatchClient` (`justwatch_client.py`) owns transport only: GraphQL request construction, HTTP round trip (`_requests_post`), retry classification, bounded backoff. It never interprets offers/providers/countries. The transport is swappable via `justwatch_transport` injection.

## 5. Explicit route selection per source

Route selection is per-source via `EGRESS_MODE` env and `source_policy.py` (`allowed_sources_for_title`, `decide_sources_for_title`). Each source retains its own request construction and interpretation.

## 6. Existing direct HTTP behavior

Direct path uses `_requests_post` against `https://apis.justwatch.com/graphql` with retry classification and bounded backoff. Preserved when `EGRESS_MODE=direct`.

## 7. Response contract and error semantics

Transport returns `{status, body}` (body = raw GraphQL JSON). Errors classified: `JustWatchError`, `JustWatchTransportError`, `JustWatchGraphQLError`, `JustWatchResponseError`. Notte path returns same contract.

## 8. Source/transport provenance distinction

- Source = JustWatch (where info came from).
- Transport = direct HTTP or Notte passthrough (how the request was executed).
- Provider = e.g. Prime Video (where user can watch), resolved via `justwatch_providers.py` `ExternalProviderMapping` seam.

## 9. Reviewed authorization vs observed probe evidence

`probe_justwatch_passthrough` management command (`backend/tracker/management/commands/probe_justwatch_passthrough.py`) provides observed probe evidence. Reviewed authorization comes from `source_permissions.py` and Stage D HMAC/execution-token validation.

## 10. Durable pre-send reservation and request accounting

`JustWatchRequestBudget` model (with migrations) provides durable pre-send reservation and request accounting. `rate_limit.py` provides per-source daily/monthly guards (`ApiCallCounter`, `ApiCallLedger`).

## 11. Existing Stage D isolation and execution controls

The Stage D signed title policy pins direct transport. The runner checks the signed scope again at handoff and consumes the existing durable reservation once. It commits the handoff before sending and uses the same debit for response settlement.

## 12. Development-only diagnostics

`probe_justwatch_passthrough` captures the budgeted Notte transport in development and requires an independently reviewed NL receipt. Direct open-mode diagnostics retain their own fixed 12-hour window and cap. The provisioning command proposed on #245 is outside the canonical runtime.

## 13. Extension points for future #248 collectors

Future Notte-backed extraction collectors (#248) will implement `AvailabilitySource` separately and register in `source_registry`. Transport stays beneath; collectors retain source-specific request construction/interpretation.

## 14. Required implementation changes and test acceptance criteria

- Transport swappable without changing collector interpretation.
- Tests: `backend/availability/tests/test_justwatch_transport.py` (if exists), budget accounting, Stage D permission.
- No Notte registered as `AvailabilitySource`; no Notte collector created.
- #244 not a required runtime dependency.

## 15. Decision

#247 implements Notte as replaceable transport now. #248 deferred. JustWatch remains availability source. Notte is transport provenance. Central authorization and durable accounting protect every outbound execution path. Existing stricter Stage D controls remain intact.
