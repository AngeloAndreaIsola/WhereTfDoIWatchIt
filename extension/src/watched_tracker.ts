import { AdapterRegistry } from './adapters/index.js';
import { PermissionManager } from './permissions.js';
import { PlaybackObservation, WatchedEvent, WatchedProposal } from './types.js';
import { WatchCoverage, watchedEventKey } from './watched_progress.js';

/** A session ends after this long without an observation. */
export const SESSION_IDLE_MS = 4 * 60 * 60 * 1000;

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
  private coverage = new WatchCoverage();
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
    this.now = options.now ?? (() => performance.now());
    this.newSessionId = options.newSessionId ?? (() => crypto.randomUUID());
  }

  /** Reads one observation, or returns null without touching the page when not allowed. */
  async sample(document: Document, urlStr: string): Promise<PlaybackObservation | null> {
    const access = await this.authorize();
    if (access?.generation !== this.generation) return null;
    try {
      const url = new URL(urlStr);
      if (url.origin !== this.siteOrigin) return this.interrupt();
      const { observedAtMs } = access;
      const sessionId = this.sessionId ?? this.newSessionId();
      const observation = access.adapter.observe?.(document, url, { sessionId, observedAtMs });
      if (!observation) return this.interrupt();
      this.sessionId = sessionId;
      this.lastObservedAtMs = observedAtMs;
      const key = watchedEventKey(observation);
      if (key === null || this.decisions.has(key)) this.coverage.interrupt();
      else this.coverage.add({ ...observation });
      return observation;
    } catch {
      return this.interrupt();
    }
  }

  private interrupt(): null {
    this.coverage.interrupt();
    return null;
  }

  async pendingProposals(): Promise<WatchedProposal[]> {
    return (await this.authorize())?.generation === this.generation ? this.pending() : [];
  }

  /** The user agrees. The returned event is the payload for a future receiver; nothing is sent. */
  async confirm(eventKey: string): Promise<WatchedEvent | null> {
    if ((await this.authorize())?.generation !== this.generation) return null;
    const proposal = this.pending().find((candidate) => candidate.eventKey === eventKey);
    if (!proposal) return null;
    this.decide(eventKey, { status: 'confirmed', proposal });
    return { ...proposal, action: 'watched' };
  }

  /** The user disagrees. The proposal does not come back in this session. */
  async reject(eventKey: string): Promise<boolean> {
    if ((await this.authorize())?.generation !== this.generation ||
        !this.pending().some((proposal) => proposal.eventKey === eventKey)) return false;
    this.decide(eventKey, { status: 'rejected' });
    return true;
  }

  /** Takes a confirmation back. Afterwards the title counts as rejected for this session. */
  async undo(eventKey: string): Promise<WatchedEvent | null> {
    if ((await this.authorize())?.generation !== this.generation) return null;
    const decision = this.decisions.get(eventKey);
    if (decision?.status !== 'confirmed') return null;
    this.decide(eventKey, { status: 'rejected' });
    return { ...decision.proposal, action: 'retracted' };
  }

  /** Call on revocation, opt-out or tab close: forgets everything and cancels calls in flight. */
  stop(): void {
    this.generation++;
    this.sessionId = null;
    this.coverage = new WatchCoverage();
    this.decisions.clear();
  }

  private pending(): WatchedProposal[] {
    return this.coverage.results()
      .flatMap(({ proposal }) => proposal && !this.decisions.has(proposal.eventKey) ? [proposal] : []);
  }

  private decide(eventKey: string, decision: Decision): void {
    this.decisions.set(eventKey, decision);
    this.coverage.forget(eventKey);
  }

  private async authorize() {
    const generation = this.generation;
    const siteUrl = `${this.siteOrigin}/`;
    try {
      const { hasPermission } = await this.permissionManager.checkHostPermission(siteUrl);
      if (generation !== this.generation) return null;
      const adapter = hasPermission && this.adapterRegistry.getAdapterForUrl(new URL(siteUrl));
      const observedAtMs = this.now();
      if (adapter && Number.isFinite(observedAtMs)) {
        const age = observedAtMs - this.lastObservedAtMs;
        if (this.sessionId !== null && (age < 0 || age > SESSION_IDLE_MS)) this.stop();
        return { generation: this.generation, adapter, observedAtMs };
      }
    } catch {
      // A failed permission or registry lookup cannot authorize access.
    }
    if (generation === this.generation) this.stop();
    return null;
  }
}
