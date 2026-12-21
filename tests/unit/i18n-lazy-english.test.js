/**
 * static/js/i18n-manager.js — a non-English UI downloads only its own locale
 * file. English loads lazily: for an English UI, when a locale file fails,
 * or when the learner switches to English. (Locale key parity with English
 * is pinned by tests/test_i18n_locale_parity.py.)
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const CODE = readFileSync(join(root, 'static/js/i18n-manager.js'), 'utf8');

const BUNDLES = {
  en: { hello: 'Hello', bye: 'Bye' },
  zh: { hello: '你好', bye: '再见' },
};

function mockFetch(failLangs = []) {
  const fetched = [];
  window.fetch = vi.fn(async (url) => {
    const lang = /\/i18n\/(\w+)\.json/.exec(url)[1];
    fetched.push(lang);
    if (failLangs.includes(lang)) return { ok: false, json: async () => ({}) };
    return { ok: true, json: async () => BUNDLES[lang] };
  });
  return fetched;
}

function loadManager() {
  (0, eval)(CODE);
  return window.LinguaI18n;
}

describe('i18n lazy English fallback', () => {
  beforeEach(() => {
    localStorage.clear();
    document.body.innerHTML = '<p data-i18n="hello">Hello</p>';
    window.LINGUA_I18N_VERSIONS = {};
  });

  it('a Chinese UI fetches only zh.json, then English on switching to it', async () => {
    localStorage.setItem('linguadojo-ui-lang', 'zh');
    const fetched = mockFetch();
    const i18n = loadManager();
    await i18n.init();
    expect(fetched).toEqual(['zh']);
    expect(i18n.t('hello')).toBe('你好');
    expect(document.querySelector('p').textContent).toBe('你好');

    await i18n.setLanguage('en');
    expect(fetched).toEqual(['zh', 'en']);
    expect(i18n.t('hello')).toBe('Hello');
    expect(document.querySelector('p').textContent).toBe('Hello');
  });

  it('an English UI fetches only en.json', async () => {
    localStorage.setItem('linguadojo-ui-lang', 'en');
    const fetched = mockFetch();
    const i18n = loadManager();
    await i18n.init();
    expect(fetched).toEqual(['en']);
    expect(i18n.t('bye')).toBe('Bye');
  });

  it('a failed locale file falls back to English', async () => {
    localStorage.setItem('linguadojo-ui-lang', 'zh');
    const fetched = mockFetch(['zh']);
    const i18n = loadManager();
    await i18n.init();
    expect(fetched).toEqual(['zh', 'en']);
    expect(i18n.t('hello')).toBe('Hello');
  });

  it('applyToDOM handles every attribute kind in one pass', async () => {
    localStorage.setItem('linguadojo-ui-lang', 'zh');
    mockFetch();
    document.body.innerHTML =
      '<p data-i18n="hello"></p>' +
      '<p data-i18n-html="bye"></p>' +
      '<input data-i18n-placeholder="hello" data-i18n-aria="bye">';
    const i18n = loadManager();
    await i18n.init();
    const [a, b] = document.querySelectorAll('p');
    expect(a.textContent).toBe('你好');
    expect(b.innerHTML).toBe('再见');
    const input = document.querySelector('input');
    expect(input.placeholder).toBe('你好');
    expect(input.getAttribute('aria-label')).toBe('再见');
  });
});
