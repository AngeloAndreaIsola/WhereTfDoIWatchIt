/**
 * Extension type contracts for WT-049.
 */

export type ContentType = 'movie' | 'tv' | 'unknown';

export interface PlaybackProgress {
  currentTime: number;
  duration: number;
  progressPercent: number;
}

export interface DetectedMetadata {
  title: string;
  contentType: ContentType;
  year?: number | null;
  season?: number | null;
  episode?: number | null;
  episodeTitle?: string | null;
  playbackProgress?: PlaybackProgress | null;
  sourceUrl: string;
  siteAdapterId: string;
  detectedAt: string;
}

/**
 * One playback sample. Nullable fields may be missing; docs/EXTENSION.md states
 * what each missing field means. It never carries a URL or other page text.
 */
export interface PlaybackObservation {
  adapterId: string;
  adapterVersion: string;
  providerTitleId: string | null;
  title: string;
  mediaType: ContentType;
  season: number | null;
  episode: number | null;
  positionSeconds: number;
  /** Null when the player reports no usable duration (missing, zero, infinite). */
  durationSeconds: number | null;
  observedAtMs: number;
  /** Random id owned by the extension, not the page, so it survives a reload. */
  sessionId: string;
}

export interface ObservationContext {
  sessionId: string;
  observedAtMs: number;
}

export interface WatchedProposal {
  /** Same viewing, same key: a receiver can drop repeats. */
  eventKey: string;
  adapterId: string;
  adapterVersion: string;
  providerTitleId: string;
  title: string;
  mediaType: 'movie' | 'tv';
  season: number | null;
  episode: number | null;
  durationSeconds: number;
  playedSeconds: number;
  sessionId: string;
}

export interface WatchProgress {
  eventKey: string;
  positionSeconds: number;
  durationSeconds: number | null;
  playedSeconds: number;
  playedFraction: number | null;
  proposal: WatchedProposal | null;
}

/** Produced only by a user decision. A retraction reuses the key it undoes. */
export interface WatchedEvent extends WatchedProposal {
  action: 'watched' | 'retracted';
}

export interface SiteAdapter {
  id: string;
  name: string;
  domains: string[];
  canHandle(url: URL): boolean;
  extract(document: Document, url: URL): DetectedMetadata | null;
  observe?(document: Document, url: URL, context: ObservationContext): PlaybackObservation | null;
}

export type CapabilityScope = 'title:send' | 'watchlist:read' | 'metadata:resolve';

export interface CapabilityToken {
  token: string;
  issuedAt: number;
  expiresAt: number;
  scopes: CapabilityScope[];
  origin: string;
}

export interface HandshakeInitRequest {
  clientNonce: string;
}

export interface HandshakeInitResponse {
  challengeId: string;
  serverNonce: string;
  authorizationUrl: string;
}

export interface HandshakeExchangeRequest {
  challengeId: string;
  clientNonce: string;
  serverNonce: string;
  requestedScopes: CapabilityScope[];
}

export interface HandshakeExchangeResponse {
  capabilityToken: CapabilityToken;
  state: 'granted' | 'denied';
}

export interface HostPermissionStatus {
  hasPermission: boolean;
  domain: string;
}
