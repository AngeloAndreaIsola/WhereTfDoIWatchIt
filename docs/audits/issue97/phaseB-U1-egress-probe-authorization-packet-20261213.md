# Phase B / U1 — Direct-egress probe authorization packet (DESIGN-ONLY)

**Status:** authorization-packet preparation only. **No probe has been run.**
No live/provider/paid call, no JustWatch POST, no spend, no build, no push.

**Base:** `origin/master` `b3dd3417e56608d54cf6a25527fea555e4b8e4c0`.
**Branch:** `audit/97-phaseB-u1-probe-packet`.
**Decision (self-chosen after coordinator stopped without answering):** the
follow-up dispatch's track was `[TRACK_PLACEHOLDER]`; B4 is already delivered
(commit `ac0000a`, `docs/audits/issue97/phaseB-B4-security-20261213.md`). This
packet prepares the single blocking U1 item named by B4/A8 as "authorization
packet ONLY" so no duplicate B4 work was guessed.

## 1. Question this probe answers

U1: can the target WTDW host reach JustWatch directly, so the self-hosted
adapter can REUSE `DirectHTTPTransport` (`AVAILABILITY_EGRESS=direct`) with no
paid Notte passthrough and no browser/proxy escalation?

This is the decisive go/no-go for "remove paid proxy = route to direct" (A8/A1).
It is also a **to-S gate** question: a reachable endpoint does not by itself
authorize ToS-uncleared automated access (open F-B4a remains a human/legal
decision).

## 2. What is already known (no probe)

- `DirectHTTPTransport` exists and is the default: `AVAILABILITY_EGRESS=direct`,
  `requests.Session().post(...)`, `session.trust_env=False`,
  `allow_redirects=False`, pinned approved GraphQL doc + explicit market,
  reviewed-permission + durable budget reservation before egress
  (`backend/availability/sources/justwatch_transport.py`).
- `ENDPOINTS["justwatch"] = "https://apis.justwatch.com/graphql"`
  (`backend/availability/services/source_permissions.py`).
- Notte passthrough `0c57b182`/`v20261213_135620` is a pure
  `(query,variables)->{status,body,headers}` passthrough (redundant with direct).
- Ratified constraints: no automatic escalation on denial; HTTP before browser;
  zero cost; quotas/pacing independent of cost.

## 3. Probe scope (minimal, read-shaped, single)

**Exactly one** approved `GetSearchTitles` (or the narrowest approved pinned
document) for one explicit market, sent once, through the existing direct path
under the normal admission/reservation gates — OR, if operator prefers a
network-only preflight before any GraphQL semantic call, a single TLS/HTTP
reachability check that sends no app-level payload beyond a harmless request.
Preferred option is A (real admission path) because it proves the actual code
path; option B is a fallback if A is not authorized.

| Option | Action | Proves | Spend/cost |
| --- | --- | --- | --- |
| A (preferred) | one `DirectHTTPTransport` call of an approved pinned query, reviewed market, reservation+budget gate intact, `AVAILABILITY_EGRESS=direct` | real egress + admission + transport path | zero monetary; counts as 1 reserved request in the existing budget (durable, auditable) |
| B (fallback) | one `curl`/HTTPS connect to the endpoint host returning status/TLS only, no GraphQL body (or OPTIONS/HEAD as appropriate) | DNS/TLS/reachability only | zero; no budget row (but also proves less) |

**Forbidden in this probe:** browser, proxy, curl_cffi/TLS impersonation,
CAPTCHA solving, Notte, retries beyond existing policy, multiple markets,
catalogue/title-offers fanout, any write to availability.

## 4. Preconditions (all required before execution)

- [ ] Human authorization recorded (who/when/scope) for exactly this one
      probe; U1 is not self-authorizing.
- [ ] ToS/legal position acknowledged by owner for this single reachability
      check (F-B4a remains open for ongoing automated use).
- [ ] `Source` `justwatch` enabled; reviewed permission exists for the chosen
      market and the chosen operation.
- [ ] No active `AvailabilityStageDRun` / `AvailabilityNotteCohortRun`.
- [ ] Budget/pacing permits 1 attempt; reservation will be durable and
      reconciled (charged even on network failure — matches existing semantics).
- [ ] `AVAILABILITY_EGRESS=direct`; no Notte key required/present in scope.
- [ ] Egress allowlist contains only `apis.justwatch.com:443`; redirects denied.
- [ ] Run from the trusted runner path (not the sandbox bypass), with scrubbed
      logging; capture only status class / headers allowlist / duration /
      reservation id (no body persisted raw except bounded scrubbed evidence per
      existing custody rules).

## 5. Pass / fail / stop criteria

- **PASS (egress reachable):** HTTP response received (2xx/4xx GraphQL-level
  response is still "reachable"; 200/400 proves network+TLS+app reachable).
  Record status class, timing, reservation outcome.
- **FAIL-BLOCKED (egress denied/blocked):** DNS/TLS failure, connect timeout,
  403/429 bot wall, or network unreachable. Record scrubbed failure class.
  **Action:** stop + human review. No escalation to browser/proxy/curl_cffi/Notte.
- **FAIL-CONTRACT:** request rejected by admission/contract (no permission,
  market mismatch, Stage D/cohort active, budget denied). No egress attempted.
- **INCONCLUSIVE:** transport error after reservation — reconcile as
  unconfirmed-but-spent per existing semantics; do not retry automatically.

## 6. Evidence to capture (redacted)

- reservation/budget row id, market, operation, timestamp, outcome class;
- transport identity = `direct`, destination host (not full URL with params),
  status code class, duration;
- scrubbed failure category if any (`timeout|connection_error|requests_error|os_error|unknown`);
- no response body, no auth headers, no signed URL, no unaliased run IDs.

## 7. Decision outcomes

- Reachable + owner ToS ack for ongoing use → proceed to Phase C
  DirectHTTPTransport reuse path (no new adapter), keep Notte dormant.
- Reachable but ToS/permission unresolved → remain blocked on legal/review; do
  not enable automation.
- Not reachable / bot-walled → do **not** auto-escalate; record evidence and
  escalate for human decision (accept Notte-dormant-only, or authorize a
  separately reviewed fallback policy — neither is pre-approved).

## 8. Provenance

DESIGN-ONLY packet. No probe executed, no request sent, no spend.
Prepared because the follow-up handoff track was `[TRACK_PLACEHOLDER]` and the
coordinator stopped without answering; choosing U1 packet prep is the smallest
ratified, non-duplicative next step after B4.
