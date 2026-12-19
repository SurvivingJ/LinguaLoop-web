/**
 * Shadowing end-of-turn detection (static/js/session/shadow-endpointer.js,
 * ADR-080): from loudness alone, when did the learner start and finish saying
 * the line back?
 */

import { describe, it, expect } from 'vitest';
import {
  createEndpointer,
  estimateDurationMs,
  median,
  rmsDb,
  turnLimits,
} from '../../static/js/session/shadow-endpointer.js';

const QUIET = -65;
const VOICE = -30;

/** Feed `ms` of one level; returns the events seen. */
function feed(ep, db, ms) {
  const events = [];
  for (let t = 0; t < ms; t += 20) {
    const ev = ep.push(db);
    if (ev) events.push(ev);
  }
  return events;
}

describe('rmsDb / median', () => {
  it('measures full-scale and silent blocks', () => {
    expect(rmsDb(new Float32Array(256).fill(1))).toBeCloseTo(0, 5);
    expect(rmsDb(new Float32Array(256))).toBe(-100);
    expect(rmsDb(null)).toBe(-100);
  });

  it('takes the middle value and ignores junk', () => {
    expect(median([3, 1, 2])).toBe(2);
    expect(median([4, 1, 2, 3])).toBe(2.5);
    expect(median([NaN, 5])).toBe(5);
    expect(Number.isNaN(median([]))).toBe(true);
  });
});

describe('estimateDurationMs / turnLimits', () => {
  it('scales by script and never goes under 0.8 s', () => {
    expect(estimateDurationMs('我们去吃饭吧', 'zh')).toBe(1500);
    expect(estimateDurationMs('ねこ', 'ja')).toBe(800);
    expect(estimateDurationMs('a b', 'en')).toBe(800);
  });

  it('asks for 40% of the line and caps the turn at three times its length + 2 s', () => {
    expect(turnLimits(3000, 700)).toEqual({ minSpokenMs: 1200, maxMs: 11000, silenceMs: 700 });
    expect(turnLimits(100).minSpokenMs).toBe(300);
    expect(turnLimits(100).silenceMs).toBe(700);
  });
});

describe('createEndpointer', () => {
  it('starts after sustained voice and ends after the silence', () => {
    const ep = createEndpointer({ floorDb: QUIET, minSpokenMs: 400, silenceMs: 700 });
    expect(feed(ep, QUIET, 400)).toEqual([]);
    expect(feed(ep, VOICE, 1000)).toEqual([{ type: 'start' }]);
    const end = feed(ep, QUIET, 800);
    expect(end).toHaveLength(1);
    expect(end[0]).toMatchObject({ type: 'done', reason: 'silence' });
    expect(end[0].spokenMs).toBeGreaterThanOrEqual(1000);
    expect(ep.state).toBe('over');
    expect(ep.push(VOICE)).toBeNull();
  });

  it('ignores a short click', () => {
    const ep = createEndpointer({ floorDb: QUIET });
    expect(feed(ep, VOICE, 100)).toEqual([]);
    expect(feed(ep, QUIET, 200)).toEqual([]);
    expect(ep.state).toBe('waiting');
  });

  it('treats a pause early in the line as a breath, not the end', () => {
    const ep = createEndpointer({ floorDb: QUIET, minSpokenMs: 2000, silenceMs: 700 });
    feed(ep, VOICE, 600);
    expect(feed(ep, QUIET, 1000)).toEqual([]); // spoke 0.6 s of 2 s: keep waiting
    feed(ep, VOICE, 1600);
    expect(feed(ep, QUIET, 800)).toEqual([{ type: 'done', reason: 'silence', spokenMs: 2200 }]);
  });

  it('reports no speech when nothing comes', () => {
    const ep = createEndpointer({ floorDb: QUIET, noSpeechMs: 1000 });
    const events = feed(ep, QUIET, 1200);
    expect(events).toEqual([{ type: 'no-speech' }]);
  });

  it('caps a turn that never goes quiet', () => {
    const ep = createEndpointer({ floorDb: QUIET, maxMs: 2000 });
    const events = feed(ep, VOICE, 2200);
    expect(events[0]).toEqual({ type: 'start' });
    expect(events[1]).toMatchObject({ type: 'done', reason: 'cap' });
  });

  it('follows a noisy room so steady noise is not speech', () => {
    const ep = createEndpointer({ floorDb: -60, noSpeechMs: 20000, maxMs: 20000 });
    // A fan at -50 dBFS: above the starting onset, but steady.
    const events = feed(ep, -50, 6000);
    expect(events).toEqual([]);
    expect(ep.floor).toBeGreaterThan(-55);
    // The learner speaks well above the fan.
    expect(feed(ep, -25, 400)).toEqual([{ type: 'start' }]);
  });

  it('finish() ends the turn by hand', () => {
    const ep = createEndpointer({ floorDb: QUIET });
    feed(ep, VOICE, 400);
    expect(ep.finish()).toMatchObject({ type: 'done', reason: 'manual' });
    expect(ep.finish()).toBeNull();
  });
});
