# WhereTfDoIWatchIt browser extension

The Companion is a Manifest V3 extension for explicit, user-initiated title and playback metadata capture. The only implemented site adapter is the local E2E fixture at `mock-streaming.localhost`; Netflix, Prime Video, and other streaming services are not supported.

## Privacy and permissions

- The extension has no `<all_urls>` or wildcard host access. Its only required permissions are `storage`, `activeTab`, and `scripting`.
- Optional host access is requested only when the user opts into the supported site or starts a connection to a local app. Streaming-site consent is recorded separately from transient `activeTab` access, so reopening the popup does not silently grant consent.
- The extension does not read cookies, inspect streaming-site network traffic, access DRM data, or read media streams. It reads supported title fields and the current time and duration from an HTML5 video element only after the user selects **Detect Title**.
- Local app requests use `credentials: 'omit'`. The server requires an allowlisted extension origin, a matching extension request marker, an explicit CSRF-protected Allow action, an unexpired one-use challenge, and a scoped bearer capability.

## Supported local adapter

The `mock-streaming-adapter` recognizes the E2E fixture selectors for title, year, season/episode, and episode title. It can read playback progress from an ordinary HTML5 `<video>` element. A page without the required title field or video fails gracefully. No production streaming-site adapter is implemented.

### Mock streaming fixture

The E2E fixture pages live in `extension/fixtures/mock-streaming/` and are served on port `4173`:

```bash
cd extension
npm run serve:mock   # http://mock-streaming.localhost:4173/
```

Pages: `movie.html` (The Test Film, 2024, 12/60s = 20%), `episode.html` (Example Series, 2021, S02:E03), `no-video.html` (The Silent Test, 2025, no video element), and `index.html` (catalog). `mock-60s.mp4` is the shared 60-second source.

## Watched progress (mock adapter only)

This is a tested contract, not a finished feature. No popup, content script or background code uses it yet, so the packaged extension does not observe playback, show proposals or send watched events. The code is in `extension/src/watched_progress.ts` (pure evaluation) and `extension/src/watched_tracker.ts` (permission, session and user decisions).

### Observation

`PlaybackObservation` in `extension/src/types.ts` is one sample of the player:

| Field | If missing or unclear |
| --- | --- |
| `adapterId`, `adapterVersion` | Always set by the adapter. |
| `providerTitleId` | `null` when absent, malformed or when the page shows several. No progress and no proposal. |
| `title` | No observation without a title or above 255 characters. Two titles under one provider id: no proposal. |
| `mediaType` | `unknown` when absent or when the page metadata, path and episode label disagree. No progress and no proposal. |
| `season`, `episode` | `null` for a film. For a series, both are required; otherwise there is no progress and no proposal. |
| `positionSeconds` | No observation without a finite position of zero or more. |
| `durationSeconds` | `null` when missing, zero, negative or infinite. That sample adds no played time. |
| `observedAtMs` | Time of the sample, from the extension's clock. |
| `sessionId` | Random id created by the extension. It survives a page reload as long as the caller keeps the same tracker. |

A page with no video, several videos or a visible-advert marker (`data-testid="advert"`) gives no observation. An unknown page, a malformed page or an adapter exception also gives none, and the error does not reach the page.

### Threshold

A title is proposed as watched when at least `WATCHED_THRESHOLD` (0.9, or 90 percent) of its duration was actually played. The position alone never counts.

- Time counts between two neighbouring samples of the same title when the position moved forward no faster than 2.1x real time and the samples are at most 30 seconds apart. Pauses, larger seeks and longer gaps add nothing. A skip small enough to look like fast playback cannot be told apart and does count.
- Replayed parts count once.
- The longest duration seen is taken as the title's duration, and only time played against it (within one second) counts. Shorter adverts and growing live durations therefore add nothing.
- Titles shorter than 120 seconds are never proposed, because they are more likely adverts or trailers. The 60-second fixture video therefore never produces a proposal; the tests set a longer duration.

The event key is built from adapter id, media type, provider title id, season, episode and session id. Duplicates and out-of-order samples do not change the result, and the same viewing always has the same key. A film and a series with the same number have different keys.

### Confirm, reject and undo

A proposal changes nothing until the user decides:

- **Confirm** returns an event with `action: "watched"`.
- **Reject** drops the proposal. It does not come back in the same session.
- **Undo** of a confirmation returns the same event with `action: "retracted"` and the same key. The title is not proposed again in that session. Undo is available only while the session is in memory; later changes belong in the app.

### Privacy

- Every sample and decision first checks the enabled adapter, the recorded opt-in and the browser's host permission. If one is missing, the page is not read and everything held is deleted.
- `stop()` deletes everything at once and cancels a check in progress. The code that connects the tracker must call it from `chrome.permissions.onRemoved`, on opt-out and when the tab closes.
- Observations contain only the fields above: no URL, history or other page text.
- Data is held in memory only, never in extension storage. A title's observations are deleted when the user decides; the decision itself, with the confirmed proposal for undo, is kept for the session. Everything is deleted on `stop()`, or at the first call made more than four hours after the last observation. There is no timer, so idle data can stay in memory until that call or until the extension context ends. At most 5,000 observations are kept.

### Sending: backend follow-up

Nothing is sent. The payload for a future endpoint is the `WatchedEvent` returned by confirm and undo:

```json
{
  "action": "watched",
  "eventKey": "[\"mock-streaming-adapter\",\"tv\",\"1001\",2,3,\"<session id>\"]",
  "adapterId": "mock-streaming-adapter",
  "adapterVersion": "1",
  "providerTitleId": "1001",
  "title": "Example Series",
  "mediaType": "tv",
  "season": 2,
  "episode": 3,
  "durationSeconds": 2820,
  "playedSeconds": 2600,
  "sessionId": "<session id>"
}
```

`POST /api/extension/titles/ingest` cannot accept it: it requires a source URL, has no field for an event key, action or provider title id, and creates a new record on every call. The backend would need:

1. A separate endpoint and capability scope for watched events.
2. A unique constraint on user and event key, so that repeats are ignored.
3. A retraction that undoes only the watched entry created by the same key, including when it arrives first or twice.
4. Conservative matching from provider title id to a canonical title, with user confirmation when it is ambiguous.

### Missing before a real site can be supported

- The backend work above, and a retry rule for events that could not be delivered.
- A user interface for proposals and undo, and code that samples the player and calls `stop()`. Sampling must be at most 30 seconds apart, also in background tabs.
- A session that survives a service worker restart, if the tracker runs there.
- A reviewed adapter per site: stable title ids, advert and live detection, and page changes without a reload.
- An owner decision on each site's terms and its new host permission, followed by real-browser verification.

## Local app connection

The extension connects to a local WhereTfDoIWatchIt server on `http://localhost:8002` (the host port in this repository's Docker Compose setup). The user explicitly starts the connection, approves the challenge in the app, then returns to the extension and finishes the connection. Local app cookies are neither sent nor used for extension authentication.

For a local development server using another approved loopback port, build with `WTDIW_EXTENSION_LOCAL_APP_ORIGIN=http://localhost:<port> npm run build`. The package script accepts only HTTP origins on `localhost` or `127.0.0.1` and ports 3000, 3001, or 8000–8003.

Set `EXTENSION_ALLOWED_ORIGINS` on the Django server to a comma-separated list of allowed extension origins, for example `chrome-extension://<installed-extension-id>`. The server routes are:

- `POST /api/extension/handshake/init` creates a five-minute challenge and returns the same-origin authorization URL.
- `GET/POST /api/extension/authorize/<challenge-id>/` displays an explicit Allow/Deny form protected by Django CSRF middleware.
- `POST /api/extension/handshake/exchange` issues a one-hour `title:send` capability only after explicit approval and nonce validation.
- `POST /api/extension/titles/ingest` validates the bearer token, origin, scope, adapter, source host, and metadata before persisting an `ExtensionPlaybackRecord`.
- `POST /api/extension/handshake/revoke` revokes the capability. Expired and revoked tokens are rejected server-side.

Capability tokens are stored as SHA-256 digests by the server. The current ingestion endpoint stores an extension playback record; it does not resolve the title into TMDb or claim that it has created a normal watched item in the app.

## Build and load in Chromium

```bash
cd extension
npm ci
npm run typecheck
npm test
npm run build
npm run validate:package
```

Load the generated unpacked package from `extension/dist/package` in `chrome://extensions/` with Developer mode enabled. The build copies the Manifest V3 manifest, popup, and emitted scripts into a self-contained directory. Do not load the TypeScript source directory directly.

## Tests

Extension unit tests cover permission persistence, popup flows, extraction, and handshake behavior. Backend tests cover explicit authorization, CSRF, scopes, expiry, revocation, origin validation, and persistence. These tests do not replace real-browser verification. See [PR #74 E2E verification](verification/PR74_EXTENSION_E2E.md) for installed Ego Lite results and limitations.
