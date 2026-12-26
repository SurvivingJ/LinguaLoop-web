/**
 * Unit tests for static/js/dt-repair-sheet.js (the DT guided self-repair pop-up,
 * wiki/features/dt-guided-self-repair.tech.md §8.5 and §8.11), against the stand-in API in
 * tests/e2e/dt-repair/mock-api.js and the normative fixtures of §4.12.
 */
import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const load = (rel) => (0, eval)(readFileSync(join(root, rel), 'utf8'));
load('static/js/active-timer.js');
load('static/js/dt-repair-sheet.js');
load('tests/e2e/dt-repair/mock-api.js');

const fixture = (name) =>
  JSON.parse(readFileSync(join(root, 'tests/unit/fixtures/dt-repair', name + '.json'), 'utf8'));
const flush = async (n = 12) => {
  for (let i = 0; i < n; i++) await new Promise((r) => setTimeout(r, 0));
};

let mock;
let onDone;
let handle;
let returnFocus;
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
const checks = () => mock.callsTo(/\/check$/);

function openPass(name, opts = {}) {
  mock = DTRepairMock.create(name);
  onDone = vi.fn();
  handle = DTRepairSheet.open({
    mode: 'pass',
    session: mock.session,
    fetch: mock.fetch,
    returnFocus,
    onDone,
    animate: false,
    autoAdvance: false,
    ...opts,
  });
  return mock;
}

function openDaily(name = 'daily_en', options, edit) {
  mock = DTRepairMock.create(name, options);
  if (edit) edit(mock.items);
  onDone = vi.fn();
  handle = DTRepairSheet.open({
    mode: 'daily',
    items: mock.items,
    l2: mock.l2,
    fetch: mock.fetch,
    returnFocus,
    onDone,
    animate: false,
    autoAdvance: false,
  });
  return mock;
}

beforeEach(() => {
  document.body.innerHTML = '<button id="host">Submit</button>';
  returnFocus = $('#host');
  window.LinguaI18n = undefined;
});

afterEach(() => {
  if (handle) handle.dispose();
  handle = null;
  document.body.innerHTML = '';
  vi.useRealTimers();
});

describe('shell', () => {
  it('is a labelled modal dialog over an inert host with the page scroll locked', () => {
    openPass('en_errors');
    const sheet = $('#dtr-sheet');
    expect(sheet.getAttribute('role')).toBe('dialog');
    expect(sheet.getAttribute('aria-modal')).toBe('true');
    expect($('#host').inert).toBe(true);
    expect(document.body.style.overflow).toBe('hidden');
    expect($('#dtr-live').getAttribute('aria-live')).toBe('polite');
    handle.dispose();
    expect($('#host').inert).toBe(false);
    expect(document.body.style.overflow).toBe('');
  });

  it('pins the page while open (no scroll even on iOS) and puts the scroll position back', () => {
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
    Object.defineProperty(window, 'scrollY', { value: 120, configurable: true });
    openPass('en_errors');
    expect(document.body.style.position).toBe('fixed');
    expect(document.body.style.top).toBe('-120px');
    expect(document.documentElement.style.overflow).toBe('hidden');
    handle.dispose();
    expect(document.body.style.position).toBe('');
    expect(document.body.style.top).toBe('');
    expect(document.documentElement.style.overflow).toBe('');
    expect(scrollTo).toHaveBeenCalledWith(0, 120);
    Object.defineProperty(window, 'scrollY', { value: 0, configurable: true });
    scrollTo.mockRestore();
  });

  it('opening a second sheet closes the first', () => {
    openPass('en_errors');
    openPass('zh_errors');
    expect(document.querySelectorAll('.dtr-sheet').length).toBe(1);
  });
});

describe('result and clean views', () => {
  it('shows the count, the label and how many look fine', () => {
    openPass('en_errors');
    expect(view()).toBe('result');
    expect($('.dtr-big').textContent).toBe('2');
    expect($('#dtr-h').textContent).toContain('sentences to fix');
    expect($('.dtr-moment p').textContent).toBe('The other 2 look fine.');
  });

  it('says "to look at" when every step is unsure, and hides the line when nothing is clean', () => {
    openPass('en_unsure');
    expect($('#dtr-h').textContent).toContain('sentence to look at');
    handle.dispose();
    mock = DTRepairMock.create('en_errors');
    mock.session.n_clean = 0;
    handle = DTRepairSheet.open({
      mode: 'pass',
      session: mock.session,
      fetch: mock.fetch,
      onDone: vi.fn(),
      animate: false,
    });
    expect($('.dtr-moment p')).toBeNull();
  });

  it('clean session: tick view, Done closes without a finish call', async () => {
    openPass('en_clean');
    expect(view()).toBe('clean');
    expect($('#dtr-h').textContent).toBe('No issues found');
    await click('#dtr-done');
    expect(onDone).toHaveBeenCalledWith(
      expect.objectContaining({ clean: true, closedEarly: false })
    );
    expect(mock.callsTo(/finish/).length).toBe(0);
    expect($('#dtr-sheet')).toBeNull();
  });

  it('Start opens the first step and posts /open with the surface', async () => {
    openPass('en_errors');
    await click('#dtr-go');
    expect(view()).toBe('fix');
    const open = mock.callsTo(/\/items\/7001\/open/);
    expect(open.length).toBe(1);
    expect(open[0].body.surface).toBe('repair_pass');
  });
});

describe('fix view', () => {
  beforeEach(async () => {
    openPass('en_errors');
    await click('#dtr-go');
  });

  it('has a real label, a pre-filled editable field and an obvious Check button', () => {
    const lab = $('label[for="dtr-ta"]');
    expect(lab.textContent.trim()).toBe('Fix your sentence');
    expect($('#dtr-ta').value).toBe("It's a sick way to learn by doing.");
    expect($('#dtr-ta').readOnly).toBe(false);
    expect($('#dtr-check').textContent).toBe('Check');
    expect($('#dtr-ta').getAttribute('placeholder')).toBeNull();
  });

  it('unchanged text: slot message, no request', async () => {
    await click('#dtr-check');
    expect($('#dtr-slot').textContent).toContain('same sentence');
    expect(checks().length).toBe(0);
  });

  it('typing clears the slot message', async () => {
    await click('#dtr-check');
    type("It's a sick way to learn by doing!");
    expect($('#dtr-slot').textContent).toBe('');
  });

  it('a double press sends one request and ignores the second', async () => {
    type("It's a great way to learn by doing.");
    $('#dtr-check').click();
    $('#dtr-check').click();
    await flush();
    expect(checks().length).toBe(1);
  });

  it('shows a spinner and read-only field while checking', async () => {
    type("It's a great way to learn by doing.");
    $('#dtr-check').click();
    expect($('#dtr-check').getAttribute('aria-busy')).toBe('true');
    expect($('#dtr-check').textContent).toContain('Checking');
    expect($('#dtr-ta').readOnly).toBe(true);
    await flush();
  });

  it('check body follows §4.6 and the idempotency key is reused after a network failure', async () => {
    mock.fail('check', 'network');
    type("It's a great  way to learn by doing.\n");
    await click('#dtr-check');
    expect($('#dtr-slot').textContent).toContain('Couldn’t check');
    expect($('#dtr-ta').value).toContain('great');
    await click('#dtr-check');
    const [a, b] = checks();
    expect(a.body.text).toBe("It's a great way to learn by doing.");
    expect(a.body.surface).toBe('repair_pass');
    expect(a.body.client_check_id).toMatch(/^[0-9a-f-]{36}$/);
    expect(b.body.client_check_id).toBe(a.body.client_check_id);
  });

  it('a server "error" result gets a new key; two errors turn the primary into Show answer', async () => {
    mock.fail('check', 'error', 'error');
    type("It's a great way to learn by doing.");
    await click('#dtr-check');
    await click('#dtr-check');
    const [a, b] = checks();
    expect(b.body.client_check_id).not.toBe(a.body.client_check_id);
    expect($('#dtr-check').textContent).toBe('Show answer');
    await click('#dtr-check');
    expect(view()).toBe('reveal');
    expect(mock.callsTo(/reveal/)[0].body.reason).toBe('grader_failed');
  });

  it('a 7 s client timeout degrades to the same retry path', async () => {
    vi.useFakeTimers();
    mock.fail('check', 'timeout');
    type("It's a great way to learn by doing.");
    $('#dtr-check').click();
    await vi.advanceTimersByTimeAsync(7100);
    vi.useRealTimers();
    await flush();
    expect($('#dtr-slot').textContent).toContain('Couldn’t check');
    expect($('#dtr-check').getAttribute('aria-busy')).toBe('false');
  });

  it('409 CHECK_IN_PROGRESS retries once with the same key', async () => {
    mock.fail('check', 'inprogress');
    type("It's a great way to learn by doing.");
    vi.useFakeTimers();
    $('#dtr-check').click();
    await vi.advanceTimersByTimeAsync(1100);
    vi.useRealTimers();
    await flush();
    const [a, b] = checks();
    expect(b.body.client_check_id).toBe(a.body.client_check_id);
    expect(view()).toBe('ok');
  });

  it('fixed: success view, "On your own", then Next', async () => {
    type("It's a great way to learn by doing.");
    await click('#dtr-check');
    expect(view()).toBe('ok');
    expect($('#dtr-h').textContent).toBe('Fixed');
    expect($('.dtr-moment p').textContent).toBe('On your own');
    await click('#dtr-next');
    expect(view()).toBe('fix');
    expect($('#dtr-ta').value).toBe('You can make many things without it.');
  });

  it('from the second failed check the issue is marked and named without a hint', async () => {
    type("It's a sick way to learn by doing. once");
    await click('#dtr-check');
    expect($('#dtr-mirror mark')).toBeNull();
    expect($('#dtr-slot').textContent).not.toContain('marked part');
    type("It's a sick way to learn by doing. twice");
    await click('#dtr-check');
    expect(view()).toBe('fix');
    expect($('#dtr-mirror mark').textContent).toBe('sick');
    expect($('#dtr-slot').textContent).toContain('Look at the marked part');
    expect($('#dtr-slot b').textContent).toBe('Register — how formal it sounds');
    expect(document.body.textContent).not.toContain('great way');
  });

  it('fixed after a wrong try: the attempts review, then Next', async () => {
    type("It's a sick way to learn by doing. once");
    await click('#dtr-check');
    type("It's a great way to learn by doing.");
    await click('#dtr-check');
    expect(view()).toBe('review');
    expect($('#dtr-h').textContent).toBe('Fixed');
    expect($('.dtr-review .dtr-sub').textContent).toBe('On your own');
    const rows = document.querySelectorAll('.dtr-att');
    expect(rows.length).toBe(3);
    expect(rows[2].classList.contains('dtr-att-ok')).toBe(true);
    expect(rows[2].querySelector('del')).toBeNull();
    await click('#dtr-next');
    expect(view()).toBe('fix');
  });

  it('still flagged: message, underline updated, no answer in the DOM', async () => {
    await click('#dtr-hint');
    type("It's a sick way to learn by doing. really");
    await click('#dtr-check');
    expect(view()).toBe('fix');
    expect($('#dtr-slot').textContent).toContain('Still not quite');
    expect($('#dtr-mirror mark').textContent).toBe('sick');
    expect(document.body.textContent).not.toContain('great way');
  });

  it('no_issue_found goes to the alt answer view', async () => {
    type("It's a lovely way to learn by doing.");
    await click('#dtr-check');
    expect(view()).toBe('alt');
    expect($('#dtr-h').textContent).toBe('No issue found. Compare:');
  });

  it('auto-reveals after the check cap', async () => {
    for (let i = 0; i < 4; i++) {
      type(`It's a sick way to learn by doing.${'x'.repeat(i + 1)}`);
      await click('#dtr-check');
    }
    expect(view()).toBe('reveal');
  });

  it('Enter during an IME composition does not check; plain Enter does', async () => {
    type("It's a great way to learn by doing.");
    const ta = $('#dtr-ta');
    ta.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, isComposing: true })
    );
    const e229 = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true });
    Object.defineProperty(e229, 'keyCode', { value: 229 });
    ta.dispatchEvent(e229);
    ta.dispatchEvent(new Event('compositionstart', { bubbles: true }));
    ta.dispatchEvent(new Event('compositionend', { bubbles: true }));
    ta.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    await flush();
    expect(checks().length).toBe(0);
    await new Promise((r) => setTimeout(r, 5));
    ta.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    await flush();
    expect(checks().length).toBe(1);
  });
});

describe('hint ladder', () => {
  beforeEach(async () => {
    openPass('en_errors');
    await click('#dtr-go');
  });

  it('where, kind, clue replace each other in one slot and the button relabels', async () => {
    expect($('#dtr-hint').textContent).toBe('Need a hint?');
    await click('#dtr-hint');
    expect($('#dtr-slot').textContent).toContain('Hint 1 of 3');
    expect($('#dtr-slot').textContent).toContain('Look at the underlined part.');
    expect($('#dtr-mirror mark').textContent).toBe('sick');
    expect($('#dtr-hint').textContent).toBe('Another hint');
    await click('#dtr-hint');
    expect($('#dtr-slot').textContent).toContain('Register — how formal it sounds');
    expect($('#dtr-slot').textContent).not.toContain('underlined');
    await click('#dtr-hint');
    expect($('#dtr-slot').textContent).toContain('casual slang');
    expect($('#dtr-hint').textContent).toBe('Show answer');
    expect(document.querySelectorAll('#dtr-slot').length).toBe(1);
    const levels = mock.callsTo(/\/hint$/).map((c) => c.body.expected_level);
    expect(levels).toEqual([1, 2, 3]);
  });

  it('server hint text carries its own lang', async () => {
    await click('#dtr-hint');
    await click('#dtr-hint');
    expect($('#dtr-slot span[lang]').getAttribute('lang')).toBe('en');
  });

  it('Show answer asks for the reveal and shows both blocks', async () => {
    for (let i = 0; i < 3; i++) await click('#dtr-hint');
    await click('#dtr-hint');
    expect(view()).toBe('reveal');
    expect(mock.callsTo(/reveal/)[0].body.reason).toBe('asked');
  });

  it('hint failure keeps the button; the second failure makes it Show answer', async () => {
    mock.fail('hint', 'network', 'network');
    await click('#dtr-hint');
    expect($('#dtr-slot').textContent).toContain('Couldn’t load a hint');
    expect($('#dtr-hint').textContent).toBe('Need a hint?');
    await click('#dtr-hint');
    expect($('#dtr-hint').textContent).toBe('Show answer');
  });

  it('a short ladder goes straight from the where hint to Show answer', async () => {
    type("It's a great way to learn by doing.");
    await click('#dtr-check');
    await click('#dtr-next');
    await click('#dtr-hint');
    expect($('#dtr-hint').textContent).toBe('Show answer');
  });
});

describe('answer view', () => {
  it('after checks: your LAST try (struck), the same try corrected, then the model answer', async () => {
    openPass('en_errors');
    await click('#dtr-go');
    for (let i = 0; i < 4; i++) {
      type(`It's a sick way to learn by doing.${'y'.repeat(i + 1)}`);
      await click('#dtr-check');
    }
    expect(view()).toBe('reveal');
    const mine = $('#dtr-cmp-mine');
    const fixd = $('#dtr-cmp-fixd');
    const ans = $('#dtr-cmp-ans');
    expect(mine.compareDocumentPosition(fixd) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(fixd.compareDocumentPosition(ans) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(mine.querySelector('.dtr-tag').textContent).toBe('Your last try');
    expect(mine.querySelector('.dtr-sent').textContent).toBe(
      "It's a sick way to learn by doing.yyyy"
    );
    expect(mine.querySelector('del').textContent).toBe('sick');
    expect(fixd.querySelector('.dtr-tag').textContent).toBe('Corrected');
    expect(fixd.querySelector('.dtr-sent').textContent).toBe(
      "It's a great way to learn by doing.yyyy"
    );
    expect(fixd.querySelector('b').textContent).toBe('great');
    expect(ans.querySelector('.dtr-tag').textContent).toBe('Model answer');
    expect(ans.querySelector('b').textContent).toBe('great');
    expect(mine.querySelector('.dtr-sent').lang).toBe('en');
    expect($('.dtr-why').textContent).toContain('slang');
  });

  it('without a check: You wrote (the original, struck) above Answer', async () => {
    openPass('en_errors');
    await click('#dtr-go');
    await click('#dtr-hint');
    await click('#dtr-hint');
    await click('#dtr-hint');
    await click('#dtr-hint');
    expect(view()).toBe('reveal');
    expect($('#dtr-cmp-mine .dtr-tag').textContent).toBe('You wrote');
    expect($('#dtr-cmp-mine .dtr-sent').textContent).toBe("It's a sick way to learn by doing.");
    expect($('#dtr-cmp-fixd')).toBeNull();
    expect($('#dtr-cmp-ans .dtr-tag').textContent).toBe('Answer');
    expect($('#dtr-review')).toBeNull();
  });

  it('asks "did you know this word?" under a wrong-word answer and saves the reply', async () => {
    openPass('en_errors');
    await click('#dtr-go');
    for (let i = 0; i < 4; i++) {
      type(`It's a sick way to learn by doing.${'q'.repeat(i + 1)}`);
      await click('#dtr-check');
    }
    expect(view()).toBe('reveal');
    const ask = $('.dtr-askw[data-eid="101"]');
    expect(ask.querySelector('.dtr-ask-q').textContent).toBe('Did you know this word? great');
    expect(ask.querySelector('b').lang).toBe('en');
    await click('.dtr-ask-b[data-ans="mixed"]');
    const sent = mock.callsTo(/word-known/);
    expect(sent.length).toBe(1);
    expect(sent[0].body).toEqual({ error_ids: [101], answer: 'mixed' });
    expect($('.dtr-askw[data-eid="101"]').textContent).toContain('Noted: you mixed up two words');
    expect($('.dtr-ask-b')).toBeNull();
    // the reply stays after a trip to the attempts review
    await click('#dtr-review');
    await click('#dtr-back');
    expect($('.dtr-askw[data-eid="101"]').textContent).toContain('Noted');
    expect($('#dtr-next')).not.toBeNull();
  });

  it('"See your attempts" lists every try and goes back to the answer', async () => {
    openPass('en_errors');
    await click('#dtr-go');
    for (let i = 0; i < 4; i++) {
      type(`It's a sick way to learn by doing.${'z'.repeat(i + 1)}`);
      await click('#dtr-check');
    }
    await click('#dtr-review');
    expect(view()).toBe('review');
    expect($('#dtr-h').textContent).toBe('Your attempts');
    const rows = document.querySelectorAll('.dtr-att');
    expect(rows.length).toBe(5);
    expect(rows[0].querySelector('.dtr-tag').textContent).toContain('Original');
    expect(rows[4].querySelector('.dtr-tag').textContent).toContain('Try 4');
    expect(rows[4].querySelector('del').textContent).toBe('sick');
    expect($('.dtr-common').textContent).toContain('×5');
    await click('#dtr-back');
    expect(view()).toBe('reveal');
    expect($('#dtr-cmp-mine .dtr-tag').textContent).toBe('Your last try');
  });

  it('renders both sentences unmarked when the mark lists are empty', async () => {
    openPass('en_mixed');
    await click('#dtr-go');
    type("It's a great way to learn by doing.");
    await click('#dtr-check');
    await click('#dtr-next');
    expect(view()).toBe('reveal'); // the direct step: reveal{reason: direct} on display
    expect(mock.callsTo(/reveal/)[0].body.reason).toBe('direct');
  });

  it('a dispute shows "Noted. Compare:"', async () => {
    openPass('en_errors');
    await click('#dtr-go');
    await click('#dtr-fine');
    expect(view()).toBe('reveal');
    expect($('#dtr-h').textContent).toBe('Noted. Compare:');
  });

  it('a failed reveal shows retry and skip, never a blank sheet', async () => {
    openPass('en_errors');
    await click('#dtr-go');
    mock.fail('reveal', 'http500');
    for (let i = 0; i < 3; i++) await click('#dtr-hint');
    await click('#dtr-hint');
    expect(view()).toBe('answer_failed');
    expect($('#dtr-retry')).not.toBeNull();
    await click('#dtr-retry');
    expect(view()).toBe('reveal');
  });
});

describe('unsure steps', () => {
  it('"Mine is fine" keeps the sentence as written', async () => {
    openPass('en_unsure');
    await click('#dtr-go');
    expect($('#dtr-lab').textContent).toContain('This part may need another look');
    expect($('#dtr-mirror mark.dtr-maybe')).not.toBeNull();
    expect($('#dtr-hint')).toBeNull();
    await click('#dtr-fine');
    expect(view()).toBe('kept');
    expect($('#dtr-h').textContent).toBe('Kept as written');
  });

  it('Check turns into the filled primary button once the text changes', async () => {
    openPass('en_unsure');
    await click('#dtr-go');
    expect($('#dtr-check').classList.contains('dtr-plain')).toBe(true);
    type('Building a simple robot arm with Arduino is a fun DIY project.');
    expect($('#dtr-check').classList.contains('dtr-primary')).toBe(true);
  });
});

describe('finishing', () => {
  it('Finish -> summary from the finish response -> Done closes with the summary', async () => {
    openPass('en_errors');
    await click('#dtr-go');
    type("It's a great way to learn by doing.");
    await click('#dtr-check');
    await click('#dtr-next');
    type('You can make many things with it.');
    await click('#dtr-check');
    expect($('#dtr-next').textContent).toBe('Finish');
    await click('#dtr-next');
    expect(view()).toBe('summary');
    expect($('.dtr-tally').textContent).toContain('Fixed yourself');
    await click('#dtr-done');
    expect(onDone).toHaveBeenCalledWith(
      expect.objectContaining({
        closedEarly: false,
        summary: expect.objectContaining({ fixed_yourself: 2 }),
      })
    );
    expect(mock.callsTo(/finish/)[0].body.closed_early).toBe(false);
    expect($('#host') === document.activeElement).toBe(true);
  });

  it('summary falls back to client counts when finish fails; Done still works', async () => {
    openPass('en_errors');
    mock.fail('finish', 'network');
    await click('#dtr-go');
    type("It's a great way to learn by doing.");
    await click('#dtr-check');
    await click('#dtr-next');
    await click('#dtr-fine');
    await click('#dtr-next');
    expect(view()).toBe('summary');
    expect($('.dtr-tally li b').textContent).toBe('1');
    await click('#dtr-done');
    expect(onDone).toHaveBeenCalled();
  });

  it('close / Escape finishes early and hands control back', async () => {
    openPass('en_errors');
    await click('#dtr-go');
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await flush();
    expect(mock.callsTo(/finish/)[0].body.closed_early).toBe(true);
    expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ closedEarly: true }));
    expect($('#dtr-sheet')).toBeNull();
  });

  it('Escape closes a full-text overlay first', async () => {
    openPass('stress_ja');
    await click('#dtr-go');
    const full = document.createElement('button');
    full.className = 'dtr-full';
    $('#dtr-sheet').appendChild(full);
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await flush();
    expect($('.dtr-full')).toBeNull();
    expect($('#dtr-sheet')).not.toBeNull();
  });
});

describe('auto-advance and motion', () => {
  it('advances after auto_advance_ms; any interaction cancels it', async () => {
    vi.useFakeTimers();
    openPass('en_errors', { autoAdvance: true });
    $('#dtr-go').click();
    await vi.advanceTimersByTimeAsync(10);
    type("It's a great way to learn by doing.");
    $('#dtr-check').click();
    await vi.advanceTimersByTimeAsync(50);
    expect(view()).toBe('ok');
    await vi.advanceTimersByTimeAsync(1700);
    expect(view()).toBe('fix');
    expect($('#dtr-sheet').dataset.i).toBe('1');
    type('You can make many things with it.');
    $('#dtr-check').click();
    await vi.advanceTimersByTimeAsync(50);
    expect(view()).toBe('ok');
    $('#dtr-sheet').dispatchEvent(new Event('click', { bubbles: true }));
    await vi.advanceTimersByTimeAsync(2000);
    expect(view()).toBe('ok');
  });

  it('reduced motion: no auto-advance, Next only', async () => {
    vi.useFakeTimers();
    window.matchMedia = (q) => ({
      matches: /reduce/.test(q),
      addEventListener() {},
      removeEventListener() {},
    });
    openPass('en_errors', { autoAdvance: true });
    $('#dtr-go').click();
    await vi.advanceTimersByTimeAsync(10);
    type("It's a great way to learn by doing.");
    $('#dtr-check').click();
    await vi.advanceTimersByTimeAsync(50);
    await vi.advanceTimersByTimeAsync(3000);
    expect(view()).toBe('ok');
    delete window.matchMedia;
  });
});

describe('daily mode: re-translation (mistake, then the sentence and an empty box)', () => {
  const MISTAKE = 'You can learn on robotics and electronics.';

  it('opens on the mistake: the learner’s own sentence, the flagged part struck and why, no answer', async () => {
    openDaily('daily_en');
    expect(view()).toBe('mistake');
    await flush();
    expect(mock.callsTo(/\/open$/)[0].body.surface).toBe('daily_practice');
    expect($('.dtr-eyebrow').textContent).toMatch(/^From your translation on /);
    expect($('#dtr-h').textContent).toBe('Your mistake');
    expect($('#dtr-cmp-mine .dtr-tag').textContent).toBe('You wrote');
    expect($('#dtr-cmp-mine .dtr-sent').textContent).toBe(MISTAKE);
    expect($('#dtr-cmp-mine .dtr-sent').lang).toBe('en');
    expect($('#dtr-cmp-mine del').textContent).toBe('learn on');
    expect($('#dtr-translate').textContent).toBe('Next');
    expect($('#dtr-ta')).toBeNull();
    expect($('#dtr-prompt')).toBeNull();
    const text = $('#dtr-sheet').textContent;
    expect($('#dtr-sheet .dtr-reason strong').textContent).toBe('Preposition');
    expect($('#dtr-sheet .dtr-reason').lang).toBe('zh');
    expect(text).toContain('Which small word follows “learn”');
    for (const secret of ['learn about', 'about”']) expect(text).not.toContain(secret);
    expect(document.documentElement.outerHTML).not.toContain('learn about');
  });

  it('Next shows the sentence to translate and an EMPTY box: no underline, no "Mine is fine"', async () => {
    openDaily('daily_en');
    await flush();
    await click('#dtr-translate');
    expect(view()).toBe('fix');
    expect($('#dtr-prompt').textContent).toBe('你可以学到机器人和电子方面的知识。');
    expect($('#dtr-prompt').classList.contains('dtr-source')).toBe(true);
    expect($('#dtr-prompt').lang).toBe('zh');
    expect($('label[for="dtr-ta"]').textContent.trim()).toBe('Your translation');
    expect($('#dtr-ta').value).toBe('');
    expect($('#dtr-ta').placeholder).toBe('Type your translation');
    expect($('#dtr-field').lang).toBe('en');
    expect($('#dtr-mirror mark')).toBeNull();
    expect($('#dtr-fine')).toBeNull();
    expect($('.dtr-eyebrow')).toBeNull();
    expect($('#dtr-hint').textContent).toBe('Need a hint?');
    expect($('#dtr-check').textContent).toBe('Check');
    expect(checks().length).toBe(0);
  });

  it('Check grades what was typed: a good translation is fixed and the sitting walks to the summary', async () => {
    openDaily('daily_en');
    await flush();
    await click('#dtr-translate');
    type('You can learn about robotics and electronics.');
    await click('#dtr-check');
    expect(view()).toBe('ok');
    expect($('.dtr-moment p').textContent).toBe('Without any more help');
    expect(checks()[0].body.text).toBe('You can learn about robotics and electronics.');
    expect(checks()[0].body.client_event_id).toMatch(/^[0-9a-f-]{36}$/);
    await click('#dtr-next');
    expect(view()).toBe('mistake'); // the second item opens on its own mistake
    await click('#dtr-fine');
    await click('#dtr-next');
    expect($('#dtr-h').textContent).toBe('Practice done');
    expect($('.dtr-tally').textContent).toContain('Back in practice later');
    await click('#dtr-done');
    expect(onDone).toHaveBeenCalledWith({ completed: 2, closedEarly: false });
    expect(mock.callsTo(/finish/).length).toBe(0);
  });

  it('typing the mistake again is "what you wrote before": no request, a different message', async () => {
    openDaily('daily_en');
    await flush();
    await click('#dtr-translate');
    type(MISTAKE);
    await click('#dtr-check');
    expect($('#dtr-slot').textContent).toContain('what you wrote before');
    expect($('#dtr-slot').textContent).not.toContain('same sentence');
    expect(checks().length).toBe(0);
    type('You can learn on robotics.');
    expect($('#dtr-slot').textContent).toBe('');
  });

  it('a translation that still has the problem is "still not quite" and underlines it where it is in the new text', async () => {
    openDaily('daily_en');
    await flush();
    await click('#dtr-translate');
    type('Electronics: you can learn on that.');
    await click('#dtr-check');
    expect(view()).toBe('fix');
    expect($('#dtr-slot').textContent).toContain('Still not quite');
    expect($('#dtr-mirror mark').textContent).toBe('learn on');
  });

  it('hints start at "what kind" (the location was the mistake screen) and end in "Show answer"', async () => {
    openDaily('daily_en');
    await flush();
    await click('#dtr-translate');
    await click('#dtr-hint');
    expect($('#dtr-slot').textContent).toContain('Preposition');
    expect($('#dtr-mirror mark')).toBeNull(); // the where of the OLD sentence is not painted on an empty box
    await click('#dtr-hint');
    expect($('#dtr-slot').textContent).toContain('Which small word follows');
    expect($('#dtr-hint').textContent).toBe('Show answer');
    await click('#dtr-hint');
    expect(view()).toBe('reveal');
    // the answer screen calls the original sentence what it is
    expect($('#dtr-cmp-mine .dtr-tag').textContent).toBe('Your mistake');
    expect($('#dtr-cmp-mine del').textContent).toBe('learn on');
    expect($('#dtr-cmp-ans b').textContent).toBe('learn about');
  });

  it('a different good wording is "no issue found" and shows the learner’s own text next to the answer', async () => {
    openDaily('daily_en');
    await flush();
    await click('#dtr-translate');
    type('You can study robotics and electronics.');
    await click('#dtr-check');
    expect(view()).toBe('alt');
    expect($('#dtr-cmp-mine .dtr-tag').textContent).toBe('You wrote');
    expect($('#dtr-cmp-mine .dtr-sent').textContent).toBe(
      'You can study robotics and electronics.'
    );
    expect($('#dtr-cmp-mine del')).toBeNull();
  });

  it('"Mine is fine" on the mistake screen disputes the flag', async () => {
    openDaily('daily_en');
    await flush();
    await click('#dtr-fine');
    expect(mock.callsTo(/\/dispute$/).length).toBe(1);
    expect(view()).toBe('reveal');
    expect($('#dtr-h').textContent).toBe('Noted. Compare:');
  });

  it('a word left out is a caret at its place, announced to a screen reader', async () => {
    openDaily('daily_en');
    await flush();
    await click('#dtr-fine');
    await click('#dtr-next'); // the second item: "First, you need Arduino board."
    expect(view()).toBe('mistake');
    const gap = $('#dtr-cmp-mine .dtr-gap');
    expect(gap).not.toBeNull();
    expect(gap.getAttribute('aria-label')).toBe('Something is missing here');
    expect($('#dtr-cmp-mine .dtr-sent').textContent).toBe('First, you need Arduino board.');
    expect($('#dtr-cmp-mine del')).toBeNull();
  });

  it('a mistake with no location shows its reason and no mark', async () => {
    openDaily('daily_en', undefined, (items) => {
      items[0].learner_marks = [];
      items[0].reasons = [{ kind: 'Added <b>', text: 'Which words are extra?', lang: 'en' }];
    });
    await flush();
    expect($('#dtr-cmp-mine del')).toBeNull();
    expect($('.dtr-reason').textContent).toBe('Added <b> Which words are extra?');
  });

  it('overlapping or nested marks make one struck part, never a stray caret', async () => {
    openDaily('daily_en', undefined, (items) => {
      items[0].learner_marks = [
        [8, 16],
        [10, 12],
        [9, 9],
        [14, 20],
      ];
    });
    await flush();
    expect($('#dtr-cmp-mine .dtr-gap')).toBeNull();
    const struck = [...document.querySelectorAll('#dtr-cmp-mine del')].map((d) => d.textContent);
    expect(struck.join('|')).toBe('learn on| rob'); // [8,16], then the part of [14,20] not yet struck
    expect($('#dtr-cmp-mine .dtr-sent').textContent).toBe(
      'You can learn on robotics and electronics.'
    );
  });

  it('a sitting that already has a checked text resumes in the box with that text', async () => {
    openDaily('daily_en', undefined, (items) => {
      items[0].last_text = 'You can learn on robots.';
    });
    await flush();
    expect(view()).toBe('fix');
    expect($('#dtr-ta').value).toBe('You can learn on robots.');
  });

  it('a "direct" step is practised like the others instead of being shown as an answer', async () => {
    openDaily('daily_en', undefined, (items) => {
      items[0].step_kind = 'direct';
      items[0].hint_rungs = [];
    });
    await flush();
    expect(view()).toBe('mistake');
    expect(mock.callsTo(/\/reveal$/).length).toBe(0);
    await click('#dtr-translate');
    expect($('#dtr-hint').textContent).toBe('Show answer');
  });

  it('closing on the mistake screen is not a skip: it posts closed_early', async () => {
    openDaily('daily_zh');
    await flush();
    expect(view()).toBe('mistake');
    await click('#dtr-close');
    expect(mock.callsTo(/\/skip$/).length).toBe(1);
    expect(mock.callsTo(/\/skip$/)[0].body.closed_early).toBe(true);
    expect(onDone).toHaveBeenCalledWith({ completed: 0, closedEarly: true });
  });
});

describe('daily mode: the pre-filled "fix your sentence" box', () => {
  it('is used when the server sends flow "edit" (an item with no sentence of its own to translate from)', async () => {
    openDaily('daily_en', { flow: 'edit' });
    expect(view()).toBe('fix');
    expect($('.dtr-eyebrow').textContent).toMatch(/^From your translation on /);
    expect($('#dtr-field').lang).toBe('en');
    await flush();
    expect(mock.callsTo(/\/open$/)[0].body.surface).toBe('daily_practice');
    expect($('#dtr-ta').value).toBe('You can learn on robotics and electronics.');
    expect($('#dtr-mirror mark')).not.toBeNull(); // the span is underlined from the start
    expect($('#dtr-fine')).not.toBeNull();
    type('You can learn about robotics and electronics.');
    await click('#dtr-check');
    expect($('.dtr-moment p').textContent).toBe('Without any more help');
  });

  it('is used by a server that sends no flow field at all', async () => {
    openDaily('daily_en', undefined, (items) =>
      items.forEach((it) => {
        delete it.flow;
        delete it.learner_marks;
      })
    );
    expect(view()).toBe('fix');
    expect($('#dtr-ta').value).toBe('You can learn on robotics and electronics.');
  });

  it('closing mid-item skips it, flagged as the sheet being closed (not a chosen skip)', async () => {
    openDaily('daily_zh', { flow: 'edit' });
    await flush();
    await click('#dtr-close');
    expect(mock.callsTo(/\/skip$/).length).toBe(1);
    expect(mock.callsTo(/\/skip$/)[0].body.closed_early).toBe(true);
    expect(onDone).toHaveBeenCalledWith({ completed: 0, closedEarly: true });
  });
});

describe('fixtures (§4.12) drive the same code', () => {
  it('the submit_open fixture session renders as a result view with two steps', () => {
    const fx = fixture('submit_open');
    handle = DTRepairSheet.open({
      mode: 'pass',
      session: fx.repair,
      fetch: async () => ({ ok: true, status: 200, json: async () => fixture('finish') }),
      onDone: vi.fn(),
      animate: false,
    });
    expect($('.dtr-big').textContent).toBe('2');
    expect(fx.redacted).toBe(true);
  });

  it('hint and check fixtures have the shapes the sheet reads', () => {
    expect(fixture('hint_where').where).toEqual({ start: 7, end: 11, text: 'sick', point: false });
    expect(fixture('check_fixed').outcome).toBe('self_repaired');
    expect(fixture('check_alt').answer.heading).toBe('no_issue');
    expect(fixture('check_auto_reveal').auto_reveal).toBe(true);
    expect(fixture('reveal').answer.learner_marks).toEqual([[25, 35]]);
  });

  it('a stubbed API serving the fixtures reaches the fixed view', async () => {
    const fx = fixture('submit_open');
    const fetch = vi.fn(async (url) => {
      const body = /\/check$/.test(url)
        ? fixture('check_fixed')
        : /\/open$/.test(url)
          ? { status: 'success', step: fx.repair.steps[0] }
          : fixture('finish');
      return { ok: true, status: 200, json: async () => body };
    });
    handle = DTRepairSheet.open({
      mode: 'pass',
      session: fx.repair,
      fetch,
      onDone: vi.fn(),
      animate: false,
      autoAdvance: false,
    });
    await click('#dtr-go');
    type("It's a great way to learn by doing.");
    await click('#dtr-check');
    expect(view()).toBe('ok');
    expect($('.dtr-moment p').textContent).toBe('With 1 hint');
  });
});

describe('helpers', () => {
  it('norm matches the server normalisation', () => {
    expect(DTRepairSheet.norm('  a\tb \n c  ')).toBe('a b c');
  });
});

// ------------------------------------------------------------------------------------------
// The lock-in drill after "Show answer" (tech §18, TASK-1321..1323). The API is the stand-in's
// §18.1 `drill` object and the two drill endpoints (§18.4, §18.5).
// ------------------------------------------------------------------------------------------
const REF = "It's a great way to learn by doing.";
const dBox = () => $('#dtr-dbox');
const gin = (j) => $(`#dtr-g${j}`);
const put = (el, text, init = {}) => {
  el.value = text;
  el.dispatchEvent(new InputEvent('input', { bubbles: true, ...init }));
};
const pressEnter = (el, init = {}) => {
  const e = new KeyboardEvent('keydown', {
    key: 'Enter',
    bubbles: true,
    cancelable: true,
    ...init,
  });
  el.dispatchEvent(e);
  return e;
};
const drillCalls = (what) => mock.callsTo(new RegExp(`/drill/${what}$`));
const gapOf = (d, span) => Array.from(d.copy_text).slice(span[0], span[1]).join('');
const gapsOf = (r, retry = false) => {
  const rd = mock.lastDrill.rounds[r];
  return (retry ? rd.retry_gaps : rd.gaps).map((sp) => gapOf(mock.lastDrill, sp));
};

function openPassWith(name, mockOptions, sheetOpts = {}) {
  mock = DTRepairMock.create(name, mockOptions);
  onDone = vi.fn();
  handle = DTRepairSheet.open({
    mode: 'pass',
    session: mock.session,
    fetch: mock.fetch,
    returnFocus,
    onDone,
    animate: false,
    autoAdvance: false,
    ...sheetOpts,
  });
  return mock;
}

// open a pass and take hints until the answer is shown
async function toAnswer(mockOptions = { drill: true }, name = 'en_errors', sheetOpts = {}) {
  openPassWith(name, mockOptions, sheetOpts);
  await click('#dtr-go');
  for (let k = 0; k < 5 && view() !== 'reveal'; k++) await click('#dtr-hint');
  expect(view()).toBe('reveal');
}

async function toCopy(mockOptions, name, sheetOpts) {
  await toAnswer(mockOptions, name, sheetOpts);
  await click('#dtr-drill');
  expect(view()).toBe('drill_copy');
}

async function copiesDone(n = 5) {
  for (let k = 0; k < n; k++) put(dBox(), mock.lastDrill.copy_text);
  await flush();
}

// every gap of the current round typed correctly
async function cleanRound(retry = false, r = null) {
  const idx = r != null ? r : Number($('#dtr-h').textContent.match(/round (\d+)/)[1]) - 1;
  gapsOf(idx, retry).forEach((t, j) => put(gin(j), t));
  await flush();
}

describe('drill: the answer view button', () => {
  it('reads "Practise it" when the answer response carries a drill', async () => {
    await toAnswer();
    expect($('#dtr-drill').textContent).toBe('Practise it');
    expect($('#dtr-next')).toBeNull();
    expect(mock.callsTo(/drill/).length).toBe(0); // opening it asks the server for nothing
  });

  it("is today's Next when the response has no drill, null or the field absent (both surfaces)", async () => {
    await toAnswer(false);
    expect($('#dtr-next').textContent).toBe('Next');
    expect($('#dtr-drill')).toBeNull();
    handle.dispose();
    // an explicit "drill": null
    mock = DTRepairMock.create('en_errors', { drill: true });
    const wrapped = async (url, o) => {
      const r = await mock.fetch(url, o);
      const body = await r.json();
      if (body.answer) body.drill = null;
      return { ok: r.ok, status: r.status, json: async () => body };
    };
    handle = DTRepairSheet.open({
      mode: 'pass',
      session: mock.session,
      fetch: wrapped,
      onDone: vi.fn(),
      animate: false,
      autoAdvance: false,
    });
    await click('#dtr-go');
    for (let k = 0; k < 5 && view() !== 'reveal'; k++) await click('#dtr-hint');
    expect($('#dtr-next').textContent).toBe('Next');
    handle.dispose();
    // daily
    openDaily('daily_en');
    await flush();
    await click('#dtr-translate');
    for (let k = 0; k < 4 && view() !== 'reveal'; k++) await click('#dtr-hint');
    expect(view()).toBe('reveal');
    expect($('#dtr-next')).not.toBeNull();
    expect($('#dtr-drill')).toBeNull();
  });

  it('a payload the sheet cannot use is no drill (never a dead end)', async () => {
    mock = DTRepairMock.create('en_errors', { drill: true });
    const broken = async (url, o) => {
      const r = await mock.fetch(url, o);
      const body = await r.json();
      if (body.drill) body.drill = { trigger: 'asked', copy_text: '   ', rounds: 'x' };
      return { ok: r.ok, status: r.status, json: async () => body };
    };
    handle = DTRepairSheet.open({
      mode: 'pass',
      session: mock.session,
      fetch: broken,
      onDone: vi.fn(),
      animate: false,
      autoAdvance: false,
    });
    await click('#dtr-go');
    for (let k = 0; k < 5 && view() !== 'reveal'; k++) await click('#dtr-hint');
    expect($('#dtr-next')).not.toBeNull();
  });

  it('shows up on the check that closes with an automatic reveal, and on a direct step', async () => {
    openPassWith('en_errors', { drill: true, checkCap: 2 });
    await click('#dtr-go');
    type("It's a sick way to learn by doing!");
    await click('#dtr-check');
    type("It's a sick way to study by doing!");
    await click('#dtr-check');
    expect(view()).toBe('reveal');
    expect($('#dtr-drill')).not.toBeNull();
    handle.dispose();
    openPassWith('en_mixed', { drill: true });
    await click('#dtr-go');
    type("It's a great way to learn by doing.");
    await click('#dtr-check'); // fixed
    await click('#dtr-next'); // step 2 is a direct step: revealed on display
    expect(view()).toBe('reveal');
    expect(mock.callsTo(/reveal/)[0].body.reason).toBe('direct');
    expect($('#dtr-drill').textContent).toBe('Practise it');
  });

  it('is not offered after a repair, a dispute or an accepted other wording', async () => {
    openPassWith('en_errors', { drill: true });
    await click('#dtr-go');
    type("It's a great way to learn by doing.");
    await click('#dtr-check');
    expect(view()).toBe('ok');
    await click('#dtr-next');
    await click('#dtr-fine'); // "Mine is fine"
    expect(view()).toBe('reveal');
    expect($('#dtr-next')).not.toBeNull();
    expect($('#dtr-drill')).toBeNull();
  });
});

describe('drill: copy it five times', () => {
  it('opens drill_copy: the answer with the changed phrase bold and underlined, a counter, five dots, an empty box', async () => {
    await toCopy();
    expect($('#dtr-h').textContent).toBe('Write it out');
    expect($('#dtr-dcount').textContent).toBe('Copy 1 of 5');
    expect($('#dtr-dsent .dtr-sent').textContent).toBe(REF);
    expect($('#dtr-dsent b').textContent).toBe('great');
    expect(document.querySelectorAll('#dtr-pips i').length).toBe(5);
    expect(dBox().value).toBe('');
    expect(document.activeElement).toBe(dBox());
    expect($('#dtr-dsent .dtr-sent').lang).toBe('en');
    expect(mock.callsTo(/drill/).length).toBe(0); // phase 1 asks the server for nothing
  });

  it('a typographic apostrophe, quote, dash or ellipsis matches its plain form, so a sentence that has one can be copied', async () => {
    await toCopy();
    put(dBox(), REF.replace("'", '\u2019')); // a keyboard types ' where the reference may hold U+2019
    expect($('#dtr-dcount').textContent).toBe('Copy 2 of 5');
    put(dBox(), REF.replace('.', '\u2026')); // but a different punctuation mark is still a miss
    expect($('#dtr-dcount').textContent).toBe('Copy 2 of 5');
  });

  it('the box stops a phone keyboard and a spell checker from touching the copy', async () => {
    await toCopy();
    const b = dBox();
    expect(b.getAttribute('autocomplete')).toBe('off');
    expect(b.getAttribute('autocorrect')).toBe('off');
    expect(b.getAttribute('autocapitalize')).toBe('off');
    expect(b.getAttribute('spellcheck')).toBe('false');
    expect(b.getAttribute('aria-labelledby')).toBe('dtr-dcount');
  });

  it('an exact copy counts by itself: the box clears and the counter moves on, no Enter', async () => {
    await toCopy();
    put(dBox(), REF);
    expect(dBox().value).toBe('');
    expect($('#dtr-dcount').textContent).toBe('Copy 2 of 5');
    expect(document.querySelectorAll('#dtr-pips i.dtr-done').length).toBe(1);
    expect(document.querySelectorAll('#dtr-pips i.dtr-cur').length).toBe(1);
    put(dBox(), `  ${REF}  `); // spaces around it are not a difference
    expect($('#dtr-dcount').textContent).toBe('Copy 3 of 5');
    expect(document.activeElement).toBe(dBox());
  });

  it('a copy that is not exact does not count, whatever is typed (case and punctuation are real)', async () => {
    await toCopy();
    put(dBox(), "it's a great way to learn by doing.");
    put(dBox(), "It's a great way to learn by doing");
    put(dBox(), "It's a grate way to learn by doing.");
    expect($('#dtr-dcount').textContent).toBe('Copy 1 of 5');
    expect(dBox().value).toBe("It's a grate way to learn by doing.");
  });

  it("full-width forms match their half-width twins (the server's NFKC), nothing more", async () => {
    await toCopy();
    put(dBox(), "It's a great way to learn by doing．".replace('.', '．'));
    expect($('#dtr-dcount').textContent).toBe('Copy 2 of 5');
  });

  it('Enter on a wrong copy marks the first differing character, keeps the text, and does not count', async () => {
    await toCopy();
    put(dBox(), "It's a grate way to learn by doing.");
    const e = pressEnter(dBox());
    expect(e.defaultPrevented).toBe(true);
    const mark = $('#dtr-dmirror .dtr-miss');
    expect(mark.textContent).toBe('a'); // "grate": the first wrong character is the "a"
    expect(dBox().value).toBe("It's a grate way to learn by doing.");
    expect($('#dtr-dcount').textContent).toBe('Copy 1 of 5');
    expect($('#dtr-dslot .dtr-sr').textContent).toBe('Check the marked character');
    expect($('#dtr-live').textContent.trim()).toBe('Check the marked character');
    // typing again clears the mark
    put(dBox(), "It's a great way to learn by doing");
    expect($('#dtr-dmirror .dtr-miss')).toBeNull();
    expect($('#dtr-dslot').textContent).toBe('');
  });

  it('marks where a too-short copy stops, and a stray extra character', async () => {
    await toCopy();
    put(dBox(), "It's a great way");
    pressEnter(dBox());
    expect($('#dtr-dmirror .dtr-miss-end')).not.toBeNull();
    put(dBox(), "It's a great way to learn by doing.!");
    pressEnter(dBox());
    expect($('#dtr-dmirror .dtr-miss').textContent).toBe('!');
    put(dBox(), "  It's  a great way to learn by doin");
    pressEnter(dBox()); // extra spaces are not a difference: the miss is at the end
    expect($('#dtr-dmirror .dtr-miss-end')).not.toBeNull();
  });

  it('Enter on an empty box does nothing; a miss shakes once (unless reduced motion)', async () => {
    await toCopy({ drill: true }, 'en_errors', { animate: true });
    pressEnter(dBox());
    expect($('#dtr-dmirror .dtr-miss')).toBeNull();
    put(dBox(), 'wrong');
    pressEnter(dBox());
    expect($('#dtr-dfield').classList.contains('dtr-shake')).toBe(true);
    handle.dispose();
    document.querySelectorAll('.dtr-scrim').forEach((e) => e.remove()); // the animated one lingers
    window.matchMedia = (q) => ({
      matches: /reduce/.test(q),
      addEventListener() {},
      removeEventListener() {},
    });
    await toCopy({ drill: true });
    put(dBox(), 'wrong');
    pressEnter(dBox());
    expect($('#dtr-dfield').classList.contains('dtr-shake')).toBe(false);
    expect($('#dtr-dmirror .dtr-miss')).not.toBeNull(); // the mark never depends on motion
    delete window.matchMedia;
  });

  it('paste, drop and the three insertFrom* input types do nothing', async () => {
    await toCopy();
    const b = dBox();
    const paste = new Event('paste', { bubbles: true, cancelable: true });
    b.dispatchEvent(paste);
    expect(paste.defaultPrevented).toBe(true);
    const drop = new Event('drop', { bubbles: true, cancelable: true });
    b.dispatchEvent(drop);
    expect(drop.defaultPrevented).toBe(true);
    for (const inputType of ['insertFromPaste', 'insertFromDrop', 'insertFromYank']) {
      const ev = new InputEvent('beforeinput', { bubbles: true, cancelable: true, inputType });
      b.dispatchEvent(ev);
      expect(ev.defaultPrevented).toBe(true);
    }
    const typed = new InputEvent('beforeinput', {
      bubbles: true,
      cancelable: true,
      inputType: 'insertText',
      data: 'a',
    });
    b.dispatchEvent(typed);
    expect(typed.defaultPrevented).toBe(false); // typing is untouched
  });

  it('an IME composition never counts a copy early; it counts when the composition ends', async () => {
    await toCopy();
    const b = dBox();
    b.dispatchEvent(new Event('compositionstart', { bubbles: true }));
    // the full, correct text is in the box while the IME is still composing: not counted
    put(b, REF, { isComposing: true, inputType: 'insertCompositionText' });
    expect($('#dtr-dcount').textContent).toBe('Copy 1 of 5');
    expect(b.value).toBe(REF);
    // Enter while composing neither counts nor marks
    pressEnter(b, { isComposing: true });
    pressEnter(b, { keyCode: 229 });
    expect($('#dtr-dmirror .dtr-miss')).toBeNull();
    expect($('#dtr-dcount').textContent).toBe('Copy 1 of 5');
    b.dispatchEvent(new Event('compositionend', { bubbles: true }));
    expect($('#dtr-dcount').textContent).toBe('Copy 2 of 5');
    expect(b.value).toBe('');
  });

  it('a composition that ends on a wrong text does not count', async () => {
    await toCopy();
    const b = dBox();
    b.dispatchEvent(new Event('compositionstart', { bubbles: true }));
    put(b, "It's a grate", { isComposing: true });
    b.dispatchEvent(new Event('compositionend', { bubbles: true }));
    expect($('#dtr-dcount').textContent).toBe('Copy 1 of 5');
  });

  it('after the last copy the sheet moves to the gaps; the miss count is kept for the log', async () => {
    await toCopy();
    put(dBox(), 'oops');
    pressEnter(dBox());
    await copiesDone(5);
    expect(view()).toBe('drill_gaps');
    expect($('#dtr-sheet').dataset.drill).toBe('gaps');
  });

  it('a payload with another number of copies is followed', async () => {
    await toCopy({ drill: { copies: 2 } });
    expect($('#dtr-dcount').textContent).toBe('Copy 1 of 2');
    expect(document.querySelectorAll('#dtr-pips i').length).toBe(2);
    await copiesDone(2);
    expect(view()).toBe('drill_gaps');
  });

  it('makes no change to the item: the outcome stays answer_shown and nothing is posted', async () => {
    await toCopy();
    await copiesDone(5);
    expect(mock.callsTo(/drill/).length).toBe(0);
    expect(mock.state[7001].outcome).toBe('answer_shown');
  });
});

describe('drill: fill the gaps', () => {
  beforeEach(async () => {
    await toCopy();
    await copiesDone(5);
  });

  it("shows the learner's language on top and the answer with each gap as a sized input", () => {
    expect($('#dtr-h').textContent).toBe('Fill the gaps · round 1 of 3');
    expect($('#dtr-gsrc').textContent).toBe('这是一个在实践中学习的好方法。');
    expect($('#dtr-gsrc').lang).toBe('zh');
    const n = mock.lastDrill.rounds[0].gaps.length;
    const inputs = document.querySelectorAll('.dtr-gin');
    expect(inputs.length).toBe(n);
    inputs.forEach((inp, j) => {
      expect(inp.getAttribute('aria-label')).toBe(`Gap ${j + 1} of ${n}`);
      expect(inp.getAttribute('autocomplete')).toBe('off');
      expect(inp.getAttribute('spellcheck')).toBe('false');
      expect(inp.style.width).toMatch(/em$/);
      expect(inp.value).toBe('');
    });
    expect(document.activeElement).toBe(gin(0));
  });

  it('the answer is not visible as a whole: only the words outside the gaps', () => {
    const text = $('#dtr-dsent').textContent;
    expect(text).not.toBe(REF);
    gapsOf(0).forEach((g) => {
      // the gap's own words are not in the sentence text (they would be in the inputs' values)
      const outside = Array.from(mock.lastDrill.copy_text);
      mock.lastDrill.rounds[0].gaps
        .slice()
        .reverse()
        .forEach((sp) => outside.splice(sp[0], sp[1] - sp[0]));
      expect(text.replace(/shown/g, '')).toBe(outside.join(''));
      expect(g.length).toBeGreaterThan(0);
    });
    expect($('#dtr-stage').querySelector('textarea')).toBeNull();
    expect(REF).not.toBe(text);
  });

  it('an exact match locks the gap as typed and moves focus to the next gap', () => {
    const g = gapsOf(0);
    expect(g.length).toBeGreaterThan(1);
    put(gin(0), g[0]);
    expect(gin(0).readOnly).toBe(true);
    expect(gin(0).classList.contains('dtr-ok')).toBe(true);
    expect(document.activeElement).toBe(gin(1));
  });

  it('a partly typed gap is judged on blur, not while typing', () => {
    const g = gapsOf(0);
    put(gin(0), g[0].slice(0, 1) + 'x');
    expect(gin(0).classList.contains('dtr-miss')).toBe(false);
    gin(0).blur();
    expect(gin(0).classList.contains('dtr-miss')).toBe(true);
    expect(gin(0).getAttribute('aria-invalid')).toBe('true');
    expect($('#dtr-g0e').textContent).toBe('Still not quite. Try again.');
    expect(gin(0).readOnly).toBe(false);
  });

  it('an empty gap left on blur is not a miss', () => {
    gin(0).focus();
    gin(0).blur();
    expect(gin(0).classList.contains('dtr-miss')).toBe(false);
  });

  it('the same wrong text twice is one miss; a second different miss fills the gap in, marked "shown"', () => {
    put(gin(0), 'zzz');
    pressEnter(gin(0));
    pressEnter(gin(0));
    gin(0).blur();
    expect(gin(0).classList.contains('dtr-miss')).toBe(true);
    expect(gin(0).readOnly).toBe(false);
    put(gin(0), 'yyy');
    pressEnter(gin(0));
    const g = gapsOf(0);
    expect(gin(0).value).toBe(g[0]);
    expect(gin(0).readOnly).toBe(true);
    expect(gin(0).classList.contains('dtr-shown')).toBe(true);
    expect($('#dtr-g0m').hidden).toBe(false);
    expect($('#dtr-g0m').textContent).toBe('shown');
    expect(document.activeElement).toBe(gin(1));
  });

  it('a gap typed right after one miss still counts as typed correctly', async () => {
    const g = gapsOf(0);
    put(gin(0), 'zzz');
    pressEnter(gin(0));
    put(gin(0), g[0]);
    expect(gin(0).classList.contains('dtr-ok')).toBe(true);
    g.slice(1).forEach((t, j) => put(gin(j + 1), t));
    await flush();
    expect($('#dtr-dnext')).not.toBeNull();
    expect($('#dtr-dslot').textContent).toBe(''); // clean: no "once more"
  });

  it('a clean round: Next appears and goes to round 2', async () => {
    expect($('#dtr-dnext')).toBeNull();
    await cleanRound();
    expect($('#dtr-dnext').textContent).toBe('Next');
    expect(document.activeElement).toBe($('#dtr-dnext'));
    await click('#dtr-dnext');
    expect($('#dtr-h').textContent).toBe('Fill the gaps · round 2 of 3');
    expect(view()).toBe('drill_gaps');
  });

  it('a clean round auto-advances when the sheet auto-advances, and waits for Next otherwise', async () => {
    handle.dispose();
    await toCopy({ drill: true }, 'en_errors', { autoAdvance: true });
    vi.useFakeTimers();
    for (let k = 0; k < 5; k++) put(dBox(), REF);
    await vi.advanceTimersByTimeAsync(10);
    gapsOf(0).forEach((t, j) => put(gin(j), t));
    await vi.advanceTimersByTimeAsync(10);
    expect($('#dtr-h').textContent).toContain('round 1 of 3');
    await vi.advanceTimersByTimeAsync(900);
    expect($('#dtr-h').textContent).toContain('round 2 of 3');
  });

  it('a round with a gap shown repeats ONCE with retry_gaps, then moves on whatever the result', async () => {
    // round 1, first pass: every gap missed twice -> shown
    for (let j = 0; j < gapsOf(0).length; j++) {
      put(gin(j), 'zz');
      pressEnter(gin(j));
      put(gin(j), 'yy');
      pressEnter(gin(j));
    }
    expect($('#dtr-dslot').textContent).toBe('We’ll go through this round once more.');
    expect($('#dtr-live').textContent.trim()).toBe('We’ll go through this round once more.');
    await click('#dtr-dnext');
    expect($('#dtr-h').textContent).toBe('Fill the gaps · round 1 of 3'); // the same round again
    const retry = mock.lastDrill.rounds[0].retry_gaps;
    expect(document.querySelectorAll('.dtr-gin').length).toBe(retry.length);
    expect(retry).not.toEqual(mock.lastDrill.rounds[0].gaps);
    // second pass: shown again -> no third pass
    for (let j = 0; j < retry.length; j++) {
      put(gin(j), 'zz');
      pressEnter(gin(j));
      put(gin(j), 'yy');
      pressEnter(gin(j));
    }
    expect($('#dtr-dslot').textContent).toBe('');
    await click('#dtr-dnext');
    expect($('#dtr-h').textContent).toBe('Fill the gaps · round 2 of 3');
  });

  it('after the last round the sheet goes to the full phase', async () => {
    for (let r = 0; r < 3; r++) {
      await cleanRound();
      await click('#dtr-dnext');
    }
    expect(view()).toBe('drill_full');
  });

  it('paste, drop and yank into a gap do nothing', () => {
    const paste = new Event('paste', { bubbles: true, cancelable: true });
    gin(0).dispatchEvent(paste);
    expect(paste.defaultPrevented).toBe(true);
    const ev = new InputEvent('beforeinput', {
      bubbles: true,
      cancelable: true,
      inputType: 'insertFromYank',
    });
    gin(0).dispatchEvent(ev);
    expect(ev.defaultPrevented).toBe(true);
  });

  it('a gap is not judged mid-composition, and Enter while composing does nothing', () => {
    const g = gapsOf(0);
    gin(0).dispatchEvent(new Event('compositionstart', { bubbles: true }));
    put(gin(0), g[0], { isComposing: true });
    expect(gin(0).readOnly).toBe(false);
    pressEnter(gin(0), { isComposing: true });
    expect(gin(0).classList.contains('dtr-miss')).toBe(false);
    gin(0).dispatchEvent(new Event('compositionend', { bubbles: true }));
    expect(gin(0).readOnly).toBe(true);
  });

  it('the same drill payload always draws the same gaps, with no random choice on the client', async () => {
    const draw = () =>
      Array.from(document.querySelectorAll('#dtr-dsent .dtr-sent')).map((e) => e.textContent) +
      '|' +
      Array.from(document.querySelectorAll('.dtr-gin')).map((i) => i.style.width + i.id);
    const first = draw();
    handle.dispose();
    const rnd = vi.spyOn(Math, 'random');
    const cryptoRnd = vi.spyOn(globalThis.crypto, 'getRandomValues');
    await toCopy();
    await copiesDone(5);
    expect(draw()).toBe(first);
    // a reload mid-drill starts again from copy 1 with the very same gaps
    handle.dispose();
    await toCopy();
    expect($('#dtr-dcount').textContent).toBe('Copy 1 of 5');
    await copiesDone(5);
    expect(draw()).toBe(first);
    expect(rnd).not.toHaveBeenCalled();
    expect(cryptoRnd).not.toHaveBeenCalled();
    rnd.mockRestore();
    cryptoRnd.mockRestore();
  });
});

describe('drill: in full', () => {
  async function toFull(mockOptions = { drill: true }, name = 'en_errors', sheetOpts = {}) {
    await toCopy(mockOptions, name, sheetOpts);
    await copiesDone(mock.lastDrill.copies);
    for (let r = 0; r < mock.lastDrill.rounds.length; r++) {
      await cleanRound(false, r);
      await click('#dtr-dnext');
    }
    expect(view()).toBe('drill_full');
  }

  it('paste into the re-translation box does nothing: the answer cannot be pasted back in', async () => {
    await toFull();
    const paste = new Event('paste', { bubbles: true, cancelable: true });
    $('#dtr-dfull').dispatchEvent(paste);
    expect(paste.defaultPrevented).toBe(true);
  });
  const fullBox = () => $('#dtr-dfull');
  const FIXED = "It's a great way to learn by doing.";

  it('re-translation: the own-language sentence, an empty box, the answer off screen', async () => {
    await toFull();
    expect($('#dtr-deye').textContent).toBe('Now in full');
    expect($('#dtr-dprompt').textContent).toBe('这是一个在实践中学习的好方法。');
    expect($('#dtr-lab').textContent).toBe('Your translation');
    expect(fullBox().value).toBe('');
    expect(fullBox().getAttribute('placeholder')).toBe('Type your translation');
    expect($('#dtr-stage').textContent).not.toContain('great way');
    expect($('#dtr-sheet').getAttribute('aria-labelledby')).toBe('dtr-lab');
    expect(drillCalls('check').length).toBe(0);
  });

  it('Check posts {surface, text, since_prev_ms, active_ms} to drill/check; a fix ends the drill and Next goes on', async () => {
    await toFull();
    put(fullBox(), `${FIXED}  `);
    await click('#dtr-dcheck');
    const c = drillCalls('check');
    expect(c.length).toBe(1);
    expect(c[0].url).toMatch(/\/items\/7001\/drill\/check$/);
    expect(Object.keys(c[0].body).sort()).toEqual([
      'active_ms',
      'since_prev_ms',
      'surface',
      'text',
    ]);
    expect(c[0].body.surface).toBe('repair_pass');
    expect(c[0].body.text).toBe(FIXED);
    expect($('#dtr-sheet').dataset.view).toBe('drill_full');
    expect($('#dtr-sheet').dataset.drill).toBe('end');
    expect($('#dtr-h').textContent).toBe('Well practised');
    expect($('#dtr-cmp-ans')).toBeNull(); // nothing more to show
    await click('#dtr-next');
    expect(view()).toBe('fix'); // the next sentence, as Next would have gone
    expect($('#dtr-sheet').dataset.i).toBe('1');
  });

  it('a result that still has the problem: "Try again" with the box kept; the second one shows the answer once more', async () => {
    await toFull();
    put(fullBox(), 'A sick way to learn by doing.');
    await click('#dtr-dcheck');
    expect($('#dtr-dslot').textContent).toBe('Still not quite. Try again.');
    expect(fullBox().value).toBe('A sick way to learn by doing.');
    expect(drillFinishCount()).toBe(0);
    expect($('#dtr-dmirror mark').textContent).toBe('sick');
    put(fullBox(), 'A sick way to study by doing.');
    await click('#dtr-dcheck');
    expect($('#dtr-sheet').dataset.drill).toBe('end');
    expect($('#dtr-cmp-ans .dtr-sent').textContent).toBe(REF);
    expect($('#dtr-cmp-ans b').textContent).toBe('great');
    expect(drillFinishCount()).toBe(1);
    expect(drillCalls('finish')[0].body.ended).toBe('full_failed');
    expect(drillCalls('finish')[0].body.full).toEqual(
      expect.objectContaining({ mode: 'retranslate', checks: 2, result: 'still_flagged' })
    );
  });

  it('typing the old sentence, or the one just checked, is "the same" with no request', async () => {
    await toFull();
    // the learner's own first sentence is caught on the client, as in a re-translation
    put(fullBox(), "It's a sick way to learn by doing.");
    await click('#dtr-dcheck');
    expect(drillCalls('check').length).toBe(0);
    expect($('#dtr-dslot').textContent).toBe(
      'That’s what you wrote before. Try a different translation.'
    );
    put(fullBox(), 'A sick way to learn by doing.');
    await click('#dtr-dcheck');
    expect(drillCalls('check').length).toBe(1);
    await click('#dtr-dcheck'); // the same text again: no second request, no second try
    expect(drillCalls('check').length).toBe(1);
    expect($('#dtr-dslot').textContent).toContain('That’s the same sentence');
  });

  it('a server "unchanged" says it is the same and uses no try', async () => {
    mock = DTRepairMock.create('en_errors', { drill: true });
    const wrapped = async (url, o) => {
      const r = await mock.fetch(url, o);
      if (!/drill\/check/.test(url)) return r;
      const body = await r.json();
      return {
        ok: true,
        status: 200,
        json: async () => ({ ...body, result: 'unchanged', drill_over: false }),
      };
    };
    onDone = vi.fn();
    handle = DTRepairSheet.open({
      mode: 'pass',
      session: mock.session,
      fetch: wrapped,
      onDone,
      animate: false,
      autoAdvance: false,
    });
    await click('#dtr-go');
    for (let k = 0; k < 5 && view() !== 'reveal'; k++) await click('#dtr-hint');
    await click('#dtr-drill');
    await copiesDone(5);
    for (let r = 0; r < mock.lastDrill.rounds.length; r++) {
      await cleanRound(false, r);
      await click('#dtr-dnext');
    }
    put(fullBox(), 'A translation the server calls unchanged.');
    await click('#dtr-dcheck');
    expect($('#dtr-dslot').textContent).toContain('same');
    expect($('#dtr-sheet').dataset.drill).toBe('full');
  });

  it('another good wording ends the drill and shows it beside the answer', async () => {
    await toFull();
    put(fullBox(), 'This is a great method of learning.');
    await click('#dtr-dcheck');
    expect($('#dtr-cmp-mine .dtr-tag').textContent).toBe('You wrote');
    expect($('#dtr-cmp-mine .dtr-sent').textContent).toBe('This is a great method of learning.');
    expect($('#dtr-cmp-ans .dtr-sent').textContent).toBe(REF);
    expect(drillCalls('finish')[0].body.ended).toBe('completed');
  });

  it('an error keeps the text and asks again; the second error ends the drill (never a dead end)', async () => {
    await toFull();
    mock.fail('drill/check', 'error', 'network');
    put(fullBox(), 'a try that never gets checked');
    await click('#dtr-dcheck');
    expect($('#dtr-dslot').textContent).toBe('Couldn’t check just now — try again.');
    expect(fullBox().value).toBe('a try that never gets checked');
    expect($('#dtr-dcheck').getAttribute('aria-busy')).toBe('false');
    await click('#dtr-dcheck');
    expect($('#dtr-sheet').dataset.drill).toBe('end');
    expect(drillCalls('finish')[0].body.ended).toBe('full_unchecked');
    expect($('#dtr-next')).not.toBeNull();
  });

  it('an error then a good check goes on normally', async () => {
    await toFull();
    mock.fail('drill/check', 'http500');
    put(fullBox(), FIXED);
    await click('#dtr-dcheck');
    expect($('#dtr-dslot').textContent).toContain('Couldn’t check');
    await click('#dtr-dcheck');
    expect($('#dtr-sheet').dataset.drill).toBe('end');
    expect(drillCalls('finish')[0].body.ended).toBe('completed');
  });

  it('409 CHECK_IN_PROGRESS is retried once after a second', async () => {
    await toFull();
    mock.fail('drill/check', 'inprogress');
    put(fullBox(), FIXED);
    vi.useFakeTimers();
    $('#dtr-dcheck').click();
    await vi.advanceTimersByTimeAsync(1100);
    vi.useRealTimers();
    await flush();
    expect(drillCalls('check').length).toBe(2);
    expect($('#dtr-sheet').dataset.drill).toBe('end');
  });

  it('409 NO_DRILL ends the drill quietly', async () => {
    await toFull();
    mock.state[7001].outcome = 'self_repaired'; // the server no longer sees a drill
    put(fullBox(), FIXED);
    await click('#dtr-dcheck');
    expect($('#dtr-sheet').dataset.drill).toBe('end');
    expect(drillCalls('finish')[0].body.ended).toBe('full_unchecked');
  });

  it('double press sends one check', async () => {
    await toFull();
    put(fullBox(), FIXED);
    $('#dtr-dcheck').click();
    $('#dtr-dcheck').click();
    await flush();
    expect(drillCalls('check').length).toBe(1);
  });

  it('Enter checks, unless an IME is composing', async () => {
    await toFull();
    put(fullBox(), FIXED);
    pressEnter(fullBox(), { isComposing: true });
    await flush();
    expect(drillCalls('check').length).toBe(0);
    pressEnter(fullBox());
    await flush();
    expect(drillCalls('check').length).toBe(1);
  });

  describe("recall (no sentence in the learner's language)", () => {
    const recall = { drill: { full: 'recall' } };

    it('hides the sentence and the answer, and compares exactly on the client', async () => {
      await toFull(recall);
      expect($('#dtr-dprompt')).toBeNull();
      expect($('#dtr-lab').textContent).toBe('Type the sentence from memory');
      expect($('#dtr-stage').textContent).not.toContain('great way');
      put(fullBox(), REF);
      await click('#dtr-dcheck');
      expect(drillCalls('check').length).toBe(0); // no request
      expect($('#dtr-sheet').dataset.drill).toBe('end');
      expect(drillCalls('finish')[0].body.ended).toBe('completed');
      expect(drillCalls('finish')[0].body.full).toEqual(
        expect.objectContaining({ mode: 'recall', checks: 1, result: 'fixed' })
      );
    });

    it('two failed tries show the answer once more and end the drill', async () => {
      await toFull(recall);
      put(fullBox(), 'I do not remember');
      await click('#dtr-dcheck');
      expect($('#dtr-dslot').textContent).toBe('Still not quite. Try again.');
      expect($('#dtr-sheet').dataset.drill).toBe('full');
      put(fullBox(), 'Still do not');
      await click('#dtr-dcheck');
      expect($('#dtr-cmp-ans .dtr-sent').textContent).toBe(REF);
      expect(drillCalls('finish')[0].body.ended).toBe('full_failed');
    });

    it('paste is blocked in the recall box', async () => {
      await toFull(recall);
      const paste = new Event('paste', { bubbles: true, cancelable: true });
      fullBox().dispatchEvent(paste);
      expect(paste.defaultPrevented).toBe(true);
    });
  });

  it('a payload that says "retranslate" without a sentence is a recall', async () => {
    mock = DTRepairMock.create('en_errors', { drill: true });
    const noPrompt = async (url, o) => {
      const r = await mock.fetch(url, o);
      const body = await r.json();
      if (body.drill) body.drill.prompt_l1 = null;
      return { ok: r.ok, status: r.status, json: async () => body };
    };
    handle = DTRepairSheet.open({
      mode: 'pass',
      session: mock.session,
      fetch: noPrompt,
      onDone: vi.fn(),
      animate: false,
      autoAdvance: false,
    });
    await click('#dtr-go');
    for (let k = 0; k < 5 && view() !== 'reveal'; k++) await click('#dtr-hint');
    await click('#dtr-drill');
    await copiesDone(5);
    for (let r = 0; r < mock.lastDrill.rounds.length; r++) {
      await cleanRound(false, r);
      await click('#dtr-dnext');
    }
    expect($('#dtr-lab').textContent).toBe('Type the sentence from memory');
    // and the gaps phase showed the learner's own sentence on top, as there is no other
  });
});

const drillFinishCount = () => drillCalls('finish').length;

describe('drill: finishing and closing', () => {
  async function toFullBox(mockOptions, name, sheetOpts) {
    await toCopy(mockOptions, name, sheetOpts);
    await copiesDone(mock.lastDrill.copies);
    for (let r = 0; r < mock.lastDrill.rounds.length; r++) {
      await cleanRound(false, r);
      await click('#dtr-dnext');
    }
  }

  it('posts drill/finish ONCE at the end with the whole record and a fresh key', async () => {
    await toCopy();
    put(dBox(), 'oops');
    pressEnter(dBox());
    put(dBox(), 'oops again');
    pressEnter(dBox());
    await copiesDone(5);
    // round 1: one gap shown, then a clean second pass; rounds 2-3 clean
    put(gin(0), 'zz');
    pressEnter(gin(0));
    put(gin(0), 'yy');
    pressEnter(gin(0));
    const n0 = mock.lastDrill.rounds[0].gaps.length;
    gapsOf(0)
      .slice(1)
      .forEach((t, j) => put(gin(j + 1), t));
    await flush();
    await click('#dtr-dnext');
    await cleanRound(true, 0);
    await click('#dtr-dnext');
    for (let r = 1; r < 3; r++) {
      await cleanRound(false, r);
      await click('#dtr-dnext');
    }
    put($('#dtr-dfull'), "It's a great way to learn by doing.");
    await click('#dtr-dcheck');
    await click('#dtr-next');
    await flush();
    const f = drillCalls('finish');
    expect(f.length).toBe(1);
    const b = f[0].body;
    expect(f[0].url).toMatch(/\/items\/7001\/drill\/finish$/);
    expect(b.surface).toBe('repair_pass');
    expect(b.client_check_id).toMatch(/^[0-9a-f-]{36}$/);
    expect(b.ended).toBe('completed');
    expect(b.copies_done).toBe(5);
    expect(b.copy_misses).toBe(2);
    expect(b.rounds).toEqual([
      { round: 1, gaps: n0, misses: 2, shown: 1, repeated: true },
      expect.objectContaining({ round: 2, misses: 0, shown: 0, repeated: false }),
      expect.objectContaining({ round: 3, misses: 0, shown: 0, repeated: false }),
    ]);
    expect(b.full).toEqual({
      mode: 'retranslate',
      checks: 0, // an exact match is settled without a model check
      result: 'fixed',
      text: "It's a great way to learn by doing.",
    });
    expect(Number.isInteger(b.active_ms)).toBe(true);
    expect(f[0].keepalive).toBe(false); // an ordinary request at an ordinary ending
  });

  it('a failed finish is ignored: the end screen and Next still work', async () => {
    await toFullBox();
    mock.fail('drill/finish', 'network');
    put($('#dtr-dfull'), "It's a great way to learn by doing.");
    await click('#dtr-dcheck');
    expect($('#dtr-sheet').dataset.drill).toBe('end');
    await click('#dtr-next');
    expect($('#dtr-sheet').dataset.i).toBe('1');
    expect(drillFinishCount()).toBe(1); // never resent, never blocking
  });

  it('the end of the drill changes nothing the learner is counted for', async () => {
    await toFullBox();
    put($('#dtr-dfull'), "It's a great way to learn by doing.");
    await click('#dtr-dcheck');
    await click('#dtr-next');
    type('You can make many things with it.');
    await click('#dtr-check');
    await click('#dtr-next');
    expect(view()).toBe('summary');
    const fin = mock.callsTo(/sessions\/\d+\/finish/)[0];
    expect(fin.body.closed_early).toBe(false);
    expect($('.dtr-tally').textContent).toContain('Needed help');
    // the stand-in's own tally: step 1 answer_shown, step 2 self_repaired
    expect(mock.state[7001].outcome).toBe('answer_shown');
    expect(mock.state[7002].outcome).toBe('self_repaired');
  });

  it('Next after the end of the last drill goes to the summary / finish', async () => {
    await toFullBox({ drill: true }, 'zh_errors');
    // zh: the first sentence has a drill; walk it to the end
    put($('#dtr-dfull'), '我最喜欢的T恤是一件非常特别的衣服。');
    await click('#dtr-dcheck');
    expect($('#dtr-next').textContent).toBe('Next');
    await click('#dtr-next');
    expect(view()).toBe('fix');
  });

  it('× in the copy phase closes the sheet and posts drill/finish "abandoned" with keepalive', async () => {
    await toCopy();
    put(dBox(), REF);
    put(dBox(), 'oops');
    pressEnter(dBox());
    await click('#dtr-close');
    const f = drillCalls('finish');
    expect(f.length).toBe(1);
    expect(f[0].keepalive).toBe(true);
    expect(f[0].body.ended).toBe('abandoned');
    expect(f[0].body.copies_done).toBe(1);
    expect(f[0].body.copy_misses).toBe(1);
    expect(f[0].body.client_check_id).toMatch(/^[0-9a-f-]{36}$/);
    // the pass still finishes as closed early
    expect(mock.callsTo(/sessions\/\d+\/finish/)[0].body.closed_early).toBe(true);
    expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ closedEarly: true }));
    expect($('#dtr-sheet')).toBeNull();
  });

  it('Escape in the gaps phase does the same, and the round in progress is in the record', async () => {
    await toCopy();
    await copiesDone(5);
    put(gin(0), 'zz');
    pressEnter(gin(0));
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await flush();
    const f = drillCalls('finish');
    expect(f.length).toBe(1);
    expect(f[0].keepalive).toBe(true);
    expect(f[0].body.ended).toBe('abandoned');
    expect(f[0].body.copies_done).toBe(5);
    expect(f[0].body.rounds).toEqual([
      expect.objectContaining({ round: 1, misses: 1, shown: 0, repeated: false }),
    ]);
    expect($('#dtr-sheet')).toBeNull();
  });

  it('Escape while an IME composes only cancels the composition', async () => {
    await toCopy();
    dBox().dispatchEvent(new Event('compositionstart', { bubbles: true }));
    document.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, isComposing: true })
    );
    await flush();
    expect($('#dtr-sheet')).not.toBeNull();
  });

  it('× in the full phase is abandoned too; × after the end of the drill is not', async () => {
    await toFullBox();
    await click('#dtr-close');
    expect(drillCalls('finish')[0].body.ended).toBe('abandoned');
    expect(drillCalls('finish')[0].body.rounds.length).toBe(3);
    handle.dispose();
    await toFullBox();
    put($('#dtr-dfull'), "It's a great way to learn by doing.");
    await click('#dtr-dcheck');
    expect(drillFinishCount()).toBe(1);
    await click('#dtr-close');
    expect(drillFinishCount()).toBe(1); // already logged as completed
    expect(drillCalls('finish')[0].body.ended).toBe('completed');
  });

  it('× on the answer view, before "Practise it", posts no drill event', async () => {
    await toAnswer();
    await click('#dtr-close');
    expect(drillFinishCount()).toBe(0);
  });

  it('a lost keepalive request (a rejected fetch) never throws', async () => {
    await toCopy();
    mock.fail('drill/finish', 'network');
    await click('#dtr-close');
    await flush();
    expect(onDone).toHaveBeenCalled();
  });

  it('daily: × mid-drill posts only the abandoned drill event (the item was closed at the reveal)', async () => {
    openDaily('daily_en', { drill: true });
    await flush();
    await click('#dtr-translate');
    for (let k = 0; k < 4 && view() !== 'reveal'; k++) await click('#dtr-hint');
    expect(view()).toBe('reveal');
    expect(mock.callsTo(/\/reveal$/)[0].body.surface).toBe('daily_practice');
    await click('#dtr-drill');
    put(dBox(), 'You can learn about robotics and electronics.');
    await click('#dtr-close');
    expect(mock.callsTo(/\/skip$/).length).toBe(0);
    const f = drillCalls('finish');
    expect(f.length).toBe(1);
    expect(f[0].body.surface).toBe('daily_practice');
    expect(f[0].body.ended).toBe('abandoned');
    expect(f[0].keepalive).toBe(true);
    expect(onDone).toHaveBeenCalledWith({ completed: 1, closedEarly: true });
  });

  it('daily: the end of the drill goes where Next would have gone (the next sentence, then the summary)', async () => {
    openDaily('daily_en', { drill: true });
    await flush();
    await click('#dtr-translate');
    for (let k = 0; k < 4 && view() !== 'reveal'; k++) await click('#dtr-hint');
    await click('#dtr-drill');
    const text = mock.lastDrill.copy_text;
    for (let k = 0; k < 5; k++) put(dBox(), text);
    for (let r = 0; r < mock.lastDrill.rounds.length; r++) {
      await cleanRound(false, r);
      await click('#dtr-dnext');
    }
    put($('#dtr-dfull'), text);
    await click('#dtr-dcheck');
    expect(drillCalls('check')[0].body.surface).toBe('daily_practice');
    await click('#dtr-next');
    expect(view()).toBe('mistake'); // the second daily item
    expect($('#dtr-sheet').dataset.i).toBe('1');
  });

  it('a reduced-motion sheet never auto-advances the end screen', async () => {
    window.matchMedia = (q) => ({
      matches: /reduce/.test(q),
      addEventListener() {},
      removeEventListener() {},
    });
    await toCopy({ drill: true }, 'en_errors', { autoAdvance: true });
    vi.useFakeTimers();
    for (let k = 0; k < 5; k++) put(dBox(), REF);
    for (let r = 0; r < 3; r++) {
      gapsOf(r).forEach((t, j) => put(gin(j), t));
      await vi.advanceTimersByTimeAsync(5);
      $('#dtr-dnext').click();
      await vi.advanceTimersByTimeAsync(5);
    }
    put($('#dtr-dfull'), REF);
    $('#dtr-dcheck').click();
    await vi.advanceTimersByTimeAsync(5000);
    expect($('#dtr-sheet').dataset.drill).toBe('end');
    delete window.matchMedia;
  });
});

describe('drill: strings', () => {
  const KEYS = [
    'drill_start',
    'drill_copy_title',
    'drill_copy_count',
    'drill_copy_mark',
    'drill_gaps_title',
    'drill_gap_label',
    'drill_gap_shown',
    'drill_full_title',
    'drill_recall_label',
    'drill_again',
    'drill_done',
  ].map((k) => `dt_repair.${k}`);
  const bundles = Object.fromEntries(
    ['en', 'zh', 'ja', 'es'].map((l) => [
      l,
      JSON.parse(readFileSync(join(root, 'static/i18n', `${l}.json`), 'utf8')),
    ])
  );

  it('every drill string exists in all four locales with the same placeholders', () => {
    const holders = (s) => (String(s).match(/\{\w+\}/g) || []).sort().join();
    KEYS.forEach((k) => {
      ['en', 'zh', 'ja', 'es'].forEach((l) => {
        expect(typeof bundles[l][k], `${l} ${k}`).toBe('string');
        expect(bundles[l][k].length, `${l} ${k}`).toBeGreaterThan(0);
        expect(holders(bundles[l][k]), `${l} ${k}`).toBe(holders(bundles.en[k]));
      });
    });
  });

  it('the sheet draws them from LinguaI18n when it is there (zh)', async () => {
    window.LinguaI18n = {
      t: (key, params) => {
        let v = bundles.zh[key] || key;
        Object.keys(params || {}).forEach((p) => {
          v = v.replace(new RegExp(`\\{${p}\\}`, 'g'), params[p]);
        });
        return v;
      },
      currentLanguage: () => 'zh',
    };
    await toAnswer();
    expect($('#dtr-drill').textContent).toBe(bundles.zh['dt_repair.drill_start']);
    await click('#dtr-drill');
    expect($('#dtr-dcount').textContent).toBe('第 1 遍，共 5 遍');
    window.LinguaI18n = undefined;
  });
});
