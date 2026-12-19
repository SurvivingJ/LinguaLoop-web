/**
 * Shadowing player (static/js/session/players/shadowing.js, ADR-080).
 * The pure helpers, and one run through a test in tap mode: no microphone
 * and no device voice (happy-dom has neither), so each line shows its text
 * and the learner taps Next once they have said it.
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import {
  cleanSettings,
  DEFAULT_SETTINGS,
  lineHtml,
  mount,
  textVisible,
} from '../../static/js/session/players/shadowing.js';
import { chooseClip } from '../../static/js/session/shadow-voice.js';

const flush = () => new Promise((r) => setTimeout(r, 0));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

describe('cleanSettings', () => {
  it('keeps known values and drops the rest', () => {
    expect(cleanSettings(null)).toEqual(DEFAULT_SETTINGS);
    const s = cleanSettings({ pauseMs: 2000, repeats: 2, showText: 'never', silence: 'long', slow: true, x: 1 });
    expect(s).toMatchObject({ pauseMs: 2000, repeats: 2, showText: 'never', silence: 'long', slow: true });
    expect(s.x).toBeUndefined();
    expect(cleanSettings({ pauseMs: 123, repeats: 9, showText: 'maybe' })).toEqual(DEFAULT_SETTINGS);
  });
});

describe('textVisible', () => {
  it('shows the text after you say it by default', () => {
    expect(textVisible('after', false, false)).toBe(false);
    expect(textVisible('after', true, false)).toBe(true);
    expect(textVisible('never', true, false)).toBe(false);
    expect(textVisible('always', false, false)).toBe(true);
  });

  it('always shows a line that nothing can read out', () => {
    expect(textVisible('never', false, true)).toBe(true);
  });
});

describe('lineHtml', () => {
  const line = { text: '本を読む', reading: [{ b: '本', r: 'ほん' }, { t: 'を' }, { b: '読', r: 'よ' }, { t: 'む' }] };

  it('draws ruby when asked', () => {
    expect(lineHtml(line, true)).toBe('<ruby>本<rt>ほん</rt></ruby>を<ruby>読<rt>よ</rt></ruby>む');
  });

  it('falls back to escaped plain text', () => {
    expect(lineHtml(line, false)).toBe('本を読む');
    expect(lineHtml({ text: '<b>', reading: null }, true)).toBe('&lt;b&gt;');
  });
});

describe('chooseClip', () => {
  it('uses the slow clip when there is one, else slows the normal clip', () => {
    const both = { clips: { 1: { url: 'https://a/1.mp3', duration_ms: 2000 }, 0.75: { url: 'https://a/s.mp3', duration_ms: 2700 } } };
    expect(chooseClip(both, false)).toEqual({ url: 'https://a/1.mp3', rate: 1, durationMs: 2000 });
    expect(chooseClip(both, true)).toEqual({ url: 'https://a/s.mp3', rate: 1, durationMs: 2700 });
    const one = { clips: { 1: { url: 'https://a/1.mp3', duration_ms: 2000 } } };
    expect(chooseClip(one, true)).toEqual({ url: 'https://a/1.mp3', rate: 0.8, durationMs: 2500 });
    expect(chooseClip({ clips: {} }, false)).toBeNull();
    expect(chooseClip({}, false)).toBeNull();
  });
});

describe('mount (tap mode)', () => {
  const LINES = [
    { sentence_idx: 0, chunk_idx: 0, chunk_count: 1, text: '猫がいる。', reading: null, reference: 'There is a cat.', clips: {} },
    { sentence_idx: 1, chunk_idx: 0, chunk_count: 1, text: '本を読む。', reading: null, reference: null, clips: {} },
  ];
  let container;

  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem('ld_shadow_settings:ja', JSON.stringify({ pauseMs: 500 }));
    window.LinguaLanguages = { codeOf: (c, d) => c || d };
    window.authFetch = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => ({ title: 'Cats', language: 'ja', clips_ready: 0, lines: LINES }),
    }));
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(() => Promise.reject(new Error('no audio')));
    vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {});
    container = document.createElement('div');
    document.body.appendChild(container);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    container.remove();
    delete window.authFetch;
    delete window.LinguaLanguages;
  });

  it('runs through every line and reports what was said', async () => {
    const onComplete = vi.fn();
    const player = mount(container, { item: { slug: 'cats' }, ready: Promise.resolve(), onComplete });
    await flush();
    await flush();
    expect(window.authFetch).toHaveBeenCalledWith('/api/tests/cats/shadowing');
    expect(container.querySelector('#sh_intro').hidden).toBe(false);
    expect(container.querySelector('#shCount').textContent).toBe('2 sentences');

    container.querySelector('#shStart').click();
    await wait(20);
    expect(container.querySelector('.shadow-player').dataset.phase).toBe('tap');
    // Nothing can read it out, so the text shows from the start.
    expect(container.querySelector('#shText').textContent).toBe('猫がいる。');

    container.querySelector('#shNext').click(); // "I said it"
    expect(container.querySelector('.shadow-player').dataset.phase).toBe('gap');
    await wait(560);
    expect(container.querySelector('#shText').textContent).toBe('本を読む。');

    container.querySelector('#shNext').click();
    await wait(560);
    expect(container.querySelector('#sh_done').hidden).toBe(false);
    expect(onComplete).toHaveBeenCalledTimes(1);
    expect(onComplete.mock.calls[0][0]).toMatchObject({ lines: 2, said: 2, skipped: 0 });
    player.destroy();
  });

  it('says when today’s dictation of the test comes first', async () => {
    window.authFetch = vi.fn(async () => ({
      ok: false,
      status: 409,
      json: async () => ({ error_code: 'DICTATION_PENDING' }),
    }));
    mount(container, { item: { slug: 'cats' }, ready: Promise.resolve() });
    await flush();
    await flush();
    expect(container.querySelector('#sh_error').hidden).toBe(false);
    expect(container.querySelector('#errorMessage').textContent).toMatch(/dictation/i);
  });
});
