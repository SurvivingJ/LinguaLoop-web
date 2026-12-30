/**
 * Unit tests for the standalone page script static/js/dual_translation.js:
 * GET /next carries the selected study language, ALL_DONE has its own message,
 * and a GRADING_UNAVAILABLE submit shows the "temporarily unavailable" notice
 * instead of the retry-inviting "Grading didn't finish" banner.
 *
 * The page markup is the real template's content block (Jinja tags stripped);
 * the script is a classic IIFE, evaluated into the window and started by
 * calling its DOMContentLoaded handler.
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const TEMPLATE = readFileSync(join(root, 'templates/dual_translation.html'), 'utf8');
const SCRIPT = readFileSync(join(root, 'static/js/dual_translation.js'), 'utf8');

function contentBlock() {
  const start = TEMPLATE.indexOf('{% block content %}') + '{% block content %}'.length;
  const end = TEMPLATE.indexOf('{% endblock %}', start);
  return TEMPLATE.slice(start, end).replace(/\{#[\s\S]*?#\}/g, '');
}

const PASSAGE = {
  status: 'success',
  type: 'passage',
  submission_id: 77,
  l1_text: 'It is sunny today. I went to the park.',
  age_tier: 3,
  rubric_descriptors: {},
};

let calls;
let responses;
let summaryCalls;

function flush() {
  return new Promise((r) => setTimeout(r, 0));
}

// Evaluate the IIFE and run ITS DOMContentLoaded handler only (dispatching the
// event would also re-run the handlers registered by earlier tests' copies).
async function boot() {
  let init = null;
  const add = document.addEventListener;
  document.addEventListener = (type, fn, ...rest) => {
    if (type === 'DOMContentLoaded') init = fn;
    else add.call(document, type, fn, ...rest);
  };
  try {
    window.eval(SCRIPT);
  } finally {
    document.addEventListener = add;
  }
  await init();
  for (let i = 0; i < 4; i++) await flush();
}

function respond(status, body) {
  return { ok: status < 400, status, json: async () => body };
}

beforeEach(() => {
  document.body.innerHTML = contentBlock();
  window.localStorage.clear();
  window.sessionStorage.clear();
  calls = [];
  summaryCalls = [];
  responses = {};
  window.showToast = vi.fn();
  window.LinguaMetadata = {
    load: async () => ({ languages: [{ id: 3, language_code: 'ja' }] }),
  };
  window.authFetch = vi.fn(async (url, opts) => {
    // The entry choice's counts: unavailable (500) unless a test says otherwise, so the
    // page goes straight to GET /next as these tests expect.
    if (String(url).startsWith('/api/dual-translation/repair/practice/summary')) {
      summaryCalls.push(String(url));
      const q = responses.summary || [];
      return q.length ? q.shift() : respond(500, { status: 'error', error_code: 'SERVER_ERROR' });
    }
    if (String(url).startsWith('/api/dual-translation/repair/practice/due')) {
      calls.push({ url, opts });
      const q = responses.due || [];
      return q.length ? q.shift() : respond(200, { status: 'success', data: { total_due: 0, items: [] } });
    }
    calls.push({ url, opts });
    const key = String(url).startsWith('/api/dual-translation/next') ? 'next' : 'submit';
    const queue = responses[key] || [];
    return queue.length ? queue.shift() : respond(200, PASSAGE);
  });
});

afterEach(() => {
  delete window.DTRepairSheet;
  delete window.authFetch;
  delete window.showToast;
  delete window.LinguaMetadata;
  document.body.innerHTML = '';
});

describe('standalone DT page: GET /next', () => {
  it('sends the selected study language', async () => {
    window.localStorage.setItem('selectedLanguageId', '3');
    await boot();
    expect(calls[0].url).toBe('/api/dual-translation/next?language_id=3');
    expect(document.getElementById('dtReference').textContent).toBe(PASSAGE.l1_text);
  });

  it('lets the server choose when no language is stored', async () => {
    await boot();
    expect(calls[0].url).toBe('/api/dual-translation/next');
  });

  it('shows the all-done state with a re-serve action on ALL_DONE', async () => {
    window.localStorage.setItem('selectedLanguageId', '3');
    responses.next = [respond(404, { status: 'error', error_code: 'ALL_DONE' })];
    await boot();
    const box = document.getElementById('dtEmpty');
    expect(box.style.display).toBe('block');
    expect(box.textContent).toContain('translated every passage');
    const reserve = document.getElementById('dtReserve');
    expect(reserve.hidden).toBe(false);
    expect(document.getElementById('dtDock').hidden).toBe(false);
    expect(document.getElementById('dtBrowseTests').hidden).toBe(false);

    // The action asks for a re-serve and shows the "translated before" note.
    responses.next = [
      respond(200, {
        ...PASSAGE,
        repeat_of: { graded_at: '2026-11-10T09:00:00Z', band: 3, of_submission_id: 5 },
      }),
    ];
    reserve.click();
    for (let i = 0; i < 4; i++) await flush();
    expect(calls[1].url).toBe('/api/dual-translation/next?language_id=3&reserve=1');
    const note = document.getElementById('dtPassageNote');
    expect(note.hidden).toBe(false);
    expect(note.textContent).toContain('band 3');
    expect(note.textContent).toContain("doesn't count");
  });

  it('does not offer a re-serve when a re-serve found nothing', async () => {
    responses.next = [respond(404, { status: 'error', error_code: 'ALL_DONE' })];
    await boot();
    responses.next = [respond(404, { status: 'error', error_code: 'ALL_DONE' })];
    document.getElementById('dtReserve').click();
    for (let i = 0; i < 4; i++) await flush();
    expect(document.getElementById('dtReserve').hidden).toBe(true);
    expect(document.getElementById('dtEmptyMsg').textContent).not.toContain('earlier one again');
  });

  it('NO_PASSAGES is an honest empty state that points to the tests', async () => {
    responses.next = [respond(404, { status: 'error', error_code: 'NO_PASSAGES' })];
    await boot();
    expect(document.getElementById('dtEmptyMsg').textContent).toContain('reviewed translation');
    expect(document.getElementById('dtReserve').hidden).toBe(true);
    expect(document.getElementById('dtBrowseTests').getAttribute('href')).toBe('/tests');
  });

  it('notes a passage from a test not taken yet', async () => {
    responses.next = [respond(200, { ...PASSAGE, from_untaken_test: true })];
    await boot();
    const note = document.getElementById('dtPassageNote');
    expect(note.hidden).toBe(false);
    expect(note.textContent).toContain("haven't taken");
  });

  it('a normal passage has no note', async () => {
    await boot();
    expect(document.getElementById('dtPassageNote').hidden).toBe(true);
  });

  it('passes a test_id from the page URL', async () => {
    window.history.replaceState(null, '', '/dual-translation?test_id=bbbbbbbb-0000-0000-0000-000000000002');
    try {
      await boot();
      expect(calls[0].url).toBe(
        '/api/dual-translation/next?test_id=bbbbbbbb-0000-0000-0000-000000000002'
      );
    } finally {
      window.history.replaceState(null, '', '/');
    }
  });
});

describe('standalone DT page: grading unavailable', () => {
  async function submit(text) {
    document.getElementById('dtReproduction').value = text;
    document.getElementById('dtSubmit').click();
    for (let i = 0; i < 4; i++) await flush();
  }

  it('shows the unavailable notice, keeps the text and saves nothing', async () => {
    window.localStorage.setItem('selectedLanguageId', '3');
    await boot();
    responses.submit = [
      respond(503, {
        status: 'error',
        error_code: 'GRADING_UNAVAILABLE',
        error: 'Grading is temporarily unavailable.',
      }),
    ];
    await submit('今日は晴れです。');
    const notice = document.getElementById('dtUnavailableNotice');
    expect(notice.hidden).toBe(false);
    expect(notice.textContent).toContain('temporarily unavailable');
    expect(notice.textContent).toContain('not graded');
    // still on the reproduce phase with the text, not on a (provisional) result
    expect(document.getElementById('dtReproduce').style.display).toBe('flex');
    expect(document.getElementById('dtResult').style.display).toBe('none');
    expect(document.getElementById('dtProvisionalNotice').style.display).toBe('none');
    expect(document.getElementById('dtReproduction').value).toBe('今日は晴れです。');
    expect(document.getElementById('dtSubmit').disabled).toBe(false);
    expect(window.showToast).not.toHaveBeenCalled();
  });

  it('a later successful submit clears the notice', async () => {
    await boot();
    responses.submit = [
      respond(503, { status: 'error', error_code: 'GRADING_UNAVAILABLE' }),
      respond(200, {
        status: 'success',
        overall_band: 3,
        scores: { accuracy: 3 },
        diff: [],
        errors: [],
      }),
    ];
    await submit('今日は晴れです。');
    expect(document.getElementById('dtUnavailableNotice').hidden).toBe(false);
    await submit('今日は晴れです。');
    expect(document.getElementById('dtUnavailableNotice').hidden).toBe(true);
    expect(document.getElementById('dtResult').style.display).toBe('flex');
  });

  it('other submit failures keep the existing toast', async () => {
    await boot();
    responses.submit = [respond(500, { status: 'error', error: 'boom' })];
    await submit('今日は晴れです。');
    expect(window.showToast).toHaveBeenCalled();
    expect(document.getElementById('dtUnavailableNotice').hidden).toBe(true);
  });
});


describe('standalone DT page: entry choice (translate or review past mistakes)', () => {
  const summary = (due, more) => respond(200, { status: 'success', data: { due, more } });
  const item = (id) => ({ item_id: id, l1: 'en', l2: 'ja' });
  const dueBody = (...ids) => respond(200, { status: 'success', data: { total_due: ids.length, items: ids.map(item) } });
  let sheet;

  beforeEach(() => {
    window.localStorage.setItem('selectedLanguageId', '3');
    sheet = [];
    window.DTRepairSheet = { open: vi.fn((opts) => { sheet.push(opts); return { close() {} }; }) };
  });

  const hub = () => document.getElementById('dtHub');
  const $t = (id) => document.getElementById(id).textContent;
  const nextCalls = () => calls.filter((c) => String(c.url).startsWith('/api/dual-translation/next'));
  const dueCalls = () => calls.filter((c) => String(c.url).includes('/practice/due'));
  const settle = async () => { for (let i = 0; i < 4; i++) await flush(); };

  it('shows two buttons and does not open a passage until one is chosen', async () => {
    responses.summary = [summary(4, 2)];
    await boot();
    expect(summaryCalls).toEqual(['/api/dual-translation/repair/practice/summary?language_id=3']);
    expect(hub().style.display).toBe('flex');
    expect(nextCalls()).toHaveLength(0);
    expect($t('dtHubTranslateTitle')).toBe('Translate something new');
    expect($t('dtHubTranslateSub')).toBe('A fresh passage, graded with feedback');
    expect($t('dtHubReviewTitle')).toBe('Review past mistakes');
    expect($t('dtHubReviewSub')).toBe('The sentences you got wrong, ready to practise');
    expect($t('dtHubReviewBadge')).toBe('4 due');
    expect(document.getElementById('dtHubReviewBadge').hidden).toBe(false);
    expect(document.getElementById('dtHubReview').disabled).toBe(false);
  });

  it('"Go to translation" loads the next passage', async () => {
    responses.summary = [summary(1, 0)];
    await boot();
    document.getElementById('dtHubTranslate').click();
    await settle();
    expect(nextCalls()).toHaveLength(1);
    expect(hub().style.display).toBe('none');
    expect(document.getElementById('dtReference').textContent).toBe(PASSAGE.l1_text);
  });

  it('review opens the daily sheet on the due items', async () => {
    responses.summary = [summary(2, 0)];
    responses.due = [dueBody(11, 12)];
    await boot();
    document.getElementById('dtHubReview').click();
    await settle();
    expect(dueCalls().map((c) => c.url)).toEqual([
      '/api/dual-translation/repair/practice/due?language_id=3',
    ]);
    expect(sheet).toHaveLength(1);
    expect(sheet[0].mode).toBe('daily');
    expect(sheet[0].items.map((i) => i.item_id)).toEqual([11, 12]);
    expect(nextCalls()).toHaveLength(0);
  });

  it('after a finished batch: keep reviewing (ahead) or new translations', async () => {
    responses.summary = [summary(2, 0), summary(0, 3)];
    responses.due = [dueBody(11, 12), dueBody(21)];
    await boot();
    document.getElementById('dtHubReview').click();
    await settle();
    sheet[0].onDone({ completed: 2, closedEarly: false });
    await settle();
    expect(hub().style.display).toBe('flex');
    expect(document.getElementById('dtHubTitle').textContent).toBe('Practice done');
    expect($t('dtHubTranslateTitle')).toBe('Translate something new');
    expect($t('dtHubTranslateSub')).toBe('Move on to a fresh passage');
    const keep = document.getElementById('dtHubReview');
    expect(keep.hidden).toBe(false);
    expect($t('dtHubReviewTitle')).toBe('Keep reviewing past mistakes');
    expect($t('dtHubReviewBadge')).toBe('3 left');

    keep.click();
    await settle();
    expect(dueCalls().map((c) => c.url)[1]).toBe(
      '/api/dual-translation/repair/practice/due?language_id=3&ahead=1'
    );
    expect(sheet).toHaveLength(2);
  });

  it('after the last batch with nothing queued only new translations remain', async () => {
    responses.summary = [summary(1, 0), summary(0, 0)];
    responses.due = [dueBody(11)];
    await boot();
    document.getElementById('dtHubReview').click();
    await settle();
    sheet[0].onDone({ completed: 1, closedEarly: false });
    await settle();
    expect(document.getElementById('dtHubReview').hidden).toBe(true);
    expect(document.getElementById('dtHubText').textContent).toContain('Nothing else is waiting');
    document.getElementById('dtHubTranslate').click();
    await settle();
    expect(nextCalls()).toHaveLength(1);
  });

  it('closing the sheet part-way returns to the first choice', async () => {
    responses.summary = [summary(3, 0), summary(2, 0)];
    responses.due = [dueBody(11, 12, 13)];
    await boot();
    document.getElementById('dtHubReview').click();
    await settle();
    sheet[0].onDone({ completed: 1, closedEarly: true });
    await settle();
    expect(document.getElementById('dtHubTitle').textContent).toBe('What would you like to do?');
    expect($t('dtHubReviewBadge')).toBe('2 due');
  });

  it('with nothing due but items queued, the first review pulls them forward', async () => {
    responses.summary = [summary(0, 5)];
    responses.due = [dueBody(31)];
    await boot();
    expect($t('dtHubReviewBadge')).toBe('5 queued');
    expect(document.getElementById('dtHubReviewBadge').classList.contains('dt-choice__badge--quiet')).toBe(true);
    expect($t('dtHubReviewSub')).toBe('Nothing due yet. You can review ahead.');
    document.getElementById('dtHubReview').click();
    await settle();
    expect(dueCalls()[0].url).toBe('/api/dual-translation/repair/practice/due?language_id=3&ahead=1');
  });

  it('with nothing queued the review button is disabled and says why', async () => {
    responses.summary = [summary(0, 0)];
    await boot();
    expect(hub().style.display).toBe('flex');
    expect(document.getElementById('dtHubReview').disabled).toBe(true);
    expect(document.getElementById('dtHubReviewBadge').hidden).toBe(true);
    expect($t('dtHubReviewSub')).toBe('Nothing queued yet');
    expect(document.getElementById('dtHubText').textContent).toContain('No mistakes are queued');
  });

  it('a failed review load keeps translation available', async () => {
    responses.summary = [summary(1, 0)];
    responses.due = [respond(500, { status: 'error' })];
    await boot();
    document.getElementById('dtHubReview').click();
    await settle();
    expect(document.getElementById('dtHubText').textContent).toContain("Couldn't load your review items");
    expect(document.getElementById('dtHubReview').hidden).toBe(true);
    expect(document.getElementById('dtHubTranslate').hidden).toBe(false);
  });

  it('goes straight to the passage for a one-test visit', async () => {
    responses.summary = [summary(4, 0)];
    window.history.replaceState(null, '', '/dual-translation?test_id=bbbbbbbb-0000-0000-0000-000000000002');
    try {
      await boot();
      expect(summaryCalls).toHaveLength(0);
      expect(nextCalls()).toHaveLength(1);
    } finally {
      window.history.replaceState(null, '', '/');
    }
  });

  it('goes straight to the feedback when the daily session handed one over', async () => {
    responses.summary = [summary(4, 0)];
    window.localStorage.setItem(
      'dt_feedback_view',
      JSON.stringify({ at: Date.now(), submission_id: 5, l1_text: 'x', reproduction: 'y', contract: { scores: {}, errors: [] } })
    );
    await boot();
    expect(summaryCalls).toHaveLength(0);
    expect(hub().style.display).toBe('none');
  });

  it('goes straight to the passage when the summary is unavailable', async () => {
    await boot();
    expect(hub().style.display).toBe('none');
    expect(nextCalls()).toHaveLength(1);
  });
});
