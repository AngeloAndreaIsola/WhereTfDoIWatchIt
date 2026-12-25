import { HandshakeClient } from './handshake.js';
import { PermissionManager } from './permissions.js';
import { AdapterRegistry } from './adapters/index.js';
import { DetectedMetadata } from './types.js';
import { extractMetadataFromTabDocument } from './content_extractor.js';
import { LOCAL_APP_ORIGIN } from './config.js';

export interface PopupState {
  currentUrl: string | null;
  activeTabId: number | null;
  isSupportedSite: boolean;
  hasHostPermission: boolean;
  isAdapterEnabled: boolean;
  isHandshakeActive: boolean;
  detectedMetadata: DetectedMetadata | null;
  statusMessage: string | null;
  hasPendingHandshake: boolean;
}

export type TabScriptExecutor = (
  tabId: number,
  urlStr: string
) => Promise<DetectedMetadata | null>;

type TargetBinding = { tabId: number; url: string; documentId: string };

export class PopupController {
  private handshakeClient: HandshakeClient;
  private permissionManager: PermissionManager;
  private adapterRegistry: AdapterRegistry;
  private scriptExecutor?: TabScriptExecutor;
  private generation = 0;
  private binding: TargetBinding | null = null;
  private sending = false;
  private observersReady = false;
  private browserContext = false;
  private targetNeedsRefresh = false;
  private cleanupObservers: (() => void) | null = null;
  private render: (() => void) | null = null;
  private state: PopupState = {
    currentUrl: null,
    activeTabId: null,
    isSupportedSite: false,
    hasHostPermission: false,
    isAdapterEnabled: false,
    isHandshakeActive: false,
    detectedMetadata: null,
    statusMessage: null,
    hasPendingHandshake: false,
  };

  constructor(options: {
    handshakeClient: HandshakeClient;
    permissionManager: PermissionManager;
    adapterRegistry: AdapterRegistry;
    scriptExecutor?: TabScriptExecutor;
  }) {
    this.handshakeClient = options.handshakeClient;
    this.permissionManager = options.permissionManager;
    this.adapterRegistry = options.adapterRegistry;
    this.scriptExecutor = options.scriptExecutor;
  }

  getState(): PopupState {
    return { ...this.state };
  }

  setStatusMessage(message: string): void {
    this.state.statusMessage = message;
  }

  private invalidate(message?: string): number {
    this.generation++;
    this.binding = null;
    this.state.detectedMetadata = null;
    if (message) this.state.statusMessage = message;
    this.render?.();
    return this.generation;
  }

  canSend(): boolean {
    return !!this.binding && !!this.state.detectedMetadata && this.state.isHandshakeActive && !this.sending;
  }

  canDetect(): boolean {
    return this.targetNeedsRefresh || (this.state.isSupportedSite && this.state.hasHostPermission);
  }

  private isCurrent(generation: number): boolean {
    return generation === this.generation;
  }

  // Existing browser APIs only. Observers belong to the popup lifetime.
  observeBrowser(render: () => void): void {
    this.dispose();
    this.render = render;
    this.browserContext = typeof chrome !== 'undefined';
    if (typeof chrome === 'undefined') return;
    const browser = chrome;
    const bindings: Array<{ event: any; listener: (...args: any[]) => void }> = [];
    const invalidateTarget = () => {
      this.targetNeedsRefresh = true;
      this.invalidate('The target changed. Detect again on the intended page.');
    };
    const permissionLost = () => {
      this.state.hasHostPermission = false;
      this.state.isAdapterEnabled = false;
      for (const adapter of this.adapterRegistry.getAllAdapters()) this.adapterRegistry.disableAdapter(adapter.id);
      this.invalidate('Permission changed. Grant access and detect again.');
    };
    const register = (event: any, listener: (...args: any[]) => void) => {
      if (!event?.addListener || !event?.removeListener) throw new Error('Missing observer API');
      event.addListener(listener);
      bindings.push({event, listener});
    };
    const cleanup = () => {
      for (const {event,listener} of bindings) event.removeListener(listener);
      this.observersReady = false;
      if (typeof window !== 'undefined') window.removeEventListener('pagehide', onClose);
    };
    const onClose = () => this.dispose();
    try {
      register(browser.tabs?.onActivated, invalidateTarget);
      register(browser.tabs?.onUpdated, (id: number, change: chrome.tabs.TabChangeInfo) => {
        if (id === this.state.activeTabId && (change.url !== undefined || change.status === 'loading')) invalidateTarget();
      });
      register(browser.tabs?.onRemoved, (id: number) => {
        if (id === this.state.activeTabId) invalidateTarget();
      });
      register(browser.permissions?.onRemoved, (permissions: chrome.permissions.Permissions) => {
        const url = this.state.currentUrl;
        const pattern = (value: string) => { const parsed = new URL(value); return parsed.protocol + '//' + parsed.hostname + '/*'; };
        try {
          if (url && permissions.origins?.includes(pattern(url))) permissionLost();
          else if (permissions.origins?.includes(pattern(this.handshakeClient.getLocalAppOrigin()))) {
            this.state.isHandshakeActive = false;
            this.invalidate('Local app permission changed.');
          }
        } catch { permissionLost(); }
      });
      register(browser.storage?.onChanged, (changes: Record<string, chrome.storage.StorageChange>, area: string) => {
        if (area !== 'local') return;
        const consentKey = (value: string) => { const parsed = new URL(value); return 'wheretfdoiwatchit_site_opt_in:' + parsed.protocol + '//' + parsed.hostname; };
        try {
          if (this.state.currentUrl && changes[consentKey(this.state.currentUrl)] &&
              changes[consentKey(this.state.currentUrl)].newValue !== 'granted') permissionLost();
          if (changes[consentKey(this.handshakeClient.getLocalAppOrigin())] &&
              changes[consentKey(this.handshakeClient.getLocalAppOrigin())].newValue !== 'granted') {
            this.state.isHandshakeActive = false;
            this.invalidate('Local app consent changed.');
          }
        } catch { permissionLost(); }
        if (changes.wheretfdoiwatchit_capability_token?.oldValue !== undefined) {
          this.state.isHandshakeActive = false;
          this.invalidate('App connection changed. Reopen and detect again.');
        }
      });
      this.observersReady = true;
      this.cleanupObservers = cleanup;
      if (typeof window !== 'undefined') window.addEventListener('pagehide', onClose);
    } catch {
      cleanup();
    }
  }

  dispose(): void {
    this.cleanupObservers?.();
    this.cleanupObservers = null;
    this.render = null;
    this.observersReady = false;
    this.invalidate();
  }

  private async readActiveTarget(): Promise<{tabId: number; url: string} | null> {
    if (!this.observersReady || typeof chrome === 'undefined' || !chrome.tabs?.query ||
        !chrome.scripting?.executeScript || !chrome.permissions?.contains || !chrome.storage?.local?.get) return null;
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      const tab = tabs[0];
      if (tabs.length !== 1 || typeof tab?.id !== 'number' || !tab.url) return null;
      return { tabId: tab.id, url: tab.url };
    } catch { return null; }
  }

  private async activeMatches(tabId: number, url: string): Promise<boolean> {
    const target = await this.readActiveTarget();
    return target?.tabId === tabId && target.url === url;
  }

  private async documentMatches(binding: TargetBinding, generation: number): Promise<boolean> {
    if (!this.isCurrent(generation) || !await this.activeMatches(binding.tabId, binding.url) || !this.isCurrent(generation)) return false;
    try {
      const results = await chrome.scripting.executeScript({
        target: { tabId: binding.tabId, frameIds: [0] },
        func: () => location.href,
      });
      return this.isCurrent(generation) && results.length === 1 &&
        results[0].frameId === 0 && results[0].documentId === binding.documentId && results[0].result === binding.url;
    } catch { return false; }
  }

  private async admit(binding: TargetBinding, generation: number): Promise<boolean> {
    if (!await this.documentMatches(binding, generation)) return false;
    if (!this.adapterRegistry.getAdapterForUrl(new URL(binding.url))) return false;
    if (!(await this.permissionManager.checkHostPermission(binding.url)).hasPermission || !this.isCurrent(generation)) return false;
    return (await this.permissionManager.checkHostPermission(this.handshakeClient.getLocalAppOrigin() + '/')).hasPermission &&
      this.isCurrent(generation);
  }

  async init(currentUrl: string | null, activeTabId: number | null = null): Promise<void> {
    const generation = this.invalidate();
    this.targetNeedsRefresh = false;
    this.state.currentUrl = currentUrl;
    this.state.activeTabId = activeTabId;
    this.state.isSupportedSite = false;
    this.state.hasHostPermission = false;
    this.state.isAdapterEnabled = false;
    const token = await this.handshakeClient.getStoredToken();
    if (!this.isCurrent(generation)) return;
    this.state.isHandshakeActive = !!token;
    const pending = await this.handshakeClient.hasPendingHandshake();
    if (!this.isCurrent(generation)) return;
    this.state.hasPendingHandshake = pending;
    if (!currentUrl) {
      this.state.hasHostPermission = false;
      this.state.isAdapterEnabled = false;
      this.state.statusMessage = 'Could not read the active tab URL. Reopen the extension on a supported site.';
      return;
    }
    const perm = await this.permissionManager.checkHostPermission(currentUrl);
    if (!this.isCurrent(generation)) return;
    this.state.hasHostPermission = perm.hasPermission;

    try {
      const parsedUrl = new URL(currentUrl);
      const adapter = this.adapterRegistry.getAllAdapters().find((a) => a.canHandle(parsedUrl));
      if (adapter) {
        this.state.isSupportedSite = true;
        if (this.state.hasHostPermission) this.adapterRegistry.enableAdapter(adapter.id);
        else this.adapterRegistry.disableAdapter(adapter.id);
        this.state.isAdapterEnabled = this.adapterRegistry.isAdapterEnabled(adapter.id);
      } else {
        this.state.statusMessage = 'This site is not supported by an installed adapter.';
      }
    } catch {
      // invalid URL
    }
  }

  async requestOptIn(currentUrl: string): Promise<boolean> {
    const generation = this.invalidate();
    const tabId = this.state.activeTabId;
    if (this.browserContext) {
      if (tabId == null || this.state.currentUrl !== currentUrl ||
          !await this.activeMatches(tabId, currentUrl) || !this.isCurrent(generation)) {
        if (this.isCurrent(generation)) {
          this.targetNeedsRefresh = true;
          this.state.statusMessage = 'The permission target changed. Detect again before granting access.';
          this.render?.();
        }
        return false;
      }
    }
    const parsedUrl = new URL(currentUrl);
    const adapter = this.adapterRegistry.getAllAdapters().find((a) => a.canHandle(parsedUrl));
    if (!adapter || (this.browserContext && parsedUrl.protocol !== 'http:')) {
      this.state.isSupportedSite = false;
      this.state.statusMessage = 'This site is not supported by an installed adapter.';
      return false;
    }
    this.state.isSupportedSite = true;
    const granted = await this.permissionManager.requestHostPermission(currentUrl);
    if (!this.isCurrent(generation)) return false;
    this.state.hasHostPermission = granted;

    if (granted) {
      try {
        this.adapterRegistry.enableAdapter(adapter.id);
        this.state.isAdapterEnabled = true;
      } catch {
        // no-op
      }
      this.state.statusMessage = 'Host permission granted for this site.';
    } else {
      this.state.statusMessage = 'Host permission was denied by the user.';
    }
    return granted;
  }

  async revokeOptIn(currentUrl: string): Promise<boolean> {
    this.state.hasHostPermission = false;
    this.state.isAdapterEnabled = false;
    for (const adapter of this.adapterRegistry.getAllAdapters()) this.adapterRegistry.disableAdapter(adapter.id);
    const generation = this.invalidate('Revoking permission.');
    const removed = await this.permissionManager.revokeHostPermission(currentUrl);
    if (this.isCurrent(generation)) this.state.statusMessage = removed ? 'Host permission revoked for this site.' : 'Host permission removal failed.';
    return removed;
  }

  async connectApp(): Promise<boolean> {
    const generation = this.invalidate();
    try {
      const localOrigin = this.handshakeClient.getLocalAppOrigin();
      const hasLocalHostPermission = (await this.permissionManager.checkHostPermission(`${localOrigin}/`)).hasPermission;
      if (!this.isCurrent(generation)) return false;
      if (!hasLocalHostPermission) {
        const granted = await this.permissionManager.requestHostPermission(`${localOrigin}/`);
        if (!this.isCurrent(generation)) return false;
        if (!granted) {
          this.state.statusMessage = 'Local app connection was denied because localhost access was not granted.';
          return false;
        }
      }

      const pending = await this.handshakeClient.hasPendingHandshake();
      if (!this.isCurrent(generation)) return false;
      if (pending) {
        await this.handshakeClient.completeHandshake(['title:send']);
        if (!this.isCurrent(generation)) return false;
        this.state.hasPendingHandshake = false;
        this.state.isHandshakeActive = true;
        this.state.statusMessage = 'Connected to the local app.';
        return true;
      }

      const authorizationUrl = await this.handshakeClient.beginHandshake();
      if (!this.isCurrent(generation)) return false;
      this.state.hasPendingHandshake = true;
      if (typeof chrome === 'undefined' || !chrome.tabs?.create) {
        this.state.statusMessage = `Open this local authorization page, approve access, then click Connect again: ${authorizationUrl}`;
        return false;
      }
      await chrome.tabs.create({ url: authorizationUrl });
      if (!this.isCurrent(generation)) return false;
      this.state.statusMessage = 'Approve access in the local app tab, then reopen the extension and click Finish app connection.';
      return false;
    } catch (err: any) {
      if (this.isCurrent(generation)) this.state.statusMessage = `Handshake failed: ${err.message || err}`;
      return false;
    }
  }

  async disconnectApp(): Promise<void> {
    this.state.isHandshakeActive = false;
    const generation = this.invalidate('Disconnecting from the local app.');
    await this.handshakeClient.revokeToken();
    await this.permissionManager.revokeHostPermission(`${this.handshakeClient.getLocalAppOrigin()}/`);
    if (this.isCurrent(generation)) this.state.statusMessage = 'Disconnected from the local app.';
  }

  /**
   * Performs explicit on-demand title detection inside the active streaming tab.
   * Guarantees that metadata is extracted from the active streaming document, NOT the popup DOM.
   */
  async detectActiveTabTitle(
    tabDocFallback?: Document
  ): Promise<DetectedMetadata | null> {
    const generation = this.invalidate();
    let url = this.state.currentUrl;
    let tabId = this.state.activeTabId;
    const browserDetection = !this.scriptExecutor && this.browserContext &&
      (!tabDocFallback || (typeof chrome !== 'undefined' && !!chrome.scripting?.executeScript));
    if (browserDetection) {
      const target = await this.readActiveTarget();
      if (!this.isCurrent(generation)) return null;
      this.targetNeedsRefresh = !target;
      url = target?.url ?? null;
      tabId = target?.tabId ?? null;
      this.state.currentUrl = url;
      this.state.activeTabId = tabId;
      this.state.isSupportedSite = false;
      this.state.hasHostPermission = false;
      this.state.isAdapterEnabled = false;
    }
    if (!url) {
      this.state.statusMessage = 'No active tab URL detected.';
      this.render?.();
      return null;
    }

    let parsedUrl: URL;
    try {
      parsedUrl = new URL(url);
    } catch {
      this.state.statusMessage = 'Invalid active tab URL.';
      this.render?.();
      return null;
    }
    const supportedAdapter = this.adapterRegistry.getAllAdapters().find((adapter) => adapter.canHandle(parsedUrl));
    this.state.isSupportedSite = !!supportedAdapter && (!browserDetection || parsedUrl.protocol === 'http:');
    if (!this.state.isSupportedSite || !supportedAdapter) {
      this.state.hasHostPermission = false;
      this.state.isAdapterEnabled = false;
      this.state.detectedMetadata = null;
      this.state.statusMessage = 'This site is not supported by an installed adapter.';
      this.render?.();
      return null;
    }

    const permission = await this.permissionManager.checkHostPermission(url);
    if (!this.isCurrent(generation)) return null;
    this.state.hasHostPermission = permission.hasPermission;
    if (!permission.hasPermission) {
      this.state.isAdapterEnabled = false;
      this.adapterRegistry.disableAdapter(supportedAdapter.id);
      this.state.statusMessage = 'Permission not granted for this domain.';
      this.render?.();
      return null;
    }

    // Fresh Detect may reuse existing explicit opt-in, never request a new grant.
    if (browserDetection) this.adapterRegistry.enableAdapter(supportedAdapter.id);
    this.state.isAdapterEnabled = this.adapterRegistry.isAdapterEnabled(supportedAdapter.id);
    const adapter = this.adapterRegistry.getAdapterForUrl(parsedUrl);
    if (!adapter) {
      this.state.statusMessage = 'No active adapter available for this domain.';
      return null;
    }

    let metadata: DetectedMetadata | null = null;

    // Execute extraction in active tab context
    if (this.scriptExecutor && tabId != null) {
      metadata = await this.scriptExecutor(tabId, url);
    } else if (typeof chrome !== 'undefined' && chrome.scripting && tabId != null) {
      // In-browser execution using chrome.scripting.executeScript
      try {
        if (parsedUrl.protocol !== 'http:' || !await this.activeMatches(tabId, url) || !this.isCurrent(generation)) return null;
        const results = await chrome.scripting.executeScript({
          target: { tabId, frameIds: [0] },
          func: (expectedUrl: string) => {
            const urlStr = location.href;
            if (urlStr !== expectedUrl) return null;
            const titleEl = document.querySelector('[data-testid="media-title"], .media-title, h1');
            const rawTitle = titleEl?.textContent?.trim();
            if (!rawTitle) return null;

            const typeMeta = document.querySelector('meta[name="media-type"]')?.getAttribute('content');
            let contentType: 'movie' | 'tv' | 'unknown' = 'unknown';
            if (typeMeta === 'movie' || urlStr.includes('/movie/')) contentType = 'movie';
            else if (typeMeta === 'tv' || typeMeta === 'episode' || urlStr.includes('/tv/')) contentType = 'tv';

            const yearText = document.querySelector('[data-testid="media-year"], .media-year')?.textContent;
            let year: number | null = null;
            if (yearText) {
              const m = yearText.match(/\b(19\d{2}|20\d{2})\b/);
              if (m) year = parseInt(m[1], 10);
            }

            let season: number | null = null;
            let episode: number | null = null;
            let episodeTitle: string | null = null;
            const seEl = document.querySelector('[data-testid="season-episode"], .season-episode');
            if (seEl?.textContent) {
              const seMatch = seEl.textContent.match(/S(\d+)\s*:\s*E(\d+)/i) ||
                              seEl.textContent.match(/Season\s+(\d+)\s+Episode\s+(\d+)/i);
              if (seMatch) {
                season = parseInt(seMatch[1], 10);
                episode = parseInt(seMatch[2], 10);
                if (contentType === 'unknown') contentType = 'tv';
              }
            }

            const epTitleEl = document.querySelector('[data-testid="episode-title"], .episode-title');
            if (epTitleEl?.textContent?.trim()) {
              episodeTitle = epTitleEl.textContent.trim();
              if (contentType === 'unknown') contentType = 'tv';
            }

            let playbackProgress = null;
            const video = document.querySelector('video') as HTMLMediaElement | null;
            if (video && typeof video.currentTime === 'number' && typeof video.duration === 'number' && video.duration > 0) {
              const duration = Math.round(video.duration);
              const currentTime = Math.round(video.currentTime);
              const progressPercent = Math.min(100, Math.max(0, Math.round((currentTime / duration) * 100)));
              playbackProgress = { currentTime, duration, progressPercent };
            }

            return {
              title: rawTitle,
              contentType,
              year,
              season,
              episode,
              episodeTitle,
              playbackProgress,
              sourceUrl: urlStr,
              siteAdapterId: 'mock-streaming-adapter',
              detectedAt: new Date().toISOString(),
            };
          },
          args: [url],
        });

        if (!this.isCurrent(generation)) return null;
        const row = results[0];
        if (results.length !== 1 || row.frameId !== 0 || !row.documentId || !row.result || row.result.sourceUrl !== url) return null;
        const binding = { tabId, url, documentId: row.documentId };
        if (!await this.documentMatches(binding, generation) ||
            !(await this.permissionManager.checkHostPermission(url)).hasPermission ||
            !this.isCurrent(generation)) return null;
        metadata = row.result;
        this.binding = binding;
      } catch (err: any) {
        if (this.isCurrent(generation)) this.state.statusMessage = `Failed executing script in tab: ${err.message || err}`;
        return null;
      }
    } else if (tabDocFallback) {
      // Test environment or fallback: explicit target document passed in
      metadata = extractMetadataFromTabDocument(tabDocFallback, url, [adapter]);
    }

    if (!this.isCurrent(generation)) return null;
    this.state.detectedMetadata = metadata;
    if (!metadata) {
      this.state.statusMessage = 'No title detected on current page.';
    } else {
      this.state.statusMessage = `Detected: ${metadata.title}`;
    }
    this.render?.();
    return metadata;
  }

  async sendDetectedTitle(): Promise<{ success: boolean; message: string }> {
    const binding = this.binding;
    const metadata = this.state.detectedMetadata;
    const generation = this.generation;
    if (this.sending) return { success: false, message: 'A send is already in progress.' };
    if (!binding || !metadata || !this.state.isHandshakeActive) {
      return { success: false, message: 'No current browser detection to send.' };
    }
    const current = () => this.isCurrent(generation) && this.binding === binding;
    this.sending = true;
    this.render?.();
    try {
      const result = await this.handshakeClient.sendMetadata(metadata, {
        admit: () => this.admit(binding, generation),
        isCurrent: current,
      });
      if (current()) {
        if (!result.success) this.invalidate(result.message);
        else this.state.statusMessage = result.message;
      }
      return result;
    } catch (error) {
      if (current()) {
        const token = await this.handshakeClient.getStoredToken();
        if (current()) {
          this.state.isHandshakeActive = !!token;
          this.invalidate('Sending metadata failed.');
        }
      }
      throw error;
    } finally {
      this.sending = false;
      this.render?.();
    }
  }
}

/**
 * UI Renderer and bootstrap wiring.
 */
export function updatePopupUI(doc: Document, controller: PopupController): void {
  const state = controller.getState();

  const permBadge = doc.getElementById('permission-badge');
  const handshakeBadge = doc.getElementById('handshake-badge');
  const btnPerm = doc.getElementById('btn-request-permission') as HTMLButtonElement | null;
  const btnDetect = doc.getElementById('btn-detect-title') as HTMLButtonElement | null;
  const btnSend = doc.getElementById('btn-send-app') as HTMLButtonElement | null;
  const metaContainer = doc.getElementById('metadata-container');
  const metaTitle = doc.getElementById('meta-title');
  const metaDetails = doc.getElementById('meta-details');
  const statusMessage = doc.getElementById('status-message');
  const btnConnect = doc.getElementById('btn-connect-app') as HTMLButtonElement | null;

  if (statusMessage) statusMessage.textContent = state.statusMessage || '';

  if (permBadge) {
    if (state.hasHostPermission) {
      permBadge.textContent = 'Granted';
      permBadge.className = 'badge badge-ok';
    } else {
      permBadge.textContent = 'Not Granted';
      permBadge.className = 'badge badge-no';
    }
  }

  if (handshakeBadge) {
    if (state.isHandshakeActive) {
      handshakeBadge.textContent = 'Connected';
      handshakeBadge.className = 'badge badge-ok';
    } else {
      handshakeBadge.textContent = 'Disconnected';
      handshakeBadge.className = 'badge badge-no';
    }
  }

  if (btnPerm) {
    btnPerm.disabled = !state.isSupportedSite;
    btnPerm.textContent = !state.isSupportedSite
      ? 'Unsupported Site'
      : state.hasHostPermission
        ? 'Revoke Permission For This Site'
        : 'Grant Permission For This Site';
  }

  if (btnDetect) {
    btnDetect.disabled = !controller.canDetect();
  }

  if (btnSend) {
    btnSend.disabled = !controller.canSend();
  }
  if (btnConnect) {
    btnConnect.textContent = state.hasPendingHandshake ? 'Finish app connection' :
      state.isHandshakeActive ? 'Disconnect local app' : 'Connect to local app';
  }

  if (metaContainer && metaTitle && metaDetails) {
    if (state.detectedMetadata) {
      metaContainer.style.display = 'block';
      metaTitle.textContent = state.detectedMetadata.title;
      const parts = [
        state.detectedMetadata.contentType.toUpperCase(),
        state.detectedMetadata.year ? `(${state.detectedMetadata.year})` : null,
        state.detectedMetadata.season && state.detectedMetadata.episode
          ? `S${state.detectedMetadata.season}:E${state.detectedMetadata.episode}`
          : null,
        state.detectedMetadata.playbackProgress
          ? `${state.detectedMetadata.playbackProgress.progressPercent}%`
          : null,
      ].filter(Boolean);
      metaDetails.textContent = parts.join(' • ');
    } else {
      metaContainer.style.display = 'none';
    }
  }
}

/**
 * Bootstrap popup application inside browser environment.
 */
export async function bootstrapPopup(
  doc: Document = document,
  controller?: PopupController,
  activeTabDocumentFallback?: Document,
  activeTabOverride?: { id: number | null; url: string | null }
): Promise<PopupController> {
  let activeController = controller;

  if (!activeController) {
    const handshakeClient = new HandshakeClient({
      localAppOrigin: LOCAL_APP_ORIGIN,
    });
    const permissionManager = new PermissionManager();
    const adapterRegistry = new AdapterRegistry();

    activeController = new PopupController({
      handshakeClient,
      permissionManager,
      adapterRegistry,
    });
  }

  // Determine current active URL & tab ID
  let currentUrl: string | null = null;
  let activeTabId: number | null = null;
  if (activeTabOverride) {
    currentUrl = activeTabOverride.url;
    activeTabId = activeTabOverride.id;
  } else if (typeof chrome !== 'undefined' && chrome.tabs?.query) {
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      if (tabs[0]?.url) {
        currentUrl = tabs[0].url;
        activeTabId = tabs[0].id ?? null;
      }
    } catch {
      // Extension pages opened as ordinary tabs may have no active browser window.
      // Keep the popup usable for app connection, but fail closed for site access.
      currentUrl = null;
      activeTabId = null;
    }
  }

  activeController.observeBrowser(() => updatePopupUI(doc, activeController!));
  await activeController.init(currentUrl, activeTabId);
  updatePopupUI(doc, activeController);

  // Wire buttons
  const btnPerm = doc.getElementById('btn-request-permission');
  const btnDetect = doc.getElementById('btn-detect-title');
  const btnSend = doc.getElementById('btn-send-app');
  const btnConnect = doc.getElementById('btn-connect-app');

  btnPerm?.addEventListener('click', async () => {
    const state = activeController!.getState();
    try {
      if (!state.currentUrl) {
        activeController!.setStatusMessage('Could not read the active tab URL. Reopen the extension on a supported site.');
      } else if (state.hasHostPermission) {
        await activeController!.revokeOptIn(state.currentUrl);
      } else {
        await activeController!.requestOptIn(state.currentUrl);
      }
    } catch (error: any) {
      activeController!.setStatusMessage(`Permission update failed: ${error?.message || error}`);
    }
    updatePopupUI(doc, activeController!);
  });

  btnDetect?.addEventListener('click', async () => {
    // Explicit on-demand extraction targeting the active tab (never inspecting popup DOM)
    try {
      await activeController!.detectActiveTabTitle(activeTabDocumentFallback);
    } catch {
      // The controller owns generation-scoped status.
    }
    updatePopupUI(doc, activeController!);
  });

  btnSend?.addEventListener('click', async () => {
    try {
      await activeController!.sendDetectedTitle();
    } catch {
      // Do not overwrite status belonging to a newer detection.
    }
    updatePopupUI(doc, activeController!);
  });

  btnConnect?.addEventListener('click', async () => {
    const state = activeController!.getState();
    if (state.isHandshakeActive) {
      await activeController!.disconnectApp();
    } else {
      await activeController!.connectApp();
    }
    updatePopupUI(doc, activeController!);
  });

  return activeController;
}

// Auto-run bootstrap when script runs in extension popup window
if (typeof window !== 'undefined' && typeof document !== 'undefined') {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      bootstrapPopup(document).catch(() => {});
    });
  } else {
    bootstrapPopup(document).catch(() => {});
  }
}
