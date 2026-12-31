import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { AdapterRegistry } from '../src/adapters/index.js';
import { MockStreamingAdapter } from '../src/adapters/mock_adapter.js';
import { PermissionManager } from '../src/permissions.js';
import { SESSION_IDLE_MS, WatchedTracker } from '../src/watched_tracker.js';

const ORIGIN = 'http://mock-streaming.localhost:4173';
const MOVIE_URL = `${ORIGIN}/movie.html`;
const EPISODE_URL = `${ORIGIN}/episode.html`;
const PERMISSION = 'http://mock-streaming.localhost/*';
const CONSENT = 'wheretfdoiwatchit_site_opt_in:http://mock-streaming.localhost';
const DURATION = 1000;

const fixture = (name: string) =>
  fs.readFileSync(path.resolve(__dirname, '../fixtures/mock-streaming', name), 'utf-8');

const page = (html: string, position = 0, duration = DURATION) => {
  const doc = new DOMParser().parseFromString(html, 'text/html');
  const video = doc.querySelector('video');
  if (video) {
    Object.defineProperty(video, 'currentTime', { value: position, writable: true });
    Object.defineProperty(video, 'duration', { value: duration, writable: true });
  }
  return doc;
};

describe('mock adapter observation', () => {
  const adapter = new MockStreamingAdapter();
  const context = { sessionId: 'session-1', observedAtMs: 5000 };
  const observe = (doc: Document, url = MOVIE_URL) => adapter.observe(doc, new URL(url), context);

  it('returns exactly the contract fields for the film fixture', () => {
    expect(observe(page(fixture('movie.html'), 12.5, 60))).toEqual({
      adapterId: 'mock-streaming-adapter',
      adapterVersion: '1',
      providerTitleId: '1001',
      title: 'The Test Film',
      mediaType: 'movie',
      season: null,
      episode: null,
      positionSeconds: 12.5,
      durationSeconds: 60,
      observedAtMs: 5000,
      sessionId: 'session-1',
    });
  });

  it('reads season and episode from the series fixture', () => {
    expect(observe(page(fixture('episode.html')), EPISODE_URL))
      .toMatchObject({ providerTitleId: '1001', mediaType: 'tv', season: 2, episode: 3 });
  });

  it.each([0, NaN, Infinity])('reports duration %s as missing', (duration) => {
    expect(observe(page(fixture('movie.html'), 10, duration))?.durationSeconds).toBeNull();
  });

  it.each([
    ['no video', fixture('no-video.html')],
    ['no title', '<main data-provider-title-id="1"><video></video></main>'],
    ['two videos', fixture('movie.html') + '<video></video>'],
    ['an advert', fixture('movie.html') + '<div data-testid="advert"></div>'],
    ['an overlong title', fixture('movie.html').replace('The Test Film', 'x'.repeat(256))],
    ['a URL in the title', fixture('movie.html').replace('The Test Film', 'https://example.invalid/path')],
    ['an unmarked title', fixture('movie.html').replace('data-testid="media-title"', '')],
    ['two marked titles', fixture('movie.html') + '<h1 data-testid="media-title">Other</h1>'],
    ['broken markup', '<h1 <video <<'],
  ])('gives no observation for a page with %s', (_, html) => {
    expect(observe(page(html))).toBeNull();
  });

  it.each([NaN, -1])('gives no observation for position %s', (position) => {
    expect(observe(page(fixture('movie.html'), position))).toBeNull();
  });

  it.each(['S02', 'S1:E2-E3', 'S9007199254740993:E2'])('leaves the episode label %s unresolved', (label) => {
    const html = fixture('episode.html').replace('S02:E03', label);
    expect(observe(page(html), EPISODE_URL)).toMatchObject({ season: null, episode: null });
  });

  it('leaves conflicting page signals unresolved', () => {
    const twoIds = fixture('movie.html').replace('</main>', '<i data-provider-title-id="2"></i></main>');
    expect(observe(page(twoIds))?.providerTitleId).toBeNull();
    const twoEpisodes = fixture('episode.html').replace('</main>', '<i class="season-episode">S02:E04</i></main>');
    expect(observe(page(twoEpisodes), EPISODE_URL)).toMatchObject({ season: null, episode: null });
    expect(observe(page(fixture('episode.html')), `${ORIGIN}/movie/1001`)?.mediaType).toBe('unknown');
    expect(observe(page(fixture('movie.html')), `${ORIGIN}/tv/1001`)?.mediaType).toBe('unknown');
  });

  it('does not take a page with an episode label for a film', () => {
    const html = fixture('movie.html').replace('</main>', '<i class="season-episode">S1:E2-E3</i></main>');
    expect(observe(page(html))?.mediaType).toBe('unknown');
  });

  it('ignores unrelated headings before the marked title', () => {
    const html = fixture('movie.html').replace('<body>', '<body><h1>https://example.invalid/path</h1>');
    expect(observe(page(html))?.title).toBe('The Test Film');
  });

  it.each([
    ['<meta name="media-type" content="tv">', MOVIE_URL],
    ['<i class="episode-title">Pilot</i>', MOVIE_URL],
    ['<i data-testid="episode-title">Pilot</i>', MOVIE_URL],
    ['', EPISODE_URL],
  ])('rejects conflicting film evidence %s at %s', (extra, url) => {
    expect(observe(page(fixture('movie.html') + extra), url)?.mediaType).toBe('unknown');
  });
});

describe('WatchedTracker', () => {
  let clock: number;
  let sessions: number;
  let grants: Set<string>;
  let consent: Map<string, string>;
  let registry: AdapterRegistry;
  let tracker: WatchedTracker;
  const fetchFn = vi.fn();
  const set = vi.fn(async (key: string, value: string) => { consent.set(key, value); });
  const remove = vi.fn(async (key: string) => { consent.delete(key); });

  beforeEach(() => {
    clock = 1_000_000;
    sessions = 0;
    grants = new Set([PERMISSION]);
    consent = new Map([[CONSENT, 'granted']]);
    registry = new AdapterRegistry();
    registry.enableAdapter('mock-streaming-adapter');
    fetchFn.mockClear();
    vi.stubGlobal('fetch', fetchFn);
    tracker = new WatchedTracker({
      siteOrigin: ORIGIN,
      permissionManager: new PermissionManager({
        contains: async (perms) => !!perms.origins?.every((origin) => grants.has(origin)),
        request: async () => false,
        remove: async () => false,
      }, {
        get: async (key) => consent.get(key) ?? null,
        set, remove,
      }),
      adapterRegistry: registry,
      now: () => clock,
      newSessionId: () => `session-${++sessions}`,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  /** A new Document per call, as after a page reload. */
  const watch = async (from = 0, to = DURATION, name = 'movie.html') => {
    const doc = page(fixture(name));
    for (let position = from; position <= to; position += 10) {
      doc.querySelector('video')!.currentTime = position;
      expect(await tracker.sample(doc, `${ORIGIN}/${name}`)).toMatchObject(name === 'movie.html'
        ? { mediaType: 'movie', providerTitleId: '1001' }
        : { mediaType: 'tv', providerTitleId: '1001', season: 2, episode: 3 });
      clock += 10_000;
    }
  };

  const unreadableDocument = () => {
    const read = vi.fn(() => { throw new Error('page error'); });
    return { doc: { querySelector: read, querySelectorAll: read } as unknown as Document, read };
  };

  it('only proposes; confirming returns the event and sends nothing', async () => {
    await watch();
    const [proposal] = await tracker.pendingProposals();
    expect(proposal.title).toBe('The Test Film');
    expect(await tracker.pendingProposals()).toEqual([proposal]);
    expect(await tracker.confirm(proposal.eventKey)).toEqual({ ...proposal, action: 'watched' });
    expect(await tracker.confirm(proposal.eventKey)).toBeNull();
    expect(await tracker.pendingProposals()).toEqual([]);
    expect(fetchFn).not.toHaveBeenCalled();
    expect(set).not.toHaveBeenCalled();
    expect(remove).not.toHaveBeenCalled();
  });

  it('does not bring a rejected proposal back in the same session', async () => {
    await watch();
    const [{ eventKey }] = await tracker.pendingProposals();
    expect(await tracker.reject(eventKey)).toBe(true);
    await watch();
    expect(await tracker.pendingProposals()).toEqual([]);
    expect(await tracker.confirm(eventKey)).toBeNull();
  });

  it('undoes a confirmation with a retraction for the same key', async () => {
    await watch();
    const [proposal] = await tracker.pendingProposals();
    await tracker.confirm(proposal.eventKey);
    expect(await tracker.undo(proposal.eventKey)).toEqual({ ...proposal, action: 'retracted' });
    expect(await tracker.undo(proposal.eventKey)).toBeNull();
    await watch();
    expect(await tracker.pendingProposals()).toEqual([]);
  });

  it('ignores decisions about an unknown key', async () => {
    expect(await tracker.confirm('unknown')).toBeNull();
    expect(await tracker.reject('unknown')).toBe(false);
    expect(await tracker.undo('unknown')).toBeNull();
  });

  it('keeps the session across a page reload', async () => {
    await watch(0, 500);
    await watch(500, 900);
    expect(await tracker.pendingProposals()).toEqual([expect.objectContaining({ sessionId: 'session-1' })]);
  });

  it('keeps a film and a series with the same provider id apart', async () => {
    await watch(0, 500, 'movie.html');
    await watch(500, 1000, 'episode.html');
    expect(await tracker.pendingProposals()).toEqual([]);
    await watch(500, 1000);
    const [film] = await tracker.pendingProposals();
    expect(film.mediaType).toBe('movie');
    await watch(0, 500, 'episode.html');
    const both = await tracker.pendingProposals();
    expect(both.map(p => p.mediaType)).toEqual(['movie', 'tv']);
    expect(both[1].eventKey).not.toBe(film.eventKey);
  });

  it.each(['reject', 'confirm'] as const)('keeps breaks across %s and ignored episodes', async action => {
    await watch(0, 900, 'episode.html');
    await watch(0, 880);
    await watch(910, 910, 'episode.html');
    await watch(900, 900);
    const pending = await tracker.pendingProposals();
    expect(pending.map(p => p.mediaType)).toEqual(['tv']);
    expect(await tracker[action](pending[0].eventKey)).toBeTruthy();
    expect(await tracker.pendingProposals()).toEqual([]);
    await watch(920, 920, 'episode.html');
    await watch(920, 920);
    expect(await tracker.pendingProposals()).toEqual([]);
    await watch(930, 940);
    expect(await tracker.pendingProposals()).toHaveLength(1);
  });

  it('breaks continuity on a marked advert', async () => {
    await watch(0, 880);
    expect(await tracker.sample(page(fixture('movie.html') + '<i data-testid="advert"></i>'), MOVIE_URL)).toBeNull();
    clock += 10000;
    await watch(900, 900);
    expect(await tracker.pendingProposals()).toEqual([]);
  });

  it.each(['playing', 'paused', 'conflicting'])('retains evidence past 5000 samples while %s', async mode => {
    const doc = page(fixture('movie.html'));
    const base = await tracker.sample(doc, MOVIE_URL);
    let i = 0;
    vi.spyOn(MockStreamingAdapter.prototype, 'observe').mockImplementation((_doc, _url, context) => ({
      ...base!, ...context, title: mode === 'conflicting' && i === 1 ? 'Other' : base!.title,
      durationSeconds: mode === 'playing' ? 6000 : 1000,
      positionSeconds: mode === 'playing' ? i : Math.min(mode === 'paused' ? i : Math.max(0, i - 1100), 900),
    }));
    for (i = 1; i <= 6000; i++) {
      clock += 1000;
      await tracker.sample(doc, MOVIE_URL);
      if (i === 900 && mode === 'paused') expect(await tracker.pendingProposals()).toHaveLength(1);
    }
    expect(await tracker.pendingProposals()).toHaveLength(mode === 'conflicting' ? 0 : 1);
  });

  it('resets the session on elapsed clock regression', async () => {
    await watch();
    clock -= 20000;
    expect(await tracker.pendingProposals()).toEqual([]);
  });

  it('ignores wall clock jumps in both directions', async () => {
    tracker = new WatchedTracker({ siteOrigin: ORIGIN, adapterRegistry: registry, permissionManager: new PermissionManager() });
    vi.spyOn(PermissionManager.prototype, 'checkHostPermission').mockResolvedValue({ hasPermission: true, domain: ORIGIN });
    vi.spyOn(performance, 'now').mockImplementation(() => clock);
    const wall = vi.spyOn(Date, 'now');
    for (const jump of [0, SESSION_IDLE_MS * 2, -SESSION_IDLE_MS]) {
      wall.mockReturnValue(clock + jump);
      expect((await tracker.sample(page(fixture('movie.html')), MOVIE_URL))?.observedAtMs).toBe(clock);
      clock += 1000;
    }
  });

  it('starts a new session and forgets the old one after the idle limit', async () => {
    await watch();
    const [first] = await tracker.pendingProposals();
    await tracker.reject(first.eventKey);
    clock += SESSION_IDLE_MS;
    expect(await tracker.pendingProposals()).toEqual([]);
    await watch();
    const [second] = await tracker.pendingProposals();
    expect(second.sessionId).toBe('session-2');
    expect(second.eventKey).not.toBe(first.eventKey);
  });

  it.each<[string, () => void]>([
    ['host permission', () => grants.clear()],
    ['recorded consent', () => consent.clear()],
    ['the enabled adapter', () => registry.disableAdapter('mock-streaming-adapter')],
  ])('does not read the page without %s and forgets what it had', async (_, revoke) => {
    await watch();
    expect(await tracker.pendingProposals()).toHaveLength(1);
    revoke();
    const { doc, read } = unreadableDocument();
    expect(await tracker.sample(doc, MOVIE_URL)).toBeNull();
    expect(read).not.toHaveBeenCalled();
    grants.add(PERMISSION);
    consent.set(CONSENT, 'granted');
    registry.enableAdapter('mock-streaming-adapter');
    expect(await tracker.pendingProposals()).toEqual([]);
  });

  it('does not read the page when stopped while a sample is waiting for permission', async () => {
    const { doc, read } = unreadableDocument();
    const sample = tracker.sample(doc, MOVIE_URL);
    tracker.stop();
    expect(await sample).toBeNull();
    expect(read).not.toHaveBeenCalled();
  });

  it('does not confirm a proposal after revocation', async () => {
    await watch();
    const [{ eventKey }] = await tracker.pendingProposals();
    grants.clear();
    expect(await tracker.confirm(eventKey)).toBeNull();
  });

  const deferPermission = () => {
    let allow!: () => void;
    vi.spyOn(PermissionManager.prototype, 'checkHostPermission').mockImplementationOnce(() =>
      new Promise(resolve => { allow = () => resolve({ hasPermission: true, domain: ORIGIN }); }));
    return () => allow();
  };

  it('cancels after the gate resumes but before the page read', async () => {
    const allow = deferPermission();
    const { doc, read } = unreadableDocument();
    const sample = tracker.sample(doc, MOVIE_URL);
    allow();
    queueMicrotask(() => tracker.stop());
    expect(await sample).toBeNull();
    expect(read).not.toHaveBeenCalled();
  });

  it('cancels confirmation during a deferred check', async () => {
    await watch();
    const [proposal] = await tracker.pendingProposals();
    const allow = deferPermission();
    const event = tracker.confirm(proposal.eventKey);
    tracker.stop();
    allow();
    expect(await event).toBeNull();
  });

  it.each(['adapter', 'permission'])('clears state when the %s check throws', async source => {
    await watch();
    const [{ eventKey }] = await tracker.pendingProposals();
    const failure = source === 'adapter'
      ? vi.spyOn(MockStreamingAdapter.prototype, 'canHandle').mockImplementation(() => { throw Error(); })
      : vi.spyOn(PermissionManager.prototype, 'checkHostPermission').mockRejectedValue(Error());
    expect(await tracker.confirm(eventKey)).toBeNull();
    expect(await tracker.reject(eventKey)).toBe(false);
    expect(await tracker.pendingProposals()).toEqual([]);
    failure.mockRestore();
    expect(await tracker.pendingProposals()).toEqual([]);
  });

  it('fails closed on another site, a bad URL and an adapter exception', async () => {
    const other = unreadableDocument();
    expect(await tracker.sample(other.doc, 'http://other.localhost/movie.html')).toBeNull();
    expect(await tracker.sample(other.doc, 'not a url')).toBeNull();
    expect(other.read).not.toHaveBeenCalled();
    const broken = unreadableDocument();
    expect(await tracker.sample(broken.doc, MOVIE_URL)).toBeNull();
    expect(broken.read).toHaveBeenCalled();
    await watch();
    expect(await tracker.pendingProposals()).toHaveLength(1);
  });
});
