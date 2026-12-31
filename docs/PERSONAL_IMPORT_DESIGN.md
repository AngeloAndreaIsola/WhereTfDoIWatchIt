# Importing your own lists and viewing history: design

**Status:** proposal for issues #157 and #159. Nothing here is built.
**Checked against:** master `5d7aaa1`.

You paste a list of titles, or choose a file you downloaded yourself. The app shows what
it understood, you correct it, and only then does it add anything. The app never signs in
to another service and never opens a private page.

This was written without web access. Statements marked **[to verify]** are collected in
section 6. File paths without a folder are in `backend/tracker/`.

## 1. What exists today

Two parsers exist. Both take bytes, return a result in memory, and look nothing up.

| | Viewing history | List of titles |
|---|---|---|
| Function | `services/viewing_activity_preview.py:148` | `services/watch_intention_preview.py:94` |
| Accepts | UTF-8 CSV with exactly the columns `Title,Date` (`:181`) | UTF-8 text, one title per line (`:123`) |
| Returns | Row number, title, date as written, and the date if it is `YYYY-MM-DD` (`:21`) | Line number, the raw line and the trimmed line (`:15`) |
| Limits | 5 MiB, 25,000 rows, 4,096 characters per field (`:14-16`) | 256 KiB, 2,000 lines, 512 characters per line (`:9-11`) |
| Refuses the whole input | Wrong header, broken quoting, bad encoding, over a limit (`:157-189`) | HTML or JSON-like start, control characters, bad encoding, over a limit (`:96-118`) |
| Refuses one line | Wrong column count, blank title or date, impossible ISO date (`:191-204`) | A line that is only a web address (`:128-130`); blank lines are skipped |

A date in another style is kept as text and reported as `date_unresolved`
(`services/viewing_activity_preview.py:209-215`). Neither parser reads a year or decides
between film and series. The history parser says it does not establish compatibility with
any real provider export (`:3-4`), and its test refuses the format name `netflix`
(`tests/test_viewing_activity_preview.py:61`).

**Neither parser is connected to anything.** A search of the repository finds only their
definitions and their own two test files.

What is connected:

- **File upload.** `POST /api/watchlist/` (`views.py:1464`) reads Letterboxd, MyAnimeList
  and backup files and imports them at once, without a preview.
- **Letterboxd and Google addresses.** `views.py:4260` and `views.py:4173`.
- **Review of unclear matches.** `frontend/app/watchlist/ambiguous/page.tsx` runs after an
  import and saves through `/api/watchlist/resolve/` (`views.py:1526`), to the watchlist
  only. Unclear items wait in the browser's session storage
  (`frontend/lib/ambiguousReview.ts:15-18`).

The shared import function, `import_rows` (`services/letterboxd.py:681`), is not suitable
here. It writes as it matches, replaces an existing rating or review when the file has one
(`:866-872`), writes the title to the log when a search fails (`:754`), and can accept a
single search result whose title is not an exact match (`:781`, `:1003-1005`).

## 2. One flow for every input

A new "Paste a list or add a file" card goes on the existing `/watchlist/import` page.

1. **Provide.** You paste text or choose a file, and say what it is: "Titles I want to
   watch" or "Things I have watched". You also say whether it holds films, series or both.
2. **Preview.** The app lists the titles it read, how many repeats it joined together, and
   which lines it could not use and why. Nothing has been looked up yet.
3. **Look up.** You press "Find these titles". Each line becomes *Found*, *Choose one* or
   *Not found*. A title already on your watchlist or already watched says so.
4. **Correct.** You can pick another candidate, edit the title or year and search again,
   or untick a line. Lines that need a choice start unticked.
5. **Confirm.** The button states the result, for example "Add 34 titles to watchlist".
6. **Result.** You see what was added, what was already there and what failed, with an
   "Undo this import" button.

**Stored before confirmation:** no title, date, file or match. The rows live only in the
open page, so reloading loses them. The one thing saved is a daily count of TMDb requests,
which contains no titles.

**Stored after confirmation:** the entries in section 4, plus the normal title record
(name, year, poster) for titles the app did not know. The browser tab keeps a signed undo
receipt containing record numbers, not titles.

## 3. Matching a line to a title

The title is compared after ignoring capitals, accents, apostrophe style and extra spaces.
This reuses `_normalize_title` and `_exact_title_decision`
(`services/letterboxd.py:945`, `:968`). A year is read only from the end of a line, in
round brackets: `Example Film (1999)`. If every line starts with a list number such as
`1.` or `1)`, that number is removed. The original line stays visible.

| Result | When |
|---|---|
| **Found**, ticked | Exactly one result has the same title, and its year equals the given year. With no year given, exactly one result has the same title among everything searched |
| **Choose one**, unticked | Several results have the same title; a film and a series share it; the year differs or is missing on TMDb; or only similar titles were found |
| **Not found**, skipped | No results; the line is only a web address; the title is blank or longer than 200 characters; or a history line has no usable date |

"Found" is strong evidence, not proof. That is why the poster, year and type are shown
and nothing is written until you confirm.

**Films and series never mix.** TMDb numbers them separately, so the same number can mean
a film and a series (`views.py:3418`). Every candidate, request and saved choice carries
both `tmdb_id` and `content_type`. A missing type is an error, never assumed to be film.

### TMDb requests

Searching one type costs one request, and searching both costs two
(`services/tmdb.py:116-134`). Confirming a title the app does not know costs one more, for
its details. A known title costs none at that step.

| Example | Find | Confirm, at most | Total |
|---|---|---|---|
| 50 films | 50 | 50 | 100 |
| 50 titles, films and series | 100 | 50 | 150 |
| 200 different titles, both types | 400 | 200 | 600 |

These are calculations, not measurements. Repeats in a file are searched once. The size of
a real viewing history is not known here.

**Caching.** The open page keeps its answers, so correcting one line searches only that
line. There is no server cache. The existing `TmdbSearchCache`
(`backend/availability/models.py:844`) saves the search text in the database, which would
store your titles before you confirm. A second run therefore repeats its searches.

**Limit.** At most 200 different titles are looked up per press of the button, ten at a
time. The import also has its own ceiling of 2,000 TMDb requests a day, using the existing
`RateLimiter` (`services/rate_limit.py:312`) under the name `tmdb_personal_import`. These
numbers are our own caution. TMDb's real limit is **[to verify V8]**.

**When the limit is reached,** finished lines stay usable and can be imported. The others
say "Not looked up yet", and a button copies them so you can paste them another day. The
same happens if TMDb itself refuses. Nothing retries by itself.
