# Phase B — Sandboxed Extraction-Function Isolation (design)

Status: DESIGN ONLY (Phase B). No implementation, no runtime build, no dependency
change, no push/PR/merge, no live probe (including no JustWatch POST). Base:
`origin/master` `b3dd3417e56608d54cf6a25527fea555e4b8e4c0`.

This document answers the one hard Phase B constraint that the registry design
(`docs/audits/issue97/phaseB-B3-registry-20261213.md`, commit `fca6260` on
`audit/97-phaseB-B3-registry`) deliberately only sketched: **generated extraction
functions are untrusted code, in-process/browser/Python guards are insufficient,
and the design must say how real isolation is achieved.** It composes with B3 by
specifying exactly what B3's `runtime_profile` value (e.g.
`python-cage-netless-v1`) enforces, and how an untrusted extractor is executed
without giving it egress, secrets, or the write path.

Track note: the dispatch handoff carried an unfilled `[TRACK_PLACEHOLDER]`. The
coordinator delegated the choice to this worker, so this dispatch covers the
**sandbox / isolation** Phase B track — the highest-risk constraint still needing
a concrete "how" — without re-covering B3 (registry/versioning/storage/identity).

---

## 1. Decision summary

1. **Split trust: trusted fetch, untrusted transform.** The HTTP request is made
   by the trusted, reviewed `DirectHTTPTransport` under the existing
   reserve/permission/budget gates. The untrusted extractor receives only the
   already-fetched `TransportResponse` bytes plus a `RequestContract`, and returns
   candidate records. **Untrusted code never gets sockets, never sees secrets, and
   never touches the ORM or the write path.**
2. **Out-of-process, network-less, resource-capped cage** (`python-cage-netless-v1`):
   a separate process with an empty network allowlist, read-only rootfs + tmpfs
   scratch, dropped capabilities / `no-new-privileges` / minimal seccomp, and CPU/
   wall-time/memory/pids limits.
3. **Immutable, content-addressed artifact** mounted read-only into the cage,
   pinned by B3's `source_sha256`; any digest mismatch fails closed.
4. **Output validated** against the v2 contract schema digest before anything is
   persisted; the trusted refresh service remains the sole writer.
5. **Denial halts to review** — no automatic TLS impersonation, CAPTCHA solving,
   proxying, or browser escalation. HTTP before browser; escalation only via an
   explicitly reviewed, separately approved policy.
6. **Dormant Notte SDK removed from the default runtime** (deps + image) and kept
   import-isolated; migrations `0019`/`0022` untouched.

---

## 2. Threat model

In scope — what untrusted extraction code may attempt:
- open outbound sockets (SSRF, data exfiltration, contacting paid/unknown hosts);
- read environment secrets / credentials (Notte key, DB creds, tokens);
- read or write the filesystem outside its artifact (tamper, persistence);
- spawn children, exhaust CPU/RAM/pids/disk, hang forever (DoS the worker);
- return malformed / oversized / schema-violating output that corrupts
  availability data;
- attempt to call directly into the app (ORM writes, `_send`, refresh service).

Out of scope (handled elsewhere): operator/host compromise, supply-chain of the
base Python image, network-layer attacks on the trusted transport itself. Those
are deployment/hardening concerns, not extractor-code concerns.

The design goal is that **the isolation boundary removes the first four classes
by construction** (no network, no secrets, read-only cage, resource caps), and
**the trusted downstream boundary** (schema validation + B3 identity guard +
write barrier) removes the rest.

---

## 3. Core boundary — trusted fetch vs untrusted transform

This is the central decision and the cleanest answer to "guards alone are
insufficient."

```
 refresh worker (trusted)
   │  claim RefreshRequest (unchanged, B3 §6.4)
   │  resolve_active() → ActiveVersion (B3)
   │  ActiveVersion.guard(RequestContract)  ← fail closed on drift
   ▼
 DirectHTTPTransport.post(..., selected_transport="selfhosted")   (trusted)
   │  _reserve → reviewed_permission → budget/pacing → _send
   ▼
 TransportResponse (raw bytes/json)             ← the ONLY thing handed to the cage
   │
   ▼  sandbox: run_extractor(ActiveVersion, RequestContract, TransportResponse)
       • no network, no secrets, read-only artifact, resource caps
       • pure transform: bytes → candidate records
   ▼
 candidate dict  ──► validate against ExtractionContract.schema_sha256   (trusted)
   │
   ▼  AvailabilityRefreshService under writer_barrier   (trusted, sole writer)
```

Consequences:
- **SSRF/exfiltration is not a class at all**: the cage cannot open a socket, so
  it cannot reach a paid/unknown endpoint, a metadata service, or an exfil host.
  Egress policy is enforced by the *trusted* transport (allowlist + budget +
  permission) **before** the cage runs, not by filtering inside it.
- **Secrets never enter the cage**: the fetch-side credential (e.g. Notte key)
  is used by the trusted transport; the sandbox env is scrubbed. There is nothing
  to steal.
- **The write path stays single and trusted**: the extractor returns data, never
  rows; `build_envelope`/persistence happen outside the cage.

---

## 4. Isolation profile `python-cage-netless-v1` (concrete controls)

A B3 version pins `runtime_profile="python-cage-netless-v1"`; the runner refuses
to execute a version whose profile is unknown or weaker than this minimum. The
profile enforces, per invocation:

| Control | Setting | Reuse / source |
|---|---|---|
| Process separation | dedicated child process (not in-process `exec`/`eval`) | new runner (justified §11) |
| Network | **no network namespace / empty egress allowlist** (`--network none`) | mirrors `docker-compose.test.yml` service-isolation style |
| Root filesystem | **read-only**; artifact mounted read-only; `tmpfs` scratch (`/tmp`, size-capped, `noexec,nosuid`) | `tmpfs` pattern already used in `docker-compose.test.yml` |
| Capabilities | `--cap-drop ALL`; `--security-opt no-new-privileges`; seccomp minimal | container hardening |
| User | non-root, unprivileged UID, no host mounts except artifact | container hardening |
| CPU / time | wall-clock timeout (hard kill), CPU quota | runner |
| Memory | hard cap, OOM-kill | runner |
| PIDs | `--pids-limit` to stop fork bombs | runner |
| Secrets | **zero secrets** in env; env allowlist only (`LANG`, `PATH` minimal) | runner scrubs env |
| Input | only `TransportResponse` bytes + `RequestContract` on stdin / read-only fd | runner |
| Output | bounded-size JSON on stdout; validated against contract digest | runner + trusted validator |

B3's `source_sha256` content-addressing guarantees the mounted artifact cannot be
swapped between review and execution; any mismatch is a hard stop (§6).

**Why not "just a browser":** a headless browser only constrains browser
behaviour, not arbitrary generated Python/JS logic, and it reintroduces network,
RAM cost, and nondeterminism. A browser, if ever approved, is treated as a
*transport* decision (reviewed policy, HTTP-before-browser), not as the isolation
mechanism.

**Why not in-process sandboxing** (`RestrictedPython`, `ast` filtering,
`__import__` hooks): these execute in the same interpreter whose code is being
constrained, so a crafted payload can escape them; they also cannot stop
resource exhaustion or process spawning. The guarantee here comes from the OS
process/namespace boundary, not the language.

---

## 5. Extractor I/O contract (precise, implementable in Phase C)

```python
# Inputs handed INTO the cage (serialized; no live objects, no ORM handles)
RequestContract = {
    "operation": str,            # e.g. "search" | "details" | "offers"
    "countries": list[str],
    "document_sha256": str,      # identity of the request currently approved
    "contract_version": str,     # "v2"
}
# TransportResponse = the raw body the TRUSTED transport already fetched
#   { "status": int, "headers": {...}, "body": bytes|json }

# Output returned FROM the cage (validated before persistence)
Candidates = {
    "schema_version": 2,
    "source": str,
    "intermediary": str | None,
    "offers": [ { ... canonical offer fields ... } ],
    "coverage": [ ... ],
}
```

Rules enforced by the runner + trusted validator:
- The cage receives **no** `ActiveVersion` DB handle, no `Source`, no model, no
  settings object — only plain serialized values.
- The cage must not import `django`, `tracker`, `availability.models`,
  `availability.services.refresh`, `notte_sdk`, or `justwatch_transport`.
- The output must validate against `ExtractionContract.schema_sha256`; on any
  violation → `SourceFetchStopped` (fail closed), no partial writes.
- `TransportResponse != normalized envelope`: the cage returns candidates; the
  trusted `build_envelope` / refresh service produces and persists the envelope.

This keeps the B3 rule intact (refresh service is the sole persistence path) and
keeps the extraction function a *pure transform*.

---

## 6. Immutability + identity integration with B3

- The artifact bytes live in the custody directory (B3 §2) keyed by
  `source_sha256`; the runner reads them via `O_NOFOLLOW` and re-hashes before
  exec; mismatch → `SourceFetchStopped`.
- The runner asserts `runtime_profile` is at least `python-cage-netless-v1`.
- The fetch request is validated by B3's `ActiveVersion.guard(RequestContract)`
  *before* `post(...)`; the cage never builds a request.
- Human promotion (B3 `CANDIDATE→…→ACTIVE`) is what authorizes a version to run;
  the runner refuses any version not `ACTIVE` per the registry.
- `org_passthrough_*` and `contract_pin_*` (B3 §4) remain provenance; the cage
  neither reads nor mutates them.

---

## 7. Secrets and dormant-Notte isolation

**Secrets.** Fetch-side credentials (Notte key if the trusted path ever uses it,
DB creds, tokens) are available only to the trusted service process, never to the
cage. The cage env is reduced to a minimal allowlist; no `NOTTE_API_KEY`,
`DJANGO_SECRET_KEY`, or DB DSN is present. Where a self-hosted route needs a
credential, the trusted transport injects it at send time and it is never
serialized into the cage input.

**Dormant Notte (keep, isolate, never delete).**
- `notte-sdk==1.10.20` (`backend/requirements.txt:9`) is **removed from the
  default runtime requirements and image**. It remains only behind an isolated,
  disabled, licence-gated adapter with its own optional requirements file and a
  reactivation approval, so the default image's licence surface stays permissive
  (no SSPL).
- `notte_sdk` is already **lazily imported** inside
  `justwatch_transport._construct_notte_client()` (`justwatch_transport.py:486`)
  and inside `notte_cohort_sdk`; the design preserves that so importing the
  transport module does not require the SDK.
- The cage's import isolation actively blocks `notte_sdk`/`notte_core`; a test
  asserts the import fails inside the cage even if the package is present.
- The Notte cohort/Stage-D/custody modules and migrations `0019`/`0022` stay in
  the tree unchanged and continue to gate production Notte egress; the sandbox
  neither removes nor bypasses them.

---

## 8. Denial handling — stop + review, no auto-escalation

A `403`/CAPTCHA/WAF/anti-bot response surfaces as the existing
`SourceFetchStopped` / `SourceQuotaExceeded(kind=...)` from the trusted transport.
The system:
- does **not** retry with TLS impersonation (`curl_cffi`), CAPTCHA solvers,
  proxies, or a browser;
- sets a review-required signal and leaves B3 registry state `ACTIVE` unchanged
  (no denial-driven transition);
- keeps strict "HTTP before browser": a browser/impersonation path is reachable
  only by an explicitly reviewed, separately approved policy change (B7 gate),
  never automatically and never from within the cage.

---

## 9. Quotas / pacing interplay

The sandbox adds CPU/time/memory caps; it does **not** relax any external
budget. The trusted transport's `_reserve`/`JustWatchRequestBudget`/pacing and the
`$0`-independent rate/timeout/backoff rules still apply exactly as in B3 §6.2.
The cage only transforms an already-admitted response, so it cannot cause extra
upstream requests.

---

## 10. Verification / test matrix (negative-first)

- **No network:** a cage script that tries to open a socket fails; assert no
  outbound connection and no DNS resolution.
- **No secrets:** cage env contains none of the sensitive keys; a script that
  prints `os.environ` shows the allowlist only.
- **Filesystem:** rootfs read-only; writing outside `tmpfs` fails; artifact
  mounted read-only.
- **Resource caps:** infinite loop hits wall-clock kill; memory bomb is OOM-killed;
  fork bomb hits `pids-limit`.
- **Import isolation:** `import notte_sdk` / `import django` inside the cage
  raises; the transport module still imports with no SDK installed.
- **Immutability:** swapping the artifact after review (digest mismatch) is
  refused before exec.
- **Output contract:** oversized or schema-violating output → `SourceFetchStopped`,
  zero availability writes (write-barrier counter unchanged).
- **Single write path:** a cage attempting an ORM write has no handle and fails;
  only `AvailabilityRefreshService` writes.
- **Denial:** simulated 403/CAPTCHA → stop+review, `ACTIVE` unchanged, no
  `curl_cffi`/browser/proxy attempt.
- **Dormant preserved:** default image has no `notte-sdk`; `0019`/`0022` still
  enforce exclusivity; the disabled adapter is not imported on the default path.
- **Paid/unknown endpoint (zero-cost):** trusted transport denies before the cage
  runs; assert **zero egress**.

---

## 11. F-B10 — new pieces and why reuse cannot cover them

| New piece | Why not reuse an existing seam | Scope kept minimal |
|---|---|---|
| `run_extractor(version, request_contract, transport_response) -> candidates` | No existing seam executes untrusted third-party logic in isolation; refresh service and transport are trusted in-process code. This is the *only* place untrusted code runs | One function; receives serialized inputs only; returns validated candidates |
| Cage launcher (`python-cage-netless-v1`) | Compose/Docker already isolates *services*, but the design reuses that hardening *pattern* for a per-invocation process; there is no existing per-request cage | Thin launcher using the §4 controls; no new platform/service |
| Optional isolated Notte requirements file | The SDK must leave the default image; keeping it in `requirements.txt` cannot satisfy "remove from default deps" | One optional file + a guard; no schema/platform change |

Everything else is reuse: `DirectHTTPTransport`, admission/budget gates, the
registry/identity from B3, the write barrier, `build_envelope`, and the dormant
Notte machinery (unchanged).

---

## 12. Alternatives rejected

- **In-process Python sandbox** (`RestrictedPython`, `ast`, import hooks): escapes
  run in the guarded interpreter; no resource/process control. Rejected.
- **Browser-only isolation**: constrains only browser behaviour, adds network and
  nondeterminism, not a general cage for generated logic. Rejected as the
  isolation mechanism.
- **Network allowlist *inside* the cage**: filtering is weaker than no network at
  all and puts security logic in the untrusted-adjacent layer. Rejected in favour
  of trusted-side egress control + no cage network.
- **Long-lived warm jailed worker**: cheaper but shares state across invocations
  and weakens the read-only/immutability guarantees; kept as a B7 performance
  question, not the default.
- **Keep `notte-sdk` in default deps "just in case"**: fails the licence and
  "remove from default" constraints. Rejected.

---

## 13. Open questions for B7

- **Q1 — Substrate:** per-invocation `--network none` process (recommended) vs a
  warm jailed worker pool (throughput)? Needs security sign-off.
- **Q2 — Kernel/runtime availability:** confirm the deployment host kernel
  supports the chosen namespaces/seccomp and that `--pids-limit` is available.
- **Q3 — Output size bound:** exact stdout cap before validation (DoS guard).
- **Q4 — Timeout budget:** per-operation wall-clock ceiling, and whether it
  interacts with the transport budget window.
- **Q5 — Secret injection:** confirm fetch-side secrets can stay entirely in the
  trusted process for every source (no source needs the cage to hold one).
- **Q6 — Diagnostics:** whether a failed-cage capture (stderr tail, exit code) may
  be retained for review, and where, without leaking secrets.
- **Q7 — Browser/impersonation policy:** if ever needed for a denial, the exact
  reviewed-policy artifact and approval scope (this is the only path to a browser,
  and it is out of scope for this design).
