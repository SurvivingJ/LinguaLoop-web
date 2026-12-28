/**
 * Prestudy spot-the-error / pick-the-sentence: the written explanation shown
 * under each answered sentence (TASK-1241).
 */

import { describe, it, expect, beforeAll } from 'vitest';

let L;
beforeAll(async () => {
  await import('../../static/js/prestudy/prestudy.js');
  L = window.LinguaPrestudy;
});

const entry = { meaning: 'I eat book', explanation: 'Books are read.', correction: '我看书' };

describe('optionNoteHtml', () => {
  it('gives the literal meaning, reason and correction of a wrong sentence', () => {
    const html = L.optionNoteHtml({ is_correct: false }, entry, false);
    expect(html).toContain('ex-opt-expl--bad');
    expect(html).toContain('I eat book');
    expect(html).toContain('Books are read.');
    expect(html).toContain('ex-opt-expl__fix');
  });

  it('shows no correction on a right sentence', () => {
    const html = L.optionNoteHtml({ is_correct: true }, entry, false);
    expect(html).toContain('ex-opt-expl--ok');
    expect(html).not.toContain('ex-opt-expl__fix');
  });

  it('adds nothing without an entry and escapes what it adds', () => {
    expect(L.optionNoteHtml({ is_correct: true }, null, true)).toBe('');
    const html = L.optionNoteHtml({ is_correct: true }, { explanation: '<b>x</b>' }, true);
    expect(html).not.toContain('<b>x</b>');
  });
});
