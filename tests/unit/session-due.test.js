/**
 * Practice page: overdue words by exercise type (session/due.js), and the review block that
 * could not be shown staying open (session/players/practice.js). TASK-1379.
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { dueRows, renderDue } from '../../static/js/session/due.js';
import { mount } from '../../static/js/session/players/practice.js';

const t = (key, params, fallback) => fallback;
const esc = (s) => String(s).replace(/</g, '&lt;');
const DUE = {
  ladder: [
    { ladder_level: 3, exercise_type: 'cloze_completion', words: 20 },
    { ladder_level: 4, exercise_type: 'cloze_typed', words: 23 },
  ],
  flashcards: 0,
  drill: 2,
};

describe('due by exercise type', () => {
  it('lists the ladder steps in order, then the rest, without empty rows', () => {
    expect(dueRows(DUE, t).map((r) => [r.step, r.label, r.words])).toEqual([
      [3, 'Cloze Completion', 20],
      [4, 'Cloze Typed', 23],
      [undefined, 'New-word drill', 2],
    ]);
  });

  it('shows the total, a caught-up line, or nothing before the counts are known', () => {
    expect(renderDue(DUE, { t, esc })).toContain('45 words');
    expect(renderDue({ ladder: [], flashcards: 0, drill: 1 }, { t, esc })).toContain('1 word<');
    expect(renderDue({ ladder: [], flashcards: 0, drill: 0 }, { t, esc })).toContain('caught up');
    expect(renderDue(null, { t, esc })).toBe('');
  });
});

describe('a review block with no exercises', () => {
  beforeEach(() => {
    window.LinguaI18n = undefined;
    window.ExRenderers = { dispatch: vi.fn() };
  });
  afterEach(() => {
    delete window.ExRenderers;
    delete window.authFetch;
    document.body.innerHTML = '';
  });

  async function finish(response, item = {}) {
    window.authFetch = vi.fn(async () => response);
    const box = document.createElement('div');
    document.body.appendChild(box);
    const ctx = {
      item: { kind: 'practice', mode: 'maintenance', minutes: 5, ...item },
      languageId: 3,
      onComplete: vi.fn(),
      onSkip: vi.fn(),
    };
    mount(box, ctx);
    await vi.waitFor(() => expect(box.querySelector('[data-session-next]')).toBeTruthy());
    box.querySelector('[data-session-next]').click();
    return [ctx.onComplete.mock.calls.length, ctx.onSkip.mock.calls.length];
  }
  const ok = (reason) => ({
    ok: true,
    json: async () => ({ items: [], no_content_reason: reason }),
  });

  it('is complete when nothing is left', async () => {
    expect(await finish(ok('all_complete'))).toEqual([1, 0]);
  });

  it('stays open when the load failed or its items could not be shown', async () => {
    expect(await finish({ ok: false, json: async () => ({}) })).toEqual([0, 1]);
    expect(await finish(ok('content_unavailable'))).toEqual([0, 1]);
    expect(await finish(ok(null))).toEqual([0, 1]);
  });

  it('an extra round just finishes', async () => {
    expect(await finish(ok(null), { is_extra: true, extra: { reviews: true } })).toEqual([1, 0]);
  });
});
