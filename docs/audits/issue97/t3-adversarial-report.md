# PR #246 targeted adversarial verification

The review baseline was `6e293a3954043271d5f56719a5f0868559d0014b`. The repaired application and test code is pinned at `4559500c384f37af30512cec66f3122adb7ce3b3`. PostgreSQL ran in disposable containers. The final focused and complete suites used an internal Docker network and mocked provider handoffs.

## Behavioral results

| Review finding | Tests and verified result |
|---|---|
| Sliding diagnostic expiry | A first reservation and another at hour 11 both settle successfully. At 12 hours and one second after the first reservation, the next request is refused and the ledger still contains exactly two attempts. A ledger read failure also refuses permission. Migration tests preserve counts and stop state and check upgrade and rollback. A legacy row with several reservations expires conservatively because its original time cannot be recovered. |
| Incomplete receipt and evidence validation | Valid independently reviewed receipts pass on the preferred JustWatch configuration and the legacy broker row. Single-field mutations of nested source, route, market or operation, receipt status, authorization basis, validity windows, and evidence counts fail. Ill-typed scope collections return no authorization. An approved single-market nested scope cannot admit the second market of a broader outer receipt. A probe cannot credit its own run. |
| Shared accounting | The tests settle a successful send, rotate to a genuinely different evidence reference, and attempt a new reservation. The exhausted strict allowance still applies. Distinct direct and Notte references share the settled debit and the refusal stop. Existing concurrency, unknown outcomes and cooldown tests also pass. |
| Strict-direct compatibility | The ordinary JustWatch client completes mocked search, seasons, catalogue, providers, details, episodes, and multi-market title-offers operations under reviewed direct scope. Missing actual market, a changed generated document, or incomplete declared market scope sends nothing and adds no attempt. The Notte adapter and the development diagnostics keep their search/seasons scope. |
| Signed Stage D and ordinary callers | The real runner verifies the signature over the manifest, database, evidence, receipt scope, and direct route. It commits one reservation and one handoff per request, and the mock observes both from a separate connection. With ambient Notte configured, two authorized requests use direct HTTP, with two debits and zero Notte calls. A signed route mutation is refused before handoff. Revoking a previously accepted ordinary receipt yields zero mocked sends, including through the former public raw entry point. |
| Body and diagnostic capture | A normal brokered request with a body succeeds; deleting just the body from the mock makes the next request fail with its debit held for reconciliation. The development command records the ordinary budgeted Notte request, forwarded variables, status, response evidence, and redacted headers. |

## Test evidence

- The tests-only reproduction ran 35 methods against the baseline. Django reported 20 failures and 9 errors across methods and subtests. Errors included malformed nested scope escaping as `TypeError`, the five missing strict-direct operations, the signed route misrouting, and the missing normal-probe capture. The existing controls for search, seasons and valid brokered receipts passed.
- The final focused suite ran **111 tests**, all passing. It covered the Stage D runner, reviewed transport, adapter, route authorization, shared accounting and migration, the adversarial matrix and probe guardrails.
- The complete isolated PostgreSQL backend suite at the repaired code commit ran **4,017 tests, with 4,016 passing and one skipped**. `makemigrations --check --dry-run` reported no model drift.

The hosted run and combined executable tree are recorded on [PR #246](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/pull/246). The tests use synthetic authorization and mocked responses. Stage D and Stage E operational authorization remain separate decisions.
