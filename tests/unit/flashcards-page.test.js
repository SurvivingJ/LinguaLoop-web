/**
 * static/js/pages/flashcards.js — the time under each rating button is the
 * card's own next gap (next_days from the server), in the real template.
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const TEMPLATE = readFileSync(join(root, 'templates/flashcards.html'), 'utf8');
const SCRIPT = readFileSync(join(root, 'static/js/pages/flashcards.js'), 'utf8');

function markup() {
  // The card counter sits in the page header's own block.
  const block = (name) => TEMPLATE.split(`{% block ${name} %}`)[1].split('{% endblock %}')[0];
  return (block('task_subtitle') + block('content'))
    .replace(/\{#[\s\S]*?#\}/g, '')
    .replace(/\{%[\s\S]*?%\}/g, '')
    .replace(/\{\{[\s\S]*?\}\}/g, '#');
}

const gaps = () =>
  [...document.querySelectorAll('.flashcard-rating-hint')].map((n) => n.textContent);
const press = (rating) => document.querySelector(`[data-rating="${rating}"]`).click();

let release;

async function start(cards) {
  document.body.innerHTML = markup();
  window.authFetch = vi.fn(async (url) =>
    url.startsWith('/api/flashcards/due')
      ? { ok: true, json: async () => ({ cards }) }
      : new Promise((r) => (release = r))
  );
  // eslint-disable-next-line no-eval
  (0, eval)(SCRIPT);
  await vi.advanceTimersByTimeAsync(0);
}

beforeEach(() => vi.useFakeTimers());

afterEach(() => {
  delete window.authFetch;
  document.body.innerHTML = '';
  vi.useRealTimers();
});

describe('flashcards page: times on the rating buttons', () => {
  it('shows each card its own gaps', async () => {
    await start([
      { card_id: 1, lemma: '木', definition: 'tree', next_days: [1, 15, 29, 67] },
      { card_id: 2, lemma: '水', definition: 'water', next_days: [1, 1, 2, 6] },
    ]);
    expect(gaps()).toEqual(['1 day', '15 days', '29 days', '67 days']);
    press(3);
    await vi.advanceTimersByTimeAsync(300);
    expect(gaps()).toEqual(['1 day', '1 day', '2 days', '6 days']);
  });

  it('a card repeated after "again" shows its new gaps, never the old ones', async () => {
    await start([{ card_id: 1, lemma: '木', definition: 'tree', next_days: [1, 15, 29, 67] }]);
    press(1);
    await vi.advanceTimersByTimeAsync(300);
    // The repeat is on screen before the review was saved.
    expect(gaps()).toEqual(['', '', '', '']);
    release({ ok: true, json: async () => ({ next_days: [1, 1, 3, 4] }) });
    await vi.advanceTimersByTimeAsync(0);
    expect(gaps()).toEqual(['1 day', '1 day', '3 days', '4 days']);
  });
});

describe('flashcards page: what the two sides show', () => {
  const text = (side) => document.querySelector(`.flashcard-${side}`).textContent;

  it('keeps the reading for the back', async () => {
    await start([{ card_id: 1, lemma: '木', pronunciation: 'mù', definition: 'tree' }]);
    expect(text('front')).toContain('木');
    expect(text('front')).not.toContain('mù');
    expect(text('back')).toContain('mù');
    expect(document.getElementById('backNote').hidden).toBe(true);
  });

  it('labels a definition that is not translated', async () => {
    await start([
      {
        card_id: 1,
        lemma: '环境',
        definition: '周围的自然条件',
        definition_untranslated: true,
        main_gloss: 'environment',
      },
    ]);
    expect(document.getElementById('backAnswer').textContent).toBe('Main meaning: environment');
    expect(document.getElementById('backNote').hidden).toBe(false);
    expect(document.getElementById('backUntranslated').textContent).toBe('周围的自然条件');
  });
});
