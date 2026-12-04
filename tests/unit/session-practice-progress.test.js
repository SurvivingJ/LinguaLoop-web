/**
 * Practice progress ("exercises left"): the pure helpers in session/progress.js, the new-word
 * drill's remaining-work figures, and the practice and speed-round players' reports to the
 * session frame. Wording is the English fallback (no i18n bundle is loaded here).
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import {
  pendingProgress,
  leftText,
  wordsLeftText,
  roundText,
  shortLeftText,
  doneFraction,
} from '../../static/js/session/progress.js';
import { progressEndText } from '../../static/js/session/players/_exercise_shell.js';
import { createDrill } from '../../static/js/session/players/intro_drill.js';
import { mount as mountPractice } from '../../static/js/session/players/practice.js';
import { mount as mountSpeed } from '../../static/js/session/players/speed_round.js';

beforeEach(() => {
  window.LinguaI18n = undefined;
});

describe('pendingProgress', () => {
  it('counts exercises and the distinct words among them', () => {
    const p = pendingProgress([{ sense_id: 1 }, { sense_id: 2 }, { sense_id: 1 }, {}]);
    expect(p).toMatchObject({ left: 4, words: 2, atLeast: false });
  });

  it('does not count ladder checkpoint / final-test markers', () => {
    const p = pendingProgress([
      { sense_id: 1 },
      { is_gate_marker: true, sense_id: 9 },
      { is_stress_test_marker: true },
    ]);
    expect(p).toMatchObject({ left: 1, words: 1 });
  });

  it('adds work held outside the list (the new-word drill)', () => {
    const p = pendingProgress([{ sense_id: 5 }], {
      atLeast: true,
      extra: { exercises: 6, senseIds: [5, 7] },
    });
    expect(p).toMatchObject({ left: 7, words: 2, atLeast: true });
  });
});

describe('wording', () => {
  it('says how many exercises are left, singular and "at least"', () => {
    expect(leftText({ left: 7 })).toBe('7 exercises left');
    expect(leftText({ left: 1 })).toBe('1 exercise left');
    expect(leftText({ left: 4, atLeast: true })).toBe('At least 4 exercises left');
    expect(leftText({ left: 1, atLeast: true })).toBe('At least 1 exercise left');
    expect(leftText({ left: 0 })).toBe('All done');
  });

  it('words, rounds and the short form', () => {
    expect(wordsLeftText(4)).toBe('4 words left');
    expect(wordsLeftText(1)).toBe('1 word left');
    expect(roundText(1, 3)).toBe('Round 1 of 3');
    expect(shortLeftText(7)).toBe('7 left');
  });

  it('the bar fills as the count falls and never leaves 0..1', () => {
    expect(doneFraction({ left: 8, total: 8 })).toBe(0);
    expect(doneFraction({ left: 2, total: 8 })).toBe(0.75);
    expect(doneFraction({ left: 0, total: 8 })).toBe(1);
    expect(doneFraction({ left: 9, total: 8 })).toBe(0); // a lower-bound count that grew
  });
});

describe('progressEndText', () => {
  it('practice mode (strip shows the count): accuracy only', () => {
    expect(progressEndText(7, 3, 4, true)).toBe('75%');
    expect(progressEndText(7, 0, 0, true)).toBe('');
  });

  it('elsewhere: "7 left · 75%", and just "7 left" before an answer', () => {
    expect(progressEndText(7, 3, 4, false)).toBe('7 left · 75%');
    expect(progressEndText(7, 0, 0, false)).toBe('7 left');
  });

  it('nothing is left once the round is done', () => {
    expect(progressEndText(0, 3, 4, false)).toBe('75%');
  });
});

describe('new-word drill remaining work', () => {
  const words = [
    { sense_id: 11, stage: 1, target: 3, cap: 8, cold: false, formats: ['recall_mc'] },
    { sense_id: 12, stage: 1, target: 2, cap: 8, cold: false, formats: ['recall_mc'] },
  ];

  it('starts at the right answers every word needs, and lists the words', () => {
    const d = createDrill(words, { rng: () => 0.5 });
    expect(d.exercisesLeft()).toBe(5);
    expect(d.activeSenseIds().sort()).toEqual([11, 12]);
  });

  it('a counted answer takes one off; a miss holds', () => {
    const d = createDrill(words, { rng: () => 0.5 });
    const first = d.next();
    d.answer(first, { correct: false });
    expect(d.exercisesLeft()).toBe(5);
    const second = d.next();
    d.answer(second, { correct: true });
    expect(d.exercisesLeft()).toBe(4);
  });
});

// ---------------------------------------------------------------------------
// Players
// ---------------------------------------------------------------------------

const flush = () => new Promise((r) => setTimeout(r, 0));
let realER;
let initOpts;
let requeue;

function fakeFrame(inStrip) {
  return {
    progressInStrip: inStrip,
    setHeader: vi.fn(),
    setProgress: vi.fn(),
    onBack: vi.fn(() => () => {}),
  };
}
const lastProgress = (f) => f.setProgress.mock.calls.at(-1)[0];
const lastEnd = (f) =>
  f.setHeader.mock.calls
    .map((c) => c[0])
    .filter((o) => 'end' in o)
    .at(-1).end;
const lastSubtitle = (f) =>
  f.setHeader.mock.calls
    .map((c) => c[0])
    .filter((o) => 'subtitle' in o)
    .at(-1).subtitle;

beforeEach(() => {
  realER = window.ExRenderers;
  initOpts = null;
  requeue = false;
  window.ExRenderers = {
    init: (o) => {
      initOpts = o;
    },
    dispatch: vi.fn(),
    escHtml: (s) => String(s),
    shuffleArr: (a) => a.slice(),
  };
  window.authFetch = vi.fn(async (url) => {
    const u = String(url);
    if (u.startsWith('/api/practice/session')) {
      const items = [1, 2, 3, 2].map((sid, i) => ({
        exercise_id: `ex-${i}`,
        exercise_type: 'mc',
        expected_seconds: 10,
        sense_id: sid,
        content: {},
      }));
      return { ok: true, json: async () => ({ items }) };
    }
    if (u.startsWith('/api/practice/attempt')) return { ok: true, json: async () => ({ requeue }) };
    return { ok: true, json: async () => ({}) };
  });
});

afterEach(() => {
  window.ExRenderers = realER;
  delete window.authFetch;
});

describe('practice player progress', () => {
  async function start(inStrip) {
    const frame = fakeFrame(inStrip);
    mountPractice(document.createElement('div'), {
      item: { mode: 'acquisition', minutes: 10 },
      languageId: 7,
      frame,
    });
    await flush();
    return frame;
  }

  it('reports everything left, and the words, when the round opens', async () => {
    const frame = await start(true);
    expect(lastProgress(frame)).toMatchObject({ left: 4, words: 3, total: 4 });
    expect(lastSubtitle(frame)).toBe('3 words left');
    expect(lastEnd(frame)).toBe('');
  });

  it('a right answer takes one off at once', async () => {
    const frame = await start(true);
    initOpts.submitAttempt(true, {});
    await flush();
    expect(lastProgress(frame).left).toBe(3);
    expect(lastEnd(frame)).toBe('100%');
  });

  it('a miss that comes back keeps the count where it was', async () => {
    const frame = await start(true);
    initOpts.submitAttempt(true, {});
    await flush();
    initOpts.nextExercise();
    requeue = true;
    initOpts.submitAttempt(false, {});
    await flush();
    expect(lastProgress(frame).left).toBe(3); // 2 more in the list + 1 retry
    initOpts.nextExercise();
    expect(lastProgress(frame).left).toBe(3);
  });

  it('a miss that does not come back counts as done', async () => {
    const frame = await start(true);
    initOpts.submitAttempt(false, {});
    await flush();
    expect(lastProgress(frame).left).toBe(3);
  });

  it('outside practice mode the header carries "N left · accuracy"', async () => {
    const frame = await start(false);
    expect(lastEnd(frame)).toBe('4 left');
    initOpts.submitAttempt(true, {});
    await flush();
    expect(lastEnd(frame)).toBe('3 left · 100%');
  });

  it('reports nothing left when the round is finished', async () => {
    const frame = await start(true);
    for (let i = 0; i < 4; i++) {
      initOpts.submitAttempt(true, {});
      await flush();
      initOpts.nextExercise();
    }
    expect(lastProgress(frame)).toMatchObject({ left: 0, words: 0 });
  });
});

describe('speed round progress', () => {
  it('counts the rest of the list, with no word figure', async () => {
    window.authFetch = vi.fn(async () => ({
      ok: true,
      json: async () => ({
        items: [1, 2, 3].map((sid, i) => ({
          exercise_id: `s-${i}`,
          exercise_type: 'mc',
          sense_id: sid,
          content: {},
        })),
        seconds_per_item: 8,
      }),
    }));
    const frame = fakeFrame(false);
    mountSpeed(document.createElement('div'), { item: {}, languageId: 7, frame });
    await flush();
    expect(lastProgress(frame)).toMatchObject({ left: 3, words: 0, total: 3 });
    initOpts.submitAttempt(true, {}, false);
    await flush();
    expect(lastProgress(frame).left).toBe(2);
    expect(lastEnd(frame)).toBe('2 left · 100%');
  });
});
