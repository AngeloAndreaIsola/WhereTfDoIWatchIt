# Item 97 — Phase B · Track B1: Overall Architecture (Zero-Cost Self-Hosted Extraction Function Factory)

**Status:** design-only · `DESIGN_ONLY_B1_READY_FOR_B7_REVIEW`
**Base:** `origin/master` = `b3dd3417e56608d54cf6a25527fea555e4b8e4c0`
**Scope:** Tier S. Produces the architecture that C (source/adapters breadth) and D (offline AI discovery/repair) implement against; B7 (independent review) gates C/D.
**Authority:** builds on A8 `docs/audits/issue97/phaseA-reuse-vs-build-20261213.md` (verdict `READY_FOR_CHATGPT_REVIEW`, outcome `PARTIALLY_PORTABLE`) and the ratified constraint packet `PHASE_B_APPROVED_WITH_REQUIRED_CHANGES`.

> **Nothing here is built, migrated, run, or pushed.** No dependency changes, no live/probe requests, no spend, no probe against JustWatch. Every file/line citation is read against `b3dd341`. Where a signature or constant is uncertain it is marked **OPEN** for B7 rather than asserted.

**Hard constraints carried in (do not re-litigate in B1):**
- Reuse WTDW infrastructure; **no** Celery/Redis/Valkey/Temporal/Prefect/new platform.
- Factory is **source-independent by architecture** for all 14 registered sources; **initial implementation and validation are JustWatch-only**.
- **Prefer `DirectHTTPTransport`** — do not create an equivalent transport subclass (F-B10 justification below).
- **Admission boundary preserved** — self-hosted egress passes through the *same* reserve/permission/budget gates, never `_send`/`post` bypass.
- **Keep dormant, do not delete** Notte cohort/Stage-D/custody machinery, migrations `0019`/`0022`, SDK paths. Remove the overnight `notte-sdk` from the default runtime dependency/image; keep an isolated, disabled adapter only.
- v2 contract = canonical candidate + generic provenance; `TransportResponse` ≠ normalized envelope; the refresh service is the **sole** persistence/write path.
- **Quotas/pacing are independent of zero monetary cost** (rate limits, timeouts, backoff stay mandatory).
- **No automatic TLS-impersonation/CAPTCHA/proxy/browser escalation on denial** — denial ⇒ stop + review; HTTP before browser; `curl_cffi`/browser only via a reviewed policy.
- Zero-cost enforcement includes credential isolation, egress allowlist, and negative tests (paid/unknown denied).
- Generated functions are **untrusted code**: isolation (sandbox/limits/scoped secrets/immutable versions/human promotion) is mandatory.
- B7 independent review gates C and D (no bypass).

---

## 1. One-paragraph architecture

The factory is a **specialized workflow inside the existing software factory**, not a new platform. It splits into a **control plane** (offline: AI-for-discovery/repair authors *extraction documents* under review) and an **execution plane** (deterministic, model-free, self-hosted: reviewed documents run through the existing transport → v2-contract → refresh-service pipeline). Concretely, the execution plane adds exactly **one thin runtime surface** — a pure `Extractor` (deterministic request-build + response-parse) registered in an extractor registry that mirrors the existing source registry — and reuses, unchanged, the existing egress seam (`DirectHTTPTransport`), the durable pre-send admission gate (`post()` → `_reserve()` → `reviewed_permission()` → `JustWatchRequestBudget`), the v2 envelope builder (`build_envelope`/`build_offer_record`/`dedupe_offers`/`resolve_markets`), and `AvailabilityRefreshService` as the only writer. Nothing about the hot path is new; the new capability is *which deterministic extractor* runs and *how it was authored, reviewed, and promoted*.

---

## 2. Component diagram

```mermaid
flowchart TB
  subgraph CONTROL["CONTROL PLANE — offline, model-dependent, never on hot path"]
    direction TB
    AI["AI discovery / repair<br/>(any model, offline)"]
    DOC["Extraction document<br/>(build+parse spec, immutable version)"]
    REV["Human review + promotion gate<br/>mirrors reviewed_permission"]
    AI --> DOC --> REV
  end

  subgraph EXEC["EXECUTION PLANE — deterministic, model-free, self-hosted"]
    direction TB
    REG["ExtractorRegistry<br/>slug -> Extractor factory<br/>(mirrors sources/registry.py)"]
    EXTRACTOR["Extractor (pure)<br/>build_request() / parse_response()"]
    SEL{"get_transport()<br/>AVAILABILITY_EGRESS"}
    POST["post() — reviewed request scope<br/>+ _reserve() durable pre-send"]
    PERM["reviewed_permission()<br/>receipt + budget + pacing"]
    BUDGET[("JustWatchRequestBudget<br/>durable ledger")]
    DIRECT["DirectHTTPTransport._send()<br/>(REUSED egress primitive)"]
    DEST["Target endpoint<br/>(reviewed allowlist)"]
    CONTRACT["v2 contract<br/>build_envelope / build_offer_record<br/>dedupe_offers / resolve_markets"]
    REFRESH["AvailabilityRefreshService<br/>SOLE writer"]
    DB[("Postgres<br/>Offer / SyncRun / Availability")]
    WORKERS["refresh_worker --lane title|catalogue<br/>(existing DB-as-queue lanes)"]
    REG --> EXTRACTOR --> SEL
    WORKERS --> REG
    SEL --> POST --> PERM --> BUDGET
    POST --> DIRECT --> DEST
    POST --> EXTRACTOR
    EXTRACTOR --> CONTRACT --> REFRESH --> DB
  end

  REV -. "promoted (untouched at runtime)" .-> REG
  DEST -. "fail-closed: unknown/metered denied in _reserve" .-> PERM

  subgraph DORMANT["DORMANT (kept in-tree, OUT of default import graph)"]
    direction TB
    NF["NotteFunctionTransport"]
    COH["issue97_notte_{admission,cohort,custody,observation,runner}.py"]
    MIG["migrations 0019 (Stage D) · 0022 (cohort)"]
    SDK["notte-sdk / notte-core (SSPL)"]
  end
  SEL -. "AVAILABILITY_EGRESS=notte only if SDK present" .-> NF
```

**Reading the diagram.** The only boxes that are *new* in the execution plane are `ExtractorRegistry` and `Extractor`; both are thin and both are justified in §7. `DirectHTTPTransport`, `post()`/`_reserve()`/`reviewed_permission()`/`JustWatchRequestBudget`, the v2 contract, `AvailabilityRefreshService`, and the two worker lanes already exist on `b3dd341` and are reused verbatim. The control plane and the dormant Notte block are explicitly **not** on the deterministic hot path.

---

## 3. Control-plane vs execution-plane split (on the existing substrate)

| Dimension | Control plane | Execution plane |
|---|---|---|
| Purpose | Author/repair *extraction documents* | Run reviewed documents deterministically |
| Determinism | Non-deterministic (model) | Deterministic (no model in loop) |
| Network | Offline (no target egress) | Egress only through `post()`/`DirectHTTPTransport` |
| Cost | Local compute only | Zero monetary cost (subscription/local/free or deny) |
| Trust | **Untrusted output** → must be reviewed | Trusted after promotion; still sandboxed |
| Cadence | Batch, human-gated | Per refresh tick (existing lanes) |
| Substrate | Operator workstation / CI, any model | `worker` / `catalogue-worker` containers |

**Decision (D1): keep the two planes physically separate; the control plane never imports the execution plane's runtime.** The execution plane's behavior is fully determined by the *artifact* (extraction document) it loads, not by the process that wrote it. This is what lets C/D evolve extractors without ever putting a model, a proxy, or a paid runtime on the hot path.

**Rejected alternatives (why):**
- *Skip the split, let the AI author+run inline.* Rejected: puts non-determinism and model/credential surface on the refresh hot path; violates "deterministic execution plane" and zero-cost (model calls = spend).
- *New orchestration service/worker pool for authoring.* Rejected: violates "no new platform"; the existing offline CI/workstation is sufficient substrate.
- *Treat generated documents as trusted once generated.* Rejected: violates "generated functions are untrusted code"; requires the sandbox+promotion gate (§10).

---

## 4. Trust boundaries

```mermaid
flowchart LR
  subgraph TB1["TB-1 untrusted: AI-generated document"]
    G["generated extractor"]
  end
  subgraph TB2["TB-2 reviewed artifact store"]
    A["promoted, immutable version"]
  end
  subgraph TB3["TB-3 execution sandbox"]
    S["Extractor run<br/>read-only rootfs, tmpfs, rlimits,<br/>scoped secrets, no DB handle"]
  end
  subgraph TB4["TB-4 egress chokepoint"]
    P["post() -> _reserve()<br/>endpoint allowlist + permission + budget"]
  end
  subgraph TB5["TB-5 canonical write path"]
    R["AvailabilityRefreshService"]
  end
  subgraph TB6["TB-6 database"]
    D[("Offer / Availability")]
  end
  G -- "human promotion (B7-gated)" --> A
  A --> S
  S -- "TransportRequest only" --> P
  P -- "TransportResponse only" --> S
  S -- "v2 envelope (data, no code)" --> R
  R --> D
  A -. "cannot import DB/settings/secrets" .-> S
  S -. "cannot write Offer directly" .-> D
```

**Boundary rules (normative for C/D):**
1. **TB-1→TB-2:** a generated document crosses into trust **only** via human review that mirrors `reviewed_permission` (`source_permissions.py:271`); the promoted artifact is immutable (content-hashed), so re-running is reproducible.
2. **TB-2→TB-3:** the execution sandbox loads the artifact as *data + a pure parser*, never as trusted code with ambient authority. No DB connection, no Django settings, no `NOTTE_API_KEY`, no operator env.
3. **TB-3→TB-4:** the sandbox may emit only a `TransportRequest`; all egress goes through `post()`→`_reserve()` (`justwatch_transport.py:600,217`). This is the **admission boundary** — an extractor that calls `_send`/`requests` directly is a defect, not a supported path.
4. **TB-4:** deny-by-default — endpoint must equal `ENDPOINTS["justwatch"]` (`source_permissions.py:27`), requested operation/markets must match the approved document, permission must cover every market for the selected route, two-lock exclusivity (Stage-D `AvailabilityStageDRun`, cohort `AvailabilityNotteCohortRun`) is unchanged, and the durable budget charge is committed **before** egress (`_reserve`, `justwatch_transport.py:217-264`).
5. **TB-5:** the v2 envelope is the only thing crossing back; `AvailabilityRefreshService` (`services/refresh.py:242`) is the **sole** writer. Extraction never persists `Offer`.
6. **TB-6:** downstream ranking/read models are unchanged.

**Trust invariants B7 must be able to assert from this document alone:** (a) no path from a generated document to a direct `Offer` write; (b) no path from a generated document to bypass `_reserve`; (c) no model/credential on the hot path; (d) the default import graph contains no SSPL module (§9).

---

## 5. Data flow

### 5.1 JustWatch-only vertical slice (initial validation)

```mermaid
sequenceDiagram
  autonumber
  participant W as refresh_worker (title lane)
  participant R as ExtractorRegistry
  participant X as Extractor (JustWatch, pure)
  participant P as post()/_reserve()
  participant B as JustWatchRequestBudget
  participant H as DirectHTTPTransport
  participant J as apis.justwatch.com/graphql
  participant C as v2 contract
  participant S as AvailabilityRefreshService
  W->>R: slug = "justwatch"
  R-->>W: extractor factory
  W->>X: build_request(content, country)
  X-->>W: TransportRequest (operation, markets, json)
  W->>P: post(url, operation, countries, json)
  P->>B: reserve() (durable, pre-send) + permission + pacing
  B-->>P: ok (or SourceQuotaExceeded / SourceFetchStopped)
  P->>H: _send(request)  [REUSED]
  H->>J: POST graphql
  J-->>H: 200 JSON (or transport fault)
  H-->>P: TransportResponse
  P-->>W: TransportResponse (provenance preserved)
  W->>X: parse_response(TransportResponse)
  X-->>W: offers + market_statuses (+ honest errors)
  W->>C: build_envelope/build_offer_record/dedupe_offers
  C-->>W: v2 envelope (schema_version=2)
  W->>S: persist(envelope)  [SOLE writer]
  S-->>W: SyncRun + Offer rows
```

> **U1 is outside this sequence.** This slice proves local execution + contract + deny-paid + isolation **offline** (recorded fixture / loopback). Whether a bare no-proxy `POST` to `apis.justwatch.com/graphql` is accepted live (U1) is a **separate owner-authorized probe** — B1 does **not** presume it and issues **no** request.

### 5.2 Generic 14-source path (architecture, not initial build)

Same spine, different registry entry: `refresh_worker` resolves a slug via `ExtractorRegistry` (analogous to `source_registry` in `sources/registry.py`, 14 sources in `sources/__init__.py`); each source's `Extractor` provides `build_request`/`parse_response`; egress still funnels through `post()`/`_reserve()` (or an architecturally identical per-source admission gate where the endpoint differs, e.g. `ENDPOINTS["watchmode"]`). The v2 envelope and refresh-service write path are source-agnostic. **Initial build chooses JustWatch only** (A1-U5 decided: JustWatch-only for validation; architecture stays source-independent).

**Rejected alternative:** *a second transport hierarchy per source.* Rejected: duplicates the egress primitive; violates "prefer `DirectHTTPTransport`, no equivalent subclass". The per-source variation belongs in the pure `Extractor`, not in transport.

---

## 6. Dormant-Notte isolation (keep, do not delete)

The Notte cohort/Stage-D/custody machinery is currently merged on `b3dd341` (`NotteFunctionTransport` `justwatch_transport.py:502`; `issue97_notte_{admission,cohort,custody,observation,runner}.py`; cohort models + `migrations/0022_issue97_notte_cohort.py`; Stage-D `0019_stage_d_run_ledger`; `experiment_runner.py`). Per ratified constraint it is **kept in-tree, disabled, and out of the default import graph** — never deleted in B1/C/D.

| Aspect | Decision |
|---|---|
| Code presence | **Kept.** No deletion, no reverse migrations in B1/C/D. |
| Default import graph | **Excluded.** `notte-sdk`/`notte-core` removed from default runtime deps/image; reachable only via an optional extra + optional import. |
| Runtime selection | `get_transport()` keeps the `notte` branch (`justwatch_transport.py:589`) but `NotteFunctionTransport` import/shape is lazily gated so a default image without the SDK never imports it. `AVAILABILITY_EGRESS=direct`/`selfhosted` is the shipped default. |
| DB/migrations | `0019`/`0022` stay applied/unapplied as-is; their models remain importable only through the dormant module set. Legacy guards in `_reserve` (`AvailabilityStageDRun.objects.exists()`, `NotteCohortRun.objects.exists()`) stay intact — they are additional write-locks, not new behavior. |
| Re-enable path | Explicit operator action: install the optional extra + set `AVAILABILITY_EGRESS=notte` + reviewed permission. **Off by default and off in the zero-cost factory.** |
| Licence (LIC) | Addressed by removal from the shipped runtime (ADR v); physical deletion deferred to F/G with owner ratification. |

**Rejected alternatives:**
- *Delete now.* Rejected: reverse-migrations on a single-user prod DB are medium risk; loses the custody/observation provenance patterns that remain independently reusable; violates "keep dormant".
- *Leave fully importable.* Rejected: keeps SSPL code on the default import graph, failing the isolation acceptance in §11 and the licence gate.

---

## 7. F-B10 — justification of **every** new abstraction vs existing seam

Rule: every new type must either (a) be unavoidable, or (b) be replaced by an existing seam. Only two new execution-plane types are proposed; both are minimal and mirror an existing pattern.

| New abstraction (proposed) | What it is | Existing seam it could reuse | Verdict | Justification | Rejected alternative |
|---|---|---|---|---|---|
| **`Extractor` (Protocol, pure)** | `build_request(content,country,cursor)->TransportRequest` + `parse_response(TransportResponse,ctx)->(offers, market_statuses, errors)` | `AvailabilitySource.fetch` (`base.py:290`) is *not* the same: it is coupled to `ContentRequest`/`SourceFetchResult` and to concrete source objects; it does not separate deterministic build/parse from egress | **KEEP (thin)** | The factory's value is a **source-independent, pure, reviewable** build/parse unit decoupled from egress and from DB. This is the single seam C/D author against. It is *smaller* than `AvailabilitySource`, not a parallel hierarchy. | *Reuse `AvailabilitySource.fetch` directly.* Rejected: forces each extractor to own egress/DB concerns, defeating the admission boundary and sandbox. |
| **`ExtractorRegistry` (slug→factory)** | name→callable map, populated statically | `sources/registry.py` (`source_registry`, `DEFAULT_SOURCE_SLUG`) already is exactly this pattern | **KEEP (clone of existing pattern)** | New *instance* of an existing pattern, not a new concept; keeps source selection data-driven so the 14-source architecture holds without touching worker code. | *Reuse `source_registry` itself.* Rejected: source registry maps to full `AvailabilitySource`s (with egress), not pure extractors; conflating them breaks the plane split. A *sibling* registry keeps them separate. |

Everything else is **reuse**, explicitly enumerated so B7 can check for hidden proliferation:

| Need | Reuse (do **not** build) | Cite |
|---|---|---|
| Egress primitive | `DirectHTTPTransport` (`_send`) | `justwatch_transport.py:381/384` |
| Durable pre-send admission | `post()` → `_reserve()` | `justwatch_transport.py:600`, `:217` |
| Permission / receipt / allowlist | `reviewed_permission`, `ENDPOINTS`, `INTERMEDIARIES` | `source_permissions.py:271,27,35` |
| Budget + pacing ledger | `JustWatchRequestBudget`, `check/charge/record_request_budget` | `justwatch_transport.py:174-215`, `models.py:143` |
| Response object | `TransportResponse` | `justwatch_transport.py:265` |
| Failure taxonomy | `SourceFetchError/Stopped/QuotaExceeded` | `base.py:68-76` |
| v2 output contract | `build_envelope`/`build_offer_record`/`dedupe_offers`/`resolve_markets` | `notte_global_contract.py:360,205,350,68` |
| Sole writer / SyncRun lifecycle | `AvailabilityRefreshService` | `services/refresh.py:242` |
| Queue + concurrency | `refresh_worker --lane title|catalogue` (DB-as-queue, advisory locks) | `refresh_worker.py` |
| Write barrier | `writer_barrier`/`acquire_maintenance_barrier` | `write_barrier.py` |
| Transport selection | `get_transport`/`configured_transport_name` (`AVAILABILITY_EGRESS`) | `justwatch_transport.py:589,585` |

**Explicit non-abstractions (B7 to confirm none sneaks in during C/D):** no new "executor service", no new "scheduler", no new "queue", no new "cache", no new HTTP client library, no new "sandbox daemon" (use OS/container primitives), no new schema fields beyond the de-Notte meta on the existing v2 body.

---

## 8. Interfaces & schemas (design-level; C/D implement)

### 8.1 `Extractor` (pure, sandbox-safe)

```python
# conceptual protocol — NOT code to add in B1
class Extractor(Protocol):
    slug: str                      # e.g. "justwatch"
    version: str                   # immutable; content-hashed promotion id
    def build_request(self, *, content, country, cursor=None) -> TransportRequest: ...
    def parse_response(self, response: TransportResponse, *, ctx) -> ExtractResult: ...

# TransportRequest: {source_identity, destination, operation, json_payload, countries, headers, timeout}
#   == the existing request dict built by post() (justwatch_transport.py:600)
# ExtractResult: {offers: Iterable[Mapping], market_statuses: Mapping[str,str], errors: list}
#   -> fed verbatim into build_envelope()
```

**Key property:** `Extractor` has **no** DB handle, **no** settings, **no** secret, **no** socket. It receives a `TransportResponse` (already produced by the admission-gated egress) and returns data. This is what makes it sandboxable and what keeps admission unbypassable.

### 8.2 Selector wiring

```
AVAILABILITY_EGRESS = "direct" | "selfhosted" | "notte"
  direct      -> get_transport() -> DirectHTTPTransport()        (existing)
  selfhosted  -> get_transport() -> DirectHTTPTransport()        (SAME class; factory route)
                 + ExtractorRegistry[slug] drives build/parse
  notte       -> NotteFunctionTransport()                        (DORMANT, licence-gated)
```

**Decision (D2): `selfhosted` maps to the *same* `DirectHTTPTransport` class; the factory's difference lives entirely in the pure `Extractor`, selected by the registry — not in a new transport subclass.** This is the direct consequence of "prefer `DirectHTTPTransport`, no equivalent subclass".

**Rejected alternative:** *add `SelfHostedTransport(DirectHTTPTransport)`.* Rejected: it would duplicate the egress primitive and re-open the admission-bypass risk; the honest difference between direct and self-hosted is *which pure parser runs*, which the registry already expresses.

### 8.3 v2 envelope (reused, de-Notte'd)

Reuse `build_envelope` output as-is (`SCHEMA_VERSION=2`, `market_statuses`, per-market coverage honesty, `dedupe_offers`). **De-Notte the `meta`:** strip the producer `function id/version` and `intermediary` from `meta` (ADR §9.2); keep every body field and the honest `flags`/`errors`. The envelope remains the factory's canonical output contract (A8 §9.5).

> **⚠ B7 reconciliation flag — function identity mismatch.**
> `notte_global_contract.py:26-27` pins `FUNCTION_ID="fe1b97b6-4d60-4371-ab9c-5a52f4f2d973"`, `FUNCTION_VERSION="v20261124_150434"`, but `source_permissions.py:48-49` pins `NOTTE_FUNCTION_ID="0c57b182-2f85-4bc5-b9a7-e4a2f7ee0963"`, `NOTTE_FUNCTION_VERSION="v20261213_135620"`. These disagree. The v2 contract module's producer `meta` therefore references a *different* function than the currently-permitted transport. **B1 does not resolve this (would require source inspection / a live artifact); B7 must reconcile which pin is canonical before the de-Notte rewrite**, or the stripped `meta` may silently mis-attribute provenance. (Low blast radius once `meta` is stripped, but it must be an explicit B7 decision, not an assumption.)

### 8.4 Self-hosted permission receipt (de-Notte `reviewed_permission`)

`reviewed_permission` today requires `intermediary=="notte"` for the reviewed route (`source_permissions.py:271`, `INTERMEDIARIES :35`). **D3: add a self-hosted route receipt and drop the mandatory `intermediary=="notte"` requirement**, so a `direct`/`selfhosted` route can be reviewed and authorised with the same receipt discipline (evidence reference, markets, operations, pacing, window). The receipt shape stays identical; only the `route`/`intermediary` field relaxes from "must be notte" to "must be a reviewed route".

---

## 9. Zero-cost & quota enforcement (independent of $0)

**D4 (zero-cost, fail-closed):** the executor may spend only on (a) local compute, (b) a subscription the owner already holds, (c) a **verified-free** endpoint. Any **unknown or metered** cost is denied **before egress** inside `_reserve()` (`justwatch_transport.py:217`), raising `SourceQuotaExceeded`/`SourceFetchStopped`. This reuses `maximum_incremental_paid_spend == 0` discipline already enforced in `issue97_notte_admission.py:74-75` (kept dormant) and the durable `JustWatchRequestBudget` charge-before-send.

**D5 (quotas/pacing independent of $0):** zero monetary cost does **not** mean unlimited request rate. `minimum_interval_seconds`, `max_requests`, timeouts, and bounded backoff remain mandatory and are enforced in `check_request_budget`/`_reserve` exactly as today (`justwatch_transport.py:174-264`). Rationale: ToS/politeness and anti-abuse survival, not money.

**D6 (no auto-escalation on denial):** a denial (403/challenge/quota) **stops and surfaces for review**. There is **no** automatic escalation to TLS-impersonation, CAPTCHA solving, proxy rotation, or browser. `curl_cffi`/browser paths exist only behind an explicit, reviewed policy and are chosen *before* egress, never auto-triggered by a denial. HTTP is attempted first; browser only when a reviewed policy says so.

**D7 (egress allowlist + credential isolation):** the sandbox has no credentials; the only credential-bearing code is the existing transport (`_notte_api_key` for the dormant route, `RAPIDAPI_KEY`/etc. for other sources) which the sandbox never sees. Endpoint must equal the reviewed `ENDPOINTS[...]` allowlist.

**Negative tests required (per decision, in §11):** paid/unknown descriptor ⇒ denied with **0** outbound calls and **0** spend; reservation not settled.

---

## 10. Untrusted generated-code handling

**D8:** generated extractors are **untrusted code**, even after review, and are treated as data-plus-pure-parser:

1. **Isolation:** run in a process with read-only rootfs, `tmpfs` scratch, CPU/mem/wall-clock rlimits, no DB handle, no settings, no secrets; only `TransportRequest` out and `v2 envelope` back.
2. **Immutable versions:** each promoted document is content-hashed and pinned; runs are reproducible from the pin.
3. **Human promotion:** mirrors `reviewed_permission` — a generated document cannot self-promote.
4. **B7 gate:** independent review signs off before any C/D execution of new extractors.
5. **No ambient authority:** the parser cannot import the app, open sockets, or touch the filesystem beyond `tmpfs`.

**Rejected alternative:** *run generated code in the worker process with full Django/DB context.* Rejected: an untrusted parser could then read secrets, write `Offer` directly (bypassing the sole-writer rule), or bypass `_reserve` — breaks TB-3/TB-4/TB-5.

---

## 11. Test & acceptance criteria (per decision)

All tests are **offline** (fixtures/mocks), **zero spend**, **no live probe**, and run on the isolated ephemeral-PostgreSQL path (`./scripts/test-backend-isolated.sh`). They define the bar C/D must meet; B1 writes none of them.

| # | Decision | Acceptance test | Pass condition |
|---|---|---|---|
| T1 | D1 planes | import-graph test | default runtime import graph imports **no** model/control-plane module on the hot path |
| T2 | D2 reuse transport | `test_transport_abstraction` + new | `AVAILABILITY_EGRESS=selfhosted` yields `DirectHTTPTransport` (same class, `__class__ is DirectHTTPTransport`); no new transport subclass exists |
| T3 | admission boundary | mock `requests`; attempt direct `_send` from an extractor | extractor with no `post()` path cannot egress; only `post()` reaches `DirectHTTPTransport._send` |
| T4 | §8.3 v2 parity | fixture → `build_envelope` vs golden | field-for-field parity, `schema_version=2`, `meta.intermediary`/producer absent, body unchanged |
| T5 | §8.4 receipt | self-hosted receipt issued without intermediary | `reviewed_permission(..., route="selfhosted")` valid; `intermediary=="notte"` no longer required |
| T6 | D4 deny-paid | metered/unknown descriptor | `SourceQuotaExceeded`, **0** HTTP calls, **0** spend, reservation not settled |
| T7 | D5 pacing independent of $0 | two back-to-back reservations under $0 | second blocks on `minimum_interval_seconds`; budget ledger charged-before-send |
| T8 | D6 no escalation | simulate 403/challenge | stops + surfaces; **no** curl_cffi/browser/proxy attempt recorded |
| T9 | D7 allowlist/creds | request to non-allowlisted endpoint | `SourceFetchStopped`; sandbox has no credential symbols |
| T10 | D8 sandbox | run extractor that tries DB write / socket / fs write | all denied by sandbox; only `TransportResponse`→data path works |
| T11 | §9 dormant isolation | import-hook test over default runtime | `notte_sdk`/`notte_core` **not** imported; `AVAILABILITY_EGRESS=direct` works with SDK absent |
| T12 | sole writer | extractor returns envelope | only `AvailabilityRefreshService` writes `Offer`; write-barrier held |
| T13 | determinism | same fixture twice | identical envelopes |

**Vertical-slice gate (A8 §6, unchanged):** local synthetic exec with `NOTTE_API_KEY` absent and `AVAILABILITY_EGRESS=selfhosted`; parity fixture; deny-paid; determinism; isolation; no-manual-write; reviewer sign-off. Passing the slice proves **local execution + contract + deny-paid + isolation offline**; it does **not** prove U1.

---

## 12. Open questions for B7 (block C/D start until answered)

1. **Function-identity reconciliation (§8.3 flag):** `fe1b97b6/v20261124_150434` vs `0c57b182/v20261213_135620` — which is canonical? Does stripping `meta` make this moot, or must provenance record the true authoring function?
2. **De-Notte scope of `meta`:** confirm stripping producer id/version + `intermediary` from `meta` is acceptable (vs retaining a neutral `producer_route="selfhosted"`), given A1-U7 recommends canonical-with-stripped-meta.
3. **Self-hosted receipt semantics (§8.4):** exact reviewed-route receipt fields after dropping `intermediary=="notte"` — reuse the notte receipt shape with `route="selfhosted"`, or a distinct minimal receipt?
4. **A1-U4 operation parity:** self-hosted must cover which of `search,seasons,catalogue,providers,details,episodes`? (Notte covers `search,seasons` only today.) Scope for C.
5. **A1-U5 confirmation:** ratify JustWatch-only for initial validation with source-independent architecture (this doc's assumption).
6. **Sandbox mechanism for execution plane:** which OS/container primitive (subprocess rlimits + read-only bind, vs a dedicated tiny container) is the sanctioned minimum — without adding a "sandbox daemon"?
7. **Dormant isolation proof:** accept the import-hook test (T11) as sufficient evidence that SSPL code is off the shipped path, or require an image-layer check too?
8. **U1 boundary:** confirm B1 issues **no** probe and that U1 remains the single owner-authorized live gate between "local exec proven" and "live direct accepted".
9. **Worker integration seam:** confirm `refresh_worker` resolves `selfhosted` extractors via the sibling `ExtractorRegistry` (T2) rather than threading a new lane.
10. **Write-barrier interaction:** confirm the refresh service's maintenance barrier (`write_barrier.py`) is the correct mutual-exclusion point when a self-hosted extractor batch runs alongside the scheduled sweep.

---

## 13. What B1 explicitly does **not** do (design-only attestation)

- No code, no new modules, no interfaces implemented — §8 is a spec, not source.
- No dependency edits: `requirements.txt`, `Dockerfile`, `docker-compose*.yml` untouched.
- No migrations authored, applied, or reversed (`0019`/`0022` stay as-is).
- No live/probe request to `apis.justwatch.com` or any source; U1 is **not** attempted.
- No spend; no credentials exercised.
- No push, PR, or merge; the only change is this one docs file, one local commit on `audit/97-phaseB-B1-architecture`.

---

## 14. Reduced fork-record (for B7 traceability)

| Decision | Alternatives rejected | Why this wins |
|---|---|---|
| D1 planes split | inline author+run; new orchestration | determinism + zero cost + no new platform |
| D2 `selfhosted`→ same `DirectHTTPTransport` | `SelfHostedTransport` subclass | "no equivalent subclass"; admission can't be re-opened |
| D3 self-hosted receipt | keep `intermediary=="notte"` | enables reviewed direct route without Notte |
| D4 zero-cost fail-closed | best-effort cost check | deny unknown/metered before egress |
| D5 pacing independent of $0 | drop pacing when free | ToS/anti-abuse survival |
| D6 no auto-escalation | auto curl_cffi/browser/proxy | denial must be a reviewed stop |
| D7 allowlist+cred isolation | shared credential context | least privilege at the chokepoint |
| D8 sandbox untrusted code | trusted-in-process | prevents secret/DB/admission bypass |
| Dormant keep-not-delete | delete now / fully importable | ratified constraint + licence isolation |

**B7 review ask:** validate §4 trust invariants, §7 F-B10 (only two new types, both minimal), §8.3 function-identity flag, and §12 questions 1–3 before authorising C/D.
