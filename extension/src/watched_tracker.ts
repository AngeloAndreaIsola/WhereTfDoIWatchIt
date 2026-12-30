import { AdapterRegistry } from './adapters/index.js';
import { PermissionManager } from './permissions.js';
import { PlaybackObservation, WatchedEvent, WatchedProposal } from './types.js';
import { evaluateWatchProgress, watchedEventKey } from './watched_progress.js';

/** A session ends after this long without an observation. */
export const SESSION_IDLE_MS = 4 * 60 * 60 * 1000;
/** Memory bound per session; the oldest samples are dropped first. */
export const MAX_OBSERVATIONS = 5000;

type Decision = { status: 'confirmed'; proposal: WatchedProposal } | { status: 'rejected' };

/**
 * Collects observations for one tab on one opted-in site and holds the user's
 * decisions. Everything stays in memory: no storage, no network, no timers.
 */
export class WatchedTracker {
  private siteOrigin: string;
  private permissionManager: PermissionManager;
  private adapterRegistry: AdapterRegistry;
  private now: () => number;
  private newSessionId: () => string;
  private generation = 0;
  private sessionId: string | null = null;
  private lastObservedAtMs = 0;
  private observations: PlaybackObservation[] = [];
  private decisions = new Map<string, Decision>();

  constructor(options: {
    siteOrigin: string;
    permissionManager: PermissionManager;
    adapterRegistry: AdapterRegistry;
    now?: () => number;
    newSessionId?: () => string;
  }) {
    this.siteOrigin = new URL(options.siteOrigin).origin;
    this.permissionManager = options.permissionManager;
    this.adapterRegistry = options.adapterRegistry;
    this.now = options.now ?? (() => Date.now());
    this.newSessionId = options.newSessionId ?? (() => crypto.randomUUID());
  }

  /** Reads one observation, or returns null without touching the page when not allowed. */
  async sample(document: Document, urlStr: string): Promise<PlaybackObservation | null> {
    if (!await this.isAllowed()) return null;
    try {
      const url = new URL(urlStr);
      if (url.origin !== this.siteOrigin) return null;
      const observedAtMs = this.now();
      const sessionId = this.sessionId ?? this.newSessionId();
      const observation = this.adapterRegistry.getAdapterForUrl(url)?.observe?.(document, url, { sessionId, observedAtMs });
      if (!observation) return null;
      this.sessionId = sessionId;
      this.lastObservedAtMs = observedAtMs;
      const key = watchedEventKey(observation);
      if (key === null || !this.decisions.has(key)) {
        this.observations.push(observation);
        if (this.observations.length > MAX_OBSERVATIONS) this.observations.shift();
      }
      return observation;
    } catch {
      return null;
    }
  }

  async pendingProposals(): Promise<WatchedProposal[]> {
    return await this.isAllowed() ? this.pending() : [];
  }

  /** The user agrees. The returned event is the payload for a future receiver; nothing is sent. */
  async confirm(eventKey: string): Promise<WatchedEvent | null> {
    if (!await this.isAllowed()) return null;
    const proposal = this.pending().find((candidate) => candidate.eventKey === eventKey);
    if (!proposal) return null;
    this.decide(eventKey, { status: 'confirmed', proposal });
    return { ...proposal, action: 'watched' };
  }

  /** The user disagrees. The proposal does not come back in this session. */
  async reject(eventKey: string): Promise<boolean> {
    if (!await this.isAllowed() || !this.pending().some((proposal) => proposal.eventKey === eventKey)) return false;
    this.decide(eventKey, { status: 'rejected' });
    return true;
  }

  /** Takes a confirmation back. Afterwards the title counts as rejected for this session. */
  async undo(eventKey: string): Promise<WatchedEvent | null> {
    if (!await this.isAllowed()) return null;
    const decision = this.decisions.get(eventKey);
    if (decision?.status !== 'confirmed') return null;
    this.decide(eventKey, { status: 'rejected' });
    return { ...decision.proposal, action: 'retracted' };
  }

  /** Call on revocation, opt-out or tab close: forgets everything and cancels calls in flight. */
  stop(): void {
    this.generation++;
    this.sessionId = null;
    this.observations = [];
    this.decisions.clear();
  }

  private pending(): WatchedProposal[] {
    return evaluateWatchProgress(this.observations)
      .flatMap(({ proposal }) => proposal && !this.decisions.has(proposal.eventKey) ? [proposal] : []);
  }

  private decide(eventKey: string, decision: Decision): void {
    this.decisions.set(eventKey, decision);
    this.observations = this.observations.filter((observation) => watchedEventKey(observation) !== eventKey);
  }

  private async isAllowed(): Promise<boolean> {
    const generation = this.generation;
    const siteUrl = `${this.siteOrigin}/`;
    const { hasPermission } = await this.permissionManager.checkHostPermission(siteUrl);
    if (generation !== this.generation) return false;
    if (!hasPermission || !this.adapterRegistry.getAdapterForUrl(new URL(siteUrl))) {
      this.stop();
      return false;
    }
    if (this.sessionId !== null && this.now() - this.lastObservedAtMs > SESSION_IDLE_MS) this.stop();
    return true;
  }
}
