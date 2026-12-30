import { describe, it, expect } from 'vitest';
import {
  evaluateWatchProgress,
  MAX_SAMPLE_GAP_SECONDS,
  MIN_TITLE_DURATION_SECONDS,
  WATCHED_THRESHOLD,
} from '../src/watched_progress.js';
import { PlaybackObservation } from '../src/types.js';

const DURATION = 1000;
const STEP = 10;

const observation = (at: number, position: number, extra: Partial<PlaybackObservation> = {}): PlaybackObservation => ({
  adapterId: 'mock-streaming-adapter',
  adapterVersion: '1',
  providerTitleId: '1001',
  title: 'The Test Film',
  mediaType: 'movie',
  season: null,
  episode: null,
  positionSeconds: position,
  durationSeconds: DURATION,
  observedAtMs: at * 1000,
  sessionId: 'session-1',
  ...extra,
});

/** Samples every STEP seconds of wall time while playing from one position to another. */
const play = (at: number, from: number, to: number, extra: Partial<PlaybackObservation> = {}, rate = 1) => {
  const samples: PlaybackObservation[] = [];
  for (let position = from; position <= to; position += STEP * rate) {
    samples.push(observation(at + (position - from) / rate, position, extra));
  }
  return samples;
};

const episode = (number: number, extra: Partial<PlaybackObservation> = {}): Partial<PlaybackObservation> =>
  ({ mediaType: 'tv', title: 'Example Series', season: 2, episode: number, ...extra });

const proposals = (observations: PlaybackObservation[]) =>
  evaluateWatchProgress(observations).flatMap(({ proposal }) => proposal ? [proposal] : []);

describe('watched threshold', () => {
  it('proposes exactly at the threshold and not one sample before it', () => {
    const threshold = DURATION * WATCHED_THRESHOLD;
    expect(proposals(play(0, 0, threshold - STEP))).toEqual([]);
    expect(proposals(play(0, 0, threshold))).toEqual([expect.objectContaining({
      title: 'The Test Film', mediaType: 'movie', playedSeconds: threshold, durationSeconds: DURATION,
    })]);
  });

  it('does not treat seeking to the end as watching', () => {
    const [progress] = evaluateWatchProgress([...play(0, 0, 50), ...play(60, 940, 1000)]);
    expect(progress.positionSeconds).toBe(1000);
    expect(progress.playedSeconds).toBe(110);
    expect(progress.proposal).toBeNull();
  });

  it('counts 2x playback but not a faster scrub', () => {
    expect(proposals(play(0, 0, 1000, {}, 2))).toHaveLength(1);
    expect(proposals(play(0, 0, 1000, {}, 4))).toEqual([]);
  });

  it('assumes nothing about a gap between samples', () => {
    const at = 450 + MAX_SAMPLE_GAP_SECONDS + 1;
    const [progress] = evaluateWatchProgress([...play(0, 0, 450), ...play(at, 481, 501)]);
    expect(progress.playedSeconds).toBe(470);
  });
});

describe('repeats and order', () => {
  const samples = play(0, 0, 950);
  const expected = evaluateWatchProgress(samples);

  it('ignores duplicates', () => {
    expect(evaluateWatchProgress([...samples, ...samples])).toEqual(expected);
  });

  it('ignores arrival order', () => {
    const shuffled = [...samples.filter((_, i) => i % 3 === 1), ...samples.filter((_, i) => i % 3 !== 1).reverse()];
    expect(evaluateWatchProgress(shuffled)).toEqual(expected);
  });

  it('gives the same result for conflicting samples taken at the same instant', () => {
    const conflicting = [...samples, observation(100, 700), observation(100, 5)];
    expect(evaluateWatchProgress([...conflicting].reverse())).toEqual(evaluateWatchProgress(conflicting));
  });

  it('keeps the event key when more is played, and changes it for a new session', () => {
    const [first] = proposals(play(0, 0, 900));
    expect(proposals(samples)[0].eventKey).toBe(first.eventKey);
    expect(proposals(play(0, 0, 900, { sessionId: 'session-2' }))[0].eventKey).not.toBe(first.eventKey);
    expect(proposals(play(0, 0, 900, { adapterVersion: '2' }))[0].eventKey).toBe(first.eventKey);
  });

  it('does not modify its input', () => {
    const input = Object.freeze([...samples].reverse().map((sample) => Object.freeze(sample)));
    expect(evaluateWatchProgress(input)).toEqual(expected);
  });
});

describe('player behaviour', () => {
  it('adds nothing while paused and continues afterwards', () => {
    const paused = Array.from({ length: 500 }, (_, i) => observation(410 + i * STEP, 400));
    const [beforeResume] = evaluateWatchProgress([...play(0, 0, 400), ...paused]);
    expect(beforeResume.playedSeconds).toBe(400);
    expect(proposals([...play(0, 0, 400), ...paused, ...play(5410, 400, 900)])).toHaveLength(1);
  });

  it('counts a replayed part once after seeking back', () => {
    const halfThreeTimes = [...play(0, 0, 500), ...play(510, 0, 500), ...play(1020, 0, 500)];
    const [progress] = evaluateWatchProgress(halfThreeTimes);
    expect(progress.playedSeconds).toBe(500);
    expect(progress.proposal).toBeNull();
  });

  it('gives one proposal with one key when the whole title is replayed in a session', () => {
    const once = play(0, 0, 1000);
    const [first] = proposals(once);
    expect(proposals([...once, ...play(1010, 0, 1000)]).map(({ eventKey }) => eventKey)).toEqual([first.eventKey]);
  });

  it('continues after a page reload within the session', () => {
    const reloaded = [...play(0, 0, 500), observation(503, 0, { durationSeconds: null }), ...play(506, 500, 900)];
    expect(proposals(reloaded)).toHaveLength(1);
  });

  it('separates episodes when the next one starts without a page load', () => {
    const first = play(0, 0, 1000, episode(3));
    const partOfNext = play(1010, 0, 500, episode(4));
    const result = evaluateWatchProgress([...first, ...partOfNext]);
    expect(result.map(({ playedSeconds, proposal }) => [playedSeconds, proposal?.episode])).toEqual([[1000, 3], [500, undefined]]);
    const both = proposals([...first, ...play(1010, 0, 1000, episode(4))]);
    expect(both.map((proposal) => proposal.episode)).toEqual([3, 4]);
    expect(new Set(both.map(({ eventKey }) => eventKey)).size).toBe(2);
  });

  it('does not bridge two titles that alternate', () => {
    const mixed = play(0, 0, 1000).map((sample, i) => i % 2 ? { ...sample, ...episode(1) } : sample);
    expect(evaluateWatchProgress(mixed).map(({ playedSeconds }) => playedSeconds)).toEqual([0, 0]);
  });
});

describe('duration', () => {
  it.each([null, 0, -1, NaN, Infinity])('gives no proposal for duration %s', (durationSeconds) => {
    const [progress] = evaluateWatchProgress(play(0, 0, 1000, { durationSeconds }));
    expect(progress).toMatchObject({ durationSeconds: null, playedFraction: null, proposal: null });
  });

  it('does not count an advert towards the title', () => {
    const advert = play(0, 0, 200, { durationSeconds: 200 });
    const [progress] = evaluateWatchProgress([...advert, ...play(210, 0, 800)]);
    expect(progress).toMatchObject({ durationSeconds: DURATION, playedSeconds: 800, proposal: null });
    expect(proposals([...advert, ...play(210, 0, 900)])).toHaveLength(1);
  });

  it('does not propose a title after only a short advert was played', () => {
    const durationSeconds = MIN_TITLE_DURATION_SECONDS - STEP;
    expect(proposals(play(0, 0, durationSeconds, { durationSeconds }))).toEqual([]);
  });

  it('gives no proposal for a live duration that keeps growing', () => {
    const live = play(0, 0, 1000).map((sample) => ({ ...sample, durationSeconds: sample.positionSeconds + 200 }));
    expect(proposals(live)).toEqual([]);
  });

  it('does not count positions beyond the duration', () => {
    expect(evaluateWatchProgress(play(0, 1010, 2000))[0]).toMatchObject({ playedSeconds: 0, proposal: null });
  });

  it('accepts rounding differences in the duration', () => {
    const jitter = play(0, 0, 950).map((sample, i) => ({ ...sample, durationSeconds: DURATION + (i % 2) * 0.4 }));
    expect(proposals(jitter)).toHaveLength(1);
  });
});

describe('identity', () => {
  it('never mixes a film and a series with the same number', () => {
    const film = play(0, 0, 500);
    const series = play(510, 500, 1000, episode(1));
    expect(evaluateWatchProgress([...film, ...series]).map(({ playedSeconds }) => playedSeconds)).toEqual([500, 500]);
    expect(proposals([...film, ...series])).toEqual([]);
    const [a] = proposals(play(0, 0, 1000));
    const [b] = proposals(play(0, 0, 1000, episode(1)));
    expect(a.eventKey).not.toBe(b.eventKey);
  });

  it.each<[string, Partial<PlaybackObservation>]>([
    ['no provider id', { providerTitleId: null }],
    ['a blank title', { title: '  ' }],
    ['an unknown media type', { mediaType: 'unknown' }],
    ['a film with an episode number', { season: 1, episode: 2 }],
    ['a series without a season', episode(3, { season: null })],
    ['a series without an episode', episode(3, { episode: null })],
    ['a fractional episode', episode(1.5)],
  ])('gives no progress or proposal for %s', (_, extra) => {
    expect(evaluateWatchProgress(play(0, 0, 1000, extra))).toEqual([]);
  });

  it('gives no proposal when one provider id carries two titles', () => {
    expect(proposals([...play(0, 0, 1000), ...play(1010, 0, 100, { title: 'Another Film' })])).toEqual([]);
  });

  it('skips malformed samples', () => {
    const malformed = [null, {}, observation(5, NaN), observation(5, -1), observation(NaN, 5)] as PlaybackObservation[];
    expect(evaluateWatchProgress(malformed)).toEqual([]);
    expect(proposals([...malformed, ...play(0, 0, 900)])).toHaveLength(1);
  });
});
