# Omniroute inventory and model matching — brief

**Run this in a Claude Code session on the Mac that has the `omniroute` MCP connected.** The cloud session that wrote it cannot reach omniroute. No model is named here because none has been checked yet.

Task IDs refer to [DISPATCH_PLAN_20261230.md](./DISPATCH_PLAN_20261230.md).

## Limits

- Read-only, apart from the probes in step 3. Do not change omniroute configuration, start any task, or edit application code.
- Do not print or save tokens, account names or email addresses.
- This repository is public. Save results to `~/omniroute-inventory-20261230.md`, outside the checkout, and do not commit them.

## Steps

1. List the omniroute tools that are actually available. Expected from earlier records: `omniroute_check_quota`, `omniroute_list_models_catalog`, `omniroute_route_request`. If a name differs, use the real one and say so.
2. Read the quota and the model catalogue. For each model record: route ID, provider, status, context window, tool-calling support, remaining quota, reset time, and cost class (free, subscription, metered). Write `unknown` for anything not reported. Null quota is unknown, not unlimited.
3. Shortlist at most 8 routes that are free or covered by a subscription. Send each one probe: `Reply with exactly: OK`. Record requested model, answering model, HTTP status and latency. Retry a failure once. Do not probe metered routes without asking the owner.
4. Drop any route that fails twice, or where the answering model differs from the requested one.
5. Fill in the assignment table using the requirements and rules below. Catalogue status alone does not qualify a route; it needs a passing probe.

## What each task needs

| Class | Tasks | Needs | Reviewer |
|---|---|---|---|
| A: read and report | T2, T4, research issues | Long context; accurate citations. Research issues also need web access | Spot check |
| B: document edits | T1, T5 | Reliable file editing; T5 needs git and care with public data | Light |
| C: contained code | T3, T7, T8b, T10, T13, T14 | Tool calling, runs tests, Django or React/TypeScript | Different model, class C or above |
| D: cross-file code | T8a, T9, T12, T18, T19, T20 | As C, plus long context. T8a includes a data migration | Different model, class D or above |
| E: concurrency and integrity | T6, T11, T15, T16, T17, T21 | Strongest reasoning available; PostgreSQL locking and transactions | Different strong model, mandatory |
| F: design only | T22 | Strong reasoning, privacy judgement | Owner |

## Matching rules

1. Use the cheapest route that meets the class. Keep the strongest routes for class E and for reviews.
2. Reserve review quota first. If a class E task cannot also be reviewed, do not start it.
3. Writer and reviewer use different models, preferably from different providers.
4. Give every task a fallback on a different provider, so one outage does not stop both.
5. A route with unknown quota may take class A or B only.
6. Start with 3 writers and 1 reviewer. Two writers must not depend on the same nearly exhausted account.

## Output

1. The inventory table from step 2, with probe results.
2. One row per task for Waves 0 and 1 (T1–T7, T8a, T8b): `task | class | writer route | fallback | reviewer route | quota known? | why`.
3. For Waves 2 and 3, a route per class only. Reassign these after Wave 1, using measured spend.
4. Tasks with no qualifying route, and what is missing.
