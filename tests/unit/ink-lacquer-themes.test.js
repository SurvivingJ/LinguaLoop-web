/**
 * Ink and Lacquer themes (ADR-081).
 *
 *  - styles.css gives every theme a light and a dark token block, each with
 *    the same token set, and every text pair in them reaches 4.5:1;
 *  - base-head.js applies a named theme and a forced mode together (a named
 *    theme used to be fixed light or dark) and puts the study language on
 *    <html data-study-lang>;
 *  - theme-manager.js keeps the named theme when the mode changes.
 */
import { describe, it, expect, beforeEach } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const CSS = readFileSync(join(root, 'static/css/styles.css'), 'utf8');
const HEAD = readFileSync(join(root, 'static/js/pages/base-head.js'), 'utf8');
const THEME = readFileSync(join(root, 'static/js/theme-manager.js'), 'utf8');
const run = (code) => (0, eval)(code);

const THEMES = ['default', 'stillwater', 'midnight', 'sakura', 'forest', 'inkstone'];

// ---- token blocks ---------------------------------------------------------

const region = CSS.slice(
  CSS.indexOf('/* GENERATED-TOKENS:START'),
  CSS.indexOf('/* GENERATED-TOKENS:END */')
);

function selectorFor(theme, mode) {
  if (theme === 'default') {
    return mode === 'light' ? ':root' : ":root[data-scheme='dark']:not([data-theme])";
  }
  return mode === 'light'
    ? `:root[data-theme='${theme}']`
    : `:root[data-theme='${theme}'][data-scheme='dark']`;
}

function block(theme, mode) {
  const sel = selectorFor(theme, mode);
  const re = new RegExp('(^|\\n)' + sel.replace(/[[\]().*:'-]/g, '\\$&') + ' \\{([^}]*)\\}');
  const m = region.match(re);
  if (!m) return null;
  const tokens = {};
  m[2].replace(/(--[\w-]+):\s*([^;]+);/g, (_, k, v) => {
    tokens[k] = v.trim();
  });
  return tokens;
}

function rgb(hex) {
  const h = hex.replace('#', '');
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
}
function lum(hex) {
  const [r, g, b] = rgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contrast(a, b) {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe('Ink and Lacquer token blocks', () => {
  const reference = Object.keys(block('default', 'light') || {}).sort();

  it('the default light block exists and sets the colour tokens', () => {
    expect(reference).toEqual(expect.arrayContaining(['--bg', '--surface', '--ink', '--brand']));
    expect(reference).toEqual(expect.arrayContaining(['--card-line', '--card-shadow']));
  });

  for (const theme of THEMES) {
    for (const mode of ['light', 'dark']) {
      it(`${theme} ${mode}: same token set as the default, text pairs reach 4.5:1`, () => {
        const t = block(theme, mode);
        expect(t, `${theme} ${mode} block`).not.toBeNull();
        const keys = Object.keys(t)
          .filter((k) => k !== '--accent-text')
          .sort();
        expect(keys).toEqual(reference.filter((k) => k !== '--accent-text'));

        const pairs = [
          ['--ink', '--surface'],
          ['--ink', '--bg'],
          ['--ink-3', '--surface'],
          ['--ink-3', '--bg'],
          ['--brand-ink', '--brand'],
          ['--brand', '--surface'],
          ['--brand', '--bg'],
          ['--brand', '--brand-wash'],
          ['--glow-text', '--surface'],
          ['--glow-ink', '--glow'],
          ['--good', '--surface'],
          ['--bad', '--surface'],
          ['--warn', '--surface'],
        ];
        for (const k of ['listen', 'read', 'dict']) {
          pairs.push([`--type-${k}`, '--surface'], [`--type-${k}`, `--type-${k}-wash`]);
        }
        if (t['--accent-text']) pairs.push(['--accent-text', '--surface']);
        for (const [fg, bg] of pairs) {
          expect(contrast(t[fg], t[bg]), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
        }
      });
    }
  }

  it('every theme has a light paper island for dark mode (test selection cards)', () => {
    for (const theme of THEMES) {
      const sel =
        theme === 'default'
          ? ":root[data-scheme='dark']:not([data-theme]) .ld-paper {"
          : `:root[data-theme='${theme}'][data-scheme='dark'] .ld-paper {`;
      const at = region.indexOf(sel);
      expect(at, theme).toBeGreaterThan(-1);
      const body = region.slice(at, region.indexOf('}', at));
      const t = {};
      body.replace(/(--[\w-]+):\s*([^;]+);/g, (_, k, v) => {
        t[k] = v.trim();
      });
      for (const [fg, bg] of [
        ['--ink', '--surface'],
        ['--ink-3', '--surface'],
        ['--brand', '--surface'],
        ['--brand-ink', '--brand'],
        ['--warn', '--surface'],
        ['--type-listen', '--surface'],
        ['--type-read', '--surface'],
        ['--type-dict', '--surface'],
        ['--brand-ink', '--type-listen'],
        ['--brand-ink', '--type-read'],
        ['--brand-ink', '--type-dict'],
      ]) {
        expect(contrast(t[fg], t[bg]), `${theme} paper ${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
      }
    }
  });

  it('dark blocks are emitted once, keyed off the resolved scheme', () => {
    // data-scheme is set before first paint (base-head.js) and kept in sync
    // by theme-manager.js, so there is no second, system-media copy of each
    // dark block to drift from the forced-mode one.
    expect(region).not.toContain('@media (prefers-color-scheme: dark)');
    expect(region).not.toContain("[data-mode='dark']");
    expect(region).not.toContain("[data-mode='light']");
    for (const theme of THEMES) {
      const sel = selectorFor(theme, 'dark') + ' {';
      expect(region.split(sel).length - 1, theme).toBe(1);
    }
  });

  it('test types take colours from the theme, not the pinyin tone colours', () => {
    const listen = new Set(THEMES.map((theme) => block(theme, 'light')['--type-listen']));
    expect(listen.size).toBe(THEMES.length);
    const tests = readFileSync(join(root, 'static/css/redesign/tests.css'), 'utf8');
    const paper = tests.slice(tests.indexOf('.tl-page .ld-paper {'));
    expect(paper).not.toMatch(/--tl-type: var\(--t[1-5]\)/);
    for (const k of ['listen', 'read', 'dict']) expect(paper).toContain(`var(--type-${k})`);
    expect(paper).toContain('.tl-page .ld-tag.slot-badge-new');
  });

  it('only Dojo and Inkstone use the study language red for highlights', () => {
    expect(block('default', 'light')['--accent-text']).toBeUndefined();
    expect(block('inkstone', 'dark')['--accent-text']).toBeUndefined();
    for (const theme of ['stillwater', 'midnight', 'sakura', 'forest']) {
      expect(block(theme, 'light')['--accent-text'], theme).toBeTruthy();
      expect(block(theme, 'dark')['--accent-text'], theme).toBeTruthy();
    }
    expect(CSS).toContain(
      ":root:is(:not([data-theme]), [data-theme='inkstone'])[data-study-lang='ja'] {"
    );
  });
});

// ---- base-head.js + theme-manager.js ----------------------------------------

function boot(metadata) {
  document.head.innerHTML =
    '<meta name="theme-color" content="#000">' +
    '<script type="application/json" id="lingua-boot">' +
    JSON.stringify({ metadata, i18nVersions: {} }) +
    '</script>';
}

describe('theme and study language on <html>', () => {
  beforeEach(() => {
    localStorage.clear();
    for (const a of [
      'data-theme',
      'data-mode',
      'data-scheme',
      'data-bs-theme',
      'data-study-lang',
    ]) {
      document.documentElement.removeAttribute(a);
    }
    boot({
      languages: [
        { id: 1, language_code: 'zh' },
        { id: 3, language_code: 'ja' },
      ],
    });
  });

  it('applies a named theme together with a forced mode', () => {
    localStorage.setItem('linguadojo-theme', 'sakura');
    localStorage.setItem('linguadojo-theme-mode', 'dark');
    run(HEAD);
    const html = document.documentElement;
    expect(html.getAttribute('data-theme')).toBe('sakura');
    expect(html.getAttribute('data-mode')).toBe('dark');
    expect(html.getAttribute('data-scheme')).toBe('dark');
    expect(html.getAttribute('data-bs-theme')).toBe('dark');
  });

  it('ignores an unknown theme', () => {
    localStorage.setItem('linguadojo-theme', 'neon');
    run(HEAD);
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
  });

  it('sets data-study-lang from the chosen study language', () => {
    localStorage.setItem('selectedLanguageId', '3');
    run(HEAD);
    expect(document.documentElement.getAttribute('data-study-lang')).toBe('ja');
    window.LinguaStudyLang.set(1);
    expect(document.documentElement.getAttribute('data-study-lang')).toBe('zh');
    window.LinguaStudyLang.set(99);
    expect(document.documentElement.hasAttribute('data-study-lang')).toBe(false);
  });

  it('keeps the named theme when light or dark is picked', () => {
    localStorage.setItem('linguadojo-theme', 'forest');
    run(THEME);
    const T = window.LinguaTheme;
    T.setMode('dark');
    expect(T.current()).toBe('forest');
    expect(document.documentElement.getAttribute('data-theme')).toBe('forest');
    expect(document.documentElement.getAttribute('data-mode')).toBe('dark');
    expect(document.documentElement.getAttribute('data-scheme')).toBe('dark');
    expect(T.scheme()).toBe('dark');
    T.toggleScheme();
    expect(T.current()).toBe('forest');
    expect(T.scheme()).toBe('light');
    expect(document.documentElement.getAttribute('data-scheme')).toBe('light');
    expect(localStorage.getItem('linguadojo-theme-mode')).toBe('light');
  });

  it('keeps a pre-ADR-081 named theme in the scheme it used to be fixed to, once', () => {
    localStorage.setItem('linguadojo-theme', 'midnight');
    run(HEAD);
    expect(document.documentElement.getAttribute('data-mode')).toBe('dark');
    run(THEME);
    expect(localStorage.getItem('linguadojo-theme-mode')).toBe('dark');
    expect(localStorage.getItem('linguadojo-theme-v')).toBe('2');
    window.LinguaTheme.setMode('system');
    run(THEME); // a later load leaves the learner's own choice alone
    expect(window.LinguaTheme.mode()).toBe('system');
  });

  it('leaves a forced mode and the default theme alone on upgrade', () => {
    localStorage.setItem('linguadojo-theme', 'sakura');
    localStorage.setItem('linguadojo-theme-mode', 'dark');
    run(THEME);
    expect(window.LinguaTheme.mode()).toBe('dark');
    localStorage.clear();
    run(THEME);
    expect(window.LinguaTheme.mode()).toBe('system');
    expect(localStorage.getItem('linguadojo-theme-mode')).toBeNull();
  });

  it('lists six themes, each with light, accent and dark swatches', () => {
    run(THEME);
    const list = window.LinguaTheme.list();
    expect(list.map((t) => t.id)).toEqual(THEMES);
    for (const t of list) expect(t.swatches).toHaveLength(3);
  });
});
