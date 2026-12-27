/**
 * Unit tests for static/js/session/runsheet.js — the Today card run-sheet.
 */

import { describe, it, expect } from 'vitest';
import { buildRunSheet, renderRunSheet } from '../../static/js/session/runsheet.js';

const stats = (over = {}) => ({
  reviews_due: 34,
  review_minutes: 11.3,
  new_words_target: 10,
  new_words_started: 0,
  new_words_left: 10,
  new_words_minutes: 30,
  ...over,
});

const queue = () => [
  { kind: 'flashcards', id: 'flashcards_1', cards: 15, is_completed: false },
  { kind: 'prestudy', id: 'prestudy_a', minutes_est: 3, is_completed: false },
  { kind: 'test', id: 'a', test_type: 'listening', minutes_est: 5, is_completed: false },
  {
    kind: 'practice',
    id: 'practice_maint_1',
    mode: 'maintenance',
    minutes: 10,
    is_completed: false,
  },
  { kind: 'test', id: 'b', test_type: 'reading', minutes_est: 7, is_completed: false },
  { kind: 'practice', id: 'practice_acq_1', mode: 'acquisition', minutes: 8, is_completed: false },
  { kind: 'dt_repair', id: 'dt_repair', items: 3, is_completed: false },
];

const row = (sheet, id) => sheet.rows.find((r) => r.id === id);

describe('buildRunSheet', () => {
  it('shows review and learn word counts from word_stats', () => {
    const s = buildRunSheet({ queue: queue(), wordStats: stats() });
    expect(row(s, 'review')).toMatchObject({ count: 34, minutes: 10, progress: 0, done: false });
    expect(row(s, 'learn')).toMatchObject({
      count: 10,
      target: 10,
      started: 0,
      minutes: 8,
      optional: false,
    });
  });

  it('counts flashcards, prestudy, tests (by type) and repair items', () => {
    const s = buildRunSheet({ queue: queue(), wordStats: stats() });
    expect(row(s, 'flashcards').count).toBe(15);
    expect(row(s, 'prestudy')).toMatchObject({ count: 1, minutes: 3 });
    expect(row(s, 'tests')).toMatchObject({ count: 2, minutes: 12 });
    expect(row(s, 'tests').byType).toEqual([
      { type: 'listening', n: 1 },
      { type: 'reading', n: 1 },
    ]);
    expect(row(s, 'dt_repair').count).toBe(3);
  });

  it('groups rows into words, tests and writing sections in that order', () => {
    const s = buildRunSheet({ queue: queue(), wordStats: stats() });
    expect(s.sections.map((x) => x.id)).toEqual(['words', 'tests', 'writing']);
  });

  it('tracks progress once chunks and tests are completed', () => {
    const q = queue();
    q[2].is_completed = true; // listening test
    q[3].is_completed = true; // the review chunk
    const s = buildRunSheet({
      queue: q,
      wordStats: stats({ reviews_due: 0, new_words_started: 4, new_words_left: 6 }),
    });
    expect(row(s, 'review')).toMatchObject({ count: 0, progress: 100, done: true, minutes: 0 });
    expect(row(s, 'learn')).toMatchObject({ count: 6, progress: 40, done: false });
    expect(row(s, 'tests')).toMatchObject({ count: 1, progress: 50, minutes: 7 });
    // the header counts session items (like the in-run progress strip), not rows
    expect([s.done, s.total]).toEqual([2, 7]);
  });

  it('does not call reviews done while words are still due', () => {
    const q = queue();
    q[3].is_completed = true; // the only review chunk
    const s = buildRunSheet({ queue: q, wordStats: stats({ reviews_due: 5 }) });
    expect(row(s, 'review')).toMatchObject({ count: 5, done: false, optional: true });
    const html = renderRunSheet(s, { t: (k, p, f) => f, esc: (x) => x });
    expect(html).toContain('Optional · after your session');
  });

  it('marks learn done only when the quota is met and its chunks are finished', () => {
    const q = queue();
    const met = stats({ new_words_started: 10, new_words_left: 0 });
    expect(row(buildRunSheet({ queue: q, wordStats: met }), 'learn').done).toBe(false);
    q[5].is_completed = true;
    expect(row(buildRunSheet({ queue: q, wordStats: met }), 'learn').done).toBe(true);
  });

  it('leaves optional (deferred) tests and tail items out of the counts', () => {
    const q = [
      { kind: 'test', id: 'a', test_type: 'listening', is_completed: false },
      { kind: 'test', id: 'b', test_type: 'reading', is_completed: false, is_bonus: true },
      {
        kind: 'practice',
        id: 'tail_maint_1',
        mode: 'maintenance',
        minutes: 5,
        is_tail: true,
        is_completed: false,
      },
    ];
    const s = buildRunSheet({ queue: q, wordStats: null });
    expect(row(s, 'tests').count).toBe(1);
    expect(row(s, 'review')).toBeUndefined();
    // ...but the deferred test is still mentioned, not silently dropped
    expect(row(s, 'tests').optionalTests).toBe(1);
    const html = renderRunSheet(s, { t: (k, p, f) => f, esc: (x) => x });
    expect(html).toContain('+1 optional');
  });

  it('treats words with no planned block as optional and leaves them out of the totals', () => {
    const q = [{ kind: 'test', id: 'a', test_type: 'listening', is_completed: false }];
    const s = buildRunSheet({ queue: q, wordStats: stats() });
    expect(row(s, 'review')).toMatchObject({ count: 34, optional: true });
    expect(row(s, 'learn')).toMatchObject({ count: 10, optional: true });
    expect([s.done, s.total]).toEqual([0, 1]);
    const html = renderRunSheet(s, { t: (k, p, f) => f, esc: (x) => x });
    expect(html).toContain('Optional · after your session');
  });

  it('works without a study plan: no word_stats, minutes stand in for counts', () => {
    const s = buildRunSheet({ queue: queue(), wordStats: null });
    expect(row(s, 'review')).toMatchObject({ count: null, minutes: 10 });
    expect(row(s, 'learn')).toMatchObject({ count: null, minutes: 8 });
  });

  it('only reports a total time when every unfinished row has an estimate', () => {
    const partial = buildRunSheet({ queue: queue(), wordStats: stats() });
    expect(partial.minutesLeft).toBeNull(); // flashcards / repair have no estimate
    const q = [
      { kind: 'test', id: 'a', test_type: 'listening', minutes_est: 6, is_completed: false },
      {
        kind: 'practice',
        id: 'practice_maint_1',
        mode: 'maintenance',
        minutes: 10,
        is_completed: false,
      },
    ];
    // learn has no planned chunk here, so it is optional and not part of the total
    expect(buildRunSheet({ queue: q, wordStats: stats() }).minutesLeft).toBe(16);
  });

  it('practice mode shows only the word rows, with new words held out of the queue', () => {
    const exercises = [
      {
        kind: 'practice',
        id: 'practice_maint_1',
        mode: 'maintenance',
        minutes: 6,
        is_completed: false,
      },
    ];
    const newWordItems = [
      {
        kind: 'practice',
        id: 'practice_acq_1',
        mode: 'acquisition',
        minutes: 9,
        is_completed: false,
      },
    ];
    const s = buildRunSheet({
      queue: exercises,
      newWordItems,
      wordStats: stats(),
      practiceOnly: true,
    });
    expect(s.rows.map((r) => r.id)).toEqual(['review', 'learn']);
    expect(row(s, 'learn').minutes).toBe(9);
  });

  it('is empty on a day with nothing scheduled', () => {
    const s = buildRunSheet({
      queue: [],
      wordStats: stats({ reviews_due: 0, new_words_target: 0, new_words_left: 0 }),
    });
    expect(s.rows).toEqual([]);
    expect(renderRunSheet(s, { t: (k, p, f) => f, esc: (x) => x })).toBe('');
  });
});

describe('renderRunSheet', () => {
  const t = (key, params, fallback) =>
    String(fallback || key).replace(/\{(\w+)\}/g, (_, k) => params[k]);
  const held = (effective, over = {}) =>
    buildRunSheet({
      queue: queue().filter((q) => effective || q.mode !== 'acquisition'),
      wordStats: stats({ new_words_target: effective, new_words_left: effective, ...over }),
      governor: { new_words_quota: 10, new_words_effective: effective, overdue_items: 34 },
    });

  it('says why there are fewer new words than the learner asked for', () => {
    const html = renderRunSheet(held(5), { t, esc });
    expect(html).toContain(
      '5 new words today instead of 10: you have 34 overdue reviews to catch up on first.'
    );
  });

  it('still shows the new-word row, with the reason, on a paused day', () => {
    const s = held(0);
    expect(row(s, 'learn')).toMatchObject({ count: 0, done: false });
    expect(renderRunSheet(s, { t, esc })).toContain(
      'No new words today: you have 34 overdue reviews to catch up on first.'
    );
  });

  it('gives no reason when nothing was held back', () => {
    expect(row(held(10), 'learn').held).toBeNull();
    expect(renderRunSheet(held(10), { t, esc })).not.toContain('overdue reviews');
  });

  const esc = (x) => String(x).replace(/</g, '&lt;');

  it('renders a labelled row per item with counts, units and a progress bar', () => {
    const html = renderRunSheet(buildRunSheet({ queue: queue(), wordStats: stats() }), { t, esc });
    expect(html).toContain('data-row="review"');
    expect(html).toContain('<span>34</span><small>words</small>');
    expect(html).toContain('<span>15</span><small>cards</small>');
    expect(html).toContain('session-sheet__bar');
    expect(html).toContain('0 / 7 done');
  });

  it('uses the singular unit for one and a tick for finished rows', () => {
    const q = [{ kind: 'test', id: 'a', test_type: 'listening', is_completed: false }];
    expect(renderRunSheet(buildRunSheet({ queue: q }), { t, esc })).toContain(
      '<small>test</small>'
    );
    q[0].is_completed = true;
    const html = renderRunSheet(buildRunSheet({ queue: q }), { t, esc });
    expect(html).toContain('is-done');
    expect(html).toContain('✓');
  });
});
