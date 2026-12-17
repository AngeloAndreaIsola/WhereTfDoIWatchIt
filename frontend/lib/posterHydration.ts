export const POSTER_IMAGE_BASE = "https://image.tmdb.org/t/p/w500";

type ContentType = "movie" | "series";
type Listener = () => void;

interface PosterRequest {
  key: string;
  identity: string;
  tmdbId: number | null;
  contentType: ContentType;
  path: string;
  scraper?: { source: "scraper"; title: string; year: number; contentType: ContentType };
}

interface Lookup {
  request: PosterRequest;
  subscribers: number;
  attempts: number;
}

const CACHE_LIMIT = 256;
const MAX_QUEUED = 64;
const SUCCESS_TTL = 15 * 60_000;
const MISS_TTL = 60_000;
const BROKEN_IMAGE_TTL = 15 * 60_000;
const MAX_ATTEMPTS = 3;

const results = new Map<string, { url: string | null; expires: number }>();
const failedImages = new Map<string, { replacement: boolean; expires: number }>();
const listeners = new Set<Listener>();
const queued = new Map<string, Lookup>();
const deferred = new Map<string, Lookup>();
let running: Lookup | undefined;
let waitUntil = 0;
let wakeTimer: ReturnType<typeof setTimeout> | undefined;

export function posterImageUrl(path: string) {
  const value = path.trim();
  if (/^\/[a-z0-9_-]+\.(jpg|jpeg|png|webp)$/i.test(value)) return POSTER_IMAGE_BASE + value;
  try {
    const url = new URL(value);
    if (url.protocol === "https:" || url.protocol === "http:") return url.href;
  } catch {
    return null;
  }
  return null;
}

export function posterRequest(tmdbId?: number | null, contentType?: string, path = ""): PosterRequest | null {
  if (!tmdbId || !Number.isSafeInteger(tmdbId) || tmdbId < 1 ||
      (contentType !== "movie" && contentType !== "series")) return null;
  const identity = JSON.stringify(["tmdb", contentType, tmdbId]);
  return { tmdbId, identity, contentType, path, key: JSON.stringify([identity, path]) };
}

export function scraperPosterRequest(card: {
  source: "scraper"; title: string; year: number | null; contentType: string;
}, path = ""): PosterRequest | null {
  const title = card.title.trim();
  if (!title || title.length > 255 || !Number.isInteger(card.year) ||
      card.year! < 1870 || card.year! > 2100 ||
      (card.contentType !== "movie" && card.contentType !== "series")) return null;
  const normalizedTitle = title.normalize("NFKC").toLocaleLowerCase().replace(/\s+/g, " ");
  const identity = JSON.stringify(["scraper", card.contentType, normalizedTitle, card.year]);
  return {
    tmdbId: null, identity, contentType: card.contentType, path,
    scraper: { source: "scraper", title, year: card.year!, contentType: card.contentType },
    // A scraper search is identified by its typed text identity. The scraped
    // image path is only a display fallback and must not create another lookup.
    key: identity,
  };
}

function read<T extends { expires: number }>(cache: Map<string, T>, key: string) {
  const entry = cache.get(key);
  return entry && entry.expires > Date.now() ? entry : undefined;
}

function remember<T>(cache: Map<string, T>, key: string, value: T) {
  cache.delete(key);
  cache.set(key, value);
  if (cache.size > CACHE_LIMIT) cache.delete(cache.keys().next().value!);
}

function failedImage(request: PosterRequest, url: string) {
  return read(failedImages, JSON.stringify([request.identity, url]));
}

export function reportPosterFailure(request: PosterRequest, url: string, replacement: boolean) {
  remember(failedImages, JSON.stringify([request.identity, url]), {
    replacement: replacement || !!failedImage(request, url)?.replacement,
    expires: Date.now() + BROKEN_IMAGE_TTL,
  });
  listeners.forEach((listener) => listener());
}

export function displayedPoster(request: PosterRequest, original: string | null) {
  if (original && !failedImage(request, original)) return original;
  const replacement = read(results, request.key)?.url;
  return replacement && !failedImage(request, replacement) ? replacement : null;
}

export function subscribeToPosters(listener: Listener) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

function enqueue(job: Lookup) {
  const pending = queued.size < MAX_QUEUED && deferred.size === 0 ? queued : deferred;
  pending.set(job.request.key, job);
}

function postpone() {
  clearTimeout(wakeTimer);
  wakeTimer = undefined;
  if (running) return;
  // Admit still-subscribed overflow in order as queue slots open up.
  while (queued.size < MAX_QUEUED && deferred.size > 0) {
    const job = deferred.values().next().value as Lookup;
    deferred.delete(job.request.key);
    queued.set(job.request.key, job);
  }
  if (queued.size === 0) return;
  if (waitUntil > Date.now()) {
    wakeTimer = setTimeout(postpone, waitUntil - Date.now());
    return;
  }
  const next = queued.values().next().value as Lookup;
  queued.delete(next.request.key);
  running = next;
  void lookupPoster(next);
}

function retryDelay(header: string | null) {
  const seconds = header && /^\d+$/.test(header)
    ? Number(header)
    : (Date.parse(header ?? "") - Date.now()) / 1000;
  return Math.min(86_400, Math.max(1, Number.isNaN(seconds) ? 60 : seconds)) * 1000;
}

async function lookupPoster(job: Lookup) {
  const { request } = job;
  let url: string | null = null;
  let retry = false;
  try {
    job.attempts++;
    const urlPath = request.scraper
      ? "/api/scrapers/poster/"
      : `/api/movie/${request.tmdbId}/poster/`;
    const body = request.scraper
      ? { source: "scraper", title: request.scraper.title, year: request.scraper.year, content_type: request.contentType }
      : { content_type: request.contentType, poster_path: request.path };
    const response = await fetch(urlPath, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: AbortSignal.timeout(10_000),
      body: JSON.stringify(body),
    });
    const retryAfter = response.headers?.get("Retry-After");
    if (response.status === 429 || (response.status === 503 && retryAfter === "1")) {
      const delay = response.status === 429 ? retryDelay(retryAfter ?? null) : job.attempts * 1000;
      waitUntil = Date.now() + delay;
      retry = job.subscribers > 0 && job.attempts < MAX_ATTEMPTS;
    } else if (response.ok) {
      const { poster_path: path } = await response.json();
      const candidate = typeof path === "string" ? posterImageUrl(path) : null;
      if (candidate && candidate !== posterImageUrl(request.path) && !failedImage(request, candidate)) {
        url = candidate;
      }
    }
  } catch {
    // Transport and response failures use the same short-lived fallback.
  } finally {
    running = undefined;
    if (retry) {
      enqueue(job);
    } else {
      const expires = Math.max(waitUntil, Date.now() + (url ? SUCCESS_TTL : MISS_TTL));
      remember(results, request.key, { url, expires });
      listeners.forEach((listener) => listener());
    }
    postpone();
  }
}

export function schedulePoster(request: PosterRequest) {
  const original = posterImageUrl(request.path);
  if (read(results, request.key) || (original && failedImage(request, original)?.replacement)) {
    return;
  }

  const active = running?.request.key === request.key
    ? running
    : queued.get(request.key) ?? deferred.get(request.key);
  const job = active ?? { request, subscribers: 0, attempts: 0 };
  job.subscribers++;
  if (!active) {
    enqueue(job);
    // Let all inventory effects and their preceding cleanups settle first.
    queueMicrotask(postpone);
  }
  return () => {
    job.subscribers--;
    if (job.subscribers === 0) {
      if (queued.get(request.key) === job) queued.delete(request.key);
      if (deferred.get(request.key) === job) deferred.delete(request.key);
      if (queued.size === 0 && deferred.size === 0) clearTimeout(wakeTimer);
    }
  };
}
