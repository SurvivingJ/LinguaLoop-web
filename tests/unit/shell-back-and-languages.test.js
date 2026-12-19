/**
 * base.js (ADR-081): Back returns to the previous page only when it is one of
 * the page's ancestors or a tab root; the language pop-up lists the languages
 * this device has studied and switches between them.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const BODY = readFileSync(join(root, 'static/js/pages/base.js'), 'utf8');
const run = (code) => (0, eval)(code);

beforeEach(() => {
  localStorage.clear();
  document.body.innerHTML = '';
  run(BODY);
});

describe('Back one level up', () => {
  const ok = JSON.stringify(['/test/market-day/preview', '/tests', '/session', '/profile']);
  const here = location.origin;

  it('returns to an ancestor or a tab root it was opened from', () => {
    const back = window.LinguaShell.backToReferrer;
    expect(back(here + '/test/market-day/preview', ok)).toBe(true);
    expect(back(here + '/session?mode=practice', ok)).toBe(true);
    expect(back(here + '/tests/', ok)).toBe(true);
  });

  it('never returns to a page further down, another site or nothing', () => {
    const back = window.LinguaShell.backToReferrer;
    expect(back(here + '/test/market-day/prestudy', ok)).toBe(false);
    expect(back(here + '/test/other/preview', ok)).toBe(false);
    expect(back('https://example.com/tests', ok)).toBe(false);
    expect(back('', ok)).toBe(false);
    expect(back(here + '/tests', 'not json')).toBe(false);
  });

  it('a page that chose its own Back target keeps it', () => {
    document.body.innerHTML = '<a id="ldBack" href="/tests"></a><b id="ldTaskTitle"></b>';
    window.LinguaShell.setTaskHeader({ backHref: '/somewhere' });
    const a = document.getElementById('ldBack');
    expect(a.getAttribute('href')).toBe('/somewhere');
    expect(a.dataset.ldBackFixed).toBe('1');
  });
});

describe('language pop-up', () => {
  it('lists the current language first, then the others studied here', () => {
    localStorage.setItem('selectedLanguageId', '3');
    localStorage.setItem('ld-studied-languages', JSON.stringify([1, 3, 99]));
    expect(window.LinguaLangSheet.studied()).toEqual([1, 3]);
    window.LinguaLangSheet.remember(3);
    expect(window.LinguaLangSheet.studied()).toEqual([3, 1]);
  });

  it('renders one row per language with the current one ticked', () => {
    localStorage.setItem('selectedLanguageId', '1');
    localStorage.setItem('ld-studied-languages', JSON.stringify([1, 3]));
    const list = document.createElement('div');
    window.LinguaLangSheet.render(list);
    const rows = list.querySelectorAll('[data-lang-id]');
    expect(rows).toHaveLength(2);
    expect(rows[0].getAttribute('aria-current')).toBe('true');
    expect(rows[0].textContent).toContain('中文');
    expect(rows[1].getAttribute('aria-current')).toBe('false');
  });

  it('choosing a language stores it and drops the legacy copy', () => {
    localStorage.setItem('selectedLanguageId', '1');
    localStorage.setItem('selectedLanguage', JSON.stringify({ name: 'Chinese' }));
    window.LinguaStudyLang = { set: vi.fn() };
    window.LinguaLangSheet.choose(3, null);
    expect(localStorage.getItem('selectedLanguageId')).toBe('3');
    expect(localStorage.getItem('selectedLanguage')).toBeNull();
    expect(window.LinguaStudyLang.set).toHaveBeenCalledWith(3);
    expect(window.LinguaLangSheet.studied()[0]).toBe(3);
  });
});
