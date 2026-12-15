# Phase 17 — local JustWatch/Notte diagnostic mode

This mode is for **local development diagnostics only**. It is not a JustWatch
permission receipt, Stage D execution grant, production deployment approval,
or proof of real-world availability accuracy.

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

## Notte credential injection

`NOTTE_API_KEY` is optional and inert unless `AVAILABILITY_EGRESS=notte` is set
explicitly. The default transport remains `direct`. Supply the credential from
the host secret store, a protected `.env` file, or a container secret; never
commit it or bake it into an image. For secret managers that prefer a file,
`NOTTE_API_KEY_FILE` may point to a readable 0600 file; when both are present,
`NOTTE_API_KEY` takes precedence.

Both the backend and worker receive `NOTTE_API_KEY` from the Compose
environment. The transport reads the credential only when the pinned Notte
transport is selected. If it is missing, blank, or unreadable, startup/request
fails closed with a message naming the variable before the SDK is constructed.
There is no fallback to a repository file, keyring, or implicit activation.
Changing `AVAILABILITY_EGRESS` or injecting the key is an explicit local
decision; neither changes production behavior by itself.

## Release boundary

Passing transport tests or observing source-reported offers is not acceptance
for #97 or #103. #97 still requires collection of the reviewed 15-title NL
cohort and contemporaneous independent evidence with valid denominators.
#103 remains fail-closed for unsupported real-world tier/add-on mappings;
Activation B needs separately reviewed product/rights evidence.
