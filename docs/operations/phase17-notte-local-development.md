# Phase 17 — local JustWatch/Notte diagnostic mode

This mode is for **local development diagnostics only**. It is not a JustWatch
permission receipt, Stage D execution grant, production deployment approval,
or proof of real-world availability accuracy.

## Credentials (B5)

- **Ordinary Notte transport** (`NotteFunctionTransport`, non-cohort):
  `NOTTE_API_KEY` env var takes precedence; if empty/unset,
  `NOTTE_API_KEY_FILE` (owner-only `0600` on POSIX) is read. Missing,
  unreadable, empty, non-UTF-8, or over-permissive files fail closed with a
  static diagnostic (no secret values logged). No automatic retries
  (`max_retries=0`); the file helper never bypasses pinned function
  identity/version or reviewed scope.
- **Cohort SDK path** (`notte_cohort_sdk.check_runtime` /
  `reviewed_sdk_client`, migrations 0022): **env-only** — `NOTTE_API_KEY`
  must be injected in the process environment. `NOTTE_API_KEY_FILE` is
  deliberately not honored there, so pinned SDK/origin/receipt/telemetry/
  broker restrictions cannot be bypassed by a file credential.

## Runtime policy

- Production (`DJANGO_DEBUG=0`) always uses the existing strict, reviewed
  `Source.configuration.outbound_availability_permission` path, including if
  `AVAILABILITY_PERMISSION_MODE=open` is accidentally present.
- Development open mode requires **both** `DJANGO_DEBUG=1` and
  `AVAILABILITY_PERMISSION_MODE=open`. It is limited to enabled `justwatch`,
  country `NL`, and `search`/`seasons` operations.
- The direct development receipt expires 12 hours after the first committed
  diagnostic reservation. It permits at most **40 reserved attempts**
  with **five seconds** between sends, using the existing durable
  `JustWatchRequestBudget` ledger. Its stable `local-dev:justwatch-nl`
  evidence reference keeps the original start time and spent attempts across
  restarts. A ledger read failure blocks diagnostics. A legacy ledger with
  multiple attempts and no original timestamp requires review before reuse.
- Other sources (Watchmode and Streaming Availability) do **not** gain an
  open-mode permission. They continue to require their own reviewed receipts.
- The Stage D signed manifest, preflight and HMAC grant are separate gates;
  none is granted by this diagnostic switch.

## Probe behavior

`probe_justwatch_passthrough` is unavailable unless `DJANGO_DEBUG=1` and the
configured transport is `AVAILABILITY_EGRESS=notte`. It requires an
independently reviewed Notte receipt for NL and uses the normal title adapter
or the exact `GetSearchTitles` client document. A raw probe must
match the selected country, title/media type and a page of at most 20 results;
it cannot use `--force` to bypass the document or transport checks.

Raw and comparison requests both go through the checked document dispatcher,
the durable attempt reservation, and denial/rate-limit accounting. The command
rejects markets outside NL before transmission. `--write` and `--clear-cache` remain explicit local
mutation options; ordinary probes do not write availability rows.

New diagnostic summaries are written under ignored `runs/justwatch-probes/`
and contain recorded handoffs, response hashes/counts, selected variables,
redacted request headers, and offer summaries;
they do **not** embed the entire raw GraphQL body. Restricted raw evidence
must be retained separately under an approved custody procedure.

## Release boundary

Passing transport tests or observing source-reported offers is not acceptance
for #97 or #103. #97 still requires collection of the reviewed 15-title NL
cohort and contemporaneous independent evidence with valid denominators.
#103 remains fail-closed for unsupported real-world tier/add-on mappings;
Activation B needs separately reviewed product/rights evidence.
