import { PlaybackObservation, WatchProgress } from './types.js';

/** Estimated share of the duration required for a watched proposal. */
export const WATCHED_THRESHOLD = 0.9;
/** Fastest advance that still counts as playing: 2x speed plus timer jitter. */
export const MAX_PLAYBACK_RATE = 2.1;
/** Nothing is assumed about what happened between samples further apart than this. */
export const MAX_SAMPLE_GAP_SECONDS = 30;
/** Durations this close are the same duration. */
export const DURATION_TOLERANCE_SECONDS = 1;
/** Shorter media is more likely an advert or trailer that the adapter did not recognize. */
export const MIN_TITLE_DURATION_SECONDS = 120;

interface Segment {
  from: number;
  to: number;
  duration: number;
}

interface Viewing {
  last: PlaybackObservation;
  ambiguous: boolean;
  longestDuration: number | null;
  segments: Segment[];
}

/**
 * Identity of one title within one viewing session, or null when the title is
 * missing or ambiguous. The adapter version is left out so that an update in the
 * middle of a session does not produce a second event.
 */
export function watchedEventKey(observation: PlaybackObservation): string | null {
  const { adapterId, mediaType, providerTitleId, title, season, episode, sessionId } = observation;
  if (!providerTitleId || !title.trim()) return null;
  if (mediaType === 'movie') {
    if (season !== null || episode !== null) return null;
  } else if (mediaType !== 'tv' || !isEpisodeNumber(season) || !isEpisodeNumber(episode)) {
    return null;
  }
  return JSON.stringify([adapterId, mediaType, providerTitleId, season, episode, sessionId]);
}

/**
 * Pure: the result depends only on the set of observations, not on their order
 * or on repeats. Returns one entry per identified title and session.
 */
export function evaluateWatchProgress(observations: readonly PlaybackObservation[]): WatchProgress[] {
  const ordered = observations
    .filter(isUsable)
    .map((observation) => ({ observation, tieBreak: tieBreak(observation) }))
    .sort((a, b) => a.observation.observedAtMs - b.observation.observedAtMs ||
      (a.tieBreak < b.tieBreak ? -1 : a.tieBreak > b.tieBreak ? 1 : 0));

  const progress = new WatchCoverage();
  for (const { observation } of ordered) progress.add(observation);
  return progress.results();
}

/** Consume samples in elapsed-time order. Decisions never recompute past adjacency. */
export class WatchCoverage {
  private viewings = new Map<string, Viewing>();
  private previous = new Map<string, PlaybackObservation>();

  interrupt(): void {
    this.previous.clear();
  }

  forget(key: string): void {
    this.viewings.delete(key);
    for (const [session, sample] of this.previous) {
      if (watchedEventKey(sample) === key) this.previous.delete(session);
    }
  }

  add(observation: PlaybackObservation): void {
    const previous = this.previous.get(observation.sessionId);
    this.previous.set(observation.sessionId, observation);
    const key = watchedEventKey(observation);
    if (key === null) return;

    const viewing: Viewing = this.viewings.get(key) ??
      { last: observation, ambiguous: false, longestDuration: null, segments: [] };
    this.viewings.set(key, viewing);
    viewing.ambiguous ||= viewing.last.title !== observation.title;
    viewing.last = observation;
    const duration = usableDuration(observation);
    if (duration !== null && duration > (viewing.longestDuration ?? 0)) {
      viewing.longestDuration = duration;
      viewing.segments = viewing.segments.filter(s => s.duration >= duration - DURATION_TOLERANCE_SECONDS);
    }

    if (previous && watchedEventKey(previous) === key) {
      const segment = playedSegment(previous, observation);
      if (segment && segment.duration >= viewing.longestDuration! - DURATION_TOLERANCE_SECONDS) {
        // Only equal durations can be merged: a later reading may invalidate one of them.
        viewing.segments = viewing.segments.filter(s => {
          if (s.duration !== segment.duration || s.to < segment.from || s.from > segment.to) return true;
          segment.from = Math.min(segment.from, s.from);
          segment.to = Math.max(segment.to, s.to);
          return false;
        });
        viewing.segments.push(segment);
      }
    }
  }

  results(): WatchProgress[] {
    return Array.from(this.viewings, ([key, viewing]) => toProgress(key, viewing));
  }
}

function toProgress(eventKey: string, { last, ambiguous, longestDuration, segments }: Viewing): WatchProgress {
  const playedSeconds = coveredSeconds(segments);
  const playedFraction = longestDuration === null ? null : Math.min(1, playedSeconds / longestDuration);
  const watched = longestDuration !== null && longestDuration >= MIN_TITLE_DURATION_SECONDS &&
    playedFraction !== null && playedFraction >= WATCHED_THRESHOLD && !ambiguous;
  return {
    eventKey,
    positionSeconds: last.positionSeconds,
    durationSeconds: longestDuration,
    playedSeconds,
    playedFraction,
    proposal: watched ? {
      eventKey,
      adapterId: last.adapterId,
      adapterVersion: last.adapterVersion,
      providerTitleId: last.providerTitleId!,
      title: last.title,
      mediaType: last.mediaType as 'movie' | 'tv',
      season: last.season,
      episode: last.episode,
      durationSeconds: longestDuration,
      playedSeconds,
      sessionId: last.sessionId,
    } : null,
  };
}

/** The stretch played between two neighbouring samples, or null for a pause, seek or gap. */
function playedSegment(from: PlaybackObservation, to: PlaybackObservation): Segment | null {
  const fromDuration = usableDuration(from);
  const toDuration = usableDuration(to);
  if (fromDuration === null || toDuration === null ||
      Math.abs(fromDuration - toDuration) > DURATION_TOLERANCE_SECONDS ||
      to.positionSeconds > toDuration + DURATION_TOLERANCE_SECONDS) return null;
  const elapsed = (to.observedAtMs - from.observedAtMs) / 1000;
  const advanced = to.positionSeconds - from.positionSeconds;
  if (elapsed > MAX_SAMPLE_GAP_SECONDS || advanced <= 0 || advanced > elapsed * MAX_PLAYBACK_RATE) return null;
  return { from: from.positionSeconds, to: to.positionSeconds, duration: Math.min(fromDuration, toDuration) };
}

/** Length of the union, so replaying a scene does not count twice. */
function coveredSeconds(segments: Segment[]): number {
  let covered = 0;
  let end = 0;
  for (const segment of [...segments].sort((a, b) => a.from - b.from)) {
    covered += Math.max(0, segment.to - Math.max(end, segment.from));
    end = Math.max(end, segment.to);
  }
  return covered;
}

function usableDuration({ durationSeconds }: PlaybackObservation): number | null {
  return durationSeconds !== null && Number.isFinite(durationSeconds) && durationSeconds > 0 ? durationSeconds : null;
}

function isEpisodeNumber(value: number | null): boolean {
  return Number.isSafeInteger(value) && value! >= 0;
}

function isUsable(observation: PlaybackObservation): boolean {
  return !!observation && !!observation.adapterId && !!observation.sessionId && typeof observation.title === 'string' &&
    Number.isFinite(observation.observedAtMs) &&
    Number.isFinite(observation.positionSeconds) && observation.positionSeconds >= 0;
}

function tieBreak(o: PlaybackObservation): string {
  return JSON.stringify([o.sessionId, o.adapterId, o.adapterVersion, o.mediaType, o.providerTitleId,
    o.season, o.episode, o.title, o.positionSeconds, o.durationSeconds]);
}
