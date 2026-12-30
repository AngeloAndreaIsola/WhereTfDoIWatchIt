import { DetectedMetadata, ObservationContext, PlaybackObservation, SiteAdapter } from '../types.js';

/**
 * Shared mock extraction. Chrome serializes this function itself, so its body
 * must only use parameters and target-realm globals (no imported runtime helpers).
 * The optional Document is strictly for explicit local preview; the injection
 * passes just the expected href and uses the actual target location and document.
 */
export function extractMockMetadata(expectedHref: string, previewDocument?: Document): DetectedMetadata | null {
  const isPreview = previewDocument !== undefined;
  const sourceUrl = isPreview ? expectedHref : location.href;
  if (!isPreview && sourceUrl !== expectedHref) return null;

  let url: URL;
  try {
    url = new URL(sourceUrl);
  } catch {
    return null;
  }
  if (url.hostname !== 'mock-streaming.localhost' || (!isPreview && url.protocol !== 'http:')) return null;
  // Do not access the target DOM before the URL, host and scheme checks above.
  const doc = previewDocument === undefined ? document : previewDocument;
  if (!doc) return null;

  const titleEl = doc.querySelector('[data-testid="media-title"], .media-title, h1');
  const rawTitle = titleEl?.textContent?.trim();
  if (!rawTitle) {
    return null;
  }

  // Check content type
  const typeMeta = doc.querySelector('meta[name="media-type"]')?.getAttribute('content');
  let contentType: 'movie' | 'tv' | 'unknown' = 'unknown';
  if (typeMeta === 'movie' || url.pathname.includes('/movie/')) {
    contentType = 'movie';
  } else if (typeMeta === 'tv' || typeMeta === 'episode' || url.pathname.includes('/tv/') || url.pathname.includes('/episode/')) {
    contentType = 'tv';
  }

  // Extract year
  const yearText = doc.querySelector('[data-testid="media-year"], .media-year')?.textContent;
  let year: number | null = null;
  if (yearText) {
    const match = yearText.match(/\b(19\d{2}|20\d{2})\b/);
    if (match) {
      year = parseInt(match[1], 10);
    }
  }

  // Extract episode info if TV
  let season: number | null = null;
  let episode: number | null = null;
  let episodeTitle: string | null = null;

  const seasonEpisodeEl = doc.querySelector('[data-testid="season-episode"], .season-episode');
  if (seasonEpisodeEl?.textContent) {
    const seMatch = seasonEpisodeEl.textContent.match(/S(\d+)\s*:\s*E(\d+)/i) ||
                    seasonEpisodeEl.textContent.match(/Season\s+(\d+)\s+Episode\s+(\d+)/i);
    if (seMatch) {
      const parsedSeason = parseInt(seMatch[1], 10);
      const parsedEpisode = parseInt(seMatch[2], 10);
      if (Number.isSafeInteger(parsedSeason) && parsedSeason >= 0 &&
          Number.isSafeInteger(parsedEpisode) && parsedEpisode >= 0) {
        season = parsedSeason;
        episode = parsedEpisode;
        if (contentType === 'unknown') contentType = 'tv';
      }
    }
  }

  const epTitleEl = doc.querySelector('[data-testid="episode-title"], .episode-title');
  if (epTitleEl?.textContent?.trim()) {
    episodeTitle = epTitleEl.textContent.trim();
    if (contentType === 'unknown') contentType = 'tv';
  }

  // Extract playback progress from HTML5 video element
  let playbackProgress = null;
  const video = doc.querySelector('video') as HTMLMediaElement | null;
  if (video) {
    const rawTime = video.currentTime;
    const rawDuration = video.duration;
    if (typeof rawTime === 'number' && Number.isFinite(rawTime) && rawTime >= 0 &&
        typeof rawDuration === 'number' && Number.isFinite(rawDuration) && rawDuration > 0) {
      const currentTime = Math.round(rawTime);
      const duration = Math.round(rawDuration);
      if (Number.isSafeInteger(currentTime) && Number.isSafeInteger(duration) && duration > 0) {
        const progressPercent = Math.min(100, Math.max(0, Math.round((currentTime / duration) * 100)));
        playbackProgress = { currentTime, duration, progressPercent };
      }
    }
  }

  return {
    title: rawTitle,
    contentType,
    year,
    season,
    episode,
    episodeTitle,
    playbackProgress,
    sourceUrl,
    siteAdapterId: 'mock-streaming-adapter',
    detectedAt: new Date().toISOString(),
  };
}

export const MOCK_ADAPTER_VERSION = '1';

/**
 * Mock streaming site adapter for offline testing and verification.
 * Target domain: mock-streaming.localhost
 *
 * Demonstrates:
 * - Detecting title, content type (movie or tv episode)
 * - Extracting season and episode info
 * - Detecting playback progress (video element currentTime / duration)
 * - Safe handling of missing or partial elements
 */
export class MockStreamingAdapter implements SiteAdapter {
  id = 'mock-streaming-adapter';
  name = 'Mock Streaming Service';
  domains = ['mock-streaming.localhost'];

  canHandle(url: URL): boolean {
    return this.domains.includes(url.hostname);
  }

  extract(document: Document, url: URL): DetectedMetadata | null {
    if (!this.canHandle(url)) {
      return null;
    }
    return extractMockMetadata(url.toString(), document);
  }

  observe(document: Document, url: URL, context: ObservationContext): PlaybackObservation | null {
    const metadata = this.extract(document, url);
    const videos = document.querySelectorAll('video');
    if (!metadata || metadata.title.length > 255 || videos.length !== 1 ||
        document.querySelector('[data-testid="advert"]')) return null;
    const { currentTime, duration } = videos[0];
    if (!Number.isFinite(currentTime) || currentTime < 0) return null;

    // extract() prefers "movie" when the page metadata and the path disagree.
    const declaredType = document.querySelector('meta[name="media-type"]')?.getAttribute('content');
    const conflictingType = metadata.contentType === 'movie' &&
      (declaredType === 'tv' || declaredType === 'episode' || /\/(tv|episode)\//.test(url.pathname) ||
        document.querySelector('[data-testid="season-episode"], .season-episode') !== null);

    const providerTitleId = singleValue(document, '[data-provider-title-id]',
      (element) => element.getAttribute('data-provider-title-id'));
    const episodeLabel = singleValue(document, '[data-testid="season-episode"], .season-episode',
      (element) => element.textContent);
    // extract() accepts a label such as "S1:E2-E3"; one observation needs exactly one episode.
    const exactEpisode = /^(S\d+\s*:\s*E\d+|Season\s+\d+\s+Episode\s+\d+)$/i.test(episodeLabel ?? '');

    return {
      adapterId: this.id,
      adapterVersion: MOCK_ADAPTER_VERSION,
      providerTitleId: /^[A-Za-z0-9_-]{1,64}$/.test(providerTitleId ?? '') ? providerTitleId : null,
      title: metadata.title,
      mediaType: conflictingType ? 'unknown' : metadata.contentType,
      season: exactEpisode ? metadata.season ?? null : null,
      episode: exactEpisode ? metadata.episode ?? null : null,
      positionSeconds: currentTime,
      durationSeconds: Number.isFinite(duration) && duration > 0 ? duration : null,
      observedAtMs: context.observedAtMs,
      sessionId: context.sessionId,
    };
  }
}

/** Returns the value only when every matching element agrees on it. */
function singleValue(document: Document, selector: string, read: (element: Element) => string | null): string | null {
  const values = new Set(Array.from(document.querySelectorAll(selector), (element) => read(element)?.trim() ?? ''));
  return values.size === 1 ? [...values][0] || null : null;
}
