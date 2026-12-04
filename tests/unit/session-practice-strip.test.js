/**
 * static/js/session/controller.js — the progress strip in practice mode: once the round on stage
 * reports what is left it reads "7 exercises left" (with the round dots and "Round 1 of 3", or a
 * bar when there is only one item); before that, and outside practice mode, it is unchanged.
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';

const frames = [];
const practice = {
  mount: vi.fn((container, ctx) => {
    frames.push(ctx.frame);
    container.innerHTML = '<p>practice</p>';
    return { destroy() {} };
  }),
  prefetch: vi.fn(() => null),
  describePrefetch: vi.fn(() => ''),
};
vi.mock('../../static/js/session/players/practice.js', () => practice);

function buildDom() {
  document.body.innerHTML = `
    <div id="sessionLoading"></div>
    <div id="sessionError" class="d-none"><span id="sessionErrorMsg"></span><button id="sessionErrorRetry"></button></div>
    <div id="sessionStart" class="d-none">
      <p id="sessionStartSummary"></p><p id="sessionStartCount" class="d-none"></p>
      <button id="sessionStartBtn"><span id="sessionStartBtnLabel"></span></button>
    </div>
    <div id="sessionProgress" class="d-none" aria-label="Session progress">
      <span id="sessionHeaderLabel">Daily Session</span>
      <span id="sessionProgressLeft" class="d-none"></span>
      <div id="sessionDots"></div>
      <span id="sessionProgressBar" class="d-none"><i id="sessionProgressFill"></i></span>
      <span id="sessionProgressCount"></span>
    </div>
    <div id="sessionStage"></div>
    <div id="sessionSummary" class="d-none"><div id="sessionSummaryBody"></div></div>`;
}

const $ = (id) => document.getElementById(id);
const hidden = (id) => $(id).classList.contains('d-none');
const settle = async (n = 8) => {
  for (let i = 0; i < n; i++) await new Promise((r) => setTimeout(r, 0));
};
const round = (id) => ({
  kind: 'practice',
  id,
  mode: 'maintenance',
  minutes: 6,
  is_completed: false,
});

async function boot(url, queue) {
  vi.resetModules();
  buildDom();
  window.history.replaceState({}, '', url);
  localStorage.setItem('selectedLanguageId', '2');
  window.authFetch = vi.fn(async () => ({
    ok: true,
    json: async () => ({
      data: { queue: queue.map((q) => ({ ...q })), next_index: 0, tail: null, tail_queue: [] },
    }),
  }));
  const realAdd = document.addEventListener.bind(document);
  let init = null;
  const spy = vi.spyOn(document, 'addEventListener').mockImplementation((type, fn, opts) => {
    if (type === 'DOMContentLoaded') init = fn;
    else realAdd(type, fn, opts);
  });
  await import('../../static/js/session/controller.js');
  spy.mockRestore();
  init();
  await settle();
  $('sessionStartBtn').click();
  await settle();
}

beforeEach(() => {
  frames.length = 0;
  practice.mount.mockClear();
  window.LinguaI18n = undefined;
  window.LinguaMetadata = undefined;
  window.showToast = vi.fn();
  window.scrollTo = vi.fn();
});

afterEach(() => {
  delete window.authFetch;
  delete window.showToast;
  document.body.innerHTML = '';
  window.history.replaceState({}, '', '/');
  vi.restoreAllMocks();
});

describe('practice-mode strip', () => {
  it('shows the round before the round has said what is left', async () => {
    await boot('/session?mode=practice', [round('maint_1'), round('maint_2'), round('maint_3')]);
    expect(frames).toHaveLength(1);
    expect(hidden('sessionProgressLeft')).toBe(true);
    expect($('sessionProgressCount').textContent).toBe('Round 1 of 3');
  });

  it('shows "N exercises left", the dots and the round once it has', async () => {
    await boot('/session?mode=practice', [round('maint_1'), round('maint_2'), round('maint_3')]);
    frames[0].setProgress({ left: 7, words: 4, total: 7, atLeast: false });
    expect($('sessionProgressLeft').textContent).toBe('7 exercises left');
    expect(hidden('sessionProgressLeft')).toBe(false);
    expect(hidden('sessionHeaderLabel')).toBe(true); // "Practice" gives way to the count
    expect(hidden('sessionDots')).toBe(false);
    expect(hidden('sessionProgressBar')).toBe(true);
    expect($('sessionDots').children).toHaveLength(3);
    expect($('sessionProgressCount').textContent).toBe('Round 1 of 3');
  });

  it('follows the count down, and says so when it is done', async () => {
    await boot('/session?mode=practice', [round('maint_1'), round('maint_2')]);
    frames[0].setProgress({ left: 1, words: 1, total: 7 });
    expect($('sessionProgressLeft').textContent).toBe('1 exercise left');
    frames[0].setProgress({ left: 0, words: 0, total: 7 });
    expect($('sessionProgressLeft').textContent).toBe('All done');
    expect($('sessionProgressLeft').classList.contains('is-done')).toBe(true);
  });

  it('with a single item the dots give way to a bar of the round so far', async () => {
    await boot('/session?mode=practice', [round('maint_1')]);
    frames[0].setProgress({ left: 2, words: 2, total: 8 });
    expect(hidden('sessionDots')).toBe(true);
    expect(hidden('sessionProgressBar')).toBe(false);
    expect($('sessionProgressFill').style.width).toBe('75%');
    expect($('sessionProgressCount').textContent).toBe('');
  });

  it('tells the player the strip carries the count', async () => {
    await boot('/session?mode=practice', [round('maint_1')]);
    expect(frames[0].progressInStrip).toBe(true);
  });

  it('a progress report from an item no longer on stage is ignored', async () => {
    await boot('/session?mode=practice', [round('maint_1'), round('maint_2')]);
    const first = frames[0];
    practice.mount.mock.calls[0][1].onComplete({});
    await settle();
    first.setProgress({ left: 99, words: 9, total: 99 });
    expect($('sessionProgressLeft').textContent).not.toBe('99 exercises left');
  });
});

describe('daily session strip', () => {
  it('is unchanged: label, dots and done/total', async () => {
    await boot('/session', [round('maint_1'), round('maint_2')]);
    expect(frames[0].progressInStrip).toBe(false);
    frames[0].setProgress({ left: 7, words: 4, total: 7 });
    expect(hidden('sessionProgressLeft')).toBe(true);
    expect(hidden('sessionHeaderLabel')).toBe(false);
    expect($('sessionProgressCount').textContent).toBe('0/2');
  });
});
