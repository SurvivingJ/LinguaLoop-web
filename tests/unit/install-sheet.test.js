/**
 * pages/install-sheet.js (ADR-081): Install as an app on Me.
 */
import { describe, it, expect, beforeAll, beforeEach } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const SRC = readFileSync(join(root, 'static/js/pages/install-sheet.js'), 'utf8');
const HEAD = readFileSync(join(root, 'static/js/pages/base-head.js'), 'utf8');

const SHEET = `
  <button id="meInstallRow" class="ld-set"></button>
  <div class="modal-body">
    <button id="ldInstallNow" hidden></button>
    <p id="ldInstallDone" hidden></p>
    <section class="ld-install__how" data-install-os="ios"></section>
    <section class="ld-install__how" data-install-os="android"></section>
  </div>`;

function fakeWin(ua, standalone) {
  return {
    navigator: { userAgent: ua, standalone: false },
    matchMedia: () => ({ matches: Boolean(standalone) }),
  };
}

let LI;
beforeAll(() => {
  window.__ldInstallNoInit = true;
  (0, eval)(SRC);
  LI = window.LinguaInstall;
});

beforeEach(() => {
  document.body.innerHTML = SHEET;
});

describe('install sheet', () => {
  it('tells iPhone, Android and other devices apart', () => {
    expect(LI.platform('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)')).toBe('ios');
    expect(LI.platform('Mozilla/5.0 (Linux; Android 15; Pixel 9)')).toBe('android');
    expect(LI.platform('Mozilla/5.0 (Windows NT 10.0; Win64; x64)')).toBe('other');
  });

  it('puts the steps for this device first', () => {
    LI.init(document, fakeWin('Mozilla/5.0 (Linux; Android 15)'));
    const first = document.querySelector('.ld-install__how');
    expect(first.dataset.installOs).toBe('android');
  });

  it('hides the Me row once LinguaDojo runs from the Home Screen', () => {
    LI.init(document, fakeWin('iPhone', true));
    expect(document.getElementById('meInstallRow').hidden).toBe(true);
  });

  it('shows Install only when the browser offered a prompt, and uses it once', async () => {
    LI.init(document, fakeWin('Android'));
    const btn = document.getElementById('ldInstallNow');
    expect(btn.hidden).toBe(true);

    let prompted = 0;
    const ev = new Event('beforeinstallprompt');
    ev.prompt = () => {
      prompted += 1;
    };
    ev.userChoice = Promise.resolve({ outcome: 'accepted' });
    window.dispatchEvent(ev);
    expect(btn.hidden).toBe(false);

    btn.click();
    btn.click();
    expect(prompted).toBe(1);
    expect(btn.hidden).toBe(true);
    await Promise.resolve();
    await Promise.resolve();
    expect(document.getElementById('ldInstallDone').hidden).toBe(false);
  });
});

describe('paper grain', () => {
  it('is on unless Me > Settings turned it off', () => {
    const html = document.documentElement;
    document.head.innerHTML =
      '<meta name="theme-color" content="#000">' +
      '<script type="application/json" id="lingua-boot">{"metadata":{},"i18nVersions":{}}</script>';
    localStorage.removeItem('ld-grain');
    (0, eval)(HEAD);
    expect(html.getAttribute('data-grain')).toBe('on');
    localStorage.setItem('ld-grain', 'off');
    (0, eval)(HEAD);
    expect(html.getAttribute('data-grain')).toBe('off');
    localStorage.removeItem('ld-grain');
  });
});
