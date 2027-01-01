# Issue #113 per-record disposition

Ready for review. This manifest uses the November 20, 2026 read-only inventory
and November 17 upstream observations retained in the
[historical plan](remediation_113_plan.md) and [issue #113][issue]. It applies
to the observed local fingerprints below. Current serving fingerprints,
visibility, and approval remain unverified. The original insertion path is
unknown for every row.

All fingerprints are `(local PK, content_type=movie, TMDb ID, display title,
year)`. Pending and failed refresh counts were zero for all rows. The
historical inventory also recorded zero watchlist memberships, user data,
watch events, cached availabilities, language rows, legacy scraper links,
bootstrap links, typed mappings, mapped provider observations, typed offers,
offer evidence, prices, provider candidates, verified candidate audits and
Movie identity audits for every row.

| PK | TMDb | Display title / year | Done | Blocked | Disposition and retained evidence |
| ---: | ---: | --- | ---: | ---: | --- |
| 814 | 999901 | X / 2020 | 0 | 0 | **Unknown.** Keep visible. Local provenance and upstream identity are unverified. |
| 818 | 33 | BehindA404 / 2000 | 1 | 0 | **Confirmed synthetic local fingerprint.** Eligible for individually approved quarantine. The pre-existing test creates the exact movie ID, title and year. The issue's upstream observation identifies movie 33 as the genuine *Unforgiven*. Preserve its independent typed identity for separate review before reuse. |
| 819 | 9001 | AllFail / 2020 | 0 | 0 | **Unknown.** Keep visible. Empty metadata and a sentinel-shaped title suggest a fixture. Upstream identity and exact fixture provenance are unverified. |
| 820 | 99001 | Trace / 2000 | 1 | 0 | **Unknown.** Keep visible. The sequential Trace/T2/T3/T4 batch is circumstantial evidence. Upstream identity is unverified. |
| 821 | 99002 | T2 / 2000 | 0 | 0 | **Unknown local provenance, upstream conflict recorded.** Keep visible. The issue reports that upstream movie 99002 is a real film different from T2. Its title was not retained here. The conflict warrants separate identity review. |
| 822 | 99003 | T3 / 2000 | 0 | 0 | **Unknown.** Keep visible. The sequential batch suggests a fixture. Upstream identity is unverified. |
| 823 | 99004 | T4 / 2000 | 1 | 0 | **Unknown.** Keep visible. The sequential batch suggests a fixture. Upstream identity is unverified. |
| 824 | 875001 | Neg / 2020 | 4 | 4 | **Unknown.** Keep visible. Repeated title and refresh pattern suggest a fixture. Upstream identity is unverified. |
| 825 | 875002 | Neg / 2021 | 8 | 4 | **Genuine metadata, local identity correction pending.** Keep visible and preserve all 12 refresh requests. Prior evidence links the synopsis, poster, cast and director to *Evacuation*. The reported wrong local title/year require separate review. |
| 826 | 875003 | Neg / 2020 | 4 | 4 | **Unknown.** Keep visible. Repeated title and refresh pattern suggest a fixture. Upstream identity is unverified. |
| 827 | 875004 | Neg / 2020 | 3 | 4 | **Unknown.** Keep visible. The prior upstream lookup returned HTTP 502, leaving the identity unverified. |
| 828 | 876001 | Neg / 2020 | 3 | 4 | **Unknown.** Keep visible. Repeated title and refresh pattern suggest a fixture. Upstream identity is unverified. |
| 829 | 877001 | Case / 2020 | 1 | 4 | **Unknown.** Keep visible. Empty metadata and the shared refresh pattern suggest a fixture. Upstream identity is unverified. |

The scoped inventory accounts for 50 refresh requests (26 done, 24
blocked). It has no retained refresh PK list. The issue reports several
upstream 404s without identifying the affected rows in the retained report.
The [source fixture][sentinel] confirms the synthetic shape of PK 818 only.
That match does not establish how the serving row was inserted.

## Review and rollback

The quarantine command previews the full inventory without writes. Forward
quarantine is limited to PK 818 and still requires the exact target and
fingerprint plus the existing metadata and relation checks. A forward batch
containing any refused record fails atomically. The command changes only
`is_quarantined` and appends an identity audit. It keeps the Movie PK, typed
identity and refresh history. Exact historical candidates with an existing
issue #113 quarantine audit remain eligible for reversal. Reversal clears
the flag on the same PK and adds a restoration audit.

The [historical clone rehearsal][rehearsal] used a verified backup and
preserved all 50 refresh rows during apply, repeat and reversal. The
disposable regression reconstructs the documented fingerprints and counts
and exercises the narrower policy, mixed-batch refusal and history retention.
Fixture-generated request PKs carry no serving provenance.

Before any serving action, the issue requires a fresh checksummed backup,
successful isolated restore, fresh row and relation inventory, and explicit
approval of the exact target and PK. A rollback uses the same reviewed PK and
the command's audited restore path. Serving review and action remain pending.

[issue]: https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/113
[sentinel]: https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/blob/67adad110afc3da4b253f01cd0fe6ae16db7a5f0/backend/tracker/tests/test_availability_report_evidence.py#L676-L689
[rehearsal]: https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/113#issuecomment-7041466562

## Update, January 1, 2027

The missing upstream evidence is now available. On December 31, 2026 TMDb was
asked for every number in the table.

| Answer | Rows |
| --- | --- |
| No such movie (HTTP 404) | 819, 820, 824, 826, 827 |
| Another movie than the stored title | 814 *Women Talking and Cooking*, 818 *Unforgiven*, 821 *Nenette and Boni*, 822 *European Concert 1994*, 823 *Condemned to Hang*, 828 *In These Parts*, 829 *Jersey All Pro Wrestling Presents 20th Anniversary Show* |

So none of these twelve rows describes a real title, whatever inserted them.
They are now eligible for quarantine. This replaces "Unknown" in the table
above. Row 825 stays out: it holds genuine metadata of *Evacuation*, and only
its title needs the guarded repair of `repair_canonical_title`.

The other checks of the command still apply, and applying it to the serving
database still needs a verified backup and the owner's approval.
