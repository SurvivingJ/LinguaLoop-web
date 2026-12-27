/**
 * Me > Your level (templates/profile.html + static/js/pages/profile.js, ADR-094):
 * the row shows the stated level, the pop-up changes it with PUT /api/study-plan.
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SCRIPT = readFileSync(join(root, 'static/js/pages/profile.js'), 'utf8');
const TEMPLATE = readFileSync(join(root, 'templates/profile.html'), 'utf8');

const LEVELS = [
  { code: 'hsk4', label: 'HSK 4' },
  { code: 'hsk7', label: 'HSK 7–9' },
];

let level;
let saveOk;
let puts;

const $ = (id) => document.getElementById(id);
const reply = (ok, body) =>
  Promise.resolve({ ok, status: ok ? 200 : 500, json: () => Promise.resolve(body) });
const settle = () => new Promise((r) => setTimeout(r, 0));

async function boot() {
  const start = TEMPLATE.indexOf('{% block content %}') + '{% block content %}'.length;
  document.body.innerHTML = TEMPLATE.slice(
    start,
    TEMPLATE.indexOf('{% endblock %}', start)
  ).replace(/\{[#%{][\s\S]*?[#%}]\}/g, '');
  window.authFetch = vi.fn((url, opts) => {
    if (url.startsWith('/api/study-plan/level'))
      return level ? reply(true, level) : reply(false, {});
    if (url === '/api/study-plan') {
      puts.push(JSON.parse(opts.body));
      return reply(saveOk, {});
    }
    return reply(false, {});
  });
  let ready;
  const add = document.addEventListener.bind(document);
  vi.spyOn(document, 'addEventListener').mockImplementation((type, fn, o) =>
    type === 'DOMContentLoaded' ? (ready = fn) : add(type, fn, o)
  );
  window.eval(SCRIPT);
  ready();
  await settle();
}

beforeEach(() => {
  localStorage.setItem('selectedLanguageId', '1');
  level = { stated_level: 'hsk4', levels: LEVELS, measured: false };
  saveOk = true;
  puts = [];
  vi.spyOn(console, 'error').mockImplementation(() => {});
});

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('Me: your level', () => {
  it('shows the stated level and offers the others', async () => {
    await boot();
    expect($('meLevelRow').hidden).toBe(false);
    expect($('meLevelCurrent').textContent).toBe('HSK 4');
    const chips = [...$('meLevelChoices').children];
    expect(chips.map((c) => c.dataset.level)).toEqual(['new', 'hsk4', 'hsk7']);
    expect(chips.map((c) => c.getAttribute('aria-pressed'))).toEqual(['false', 'true', 'false']);
  });

  it('saves a new level', async () => {
    await boot();
    $('meLevelChoices').querySelector('[data-level="hsk7"]').click();
    await settle();
    expect(puts).toEqual([{ language_id: 1, stated_level: 'hsk7' }]);
    expect($('meLevelCurrent').textContent).toBe('HSK 7–9');
    expect($('meLevelStatus').textContent).toBe('Saved.');
  });

  it('keeps the old level when the save fails', async () => {
    saveOk = false;
    await boot();
    $('meLevelChoices').querySelector('[data-level="hsk7"]').click();
    await settle();
    expect($('meLevelCurrent').textContent).toBe('HSK 4');
    expect($('meLevelStatus').textContent).toContain('Could not save');
    expect($('meLevelChoices').querySelector('button').disabled).toBe(false);
  });

  it('says that a word check decides once it has measured the vocabulary', async () => {
    level.measured = true;
    await boot();
    expect($('meLevelHint').textContent).toContain('has measured');
  });

  it('stays hidden without a study plan', async () => {
    level = null;
    await boot();
    expect($('meLevelRow').hidden).toBe(true);
  });
});
