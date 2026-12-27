/**
 * WP-INT contract test for DT guided self-repair: the frontend against REAL backend responses.
 *
 * tests/unit/fixtures/dt-repair/real/*.json are written by tests/test_dt_repair_contract.py,
 * which drives the real Flask routes (submit hook + dt_repair blueprint + service code) over an
 * in-memory DB and a scripted model. Each file is {http, body}. This file checks:
 *   1. shapes  - the stand-in API the frontend was built against (tests/e2e/dt-repair/mock-api.js)
 *                answers every endpoint with exactly the keys the real backend sends;
 *   2. reads   - every field the sheet / hosts / daily player read is present in the real bodies;
 *   3. replay  - the real sheet walks the pass, an unsure + direct pass and a daily set while a
 *                strict replay server answers with the real bodies in the order the sheet calls;
 *   4. leaks   - before a sentence's reveal nothing the browser holds (DOM, attributes, storage,
 *                the sheet's own state) contains that sentence's reference text or explanation, and no
 *                response before a reveal carries the `drill` key or any reference sentence; during
 *                the drill nothing about OTHER sentences' references is held either.
 *   5. drill   - the lock-in drill (tech §18) is played from the REAL `drill` payload of a real
 *                reveal: copy x5, every gap of every round from the code-point offsets, then the full
 *                phase through the real drill_check / drill_finish bodies; finish is posted exactly
 *                once per drill and the outcome counts of the summary do not change.
 * When the Python test fails because the backend changed, regenerate the files and run this.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { readFileSync, readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const load = (rel) => (0, eval)(readFileSync(join(root, rel), 'utf8'));
load('static/js/active-timer.js');
load('static/js/dt-repair-sheet.js');
load('tests/e2e/dt-repair/mock-api.js');

const REAL_DIR = process.env.DT_REPAIR_REAL_DIR || join(root, 'tests/unit/fixtures/dt-repair/real');
const real = (name) => JSON.parse(readFileSync(join(REAL_DIR, `${name}.json`), 'utf8'));
const BASE = '/api/dual-translation/repair';

const flush = async (n = 14) => {
  for (let i = 0; i < n; i++) await new Promise((r) => setTimeout(r, 0));
};
const $ = (sel) => document.querySelector(sel);
const view = () => $('#dtr-sheet') && $('#dtr-sheet').dataset.view;
const click = async (sel) => {
  $(sel).click();
  await flush();
};
const type = (text) => {
  const ta = $('#dtr-ta');
  ta.value = text;
  ta.dispatchEvent(new Event('input', { bubbles: true }));
};
const typeInto = (sel, text) => {
  const el = $(sel);
  el.value = text;
  el.dispatchEvent(new Event('input', { bubbles: true }));
};

// ---------------------------------------------------------------------------- shape helpers
const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);

// Key differences between a mock body and a real body, recursively (arrays: first elements).
function keyDiff(mock, rl, path = '') {
  const out = [];
  if (isObj(mock) && isObj(rl)) {
    new Set([...Object.keys(mock), ...Object.keys(rl)]).forEach((k) => {
      const p = path ? `${path}.${k}` : k;
      if (!(k in mock)) out.push(`${p}: sent by the backend, missing in the mock`);
      else if (!(k in rl)) out.push(`${p}: in the mock, not sent by the backend`);
      else out.push(...keyDiff(mock[k], rl[k], p));
    });
  } else if (Array.isArray(mock) && Array.isArray(rl) && mock.length && rl.length) {
    out.push(...keyDiff(mock[0], rl[0], `${path}[0]`));
  }
  return out;
}

async function call(mock, method, path, body) {
  const res = await mock.fetch(BASE + path, {
    method,
    body: body ? JSON.stringify(body) : undefined,
  });
  return { http: res.status, body: await res.json() };
}

const P = { surface: 'repair_pass' };
const D = { surface: 'daily_practice' };

// The same endpoints and outcomes, asked of the stand-in API.
async function mockBodies() {
  const m = {};
  let mk = DTRepairMock.create('en_errors', { drill: true });
  m.submit_open = { http: 200, body: mk.submitResponse() };
  m.session_open = await call(mk, 'GET', '/submissions/9001/session');
  m.open_pass = await call(mk, 'POST', '/items/7001/open', P);
  m.hint_where = await call(mk, 'POST', '/items/7001/hint', { ...P, expected_level: 1 });
  m.hint_kind = await call(mk, 'POST', '/items/7001/hint', { ...P, expected_level: 2 });
  m.hint_clue = await call(mk, 'POST', '/items/7001/hint', { ...P, expected_level: 3 });
  m.check_unchanged = await call(mk, 'POST', '/items/7001/check', {
    ...P,
    text: "It's a sick way to learn by doing.",
    client_check_id: 'a',
  });
  m.check_still = await call(mk, 'POST', '/items/7001/check', {
    ...P,
    text: "It's a sick, cool way to learn by doing.",
    client_check_id: 'b',
  });
  m.check_fixed = await call(mk, 'POST', '/items/7001/check', {
    ...P,
    text: "It's a great way to learn by doing.",
    client_check_id: 'c',
  });
  m.open_second = await call(mk, 'POST', '/items/7002/open', P);
  m.hint_where_second = await call(mk, 'POST', '/items/7002/hint', { ...P, expected_level: 1 });
  m.result_in_progress = await call(mk, 'GET', '/submissions/9001/result');
  m.reveal = await call(mk, 'POST', '/items/7002/reveal', { ...P, reason: 'asked' });
  m.finish = await call(mk, 'POST', '/sessions/501/finish', { closed_early: false });
  m.result = await call(mk, 'GET', '/submissions/9001/result');

  mk = DTRepairMock.create('en_errors');
  mk.fail('check', 'error');
  m.check_error = await call(mk, 'POST', '/items/7001/check', {
    ...P,
    text: 'x y',
    client_check_id: 'd',
  });
  mk.fail('check', 'inprogress');
  m.error_409_check_in_progress = await call(mk, 'POST', '/items/7001/check', {
    ...P,
    text: 'x y',
    client_check_id: 'e',
  });
  m.check_alt = await call(mk, 'POST', '/items/7001/check', {
    ...P,
    text: "It's a fine way to learn by doing.",
    client_check_id: 'f',
  });
  m.dispute = await call(mk, 'POST', '/items/7002/dispute', P);

  mk = DTRepairMock.create('en_errors', { drill: true });
  for (let n = 0; n < 4; n++) {
    m.check_auto_reveal = await call(mk, 'POST', '/items/7001/check', {
      ...P,
      text: `It's a sick c${n}l way to learn by doing.`,
      client_check_id: `g${n}`,
    });
  }

  mk = DTRepairMock.create('en_mixed');
  m.submit_open_mixed = { http: 200, body: mk.submitResponse() };
  m.reveal_direct = await call(mk, 'POST', '/items/7002/reveal', { ...P, reason: 'direct' });
  m.open_unsure = await call(mk, 'POST', '/items/7004/open', P);
  m.dispute_unsure = await call(mk, 'POST', '/items/7004/dispute', P);
  // a directly shown, low-graded sentence is offered the drill (trigger "low_grade")
  mk = DTRepairMock.create('en_mixed', { drill: { trigger: 'low_grade' } });
  m.reveal_direct_low_grade = await call(mk, 'POST', '/items/7002/reveal', {
    ...P,
    reason: 'direct',
  });

  // the lock-in drill endpoints (tech 18.4, 18.5)
  mk = DTRepairMock.create('en_errors', { drill: true });
  m.error_409_no_drill = await call(mk, 'POST', '/items/7001/drill/check', {
    ...P,
    text: "It's a fine way to learn by doing.",
  });
  await call(mk, 'POST', '/items/7001/reveal', { ...P, reason: 'asked' });
  m.drill_check_unchanged = await call(mk, 'POST', '/items/7001/drill/check', {
    ...P,
    text: "It's a sick way to learn by doing.",
  });
  m.drill_check_still = await call(mk, 'POST', '/items/7001/drill/check', {
    ...P,
    text: "It's a sick way to learn by doing!!",
  });
  m.drill_check_over = await call(mk, 'POST', '/items/7001/drill/check', {
    ...P,
    text: "It's a sick way to learn by doing?",
  });
  m.drill_finish = await call(mk, 'POST', '/items/7001/drill/finish', {
    ...P,
    client_check_id: 'k',
    ended: 'full_failed',
  });
  await call(mk, 'POST', '/items/7002/reveal', { ...P, reason: 'asked' });
  m.drill_check_fixed = await call(mk, 'POST', '/items/7002/drill/check', {
    ...P,
    text: 'You can make many things with it.',
  });
  m.drill_check_no_issue = await call(mk, 'POST', '/items/7002/drill/check', {
    ...P,
    text: 'You can make many things using it.',
  });

  m.submit_clean = { http: 200, body: DTRepairMock.create('en_clean').submitResponse() };

  mk = DTRepairMock.create('daily_en', { drill: true });
  m.practice_due = await call(mk, 'GET', '/practice/due?language_id=2');
  m.daily_open = await call(mk, 'POST', '/items/8101/open', D);
  m.daily_hint_kind = await call(mk, 'POST', '/items/8101/hint', { ...D, expected_level: 2 });
  m.daily_check_still = await call(mk, 'POST', '/items/8101/check', {
    ...D,
    text: 'You can learn on robots and electronics.',
    client_check_id: 'h',
  });
  m.daily_check_fixed = await call(mk, 'POST', '/items/8101/check', {
    ...D,
    text: 'You can learn about robotics and electronics.',
    client_check_id: 'i',
  });
  m.daily_reveal = await call(mk, 'POST', '/items/8102/reveal', { ...D, reason: 'asked' });
  m.daily_skip = await call(mk, 'POST', '/items/8102/skip', D);
  return m;
}

// ---------------------------------------------------------------------------- replay server
function replay(script) {
  const problems = [];
  const calls = [];
  const fetch = async (url, o) => {
    const method = (o && o.method) || 'GET';
    const body = o && o.body ? JSON.parse(o.body) : null;
    const line = `${method} ${String(url).replace(BASE, '')}`;
    calls.push({ line, body, keepalive: !!(o && o.keepalive) });
    const next = script.shift();
    if (!next) {
      problems.push(`unexpected call ${line}`);
      return { ok: false, status: 599, json: async () => ({}) };
    }
    const [pattern, name, checkBody] = next;
    if (!pattern.test(line)) problems.push(`expected ${pattern}, got ${line}`);
    if (checkBody) {
      const why = checkBody(body);
      if (why) problems.push(`${line}: ${why}`);
    }
    const fx = typeof name === 'string' ? real(name) : name;
    return { ok: fx.http < 400, status: fx.http, json: async () => fx.body };
  };
  return { fetch, problems, calls, script, order: () => calls.map((c) => c.line) };
}

// Everything the browser holds right now, as one string.
function browserState(handle) {
  let storage = '';
  for (const st of [window.localStorage, window.sessionStorage]) {
    for (let i = 0; i < st.length; i++) storage += st.key(i) + '=' + st.getItem(st.key(i)) + '\n';
  }
  let sheetState = '';
  try {
    sheetState = JSON.stringify(handle && handle._state, (k, v) =>
      typeof v === 'function' || (v && v.nodeType) ? undefined : v
    );
  } catch {
    sheetState = '';
  }
  return document.documentElement.outerHTML + '\n' + storage + '\n' + sheetState;
}

const S1_SECRETS = () => {
  const a = real('check_alt').body.answer;
  return [a.answer_sentence, a.explanation, 'great'];
};
const S2_SECRETS = () => {
  const a = real('reveal').body.answer;
  return [a.answer_sentence, a.explanation, 'with it.'];
};

// ---------------------------------------------------------------------------- drill helpers
const UUID = /^[0-9a-f-]{36}$/;
const tallyText = () => $('.dtr-tally').textContent.replace(/\s+/g, ' ');
const cps = (text, a, b) => Array.from(text).slice(a, b).join('');

// The sentence of a gap round with every gap taken out: what is printed around the inputs.
const outsideGaps = (text, spans) => {
  const chars = Array.from(text);
  const gone = new Set();
  spans.forEach(([a, b]) => {
    for (let i = a; i < b; i++) gone.add(i);
  });
  return chars.filter((_, i) => !gone.has(i)).join('');
};

// Copy x N, then every gap of every round, from the REAL payload. Stops at the full phase.
// `held()` is asserted at each step (what must not be in the browser during the drill).
async function playDrillToFull(drill, held) {
  expect(view()).toBe('drill_copy');
  expect($('#dtr-sheet').dataset.drill).toBe('copy');
  expect($('#dtr-dsent .dtr-sent').textContent).toBe(drill.copy_text);
  // the changed phrase is the one marked (bold), at the payload's code-point offsets
  const marked = [...document.querySelectorAll('#dtr-dsent .dtr-sent b')].map((b) => b.textContent);
  expect(marked).toEqual(drill.copy_marks.map(([a, b]) => cps(drill.copy_text, a, b)));
  for (let i = 0; i < drill.copies; i++) {
    expect($('#dtr-dcount').textContent).toBe(`Copy ${i + 1} of ${drill.copies}`);
    typeInto('#dtr-dbox', drill.copy_text); // an exact copy counts by itself: no Enter, no button
    await flush(2);
    if (i < drill.copies - 1) expect($('#dtr-dbox').value).toBe('');
    held();
  }
  for (let r = 0; r < drill.rounds.length; r++) {
    expect(view()).toBe('drill_gaps');
    expect($('#dtr-h').textContent).toContain(`round ${r + 1} of ${drill.rounds.length}`);
    const spans = drill.rounds[r].gaps;
    expect(document.querySelectorAll('.dtr-gin')).toHaveLength(spans.length);
    // the printed sentence is the copy text minus the gap spans (code points, not UTF-16 units)
    const printed = $('#dtr-dsent .dtr-sent').cloneNode(true);
    printed.querySelectorAll('.dtr-gw').forEach((n) => n.remove());
    expect(printed.textContent).toBe(outsideGaps(drill.copy_text, spans));
    held();
    spans.forEach(([a, b], j) => typeInto(`#dtr-g${j}`, cps(drill.copy_text, a, b)));
    await flush(2);
    document
      .querySelectorAll('.dtr-gin')
      .forEach((g) => expect(g.classList.contains('dtr-ok')).toBe(true));
    expect($('#dtr-dslot').textContent).toBe(''); // a clean round is not repeated
    await click('#dtr-dnext');
  }
  expect(view()).toBe('drill_full');
  expect($('#dtr-sheet').dataset.drill).toBe('full');
  expect($('#dtr-dfull').value).toBe('');
  expect($('#dtr-dprompt').textContent).toBe(drill.prompt_l1);
  expect($('#dtr-dprompt').getAttribute('lang')).toBe('zh');
  // the answer is off screen while the learner writes it again
  expect($('#dtr-sheet').textContent).not.toContain(drill.copy_text);
  held();
}

const P_TYPED = 'You can make many things with it.';
// the daily drill's full phase: the old sentence in full-width letters (the server says "unchanged")
const D_FULLWIDTH = "\uff29t's a sick way to learn by doing.";
const D_STILL = "It's a sick way to learn by doing!!";
const D_OVER = "It's a sick way to learn by doing?";
const type_ = (text) => typeInto('#dtr-dfull', text);

// replay-server body checks for the two drill endpoints
const drillCheck =
  (typed, surface = 'repair_pass') =>
  (b) =>
    b.surface === surface && b.text === typed && b.since_prev_ms >= 0 && b.active_ms >= 0
      ? ''
      : `bad drill/check body ${JSON.stringify(b)}`;
const drillFinished = (surface, ended, more) => (b) => {
  if (b.surface !== surface || !UUID.test(b.client_check_id) || b.ended !== ended) {
    return `bad drill/finish body ${JSON.stringify(b)}`;
  }
  return more ? more(b) : '';
};

const finishBody = (calls) => calls.filter((c) => /\/drill\/finish$/.test(c.line));

let handle;
beforeEach(() => {
  document.body.innerHTML = '<button id="host">Submit</button>';
  window.LinguaI18n = undefined;
  window.localStorage.clear();
  window.sessionStorage.clear();
});
afterEach(() => {
  if (handle) handle.dispose();
  handle = null;
  document.body.innerHTML = '';
});

// ---------------------------------------------------------------------------- 1. shapes
describe('real backend responses vs the stand-in API', () => {
  it('the fixture set is complete', () => {
    const names = readdirSync(REAL_DIR).map((f) => f.replace(/\.json$/, ''));
    for (const n of ['submit_open', 'practice_due', 'check_still', 'reveal', 'finish', 'result']) {
      expect(names).toContain(n);
    }
  });

  it('every endpoint answers with the same keys (recursively)', async () => {
    const mock = await mockBodies();
    const diffs = [];
    for (const [name, m] of Object.entries(mock)) {
      const r = real(name);
      if (m.http !== r.http) diffs.push(`${name}: http ${m.http} (mock) vs ${r.http} (real)`);
      // /result is today's grade contract, rendered by the existing result view: top level only
      const mb =
        name === 'result' ? Object.fromEntries(Object.keys(m.body).map((k) => [k, 0])) : m.body;
      const rb =
        name === 'result' ? Object.fromEntries(Object.keys(r.body).map((k) => [k, 0])) : r.body;
      keyDiff(mb, rb).forEach((d) => diffs.push(`${name}: ${d}`));
    }
    expect(diffs).toEqual([]);
  });

  it('every response is an api_success / api_error envelope', () => {
    for (const f of readdirSync(REAL_DIR)) {
      const fx = JSON.parse(readFileSync(join(REAL_DIR, f), 'utf8'));
      if (fx.http === 401) continue; // the auth middleware's own body
      expect(fx.body.status, f).toBe(fx.http < 400 ? 'success' : 'error');
      if (fx.http >= 400) expect(typeof fx.body.error_code, f).toBe('string');
    }
  });
});

// ---------------------------------------------------------------------------- 2. reads
describe('every field the frontend reads is in the real responses', () => {
  const STEP = [
    'item_id',
    'step_kind',
    'hint_rungs',
    'hint_level',
    'where',
    'last_text',
    'learner_sentence',
    'prompt_l1',
    'prompt_l1_passage',
    'state',
    'outcome',
    'from_date',
    'l1',
    'l2',
  ];
  const ANSWER = [
    'heading',
    'learner_sentence',
    'learner_marks',
    'answer_sentence',
    'answer_marks',
    'explanation',
    'explanation_lang',
    'l2',
  ];
  const has = (obj, keys, where) =>
    keys.forEach((k) => expect(obj, `${where}.${k}`).toHaveProperty(k));

  it('session payload and steps', () => {
    for (const name of ['submit_open', 'submit_open_mixed', 'submit_clean', 'submit_bypassed']) {
      const rep = real(name).body.repair;
      has(
        rep,
        [
          'session_id',
          'submission_id',
          'status',
          'clean',
          'l1',
          'l2',
          'n_clean',
          'prompt_l1_passage',
          'auto_advance_ms',
          'steps',
          'summary',
        ],
        name
      );
      rep.steps.forEach((s) => has(s, STEP, `${name}.step`));
    }
    has(real('session_open').body.session, ['status', 'steps', 'submission_id'], 'session');
    expect(real('submit_open').body.redacted).toBe(true);
    expect(real('submit_clean').body.redacted).toBeUndefined();
  });

  it('open, hint, check, reveal, dispute, skip, finish, due', () => {
    for (const n of ['open_pass', 'daily_open', 'open_unsure']) has(real(n).body.step, STEP, n);
    for (const n of ['hint_where', 'hint_kind', 'hint_clue', 'daily_hint_kind']) {
      has(real(n).body, ['hint', 'hint_level', 'hint_number', 'hint_total', 'where', 'next'], n);
      has(real(n).body.hint, ['type', 'text', 'lang'], n);
    }
    for (const n of [
      'check_still',
      'check_fixed',
      'check_alt',
      'check_auto_reveal',
      'check_error',
      'check_unchanged',
      'check_budget_exhausted',
      'daily_check_fixed',
    ]) {
      has(
        real(n).body,
        [
          'result',
          'closed',
          'answer',
          'outcome',
          'where',
          'checks_used',
          'hints_used',
          'back_later',
        ],
        n
      );
    }
    for (const n of [
      'check_alt',
      'check_auto_reveal',
      'check_budget_exhausted',
      'reveal',
      'reveal_direct',
      'dispute',
      'daily_reveal',
    ])
      has(real(n).body.answer, ANSWER, n);
    for (const n of ['reveal', 'dispute', 'dispute_unsure', 'daily_reveal', 'daily_skip']) {
      has(real(n).body, ['closed', 'outcome', 'answer', 'back_later'], n);
    }
    has(
      real('finish').body.summary,
      ['fixed_yourself', 'needed_help', 'saved_to_practice'],
      'finish'
    );
    has(real('practice_due').body, ['items', 'total_due'], 'due');
  });

  it('daily items say their own languages and have a prompt', () => {
    real('practice_due').body.items.forEach((s) => {
      expect(s.l1).toBe('zh');
      expect(s.l2).toBe('en');
      expect(s.prompt_l1 || s.prompt_l1_passage).toBeTruthy();
    });
  });

  it('daily items are re-translations with the mistake marked; pass steps are edits', () => {
    real('practice_due').body.items.forEach((s) => {
      expect(s.flow).toBe('retranslate');
      expect(s.prompt_l1).toBeTruthy();
      expect(s.learner_marks.length).toBeGreaterThan(0);
      s.learner_marks.forEach((m) => expect(m).toHaveLength(2));
      expect(s.reasons.length).toBeGreaterThan(0);
      s.reasons.forEach((r) => has(r, ['kind', 'text', 'lang'], 'reason'));
    });
    for (const n of ['submit_open', 'submit_open_mixed']) {
      real(n).body.repair.steps.forEach((s) => {
        expect(s.flow).toBe('edit');
        expect(s.learner_marks).toBeNull();
      });
    }
  });
});

// ---------------------------------------------------------------------------- 2b. the drill
describe('the lock-in drill in the real responses (tech §18)', () => {
  const DRILL = [
    'trigger',
    'copies',
    'copy_text',
    'copy_marks',
    'rounds',
    'full',
    'prompt_l1',
    'full_checks',
    'gap_misses',
  ];
  const WITH_DRILL = [
    'reveal',
    'reveal_repeat',
    'check_auto_reveal',
    'daily_reveal',
    'reveal_direct_low_grade',
  ];
  const has = (obj, keys, where) =>
    keys.forEach((k) => expect(obj, `${where}.${k}`).toHaveProperty(k));
  const inside = (spans, len) => {
    let prev = 0;
    spans.forEach(([a, b]) => {
      expect(Number.isInteger(a) && Number.isInteger(b)).toBe(true);
      expect(a).toBeGreaterThanOrEqual(prev); // sorted, not overlapping
      expect(b).toBeGreaterThan(a);
      expect(b).toBeLessThanOrEqual(len); // code points of copy_text
      prev = b;
    });
  };

  it('every answer that offers a drill carries the whole object, consistent with its answer', () => {
    for (const n of WITH_DRILL) {
      const { answer, drill } = real(n).body;
      has(drill, DRILL, n);
      expect(drill.copy_text, n).toBe(answer.answer_sentence);
      expect(drill.copy_marks, n).toEqual(answer.answer_marks);
      expect(drill.copies, n).toBe(5);
      expect(drill.full_checks, n).toBe(2);
      expect(drill.gap_misses, n).toBe(2);
      expect(['asked', 'auto_cap', 'low_grade'], n).toContain(drill.trigger);
      expect(drill.rounds.length, n).toBeGreaterThanOrEqual(1);
      expect(drill.rounds.length, n).toBeLessThanOrEqual(3);
      const len = Array.from(drill.copy_text).length;
      inside(drill.copy_marks, len);
      drill.rounds.forEach((r) => {
        has(r, ['share', 'gaps', 'retry_gaps'], `${n}.round`);
        expect(r.gaps.length).toBeGreaterThan(0);
        inside(r.gaps, len);
        inside(r.retry_gaps, len);
      });
      expect(drill.full, n).toBe('retranslate');
      expect(drill.prompt_l1, n).toBeTruthy();
    }
  });

  it('the triggers come from the right places; a repeat of a reveal carries the same drill', () => {
    expect(real('reveal').body.drill.trigger).toBe('asked');
    expect(real('daily_reveal').body.drill.trigger).toBe('asked');
    expect(real('check_auto_reveal').body.drill.trigger).toBe('auto_cap');
    expect(real('reveal_direct_low_grade').body.drill.trigger).toBe('low_grade');
    expect(real('reveal_repeat').body.drill).toEqual(real('reveal').body.drill);
    // not low-graded here, so a directly shown sentence is today's screen
    expect(real('reveal_direct').body).toHaveProperty('drill', null);
  });

  it('drill/check and drill/finish answer with the keys the sheet reads', () => {
    const CHECK = [
      'item_id',
      'result',
      'full_checks_used',
      'full_checks',
      'where',
      'drill_over',
      'answer',
    ];
    for (const n of [
      'drill_check_unchanged',
      'drill_check_still',
      'drill_check_over',
      'drill_check_fixed',
      'drill_check_no_issue',
      'drill_check_budget',
    ]) {
      has(real(n).body, CHECK, n);
    }
    const r = (n) => real(n).body;
    expect(r('drill_check_unchanged')).toMatchObject({
      result: 'unchanged',
      full_checks_used: 0,
      drill_over: false,
      answer: null,
    });
    expect(r('drill_check_still')).toMatchObject({
      result: 'still_flagged',
      full_checks_used: 1,
      drill_over: false,
      answer: null,
    });
    expect(r('drill_check_still').where).toMatchObject({ start: 7, end: 11 });
    expect(r('drill_check_over')).toMatchObject({
      result: 'still_flagged',
      full_checks_used: 2,
      drill_over: true,
    });
    has(
      r('drill_check_over').answer,
      ['heading', 'answer_sentence', 'answer_marks', 'explanation', 'l2'],
      'over.answer'
    );
    expect(r('drill_check_fixed')).toMatchObject({
      result: 'fixed',
      full_checks_used: 0,
      drill_over: true,
      answer: null,
    });
    expect(r('drill_check_no_issue')).toMatchObject({
      result: 'no_issue_found',
      drill_over: true,
      answer: null,
    });
    expect(r('drill_check_budget')).toMatchObject({ result: 'budget_exhausted', drill_over: true });
    expect(r('drill_check_budget').answer.answer_sentence).toBeTruthy();
    expect(real('error_409_no_drill')).toMatchObject({
      http: 409,
      body: { error_code: 'NO_DRILL' },
    });
    has(r('drill_finish'), ['item_id', 'recorded'], 'drill_finish');
    expect(r('drill_finish').recorded).toBe(true);
    expect(r('drill_finish_not_recorded').recorded).toBe(false); // the migration is not applied
    expect(real('drill_finish_not_recorded').http).toBe(200);
  });
});

// ---------------------------------------------------------------------------- 4a. fixture leaks
describe('nothing before a reveal carries the drill or a reference sentence', () => {
  // Every real response the sheet can receive before the sentence's reveal (or that is not about an
  // answer at all): the session payload, open, hints, checks that did not close, the due lists.
  const BEFORE_REVEAL = [
    'submit_open',
    'submit_open_mixed',
    'submit_cached_open',
    'session_open',
    'open_pass',
    'open_second',
    'open_unsure',
    'hint_where',
    'hint_where_repeat',
    'hint_kind',
    'hint_clue',
    'hint_no_more',
    'hint_where_second',
    'check_unchanged',
    'check_error',
    'check_still',
    'check_replay',
    'result_in_progress',
    'practice_due_none',
    'practice_due',
    'practice_due_after',
    'daily_open',
    'daily_open_second',
    'daily_hint_kind',
    'daily_hint_clue',
    'daily_check_still',
    'daily_check_not_opened',
    'error_400_too_long',
    'error_409_check_in_progress',
    'error_409_no_drill',
  ];

  // The reference sentences the real backend revealed in these fixtures, and what explains them.
  const references = () => {
    const out = new Set();
    const walk = (v) => {
      if (Array.isArray(v)) v.forEach(walk);
      else if (isObj(v)) {
        if (typeof v.answer_sentence === 'string') out.add(v.answer_sentence);
        if (typeof v.explanation === 'string') out.add(v.explanation);
        if (typeof v.copy_text === 'string') out.add(v.copy_text);
        Object.values(v).forEach(walk);
      }
    };
    readdirSync(REAL_DIR).forEach((f) => walk(JSON.parse(readFileSync(join(REAL_DIR, f), 'utf8'))));
    return [...out];
  };
  // A submit that opens no repair session (clean, bypassed, ineligible) answers
  // with today's full grade, errors and explanations included, by design: only the drill is checked.
  const NO_SESSION = [
    'submit_clean',
    'submit_bypassed',
    'submit_ineligible',
    'submit_tables_missing',
  ];
  const hasKey = (v, key) =>
    Array.isArray(v)
      ? v.some((x) => hasKey(x, key))
      : isObj(v) && (key in v || Object.values(v).some((x) => hasKey(x, key)));

  it('the list is complete: every fixture is either before a reveal or an answer / drill response', () => {
    const names = readdirSync(REAL_DIR).map((f) => f.replace(/\.json$/, ''));
    BEFORE_REVEAL.forEach((n) => expect(names, n).toContain(n));
    const after = names.filter((n) => !BEFORE_REVEAL.includes(n) && !NO_SESSION.includes(n));
    // everything else is a closing response (answer, drill, finish, result, table errors)
    after.forEach((n) =>
      expect(n).toMatch(
        /^(reveal|check_(fixed|alt|closed|auto_reveal|budget_exhausted)|dispute|daily_(reveal|check_fixed|dispute_closed|skip|open_not_due)|drill_|finish|result|session_finished|submit_(cached_finished|tables_missing)|error_40[13]|error_404|dispute_)/
      )
    );
  });

  it('no pre-reveal response has the key "drill" or any reference sentence', () => {
    const refs = references();
    expect(refs.length).toBeGreaterThan(3);
    for (const n of BEFORE_REVEAL) {
      const body = real(n).body;
      expect(hasKey(body, 'drill'), `${n} carries a drill`).toBe(false);
      const text = JSON.stringify(body);
      for (const r of refs)
        expect(text, `${n} contains "${r}"`).not.toContain(JSON.stringify(r).slice(1, -1));
    }
    for (const n of NO_SESSION)
      expect(hasKey(real(n).body, 'drill'), `${n} carries a drill`).toBe(false);
  });

  it('the drill is only ever on an answer response (reveal, automatic reveal)', () => {
    for (const f of readdirSync(REAL_DIR)) {
      const n = f.replace(/\.json$/, '');
      const { body } = JSON.parse(readFileSync(join(REAL_DIR, f), 'utf8'));
      if (!hasKey(body, 'drill')) continue;
      expect(
        [
          'reveal',
          'reveal_repeat',
          'reveal_direct',
          'reveal_direct_low_grade',
          'check_auto_reveal',
          'daily_reveal',
        ],
        n
      ).toContain(n);
      expect(body.closed, n).toBe(true);
      expect(['answer_shown', 'shown_directly'], n).toContain(body.outcome);
    }
    // a self-repaired, kept, disputed or alternative-wording close does not carry the key at all
    for (const n of [
      'check_fixed',
      'check_alt',
      'dispute',
      'dispute_unsure',
      'daily_check_fixed',
      'daily_skip',
      'check_closed',
      'check_budget_exhausted',
    ]) {
      expect(hasKey(real(n).body, 'drill'), n).toBe(false);
    }
  });
});

// ---------------------------------------------------------------------------- 3 + 4. replay
describe('the real sheet against the real responses', () => {
  it('repair pass: hints, still, fixed, reveal, finish, summary — and no answer before its reveal', async () => {
    const rep = real('submit_open').body.repair;
    const ccid = (b) =>
      /^[0-9a-f-]{36}$/.test(b.client_check_id) && b.surface === 'repair_pass'
        ? ''
        : 'bad check body';
    const srv = replay([
      [/^POST \/items\/7002\/open$/, 'open_pass'],
      [/^POST \/items\/7002\/hint$/, 'hint_where', (b) => (b.expected_level === 1 ? '' : 'level')],
      [/^POST \/items\/7002\/hint$/, 'hint_kind', (b) => (b.expected_level === 2 ? '' : 'level')],
      [/^POST \/items\/7002\/hint$/, 'hint_clue', (b) => (b.expected_level === 3 ? '' : 'level')],
      [/^POST \/items\/7002\/check$/, 'check_still', ccid],
      [/^POST \/items\/7002\/check$/, 'check_fixed', ccid],
      [/^POST \/items\/7003\/open$/, 'open_second'],
      [/^POST \/items\/7003\/hint$/, 'hint_where_second'],
      [/^POST \/items\/7003\/reveal$/, 'reveal', (b) => (b.reason === 'asked' ? '' : 'reason')],
      [/^POST \/items\/7003\/drill\/check$/, 'drill_check_fixed', drillCheck(P_TYPED)],
      [
        /^POST \/items\/7003\/drill\/finish$/,
        'drill_finish',
        drillFinished('repair_pass', 'completed'),
      ],
      [
        /^POST \/sessions\/501\/finish$/,
        'finish',
        (b) => (b.closed_early === false ? '' : 'early'),
      ],
    ]);
    const onDone = vi.fn();
    handle = DTRepairSheet.open({
      mode: 'pass',
      session: rep,
      fetch: srv.fetch,
      returnFocus: $('#host'),
      onDone,
      animate: false,
      autoAdvance: false,
    });
    expect(view()).toBe('result');
    expect($('.dtr-big').textContent).toBe('2');
    await click('#dtr-go');
    expect(view()).toBe('fix');
    expect($('#dtr-ta').value).toBe(rep.steps[0].learner_sentence);
    expect($('#dtr-prompt').getAttribute('lang')).toBe('zh');
    expect($('#dtr-field').getAttribute('lang')).toBe('en');
    await click('#dtr-hint');
    expect($('#dtr-mirror mark').textContent).toBe('sick');
    await click('#dtr-hint');
    expect($('#dtr-slot span[lang="zh"]').textContent).toBe(real('hint_kind').body.hint.text);
    await click('#dtr-hint');
    expect($('#dtr-slot').textContent).toContain(real('hint_clue').body.hint.text);
    expect($('#dtr-hint').textContent).toBe('Show answer');
    for (const s of S1_SECRETS()) expect(browserState(handle)).not.toContain(s);
    for (const s of S2_SECRETS()) expect(browserState(handle)).not.toContain(s);
    type("It's a cool way to learn by doing.");
    await click('#dtr-check');
    expect(view()).toBe('fix');
    expect($('#dtr-sheet').textContent).toContain('Still not quite');
    expect($('#dtr-mirror mark').textContent).toBe('cool');
    type("It's a great way to learn by doing!");
    await click('#dtr-check');
    // fixed after a wrong try: every try this sitting, the original first, then the summary
    expect(view()).toBe('review');
    expect($('.dtr-review .dtr-sub').textContent).toBe('With 3 hints');
    const tries = Array.from(document.querySelectorAll('.dtr-att .dtr-sent')).map(
      (n) => n.textContent
    );
    expect(tries).toEqual(real('check_fixed').body.attempts.attempts.map((x) => x.text));
    expect($('.dtr-att del').textContent).toBe('sick');
    expect($('.dtr-common').textContent).toContain('×2');
    await click('#dtr-next');
    expect(view()).toBe('fix');
    await click('#dtr-hint');
    expect($('#dtr-mirror mark').textContent).toBe('without it');
    expect($('#dtr-hint').textContent).toBe('Show answer');
    for (const s of S2_SECRETS()) expect(browserState(handle)).not.toContain(s);
    await click('#dtr-hint');
    expect(view()).toBe('reveal');
    expect($('#dtr-cmp-mine del').textContent).toBe('without');
    expect($('#dtr-cmp-ans b').textContent).toBe('with');
    expect($('.dtr-why').textContent).toBe(real('reveal').body.answer.explanation);
    // the answer response carries a drill: "Practise it" replaces Next, the outcome is unchanged
    const drill = real('reveal').body.drill;
    expect(drill).not.toBeNull();
    expect($('#dtr-next')).toBeNull();
    expect($('#dtr-drill').textContent).toBe('Practise it');
    expect(srv.order().filter((l) => /drill/.test(l))).toEqual([]); // nothing is asked for yet
    // 5 copies and every gap of every round, from the real payload; the other sentence stays out
    await click('#dtr-drill');
    await playDrillToFull(drill, () => {
      for (const sec of S1_SECRETS().slice(0, 2)) expect(browserState(handle)).not.toContain(sec);
    });
    // the full phase: the real answer to a correct re-translation (Tier 0 equal, no model call)
    type_(P_TYPED);
    await click('#dtr-dcheck');
    expect($('#dtr-sheet').dataset.drill).toBe('end');
    expect(finishBody(srv.calls)).toHaveLength(1); // posted once, as soon as the drill ended
    expect(finishBody(srv.calls)[0].body).toEqual(
      expect.objectContaining({
        ended: 'completed',
        copies_done: drill.copies,
        copy_misses: 0,
        rounds: drill.rounds.map((_, i) => ({
          round: i + 1,
          gaps: drill.rounds[i].gaps.length,
          misses: 0,
          shown: 0,
          repeated: false,
        })),
        full: { mode: 'retranslate', checks: 0, result: 'fixed', text: P_TYPED },
      })
    );
    expect($('#dtr-next').textContent).toBe('Finish');
    await click('#dtr-next');
    expect(view()).toBe('summary');
    const tally = tallyText();
    expect(tally).toContain('Fixed yourself 1');
    await click('#dtr-done');
    expect(onDone).toHaveBeenCalledWith(
      expect.objectContaining({ closedEarly: false, summary: real('finish').body.summary })
    );
    expect(srv.problems).toEqual([]);
    expect(srv.script).toEqual([]);
    expect(srv.order().slice(-4)).toEqual([
      'POST /items/7003/reveal',
      'POST /items/7003/drill/check',
      'POST /items/7003/drill/finish',
      'POST /sessions/501/finish',
    ]);
    expect(finishBody(srv.calls)).toHaveLength(1); // closing the sheet afterwards sends nothing more
  });

  it('unsure + direct pass: "Mine is fine" keeps it, the direct step is revealed on display', async () => {
    const rep = real('submit_open_mixed').body.repair;
    const srv = replay([
      [/^POST \/items\/7002\/open$/, 'open_unsure'],
      [/^POST \/items\/7002\/dispute$/, 'dispute_unsure'],
      [
        /^POST \/items\/7003\/reveal$/,
        'reveal_direct',
        (b) => (b.reason === 'direct' ? '' : 'reason'),
      ],
      [/^POST \/sessions\/501\/finish$/, 'finish'],
    ]);
    handle = DTRepairSheet.open({
      mode: 'pass',
      session: rep,
      fetch: srv.fetch,
      onDone: vi.fn(),
      animate: false,
      autoAdvance: false,
    });
    expect($('#dtr-h').textContent).toContain('sentences to look at');
    await click('#dtr-go');
    expect($('#dtr-mirror mark.dtr-maybe').textContent).toBe('sick');
    await click('#dtr-fine');
    expect(view()).toBe('kept');
    await click('#dtr-next');
    expect(view()).toBe('reveal');
    expect($('#dtr-cmp-ans b').textContent).toBe('with');
    expect(real('reveal_direct').body.drill).toBeNull(); // not low-graded here: today's screen
    expect($('#dtr-drill')).toBeNull();
    await click('#dtr-next');
    expect(view()).toBe('summary');
    expect(srv.problems).toEqual([]);
    expect(srv.script).toEqual([]);
    expect(srv.order().filter((l) => /drill/.test(l))).toEqual([]);
  });

  it('a low-graded sentence shown directly gets the drill; another good wording ends it with the answer', async () => {
    const rep = real('submit_open_mixed').body.repair;
    const drill = real('reveal_direct_low_grade').body.drill;
    expect(drill.trigger).toBe('low_grade');
    const WORDING = 'You can make many things using it.';
    const srv = replay([
      [/^POST \/items\/7002\/open$/, 'open_unsure'],
      [/^POST \/items\/7002\/dispute$/, 'dispute_unsure'],
      [
        /^POST \/items\/7003\/reveal$/,
        'reveal_direct_low_grade',
        (b) => (b.reason === 'direct' ? '' : 'reason'),
      ],
      [/^POST \/items\/7003\/drill\/check$/, 'drill_check_no_issue', drillCheck(WORDING)],
      [
        /^POST \/items\/7003\/drill\/finish$/,
        'drill_finish',
        drillFinished('repair_pass', 'completed'),
      ],
      [/^POST \/sessions\/501\/finish$/, 'finish'],
    ]);
    handle = DTRepairSheet.open({
      mode: 'pass',
      session: rep,
      fetch: srv.fetch,
      onDone: vi.fn(),
      animate: false,
      autoAdvance: false,
    });
    await click('#dtr-go');
    await click('#dtr-fine');
    await click('#dtr-next');
    expect(view()).toBe('reveal');
    expect($('#dtr-next')).toBeNull();
    expect($('#dtr-drill').textContent).toBe('Practise it');
    // the unsure sentence that was kept never had its answer sent: it is not on the device either
    const unsureAnswer = real('check_alt').body.answer;
    const held = () => {
      expect(browserState(handle)).not.toContain(unsureAnswer.answer_sentence);
      expect(browserState(handle)).not.toContain(unsureAnswer.explanation);
    };
    held();
    await click('#dtr-drill');
    await playDrillToFull(drill, held);
    typeInto('#dtr-dfull', WORDING);
    await click('#dtr-dcheck');
    // the learner's own wording beside the answer
    expect($('#dtr-cmp-mine .dtr-sent').textContent).toBe(WORDING);
    expect($('#dtr-cmp-ans .dtr-sent').textContent).toBe(
      real('reveal_direct_low_grade').body.answer.answer_sentence
    );
    expect(finishBody(srv.calls)).toHaveLength(1);
    expect(finishBody(srv.calls)[0].body.full).toEqual(
      expect.objectContaining({ checks: 1, result: 'no_issue_found' })
    );
    await click('#dtr-next');
    expect(view()).toBe('summary');
    expect(srv.problems).toEqual([]);
    expect(srv.script).toEqual([]);
  });

  it('closing the sheet in the middle of a drill posts "abandoned" once, and never after it ended', async () => {
    const items = real('practice_due').body.items;
    const srv = replay([
      [/^POST \/items\/7002\/open$/, 'daily_open_second'],
      [/^POST \/items\/7002\/hint$/, 'daily_hint_kind'],
      [/^POST \/items\/7002\/hint$/, 'daily_hint_clue'],
      [/^POST \/items\/7002\/reveal$/, 'daily_reveal'],
      [
        /^POST \/items\/7002\/drill\/finish$/,
        'drill_finish',
        drillFinished('daily_practice', 'abandoned', (b) =>
          b.copies_done === 2 && b.rounds.length === 0 && b.full.checks === 0
            ? ''
            : `bad finish detail ${JSON.stringify(b)}`
        ),
      ],
    ]);
    handle = DTRepairSheet.open({
      mode: 'daily',
      items: [items[1]],
      fetch: srv.fetch,
      onDone: vi.fn(),
      animate: false,
      autoAdvance: false,
    });
    await flush();
    await click('#dtr-translate');
    await click('#dtr-hint');
    await click('#dtr-hint');
    await click('#dtr-hint');
    expect(view()).toBe('reveal');
    const drill = real('daily_reveal').body.drill;
    await click('#dtr-drill');
    typeInto('#dtr-dbox', drill.copy_text);
    typeInto('#dtr-dbox', drill.copy_text);
    await flush(2);
    expect($('#dtr-dcount').textContent).toBe(`Copy 3 of ${drill.copies}`);
    expect(finishBody(srv.calls)).toHaveLength(0);
    handle.close();
    await flush();
    handle.close();
    await flush();
    expect(finishBody(srv.calls)).toHaveLength(1);
    expect(finishBody(srv.calls)[0].keepalive).toBe(true); // outlives the sheet
    expect(srv.problems).toEqual([]);
    expect(srv.script).toEqual([]);
  });

  it('the drill changes no outcome count: the summary is the same with and without it', async () => {
    const rep = real('submit_open').body.repair;
    const stripped = { http: 200, body: { ...real('reveal').body, drill: null } };
    const run = async (revealFx, withDrill) => {
      const script = [
        [/^POST \/items\/7002\/open$/, 'open_pass'],
        [/^POST \/items\/7002\/check$/, 'check_fixed'],
        [/^POST \/items\/7003\/open$/, 'open_second'],
        [/^POST \/items\/7003\/hint$/, 'hint_where_second'],
        [/^POST \/items\/7003\/reveal$/, revealFx],
      ];
      if (withDrill) {
        script.push([/^POST \/items\/7003\/drill\/check$/, 'drill_check_fixed']);
        script.push([/^POST \/items\/7003\/drill\/finish$/, 'drill_finish']);
      }
      script.push([/^POST \/sessions\/501\/finish$/, 'finish']);
      const srv = replay(script);
      const onDone = vi.fn();
      handle = DTRepairSheet.open({
        mode: 'pass',
        session: rep,
        fetch: srv.fetch,
        onDone,
        animate: false,
        autoAdvance: false,
      });
      await click('#dtr-go');
      type("It's a great way to learn by doing!");
      await click('#dtr-check');
      await click('#dtr-next');
      await click('#dtr-hint'); // "where" is the only hint of this sentence
      await click('#dtr-hint');
      expect(view()).toBe('reveal');
      expect(!!$('#dtr-drill')).toBe(withDrill);
      if (withDrill) {
        await click('#dtr-drill');
        await playDrillToFull(real('reveal').body.drill, () => {});
        typeInto('#dtr-dfull', P_TYPED);
        await click('#dtr-dcheck');
      }
      await click('#dtr-next');
      expect(view()).toBe('summary');
      const out = { tally: tallyText(), calls: srv.order().filter((l) => !/drill/.test(l)) };
      expect(srv.problems).toEqual([]);
      expect(srv.script).toEqual([]);
      expect(finishBody(srv.calls)).toHaveLength(withDrill ? 1 : 0);
      await click('#dtr-done');
      expect(onDone).toHaveBeenCalledWith(
        expect.objectContaining({ summary: real('finish').body.summary })
      );
      handle.dispose();
      document.body.innerHTML = '<button id="host">Submit</button>';
      return out;
    };
    const without = await run(stripped, false);
    const withIt = await run('reveal', true);
    expect(withIt.tally).toBe(without.tally);
    expect(withIt.tally).toContain('Fixed yourself 1');
    expect(withIt.calls).toEqual(without.calls); // the same calls outside the drill's two
  });

  it('daily practice: languages and prompt from the items, fixed, hints, reveal, summary from the server', async () => {
    const items = real('practice_due').body.items;
    const timed = (b) =>
      b.surface === 'daily_practice' &&
      b.active_ms >= 0 &&
      /^[0-9a-f-]{36}$/.test(b.client_event_id)
        ? ''
        : 'closing call without active_ms / client_event_id';
    const srv = replay([
      [/^POST \/items\/7003\/open$/, 'daily_open'],
      [/^POST \/items\/7003\/check$/, 'daily_check_still'],
      [/^POST \/items\/7003\/check$/, 'daily_check_fixed', timed],
      [/^POST \/items\/7002\/open$/, 'daily_open_second'],
      [
        /^POST \/items\/7002\/hint$/,
        'daily_hint_kind',
        (b) => (b.expected_level === 2 ? '' : 'level'),
      ],
      [/^POST \/items\/7002\/hint$/, 'daily_hint_clue'],
      [/^POST \/items\/7002\/reveal$/, 'daily_reveal', timed],
      [
        /^POST \/items\/7002\/drill\/check$/,
        'drill_check_unchanged',
        drillCheck(D_FULLWIDTH, 'daily_practice'),
      ],
      [
        /^POST \/items\/7002\/drill\/check$/,
        'drill_check_still',
        drillCheck(D_STILL, 'daily_practice'),
      ],
      [
        /^POST \/items\/7002\/drill\/check$/,
        'drill_check_over',
        drillCheck(D_OVER, 'daily_practice'),
      ],
      [
        /^POST \/items\/7002\/drill\/finish$/,
        'drill_finish',
        drillFinished('daily_practice', 'full_failed', (b) =>
          b.full.mode === 'retranslate' &&
          b.full.checks === 2 &&
          b.full.result === 'still_flagged' &&
          b.full.text === D_OVER &&
          b.copies_done === 5 &&
          b.rounds.length === 3
            ? ''
            : `bad finish detail ${JSON.stringify(b)}`
        ),
      ],
    ]);
    const onDone = vi.fn();
    handle = DTRepairSheet.open({
      mode: 'daily',
      items,
      fetch: srv.fetch,
      onDone,
      animate: false,
      autoAdvance: false,
    });
    await flush();
    // 1. the mistake: the learner's own sentence with the flagged part struck, and why
    expect(view()).toBe('mistake');
    expect($('.dtr-eyebrow')).not.toBeNull();
    expect($('#dtr-cmp-mine del').textContent).toBe('without');
    expect($('#dtr-cmp-mine .dtr-sent').getAttribute('lang')).toBe('en');
    expect($('.dtr-reason').textContent).toContain(items[0].reasons[0].text);
    expect($('#dtr-ta')).toBeNull();
    for (const sec of S2_SECRETS()) expect(browserState(handle)).not.toContain(sec);
    // 2. Next: the sentence in the learner's language and an empty box
    await click('#dtr-translate');
    expect(view()).toBe('fix');
    expect($('#dtr-field').getAttribute('lang')).toBe('en');
    expect($('#dtr-prompt').getAttribute('lang')).toBe('zh');
    expect($('#dtr-prompt').textContent).toBe(items[0].prompt_l1);
    expect($('#dtr-ta').value).toBe('');
    expect($('#dtr-mirror mark')).toBeNull();
    for (const sec of S2_SECRETS()) expect(browserState(handle)).not.toContain(sec);
    // 3. Check grades what was typed
    type('You can make lots of things without it.');
    await click('#dtr-check');
    expect($('#dtr-sheet').textContent).toContain('Still not quite');
    type('You can make many things with it.');
    await click('#dtr-check');
    expect(view()).toBe('review');
    expect($('.dtr-review .dtr-sub').textContent).toBe('Without any more help');
    expect(document.querySelectorAll('.dtr-att').length).toBe(
      real('daily_check_fixed').body.attempts.attempts.length
    );
    await click('#dtr-next');
    expect(view()).toBe('mistake');
    await click('#dtr-translate');
    await click('#dtr-hint');
    await click('#dtr-hint');
    expect($('#dtr-hint').textContent).toBe('Show answer');
    await click('#dtr-hint');
    expect(view()).toBe('reveal');
    const drill = real('daily_reveal').body.drill;
    expect(drill.trigger).toBe('asked');
    expect($('#dtr-next')).toBeNull();
    expect($('#dtr-drill').textContent).toBe('Practise it');
    // the sentence that was fixed earlier is somebody else's: its explanation is not on the device
    const other = real('reveal').body.answer.explanation;
    const held = () => expect(browserState(handle)).not.toContain(other);
    held();
    await click('#dtr-drill');
    await playDrillToFull(drill, held);
    // 1. what the learner wrote before (in full-width letters): the server's "unchanged", no try used
    typeInto('#dtr-dfull', D_FULLWIDTH);
    await click('#dtr-dcheck');
    // (the sheet only knows an exact repeat of the old sentence, so it words this as "same sentence")
    expect($('#dtr-dslot').textContent).toContain('Change something first');
    expect(real('drill_check_unchanged').body).toEqual(
      expect.objectContaining({ result: 'unchanged', full_checks_used: 0, drill_over: false })
    );
    expect(view()).toBe('drill_full');
    // 2. still flagged with a check left: the box is kept and the learner tries again
    typeInto('#dtr-dfull', D_STILL);
    await click('#dtr-dcheck');
    expect($('#dtr-dslot').textContent).toContain('Still not quite');
    expect($('#dtr-dfull').value).toBe(D_STILL);
    expect($('#dtr-sheet').dataset.drill).toBe('full');
    expect(finishBody(srv.calls)).toHaveLength(0); // not finished yet
    // 3. the second still_flagged ends the drill and shows the answer once more
    typeInto('#dtr-dfull', D_OVER);
    await click('#dtr-dcheck');
    expect($('#dtr-sheet').dataset.drill).toBe('end');
    expect($('#dtr-cmp-ans .dtr-sent').textContent).toBe(
      real('drill_check_over').body.answer.answer_sentence
    );
    expect(finishBody(srv.calls)).toHaveLength(1);
    held();
    await click('#dtr-next');
    expect(view()).toBe('summary');
    const tally = tallyText();
    expect(tally).toContain('Fixed yourself 1');
    expect(tally).toContain('Needed help 1');
    expect(tally).toContain(
      `Back in practice later ${real('daily_reveal').body.back_later ? 1 : 0}`
    );
    await click('#dtr-done');
    expect(onDone).toHaveBeenCalledWith({ completed: 2, closedEarly: false });
    expect(srv.problems).toEqual([]);
    expect(srv.script).toEqual([]);
    expect(srv.order().slice(-5)).toEqual([
      'POST /items/7002/reveal',
      'POST /items/7002/drill/check',
      'POST /items/7002/drill/check',
      'POST /items/7002/drill/check',
      'POST /items/7002/drill/finish',
    ]);
    expect(finishBody(srv.calls)).toHaveLength(1); // closing the sheet afterwards sends nothing more
  });
});
