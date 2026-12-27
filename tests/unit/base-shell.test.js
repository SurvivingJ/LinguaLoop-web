/**
 * base.js behaviour pinned after the mobile redesign (TASK-986): both logout
 * controls, the study-language chip, and a toast that clears the bottom dock
 * (TASK-978).
 */
import { describe, it, expect, beforeAll, beforeEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const read = (p) => readFileSync(join(root, p), 'utf8');

const location = {
  href: 'http://localhost/',
  pathname: '/',
  search: '',
  origin: 'http://localhost',
};

beforeAll(() => {
  (0, eval)(read('static/js/pages/base.js'));
});

describe('logout', () => {
  beforeAll(() => {
    document.dispatchEvent(new Event('DOMContentLoaded'));
  });

  beforeEach(() => {
    location.href = 'http://localhost/';
    vi.stubGlobal('location', location);
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => ({ ok: true }))
    );
    for (const k of ['jwt_token', 'refresh_token', 'user_data']) localStorage.setItem(k, 'x');
  });

  it.each([
    ['the desktop menu', '<button id="logout-btn"><span>Logout</span></button>'],
    ['the Me page', '<button data-ld-logout><span>Logout</span></button>'],
  ])('from %s clears the tokens and goes to /login', async (_where, html) => {
    document.body.innerHTML = html;
    document.querySelector('span').click();
    await vi.waitFor(() => expect(location.href).toBe('/login'));
    for (const k of ['jwt_token', 'refresh_token', 'user_data'])
      expect(localStorage.getItem(k)).toBeNull();
  });
});

describe('study-language chip', () => {
  it('shows the language from the key language selection writes', async () => {
    expect(read('static/js/pages/language-selection.js')).toContain(
      "localStorage.setItem('selectedLanguageId'"
    );
    localStorage.clear();
    localStorage.setItem('selectedLanguageId', '3');
    window.LinguaMetadata = {
      load: async () => ({
        languages: [{ id: 3, language_code: 'ja', language_name: 'Japanese' }],
      }),
    };
    document.body.innerHTML =
      '<a id="navLanguageIndicator" style="display:none"><span id="navLanguageFlag"></span><span id="navLanguageName"></span></a>';
    window.updateLanguageIndicator();
    await vi.waitFor(() =>
      expect(document.getElementById('navLanguageName').textContent).toBe('Japanese')
    );
    expect(document.getElementById('navLanguageIndicator').style.display).toBe('flex');
  });
});

describe('showToast', () => {
  const bottom = () => document.getElementById('lingua-toast-container').style.bottom;

  it('sits above the dock on screen, however tall it is', () => {
    document.body.innerHTML = '<div class="ld-dock"></div>';
    document.querySelector('.ld-dock').getBoundingClientRect = () => ({
      height: 140,
      top: window.innerHeight - 140,
    });
    window.showToast('saved', 'success');
    expect(bottom()).toBe('152px');
  });

  it('leaves the stylesheet offset when there is no dock', () => {
    document.body.innerHTML = '';
    window.showToast('saved', 'success');
    expect(bottom()).toBe('');
  });
});
