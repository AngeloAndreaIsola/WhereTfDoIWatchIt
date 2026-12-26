import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { PopupController, bootstrapPopup, updatePopupUI } from '../src/popup.js';
import { HandshakeClient, MemoryStorageAdapter } from '../src/handshake.js';
import { PermissionManager, PermissionsAPI } from '../src/permissions.js';
import { AdapterRegistry } from '../src/adapters/index.js';
import { extractMetadataFromTabDocument } from '../src/content_extractor.js';
import type { DetectedMetadata } from '../src/types.js';
import { MOCK_MOVIE_PAGE, MOCK_SERIES_EPISODE_PAGE } from './fixtures/mock_pages.js';
import fs from 'node:fs';
import path from 'node:path';

describe('Popup Opt-In and Controller Workflow', () => {
  let storage: MemoryStorageAdapter;
  let grantedOrigins: Set<string>;
  let mockApi: PermissionsAPI;
  let permissionManager: PermissionManager;
  let handshakeClient: HandshakeClient;
  let adapterRegistry: AdapterRegistry;
  let controller: PopupController;

  beforeEach(() => {
    storage = new MemoryStorageAdapter();
    grantedOrigins = new Set<string>();

    mockApi = {
      contains: async (perms) => perms.origins?.every((o) => grantedOrigins.has(o)) ?? false,
      request: async (perms) => {
        perms.origins?.forEach((o) => grantedOrigins.add(o));
        return true;
      },
      remove: async (perms) => {
        perms.origins?.forEach((o) => grantedOrigins.delete(o));
        return true;
      },
    };

    permissionManager = new PermissionManager(mockApi);
    handshakeClient = new HandshakeClient({
      localAppOrigin: 'http://localhost:3001',
      storage,
    });
    adapterRegistry = new AdapterRegistry();

    controller = new PopupController({
      handshakeClient,
      permissionManager,
      adapterRegistry,
    });
  });

  it('initializes popup state and reflects permission absence', async () => {
    await controller.init('https://mock-streaming.localhost/movie/inception');
    const state = controller.getState();
    expect(state.currentUrl).toBe('https://mock-streaming.localhost/movie/inception');
    expect(state.hasHostPermission).toBe(false);
    expect(state.isAdapterEnabled).toBe(false);
    expect(state.detectedMetadata).toBeNull();
  });

  it('does not request host permission for a site without an installed adapter', async () => {
    const request = vi.spyOn(mockApi, 'request');
    const url = 'http://unsupported.localhost:4173/';
    await controller.init(url);

    expect(controller.getState().isSupportedSite).toBe(false);
    expect(await controller.requestOptIn(url)).toBe(false);
    expect(request).not.toHaveBeenCalled();
    expect(controller.getState().statusMessage).toContain('not supported');
  });

  it('requests host opt-in permission and enables adapter upon user approval', async () => {
    const url = 'https://mock-streaming.localhost/movie/inception';
    await controller.init(url);

    const granted = await controller.requestOptIn(url);
    expect(granted).toBe(true);

    const state = controller.getState();
    expect(state.hasHostPermission).toBe(true);
    expect(state.isAdapterEnabled).toBe(true);
    expect(state.statusMessage).toContain('Host permission granted');
  });

  it('revokes opt-in permission and disables adapter cleanly', async () => {
    const url = 'https://mock-streaming.localhost/movie/inception';
    await controller.init(url);
    await controller.requestOptIn(url);

    const revoked = await controller.revokeOptIn(url);
    expect(revoked).toBe(true);

    const state = controller.getState();
    expect(state.hasHostPermission).toBe(false);
    expect(state.isAdapterEnabled).toBe(false);
    expect(state.statusMessage).toContain('Host permission revoked');
  });

  it('restores the explicit site opt-in and adapter after popup closure and reopening', async () => {
    const values = new Map<string, string>();
    const consentStorage = {
      get: async (key: string) => values.get(key) ?? null,
      set: async (key: string, value: string) => { values.set(key, value); },
      remove: async (key: string) => { values.delete(key); },
    };
    const url = 'http://mock-streaming.localhost:4173/movie/inception';
    const origins = new Set<string>();
    const api: PermissionsAPI = {
      contains: async (perms) => perms.origins?.every((origin) => origins.has(origin)) ?? false,
      request: async (perms) => { perms.origins?.forEach((origin) => origins.add(origin)); return true; },
      remove: async (perms) => { perms.origins?.forEach((origin) => origins.delete(origin)); return true; },
    };
    const first = new PopupController({
      handshakeClient,
      permissionManager: new PermissionManager(api, consentStorage),
      adapterRegistry: new AdapterRegistry(),
    });
    await first.init(url);
    await first.requestOptIn(url);

    const reopened = new PopupController({
      handshakeClient,
      permissionManager: new PermissionManager(api, consentStorage),
      adapterRegistry: new AdapterRegistry(),
    });
    await reopened.init(url);
    expect(reopened.getState().hasHostPermission).toBe(true);
    expect(reopened.getState().isAdapterEnabled).toBe(true);
    expect((await reopened.detectActiveTabTitle(new DOMParser().parseFromString(MOCK_MOVIE_PAGE, 'text/html')))?.title).toBe('Inception');
  });

  it('extracts metadata only when host permission is granted', async () => {
    const url = 'https://mock-streaming.localhost/movie/inception';
    const siteDoc = new DOMParser().parseFromString(MOCK_MOVIE_PAGE, 'text/html');

    // Without permission -> blocked
    await controller.init(url);
    const resultBlocked = await controller.detectActiveTabTitle(siteDoc);
    expect(resultBlocked).toBeNull();
    expect(controller.getState().statusMessage).toContain('Permission not granted');

    // Grant permission
    await controller.requestOptIn(url);
    const resultAllowed = await controller.detectActiveTabTitle(siteDoc);
    expect(resultAllowed).not.toBeNull();
    expect(resultAllowed?.title).toBe('Inception');
  });

  describe('DOM Integration and UI Wiring with Distinct Popup vs Active Page DOM', () => {
    let popupDoc: Document;

    beforeEach(() => {
      const htmlPath = path.resolve(__dirname, '../popup.html');
      let htmlContent = fs.readFileSync(htmlPath, 'utf-8');
      // Strip script tag during DOM test so happy-dom doesn't try to fetch non-existent server script
      htmlContent = htmlContent.replace(/<script[\s\S]*?<\/script>/gi, '');
      popupDoc = new DOMParser().parseFromString(htmlContent, 'text/html');
    });

    it('renders initial state with disabled detection button and disconnected badges', async () => {
      await bootstrapPopup(popupDoc, controller);

      const permBadge = popupDoc.getElementById('permission-badge')!;
      const handshakeBadge = popupDoc.getElementById('handshake-badge')!;
      const btnDetect = popupDoc.getElementById('btn-detect-title') as HTMLButtonElement;
      const btnSend = popupDoc.getElementById('btn-send-app') as HTMLButtonElement;

      expect(permBadge.textContent).toBe('Not Granted');
      expect(handshakeBadge.textContent).toBe('Disconnected');
      expect(btnDetect.disabled).toBe(true);
      expect(btnSend.disabled).toBe(true);
      expect(controller.getState().currentUrl).toBeNull();
      expect(controller.getState().isSupportedSite).toBe(false);
      expect(popupDoc.getElementById('status-message')?.textContent).toContain('Could not read the active tab URL');
    });

    it('restores app connection state when the active tab URL is unavailable', async () => {
      await storage.set('wheretfdoiwatchit_capability_token', JSON.stringify({
        token: 'test-capability-token',
        expiresAt: Date.now() + 60_000,
        scopes: ['title:send'],
        origin: 'chrome-extension://test-extension-id',
      }));
      await bootstrapPopup(popupDoc, controller);

      expect(controller.getState().isHandshakeActive).toBe(true);
      expect((popupDoc.getElementById('handshake-badge') as HTMLElement).textContent).toBe('Connected');
      expect((popupDoc.getElementById('btn-request-permission') as HTMLButtonElement).disabled).toBe(true);
    });

    it('handles an unavailable active browser window without an unhandled query error', async () => {
      const originalChrome = (globalThis as any).chrome;
      (globalThis as any).chrome = {
        tabs: { query: vi.fn(async () => { throw new Error('Could not find an active browser window.'); }) },
      };
      try {
        await expect(bootstrapPopup(popupDoc, controller)).resolves.toBe(controller);
        expect(controller.getState().currentUrl).toBeNull();
        expect((popupDoc.getElementById('btn-request-permission') as HTMLButtonElement).disabled).toBe(true);
        expect(popupDoc.getElementById('status-message')?.textContent).toContain('Could not read the active tab URL');
      } finally {
        (globalThis as any).chrome = originalChrome;
      }
    });

    it('shows unsupported sites without offering a host permission prompt', async () => {
      await controller.init('http://unsupported.localhost:4173/');
      updatePopupUI(popupDoc, controller);

      const btnPerm = popupDoc.getElementById('btn-request-permission') as HTMLButtonElement;
      const btnDetect = popupDoc.getElementById('btn-detect-title') as HTMLButtonElement;
      expect(btnPerm.disabled).toBe(true);
      expect(btnPerm.textContent).toBe('Unsupported Site');
      expect(btnDetect.disabled).toBe(true);
      expect(popupDoc.getElementById('status-message')?.textContent).toContain('not supported');
    });

    it('toggles permission button click and enables detection', async () => {
      await bootstrapPopup(popupDoc, controller, undefined, {
        id: 42,
        url: 'http://mock-streaming.localhost:4173/movie.html',
      });

      const btnPerm = popupDoc.getElementById('btn-request-permission') as HTMLButtonElement;
      const permBadge = popupDoc.getElementById('permission-badge')!;
      const btnDetect = popupDoc.getElementById('btn-detect-title') as HTMLButtonElement;

      // Click grant permission
      btnPerm.click();
      await new Promise((r) => setTimeout(r, 10));

      expect(permBadge.textContent).toBe('Granted');
      expect(btnDetect.disabled).toBe(false);
      expect(btnPerm.textContent).toBe('Revoke Permission For This Site');

      // Click again to revoke
      btnPerm.click();
      await new Promise((r) => setTimeout(r, 10));

      expect(permBadge.textContent).toBe('Not Granted');
      expect(btnDetect.disabled).toBe(true);
      expect(btnPerm.textContent).toBe('Grant Permission For This Site');
    });

    it('extracts metadata from active streaming tab document (NOT popup DOM) and renders details', async () => {
      // Mock active streaming page document (completely separate from popupDoc)
      const activeStreamingDoc = new DOMParser().parseFromString(MOCK_SERIES_EPISODE_PAGE, 'text/html');

      // Bootstrap popup with active streaming document passed as active tab fallback
      await bootstrapPopup(popupDoc, controller, activeStreamingDoc, {
        id: 42,
        url: 'http://mock-streaming.localhost:4173/episode.html',
      });

      // Grant permission
      const btnPerm = popupDoc.getElementById('btn-request-permission') as HTMLButtonElement;
      btnPerm.click();
      await new Promise((r) => setTimeout(r, 10));

      // Trigger detection
      const btnDetect = popupDoc.getElementById('btn-detect-title') as HTMLButtonElement;
      btnDetect.click();
      await new Promise((r) => setTimeout(r, 10));

      const metaContainer = popupDoc.getElementById('metadata-container')!;
      const metaTitle = popupDoc.getElementById('meta-title')!;
      const metaDetails = popupDoc.getElementById('meta-details')!;

      // Verified extracted from activeStreamingDoc, not popupDoc
      expect(metaContainer.style.display).toBe('block');
      expect(metaTitle.textContent).toBe('Breaking Bad');
      expect(metaDetails.textContent).toContain('TV');
      expect(metaDetails.textContent).toContain('S5:E14');
    });

    it('supports tab script executor delegation for in-browser tab isolation', async () => {
      const mockScriptExecutor = vi.fn(async (tabId: number, urlStr: string) => {
        return {
          title: 'Remote Streaming Title',
          contentType: 'movie' as const,
          year: 2024,
          sourceUrl: urlStr,
          siteAdapterId: 'mock-streaming-adapter',
          detectedAt: new Date().toISOString(),
        };
      });

      const delegatedController = new PopupController({
        handshakeClient,
        permissionManager,
        adapterRegistry,
        scriptExecutor: mockScriptExecutor,
      });

      await bootstrapPopup(popupDoc, delegatedController, undefined, {
        id: 42,
        url: 'https://mock-streaming.localhost/watch/remote',
      });

      // Grant permission
      const btnPerm = popupDoc.getElementById('btn-request-permission') as HTMLButtonElement;
      btnPerm.click();
      await new Promise((r) => setTimeout(r, 10));

      // Set activeTabId on state to simulate real browser active tab
      await delegatedController.init('https://mock-streaming.localhost/watch/remote', 42);

      const btnDetect = popupDoc.getElementById('btn-detect-title') as HTMLButtonElement;
      btnDetect.click();
      await new Promise((r) => setTimeout(r, 10));

      expect(mockScriptExecutor).toHaveBeenCalledWith(42, 'https://mock-streaming.localhost/watch/remote');
      const metaTitle = popupDoc.getElementById('meta-title')!;
      expect(metaTitle.textContent).toBe('Remote Streaming Title');
    });

    it('shows the user approval handoff when connecting to the local app', async () => {
      const originalChrome = (globalThis as any).chrome;
      const createTab = vi.fn(async () => ({ id: 88 }));
      (globalThis as any).chrome = { tabs: { create: createTab } };
      const fetchFn: typeof fetch = vi.fn(async (input: RequestInfo | URL) => {
        if (input.toString().endsWith('/handshake/init')) {
          return new Response(JSON.stringify({
            challengeId: '65b27100-550a-4500-a5a7-c5d785ab8d7f',
            serverNonce: 'server-nonce',
            authorizationUrl: 'http://localhost:3001/api/extension/authorize/65b27100-550a-4500-a5a7-c5d785ab8d7f/',
          }), { status: 200 });
        }
        return new Response('not approved', { status: 409 });
      });
      const appHandshake = new HandshakeClient({ localAppOrigin: 'http://localhost:3001', storage, fetchFn });
      const appController = new PopupController({
        handshakeClient: appHandshake,
        permissionManager: new PermissionManager(mockApi),
        adapterRegistry: new AdapterRegistry(),
      });

      try {
        await appController.init('http://mock-streaming.localhost:4173/movie/inception');
        expect(await appController.connectApp()).toBe(false);
        expect(createTab).toHaveBeenCalledWith({
          url: 'http://localhost:3001/api/extension/authorize/65b27100-550a-4500-a5a7-c5d785ab8d7f/',
        });
        expect(appController.getState().hasPendingHandshake).toBe(true);
        expect(appController.getState().statusMessage).toContain('Approve access');
        expect(await appController.connectApp()).toBe(false);
        expect(appController.getState().statusMessage).toContain('409');
      } finally {
        (globalThis as any).chrome = originalChrome;
      }
    });
  });
});

/** A1 adversarial synthetic browser: actual PopupController, real PermissionManager and
 * HandshakeClient; no site, server, or real browser access. Captured injection func
 * is invoked against a synthetic document, not provider pages or the popup DOM. */
describe('A1 explicit-send target and consent freshness', () => {
  const mockUrl = 'http://mock-streaming.localhost:4173/movie/inception';
  const sitePattern = 'http://mock-streaming.localhost/*';
  const appPattern = 'http://localhost/*';
  const siteConsent = 'wheretfdoiwatchit_site_opt_in:http://mock-streaming.localhost';
  const tokenKey = 'wheretfdoiwatchit_capability_token';
  const gate = <T,>() => {
    let release!: (value: T) => void;
    const promise = new Promise<T>((resolve) => { release = resolve; });
    return { promise, release };
  };
  const event = () => {
    const listeners = new Set<(...args: any[]) => void>();
    return {
      addListener: (fn: (...args: any[]) => void) => { listeners.add(fn); },
      removeListener: (fn: (...args: any[]) => void) => { listeners.delete(fn); },
      emit: (...args: any[]) => { for (const fn of [...listeners]) fn(...args); },
      count: () => listeners.size,
    };
  };

  const activeControllers: PopupController[] = [];
  async function setup() {
    const storage = new MemoryStorageAdapter();
    const values = new Map<string, string>();
    const grants = new Set<string>();
    const trace: string[] = [];
    const permissionRemoved = event();
    const storageChanged = event();
    const activated = event();
    const updated = event();
    const removed = event();
    const target = { id: 42, url: mockUrl, documentId: 'document-a', frameId: 0 };
    let injectedTitle = 'Inception';
    let injectedDocument: Document | undefined;
    let omitDocumentId = false;
    let doubleResult = false;
    const query = vi.fn(async () => {
      trace.push('query');
      return [{ id: target.id, url: target.url, active: true, windowId: 1 }];
    });
    const executeScript = vi.fn(async (options: any) => {
      trace.push('inject');
      const doc = injectedDocument ?? new DOMParser().parseFromString('<h1>' + injectedTitle + '</h1>', 'text/html');
      const location = new URL(target.url);
      // Execute the actual supplied function in a synthetic target DOM; no result stub.
      const result = new Function('document', 'location', 'args',
        'return (' + options.func.toString() + ')(...args);')(doc, location, options.args ?? []);
      const row = { frameId: target.frameId, ...(omitDocumentId ? {} : { documentId: target.documentId }), result };
      return doubleResult ? [row, row] : [row];
    });
    const api = {
      contains: vi.fn(async (perms: chrome.permissions.Permissions) => {
        trace.push('contains:' + (perms.origins ?? []).join(','));
        return perms.origins?.every((origin) => grants.has(origin)) ?? false;
      }),
      request: vi.fn(async (perms: chrome.permissions.Permissions) => {
        perms.origins?.forEach((origin) => grants.add(origin)); return true;
      }),
      remove: vi.fn(async (perms: chrome.permissions.Permissions) => {
        perms.origins?.forEach((origin) => grants.delete(origin));
        permissionRemoved.emit(perms); return true;
      }),
      onRemoved: permissionRemoved,
    };
    vi.stubGlobal('chrome', {
      tabs: { query, onActivated: activated, onUpdated: updated, onRemoved: removed },
      scripting: { executeScript },
      permissions: api,
      storage: {
        local: {
          get: async (key: string) => {
            trace.push('consent:' + key);
            return { [key]: values.get(key) };
          },
          set: async (record: Record<string, string>) => {
            for (const [key, value] of Object.entries(record)) values.set(key, value);
          },
          remove: async (key: string) => { values.delete(key); },
        },
        onChanged: storageChanged,
      },
    });
    const fetchFn = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = input.toString();
      if (url.endsWith('/api/extension/titles/ingest')) {
        trace.push('ingest');
        return new Response(JSON.stringify({ success: true, message: 'Ingested' }), { status: 200 });
      }
      if (url.endsWith('/api/extension/handshake/revoke')) {
        return new Response(JSON.stringify({ revoked: true }), { status: 200 });
      }
      throw new Error('Unexpected synthetic fetch endpoint: ' + url);
    });
    const handshake = new HandshakeClient({ localAppOrigin: 'http://localhost:3001', storage, fetchFn });
    const permission = new PermissionManager();
    const controller = new PopupController({ handshakeClient: handshake, permissionManager: permission, adapterRegistry: new AdapterRegistry() });
    await storage.set(tokenKey, JSON.stringify({
      token: 'synthetic-a', issuedAt: Date.now(), expiresAt: Date.now() + 60_000,
      scopes: ['title:send'], origin: 'http://localhost:3001',
    }));
    await permission.requestHostPermission(mockUrl);
    await permission.requestHostPermission('http://localhost:3001/');
    const doc = new DOMParser().parseFromString(fs.readFileSync(path.resolve(__dirname, '../popup.html'), 'utf8')
      .replace(/<script[\s\S]*?<\/script>/gi, ''), 'text/html');
    await bootstrapPopup(doc, controller);
    activeControllers.push(controller);
    const ingestCalls = () => fetchFn.mock.calls.filter(([url]) => url.toString().endsWith('/api/extension/titles/ingest'));
    const detect = async () => {
      const result = await controller.detectActiveTabTitle();
      expect(result?.title).toBe(injectedTitle);
      expect(executeScript).toHaveBeenCalled();
      return result;
    };
    const refusal = async (send: Promise<{ success: boolean; message: string }>) => {
      const result = await send.catch(() => ({ success: false, message: 'refused' }));
      expect(ingestCalls()).toHaveLength(0);
      expect(result.success).toBe(false);
      expect(controller.getState().detectedMetadata).toBeNull();
      updatePopupUI(doc, controller);
      expect((doc.getElementById('btn-send-app') as HTMLButtonElement).disabled).toBe(true);
    };
    return { storage, values, grants, target, trace, query, executeScript, api, permissionRemoved, storageChanged,
      activated, updated, removed, fetchFn, handshake, permission, controller, doc, ingestCalls, detect, refusal,
      setDocument: (value: Document) => { injectedDocument = value; },
      setTitle: (value: string) => { injectedTitle = value; }, omitId: () => { omitDocumentId = true; },
      duplicateResult: () => { doubleResult = true; } };
  }

  afterEach(() => { for (const controller of activeControllers.splice(0)) controller.dispose(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  it('unchanged active document with explicit opt-in sends exactly once from real popup clicks', async () => {
    const h = await setup();
    const detected = gate<void>();
    const originalDetect = h.controller.detectActiveTabTitle.bind(h.controller);
    const detectSpy = vi.spyOn(h.controller, 'detectActiveTabTitle').mockImplementation(async (...args) => {
      try { return await originalDetect(...args); } finally { detected.release(); }
    });
    (h.doc.getElementById('btn-detect-title') as HTMLButtonElement).click();
    await detected.promise;
    // Allow the existing click handler's continuation to paint the response.
    await Promise.resolve();
    expect(detectSpy).toHaveBeenCalledTimes(1);
    expect(h.executeScript.mock.calls[0][0].target.tabId).toBe(42);
    expect(h.executeScript.mock.calls[0][0].target.frameIds).toEqual([0]);
    expect(h.controller.getState().detectedMetadata?.title).toBe('Inception');
    const sent = gate<void>();
    const originalSend = h.controller.sendDetectedTitle.bind(h.controller);
    vi.spyOn(h.controller, 'sendDetectedTitle').mockImplementation(async () => {
      try { return await originalSend(); } finally { sent.release(); }
    });
    (h.doc.getElementById('btn-send-app') as HTMLButtonElement).click();
    await sent.promise;
    expect(h.ingestCalls()).toHaveLength(1);
    const [url, options] = h.ingestCalls()[0];
    expect(url.toString()).toBe('http://localhost:3001/api/extension/titles/ingest');
    expect(options?.credentials).toBe('omit');
    expect((options?.headers as Record<string, string>).Authorization).toBe('Bearer synthetic-a');
    expect(JSON.parse(options?.body as string)).toMatchObject({ title: 'Inception', sourceUrl: mockUrl });
  });

  it('valid send rechecks actual tab and persisted site/app consent after stored token retrieval', async () => {
    const h = await setup();
    await h.detect();
    const original = h.storage.get.bind(h.storage);
    vi.spyOn(h.storage, 'get').mockImplementation(async (key) => {
      const result = await original(key);
      if (key === tokenKey) h.trace.push('token-read');
      return result;
    });
    h.trace.length = 0;
    expect((await h.controller.sendDetectedTitle()).success).toBe(true);
    expect(h.ingestCalls()).toHaveLength(1);
    const beforeFetch = h.trace.slice(h.trace.indexOf('token-read') + 1, h.trace.indexOf('ingest'));
    expect(beforeFetch).toContain('query');
    expect(beforeFetch).toContain('inject');
    expect(beforeFetch).toContain('contains:' + sitePattern);
    expect(beforeFetch).toContain('contains:' + appPattern);
    expect(beforeFetch).toContain('consent:' + siteConsent);
    expect(beforeFetch).toContain('consent:wheretfdoiwatchit_site_opt_in:http://localhost');
  });

  it.each([
    ['same URL reload has different documentId', (h: Awaited<ReturnType<typeof setup>>) => { h.target.documentId = 'document-b'; }],
    ['same document SPA path changed', (h: Awaited<ReturnType<typeof setup>>) => { h.target.url = mockUrl + '/other'; }],
    ['same document query changed', (h: Awaited<ReturnType<typeof setup>>) => { h.target.url = mockUrl + '?episode=2'; }],
    ['same document hash changed', (h: Awaited<ReturnType<typeof setup>>) => { h.target.url = mockUrl + '#next'; }],
    ['different active tab', (h: Awaited<ReturnType<typeof setup>>) => { h.target.id = 99; }],
    ['missing current tab', (h: Awaited<ReturnType<typeof setup>>) => { h.query.mockResolvedValueOnce([]); }],
  ] as const)('refuses stale target: %s', async (_label, mutate) => {
    const h = await setup();
    await h.detect();
    mutate(h);
    await h.refusal(h.controller.sendDetectedTitle());
  });

  it.each([
    ['missing documentId', (h: Awaited<ReturnType<typeof setup>>) => h.omitId()],
    ['wrong frame', (h: Awaited<ReturnType<typeof setup>>) => { h.target.frameId = 2; }],
    ['ambiguous duplicate results', (h: Awaited<ReturnType<typeof setup>>) => h.duplicateResult()],
  ] as const)('does not make incomplete injection identity sendable: %s', async (_label, mutate) => {
    const h = await setup();
    mutate(h);
    await h.controller.detectActiveTabTitle();
    await h.refusal(h.controller.sendDetectedTitle());
  });

  it.each([
    ['site permission', (h: Awaited<ReturnType<typeof setup>>) => { h.grants.delete(sitePattern); }],
    ['persisted site consent', (h: Awaited<ReturnType<typeof setup>>) => { h.values.delete(siteConsent); }],
    ['local app permission', (h: Awaited<ReturnType<typeof setup>>) => { h.grants.delete(appPattern); }],
  ] as const)('refuses lost %s during stored token read', async (_label, mutate) => {
    const h = await setup();
    await h.detect();
    const entered = gate<void>();
    const resume = gate<void>();
    const original = h.storage.get.bind(h.storage);
    vi.spyOn(h.storage, 'get').mockImplementationOnce(async (key) => {
      const value = await original(key);
      expect(key).toBe(tokenKey);
      entered.release();
      await resume.promise;
      return value;
    });
    const sending = h.controller.sendDetectedTitle();
    await entered.promise;
    mutate(h);
    expect(h.ingestCalls()).toHaveLength(0);
    resume.release();
    await h.refusal(sending);
  });

  it('blocks dispatch when actual token retrieval has completed but observed revoke precedes continuation', async () => {
    const h = await setup();
    await h.detect();
    const original = h.handshake.getStoredToken.bind(h.handshake);
    const retrieved = gate<void>();
    const resume = gate<void>();
    vi.spyOn(h.handshake, 'getStoredToken').mockImplementationOnce(async () => {
      const token = await original();
      expect(token?.token).toBe('synthetic-a');
      retrieved.release();
      await resume.promise;
      return token;
    });
    const sending = h.controller.sendDetectedTitle();
    await retrieved.promise;
    expect(await h.controller.revokeOptIn(mockUrl)).toBe(true);
    expect(h.ingestCalls()).toHaveLength(0);
    resume.release();
    await h.refusal(sending);
  });

  it('observed permission removal then restoration does not resurrect cached detection', async () => {
    const h = await setup();
    await h.detect();
    h.grants.delete(sitePattern);
    h.permissionRemoved.emit({ origins: [sitePattern] });
    h.grants.add(sitePattern);
    await h.refusal(h.controller.sendDetectedTitle());
  });

  it('synchronously invalidates on revoke intent even while removal fails asynchronously', async () => {
    const h = await setup();
    await h.detect();
    const entered = gate<void>();
    const resume = gate<void>();
    h.api.remove.mockImplementationOnce(async () => {
      entered.release();
      await resume.promise;
      throw new Error('synthetic permission removal failed');
    });
    const revoking = h.controller.revokeOptIn(mockUrl);
    await entered.promise;
    const send = h.controller.sendDetectedTitle();
    resume.release();
    expect(await revoking).toBe(false);
    await h.refusal(send);
  });

  it.each(['reinit', 'revoke', 'disconnect'] as const)('late actual injection cannot resurrect detection after %s', async (kind) => {
    const h = await setup();
    const entered = gate<void>();
    const resume = gate<void>();
    const original = h.executeScript.getMockImplementation()!;
    h.executeScript.mockImplementationOnce(async (options) => {
      const result = await original(options);
      entered.release();
      await resume.promise;
      return result;
    });
    const pending = h.controller.detectActiveTabTitle();
    await entered.promise;
    if (kind === 'reinit') await h.controller.init(mockUrl, 42);
    else if (kind === 'revoke') await h.controller.revokeOptIn(mockUrl);
    else await h.controller.disconnectApp();
    resume.release();
    await pending;
    expect(h.controller.getState().detectedMetadata).toBeNull();
    expect(h.ingestCalls()).toHaveLength(0);
  });

  it('older actual extraction result cannot overwrite the newer detection', async () => {
    const h = await setup();
    const entered = gate<void>();
    const resume = gate<void>();
    const original = h.executeScript.getMockImplementation()!;
    h.executeScript.mockImplementationOnce(async (options) => {
      const result = await original(options);
      entered.release();
      await resume.promise;
      return result;
    });
    const old = h.controller.detectActiveTabTitle();
    await entered.promise;
    h.setTitle('Newer movie');
    await h.detect();
    resume.release();
    await old;
    expect(h.controller.getState().detectedMetadata?.title).toBe('Newer movie');
    expect(h.ingestCalls()).toHaveLength(0);
  });

  it('duplicate send while first request pending dispatches at most one ingest', async () => {
    const h = await setup();
    await h.detect();
    const entered = gate<void>();
    const resume = gate<void>();
    h.fetchFn.mockImplementationOnce(async () => {
      entered.release();
      await resume.promise;
      return new Response(JSON.stringify({ success: true, message: 'Ingested' }), { status: 200 });
    });
    const first = h.controller.sendDetectedTitle();
    await entered.promise;
    // Do not assume refusal is synchronous or that a coalesced promise resolves first.
    const second = h.controller.sendDetectedTitle().catch(() => ({ success: false }));
    resume.release();
    await Promise.all([first, second]);
    expect(h.ingestCalls()).toHaveLength(1);
  });

  it('missing scripting or tabs API after detection cannot authorize send', async () => {
    const h = await setup();
    await h.detect();
    (globalThis as any).chrome.scripting = undefined;
    (globalThis as any).chrome.tabs.query = undefined;
    await h.refusal(h.controller.sendDetectedTitle());
  });

  it('already dispatched send does not overwrite status of newer detection or retry', async () => {
    const h = await setup();
    await h.detect();
    updatePopupUI(h.doc, h.controller);
    const entered = gate<void>();
    const resume = gate<void>();
    const sent = gate<void>();
    h.fetchFn.mockImplementationOnce(async () => {
      entered.release();
      await resume.promise;
      return new Response(JSON.stringify({ success: true, message: 'Old request completed' }), { status: 200 });
    });
    const realSend = h.controller.sendDetectedTitle.bind(h.controller);
    vi.spyOn(h.controller, 'sendDetectedTitle').mockImplementation(async () => {
      try { return await realSend(); } finally { sent.release(); }
    });
    (h.doc.getElementById('btn-send-app') as HTMLButtonElement).click();
    await entered.promise;
    h.setTitle('Newer movie');
    await h.detect();
    updatePopupUI(h.doc, h.controller);
    resume.release();
    await sent.promise;
    await Promise.resolve();
    expect(h.ingestCalls()).toHaveLength(1);
    expect(h.controller.getState().detectedMetadata?.title).toBe('Newer movie');
    expect(h.doc.getElementById('status-message')?.textContent).toContain('Newer movie');
  });

  it('offline explicit document fallback may preview but not authorize ingest', async () => {
    const h = await setup();
    // Retain fake consent storage but remove the browser execution API.
    (globalThis as any).chrome.scripting = undefined;
    await h.controller.init(mockUrl, null);
    const fallback = new DOMParser().parseFromString('<h1>Preview</h1>', 'text/html');
    expect((await h.controller.detectActiveTabTitle(fallback))?.title).toBe('Preview');
    const send = await h.controller.sendDetectedTitle().catch(() => ({ success: false }));
    expect(h.ingestCalls()).toHaveLength(0);
    expect(send.success).toBe(false);
  });
  it('positive async admission resolves before synchronous observed invalidation and fetch continuation', async () => {
    const h = await setup();
    await h.detect();
    const actual = h.handshake.sendMetadata.bind(h.handshake);
    let positiveResolved = false;
    let invalidated = false;
    let admissionCalls = 0;
    vi.spyOn(h.handshake, 'sendMetadata').mockImplementationOnce((metadata, admission) =>
      actual(metadata, { ...admission, admit: () => {
        const admitted = admission.admit();
        admissionCalls++;
        if (admissionCalls === 1) return admitted;
        // Install this reaction before HandshakeClient awaits the very same promise.
        admitted.then((positive) => {
          positiveResolved = positive && admission.isCurrent();
          h.activated.emit({ tabId: 99, windowId: 1 });
          invalidated = !admission.isCurrent();
        });
        return admitted;
      } }));
    await h.refusal(h.controller.sendDetectedTitle());
    expect(admissionCalls).toBe(2);
    expect(positiveResolved).toBe(true);
    expect(invalidated).toBe(true);
  });

  it.each(['browser', 'consent'] as const)('observed revocation while final %s permission check is pending', async (kind) => {
    const h = await setup();
    await h.detect();
    const entered = gate<void>();
    const resume = gate<void>();
    let ordinal = 0;
    let firstPositive = false;
    let tokenReadsCompleted = 0;
    let secondBrowserChecks = 0;
    const readToken = h.handshake.getStoredToken.bind(h.handshake);
    vi.spyOn(h.handshake, 'getStoredToken').mockImplementation(async () => {
      const result = await readToken();
      tokenReadsCompleted++;
      return result;
    });
    const send = h.handshake.sendMetadata.bind(h.handshake);
    vi.spyOn(h.handshake, 'sendMetadata').mockImplementationOnce((metadata, admission) =>
      send(metadata, { ...admission, admit: async () => {
        ordinal++;
        const positive = await admission.admit();
        if (ordinal === 1) firstPositive = positive;
        return positive;
      } }));
    if (kind === 'browser') {
      const actual = h.api.contains.getMockImplementation()!;
      h.api.contains.mockImplementation(async (perms) => {
        const value = await actual(perms);
        if (ordinal === 2 && perms.origins?.includes(appPattern) && ++secondBrowserChecks === 2) {
          entered.release(); await resume.promise;
        }
        return value;
      });
    } else {
      const local = (globalThis as any).chrome.storage.local;
      const actual = local.get;
      local.get = async (key: string) => {
        const value = await actual(key);
        if (ordinal === 2 && key === 'wheretfdoiwatchit_site_opt_in:http://localhost') {
          entered.release(); await resume.promise;
        }
        return value;
      };
    }
    const sending = h.controller.sendDetectedTitle();
    await entered.promise;
    expect(ordinal).toBe(2);
    expect(firstPositive).toBe(true);
    expect(tokenReadsCompleted).toBe(2);
    if (kind === 'browser') expect(secondBrowserChecks).toBe(2);
    expect(h.ingestCalls()).toHaveLength(0);
    if (kind === 'browser') {
      h.grants.delete(appPattern);
      h.permissionRemoved.emit({ origins: [appPattern] });
    } else {
      const key = 'wheretfdoiwatchit_site_opt_in:http://localhost';
      h.values.delete(key);
      h.storageChanged.emit({ [key]: { oldValue: 'granted' } }, 'local');
    }
    expect(h.controller.getState().detectedMetadata).toBeNull();
    expect((h.doc.getElementById('btn-send-app') as HTMLButtonElement).disabled).toBe(true);
    resume.release();
    await h.refusal(sending);
  });

  it('navigation after extracting actual document but before post-extraction validation rejects metadata', async () => {
    const h = await setup();
    const entered = gate<void>();
    const resume = gate<void>();
    const actual = h.executeScript.getMockImplementation()!;
    h.executeScript.mockImplementationOnce(async (options) => {
      const result = await actual(options);
      entered.release();
      await resume.promise;
      return result;
    });
    const detecting = h.controller.detectActiveTabTitle();
    await entered.promise;
    h.target.documentId = 'new-document';
    resume.release();
    expect(await detecting).toBeNull();
    await h.refusal(h.controller.sendDetectedTitle());
  });

  it('duplicate Send while positive admission is pending dispatches exactly one request', async () => {
    const h = await setup();
    await h.detect();
    const entered = gate<void>();
    const resume = gate<void>();
    const actual = h.query.getMockImplementation()!;
    h.query.mockImplementationOnce(async () => {
      entered.release();
      await resume.promise;
      return actual();
    });
    const first = h.controller.sendDetectedTitle();
    await entered.promise;
    const second = h.controller.sendDetectedTitle();
    expect(h.ingestCalls()).toHaveLength(0);
    resume.release();
    const [a,b] = await Promise.all([first,second]);
    expect(a.success).toBe(true);
    expect(b.success).toBe(false);
    expect(h.ingestCalls()).toHaveLength(1);
  });

  it('popup observers immediately disable Send and dispose removes exact listeners', async () => {
    const h = await setup();
    await h.detect();
    const button = h.doc.getElementById('btn-send-app') as HTMLButtonElement;
    expect(button.disabled).toBe(false);
    const events = [h.activated,h.updated,h.removed,h.permissionRemoved,h.storageChanged];
    expect(events.map(e => e.count())).toEqual([1,1,1,1,1]);
    h.updated.emit(42, { status: 'loading' });
    expect(button.disabled).toBe(true);
    expect(h.controller.getState().detectedMetadata).toBeNull();
    h.controller.dispose();
    expect(events.map(e => e.count())).toEqual([0,0,0,0,0]);
    expect(h.ingestCalls()).toHaveLength(0);
  });

  it('fresh explicit Detect after observed navigation uses current tab and full URL with existing consent', async () => {
    const h = await setup();
    await h.detect();
    h.target.id = 99;
    h.target.url = mockUrl + '/next?episode=2#start';
    h.target.documentId = 'document-b';
    h.setTitle('New target');
    h.activated.emit({ tabId: 99, windowId: 1 });
    expect(h.controller.getState().detectedMetadata).toBeNull();
    expect((h.doc.getElementById('btn-send-app') as HTMLButtonElement).disabled).toBe(true);
    const requests = h.api.request.mock.calls.length;
    const detected = gate<void>();
    const realDetect = h.controller.detectActiveTabTitle.bind(h.controller);
    vi.spyOn(h.controller, 'detectActiveTabTitle').mockImplementationOnce(async (...args) => {
      try { return await realDetect(...args); } finally { detected.release(); }
    });
    (h.doc.getElementById('btn-detect-title') as HTMLButtonElement).click();
    await detected.promise;
    expect(h.controller.getState().activeTabId).toBe(99);
    expect(h.controller.getState().currentUrl).toBe(h.target.url);
    expect(h.controller.getState().detectedMetadata).toMatchObject({title:'New target', sourceUrl:h.target.url});
    expect(h.executeScript.mock.calls.some(([options]) => options.target.tabId === 99 && options.args?.[0] === h.target.url)).toBe(true);
    expect(h.api.request.mock.calls.length).toBe(requests);
    expect((await h.controller.sendDetectedTitle()).success).toBe(true);
    expect(h.ingestCalls()).toHaveLength(1);
    expect(JSON.parse(h.ingestCalls()[0][1]?.body as string).sourceUrl).toBe(h.target.url);
  });

  it.each(['unsupported', 'missing consent'] as const)('fresh Detect rejects %s current target without injection or new grant', async (kind) => {
    const h = await setup();
    await h.detect();
    const count = h.executeScript.mock.calls.length;
    const requests = h.api.request.mock.calls.length;
    h.target.url = kind === 'unsupported' ? 'http://unsupported.localhost/movie/mock' : mockUrl + '/other';
    if (kind === 'missing consent') h.values.delete(siteConsent);
    expect(await h.controller.detectActiveTabTitle()).toBeNull();
    expect(h.controller.getState().currentUrl).toBe(h.target.url);
    expect(h.executeScript.mock.calls.length).toBe(count);
    expect(h.api.request.mock.calls.length).toBe(requests);
    await h.refusal(h.controller.sendDetectedTitle());
  });

  it('stale permission-button target cannot request permission for either old or newly navigated URL', async () => {
    const h = await setup();
    await h.controller.revokeOptIn(mockUrl);
    updatePopupUI(h.doc,h.controller);
    h.target.url = mockUrl + '/other';
    h.target.documentId = 'document-b';
    const requests = h.api.request.mock.calls.length;
    const completed = gate<void>();
    const realRequest = h.controller.requestOptIn.bind(h.controller);
    vi.spyOn(h.controller,'requestOptIn').mockImplementationOnce(async (...args) => {
      try { return await realRequest(...args); } finally { completed.release(); }
    });
    (h.doc.getElementById('btn-request-permission') as HTMLButtonElement).click();
    await completed.promise;
    expect(h.api.request.mock.calls.length).toBe(requests);
    expect(h.grants.has(sitePattern)).toBe(false);
    expect(h.controller.getState().detectedMetadata).toBeNull();
  });

  it('injected extraction rejects actual unexpected href before querying target DOM', async () => {
    const h = await setup();
    const unexpected = mockUrl + '/unexpected';
    const querySelector = vi.fn(() => { throw new Error('Unexpected DOM read'); });
    let result: unknown = 'not-executed';
    h.executeScript.mockImplementationOnce(async (options) => {
      expect(options.args).toEqual([mockUrl]);
      result = new Function('document','location','args',
        'return (' + options.func.toString() + ')(...args);')({querySelector},new URL(unexpected),options.args);
      return [{frameId:0,documentId:h.target.documentId,result}];
    });
    expect(await h.controller.detectActiveTabTitle()).toBeNull();
    expect(result).toBeNull();
    expect(querySelector).not.toHaveBeenCalled();
    await h.refusal(h.controller.sendDetectedTitle());
  });

  it('observed navigation while fresh Detect awaits active-tab lookup cannot publish late target', async () => {
    const h = await setup();
    const entered = gate<void>();
    const resume = gate<void>();
    const actual = h.query.getMockImplementation()!;
    h.query.mockImplementationOnce(async () => {
      const snapshot = await actual();
      entered.release();
      await resume.promise;
      return snapshot;
    });
    const detecting = h.controller.detectActiveTabTitle();
    await entered.promise;
    h.target.id = 99;
    h.target.url = mockUrl + '/other';
    h.activated.emit({tabId:99,windowId:1});
    resume.release();
    expect(await detecting).toBeNull();
    expect(h.executeScript).not.toHaveBeenCalled();
    await h.refusal(h.controller.sendDetectedTitle());
  });

  describe('A2 actual injected and registered mock extraction parity', () => {
    type ExpectedFields = {
      title: string; contentType: 'movie' | 'tv' | 'unknown'; year: number | null;
      season: number | null; episode: number | null; episodeTitle: string | null;
      playbackProgress: {currentTime:number;duration:number;progressPercent:number} | null;
    };
    const rootUrl = 'http://mock-streaming.localhost:4173';
    const plain = '<h1>  Synthetic title  </h1>';
    const expected = (overrides: Partial<ExpectedFields> = {}): ExpectedFields => ({
      title: 'Synthetic title', contentType: 'unknown', year: null,
      season: null, episode: null, episodeTitle: null, playbackProgress: null, ...overrides,
    });
    const documentFor = (html: string, videoValues?: readonly [unknown,unknown]) => {
      const doc = new DOMParser().parseFromString(html, 'text/html');
      if (videoValues) {
        const video = doc.querySelector('video')!;
        Object.defineProperty(video, 'currentTime', {value: videoValues[0], configurable:true});
        Object.defineProperty(video, 'duration', {value: videoValues[1], configurable:true});
        const second = doc.querySelectorAll('video')[1];
        if (second) {
          Object.defineProperty(second, 'currentTime', {value: 1, configurable:true});
          Object.defineProperty(second, 'duration', {value: 2, configurable:true});
        }
      }
      return doc;
    };
    const shape = (metadata: DetectedMetadata | null, fields: ExpectedFields | null, url: string) => {
      if (fields === null) {
        expect.soft(metadata).toBeNull();
        return;
      }
      expect.soft(metadata).not.toBeNull();
      if (!metadata) return;
      const {detectedAt, ...rest} = metadata;
      // Judge the raw number values before any serialization; JSON would conceal NaN/Infinity.
      if (metadata.playbackProgress !== null && metadata.playbackProgress !== undefined) {
        expect.soft(Object.values(metadata.playbackProgress).every(Number.isFinite)).toBe(true);
      }
      expect.soft(typeof detectedAt).toBe('string');
      expect.soft(Number.isFinite(Date.parse(detectedAt))).toBe(true);
      if (Number.isFinite(Date.parse(detectedAt))) expect.soft(new Date(detectedAt).toISOString()).toBe(detectedAt);
      expect.soft(rest).toEqual({...fields, sourceUrl:url, siteAdapterId:'mock-streaming-adapter'});
    };
    async function compare(urlSuffix: string, html: string, fields: ExpectedFields | null, videoValues?: readonly [unknown,unknown]) {
      const h = await setup();
      h.target.url = rootUrl + urlSuffix;
      const targetDoc = documentFor(html, videoValues);
      // A deliberately different popup DOM must never be the extraction source.
      const decoy = h.doc.createElement('h1');
      decoy.textContent = 'Popup decoy';
      h.doc.body.appendChild(decoy);
      h.setDocument(targetDoc);
      const grantsBefore = h.api.request.mock.calls.length;
      const injected = await h.controller.detectActiveTabTitle();
      const registry = new AdapterRegistry();
      registry.enableAdapter('mock-streaming-adapter');
      const adapter = registry.getAdapterForUrl(new URL(h.target.url))!;
      expect(adapter).not.toBeNull();
      const registered = adapter.extract(targetDoc, new URL(h.target.url));
      const preview = extractMetadataFromTabDocument(targetDoc, h.target.url, [adapter]);
      // Both paths must meet independent expected fields, even if they agree with each other.
      shape(injected, fields, h.target.url);
      shape(registered, fields, h.target.url);
      shape(preview, fields, h.target.url);
      const withoutClock = (m: DetectedMetadata | null) => {
        if (!m) return null;
        const {detectedAt, ...rest} = m;
        return rest;
      };
      expect.soft(withoutClock(injected)).toEqual(withoutClock(registered));
      expect.soft(withoutClock(preview)).toEqual(withoutClock(registered));
      expect(h.executeScript).toHaveBeenCalled();
      expect(h.executeScript.mock.calls[0][0].target).toEqual({tabId: h.target.id, frameIds:[0]});
      expect(h.executeScript.mock.calls[0][0].args).toEqual([h.target.url]);
      expect(h.api.request.mock.calls.length).toBe(grantsBefore);
      expect(h.ingestCalls()).toHaveLength(0);
    }

    it.each([
      {name:'movie exact fields and first video', suffix:'/movie/example', html:plain+'<span class="media-year">2010</span><video></video><video></video>',
        fields:expected({contentType:'movie',year:2010,playbackProgress:{currentTime:3600,duration:8880,progressPercent:41}}), video:[3600,8880] as const},
      {name:'series Sx:Ey fields', suffix:'/tv/example', html:plain+'<span class="media-year">2013</span><span class="season-episode">S5:E14</span><span class="episode-title">  Ozymandias </span><video></video>',
        fields:expected({contentType:'tv',year:2013,season:5,episode:14,episodeTitle:'Ozymandias',playbackProgress:{currentTime:1200,duration:2820,progressPercent:43}}), video:[1200,2820] as const},
      {name:'alternate episode syntax infers tv', suffix:'/watch/example', html:plain+'<span class="season-episode">Season 5 Episode 14</span>',
        fields:expected({contentType:'tv',season:5,episode:14})},
      {name:'episode title alone infers tv', suffix:'/watch/example', html:plain+'<span class="episode-title"> Pilot </span>',
        fields:expected({contentType:'tv',episodeTitle:'Pilot'})},
      {name:'no type signals stays unknown', suffix:'/watch/example', html:plain, fields:expected()},
      {name:'movie meta wins tv path', suffix:'/tv/example', html:'<meta name="media-type" content="movie">'+plain, fields:expected({contentType:'movie'})},
      {name:'movie path wins tv meta', suffix:'/movie/example', html:'<meta name="media-type" content="tv">'+plain, fields:expected({contentType:'movie'})},
      {name:'episode pathname alone is tv', suffix:'/episode/example', html:plain, fields:expected({contentType:'tv'})},
      {name:'query movie substring is not classification', suffix:'/watch/example?next=/movie/no', html:plain, fields:expected()},
      {name:'query tv substring is not classification', suffix:'/watch/example?next=/tv/no', html:plain, fields:expected()},
      {name:'hash movie substring is not classification', suffix:'/watch/example#next=/movie/no', html:plain, fields:expected()},
      {name:'tv pathname wins misleading movie query', suffix:'/tv/example?next=/movie/no', html:plain, fields:expected({contentType:'tv'})},
      {name:'movie pathname remains movie with episode query', suffix:'/movie/example?next=/episode/no', html:plain, fields:expected({contentType:'movie'})},
      {name:'malformed optional fields stay null', suffix:'/watch/example', html:plain+'<span class="media-year">1899 or 2100</span><span class="season-episode">Sx:Ey</span><span class="episode-title">  </span>', fields:expected()},
      {name:'oversized season invalidates pair', suffix:'/watch/example', html:plain+'<span class="season-episode">S9007199254740993:E2</span>', fields:expected()},
      {name:'oversized episode invalidates pair', suffix:'/watch/example', html:plain+'<span class="season-episode">S1:E9007199254740993</span>', fields:expected()},
      {name:'season zero preserved', suffix:'/watch/example', html:plain+'<span class="season-episode">S0:E2</span>', fields:expected({contentType:'tv',season:0,episode:2})},
      {name:'alternate title selector trimmed', suffix:'/watch/example', html:'<span data-testid="media-title"> Synthetic title </span>', fields:expected()},
      {name:'absent title returns null', suffix:'/watch/example', html:'<p>No title selector</p>', fields:null},
      {name:'blank title returns null', suffix:'/watch/example', html:'<h1>   </h1>', fields:null},
    ])('A2 metadata: $name', async ({suffix,html,fields,video}) => compare(suffix,html,fields,video));

    it.each([
      {name:'zero valid position', time:0,duration:100,progress:{currentTime:0,duration:100,progressPercent:0}},
      {name:'fraction rounding', time:12.6,duration:30.4,progress:{currentTime:13,duration:30,progressPercent:43}},
      {name:'finite overrun extraction only', time:120,duration:100,progress:{currentTime:120,duration:100,progressPercent:100}},
      {name:'positive duration rounded to zero', time:0.2,duration:0.4,progress:null},
      {name:'zero duration', time:0,duration:0,progress:null},
      {name:'negative duration', time:1,duration:-20,progress:null},
      {name:'NaN duration', time:1,duration:NaN,progress:null},
      {name:'infinite duration', time:1,duration:Infinity,progress:null},
      {name:'negative time', time:-1,duration:100,progress:null},
      {name:'NaN time', time:NaN,duration:100,progress:null},
      {name:'positive infinite time', time:Infinity,duration:100,progress:null},
      {name:'negative infinite time', time:-Infinity,duration:100,progress:null},
      {name:'nonnumeric time', time:'2',duration:100,progress:null},
      {name:'nonnumeric duration', time:2,duration:'100',progress:null},
      {name:'unsafe rounded time', time:Number.MAX_SAFE_INTEGER+1,duration:100,progress:null},
      {name:'unsafe rounded duration', time:1,duration:Number.MAX_SAFE_INTEGER+1,progress:null},
    ])('A2 playback: $name', async ({time,duration,progress}) => {
      await compare('/watch/example',plain+'<video></video>',expected({playbackProgress:progress}),[time,duration]);
    });

    it('A2 actual captured function refuses an unsupported synthetic host before reading DOM', async () => {
      const h = await setup();
      await h.detect();
      const {func} = h.executeScript.mock.calls[0][0];
      const unsupported = 'http://unsupported.localhost/movie/mock';
      const querySelector = vi.fn(() => null);
      const result = new Function('document','location','args',
        'return ('+func.toString()+')(...args);')({querySelector},new URL(unsupported),[unsupported]);
      expect.soft(result).toBeNull();
      expect(querySelector).not.toHaveBeenCalled();
      expect(h.ingestCalls()).toHaveLength(0);
    });
  });

});
