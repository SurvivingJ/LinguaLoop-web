/**
 * static/js/pages/knowledge.js — "My vocabulary", the goal-path layout.
 * wiki/features/knowledge-report.tech.md §3.1, §4, §10, §13.
 *
 * The page markup is the real template's content block (Jinja tags stripped); the script is the
 * classic IIFE, evaluated into the window. LinguaI18n is a stand-in that reads static/i18n/en.json
 * with i18n-manager.js's plural and interpolation rules, so a key missing from en.json shows up as
 * its raw key text and fails the "no raw keys" checks.
 */

import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const TEMPLATE = readFileSync(join(root, 'templates/knowledge.html'), 'utf8');
const SCRIPT = readFileSync(join(root, 'static/js/pages/knowledge.js'), 'utf8');
const EN = JSON.parse(readFileSync(join(root, 'static/i18n/en.json'), 'utf8'));

function markup() {
  const content = TEMPLATE.split('{% block content %}')[1].split('{% endblock %}')[0];
  return content
    .replace(/\{#[\s\S]*?#\}/g, '')
    .replace(/\{%[\s\S]*?%\}/g, '')
    .replace(/\{\{[\s\S]*?\}\}/g, '#');
}

function t(key, params) {
  let text = EN[key] !== undefined ? EN[key] : key;
  if (params && typeof params.count === 'number' && text.indexOf('|') !== -1) {
    const parts = text.split('|');
    text = params.count === 1 ? parts[0] : parts[1];
  }
  if (params) {
    Object.keys(params).forEach((p) => {
      text = text.replace(new RegExp('\\{' + p + '\\}', 'g'), params[p]);
    });
  }
  return text;
}

// The de6fd05b/ja summary as services/vocabulary/knowledge_report.summary() builds it (§6.3).
function full() {
  return {
    status: 'success',
    language_id: 3,
    language: { id: 3, code: 'ja', name: 'Japanese' },
    as_of: '2026-11-17T12:00:00+00:00',
    method_version: 1,
    detail: { level: 0, enforced: false, preview: true },
    state: null,
    stale_days: null,
    few_tracked: false,
    estimate: {
      shown: true,
      kind: 'range',
      lo: 850,
      hi: 1400,
      label: 'medium',
      rel: 0.232,
      universe_words: 3175,
      definition_language_id: 2,
      answers: 172,
      first_answer_at: '2026-09-13',
      last_answer_at: '2026-11-15',
      reason: null,
      have: null,
      answers_needed: null,
      disagreement: false,
      rated_known_in_frame: 60,
      tick: 1111,
    },
    rated_known_words: 69,
    tracked_words: 251,
    groups: [
      {
        group: 'most_common',
        universe: 77,
        answers: 23,
        shown: true,
        share_lo: 0.73,
        share_hi: 1.0,
        tracked: 40,
        rated_known: 18,
      },
      {
        group: 'common',
        universe: 820,
        answers: 50,
        shown: false,
        share_lo: null,
        share_hi: null,
        tracked: 100,
        rated_known: 31,
      },
      {
        group: 'mid',
        universe: 1276,
        answers: 50,
        shown: true,
        share_lo: 0.17,
        share_hi: 0.47,
        tracked: 70,
        rated_known: 15,
      },
      {
        group: 'rare',
        universe: 1002,
        answers: 49,
        shown: true,
        share_lo: 0.08,
        share_hi: 0.35,
        tracked: 38,
        rated_known: 5,
      },
      {
        group: 'none',
        universe: null,
        answers: 0,
        shown: false,
        share_lo: null,
        share_hi: null,
        tracked: 3,
        rated_known: 0,
      },
    ],
    lists: [],
    lists_unavailable: false,
    watchlist: null,
    growth: {
      idle60: 95,
      d30: {
        practised: 41,
        direct_checks: 164,
        met_in_texts: 44,
        rated_known_delta: null,
        anchor_date: null,
        since: false,
        first_trend_on: '2026-12-01',
        estimate_change: null,
        pool_changed: null,
      },
      d90: {
        practised: 83,
        direct_checks: 318,
        met_in_texts: 142,
        rated_known_delta: null,
        anchor_date: null,
        since: false,
        first_trend_on: '2026-12-01',
        estimate_change: null,
        pool_changed: null,
      },
    },
    skills: {
      families: [
        {
          family: 'form_recognition',
          n: 84,
          correct: 79,
          meanings: 17,
          shown: true,
          lo: 0.868,
          hi: 0.974,
        },
        {
          family: 'form_production',
          n: 55,
          correct: 38,
          meanings: 9,
          shown: false,
          lo: null,
          hi: null,
        },
        {
          family: 'semantic_discrimination',
          n: 32,
          correct: 17,
          meanings: 11,
          shown: true,
          lo: 0.346,
          hi: 0.709,
        },
      ],
      sentence: { weak: 'semantic_discrimination', strong: 'form_recognition' },
    },
    missed_recent: { meanings: 10, flagged: 1 },
    next_steps: [
      {
        key: 'knowledge.next.review_practice',
        href: '/session?mode=practice&extra=reviews',
        params: {},
      },
      { key: 'knowledge.next.take_test', href: '/tests', params: {} },
    ],
    pro_teaser: {
      tracked_meanings: 251,
      missed_recent: 10,
      missing_next_level: null,
      next_level: null,
    },
  };
}

function respond(status, body) {
  return { ok: status < 400, status, json: async () => body };
}

// One `lists` item as knowledge_report.list_coverage builds it (§6.3): N5 is past the 80% line,
// so N4 is the focus level; the default goal is N3.
function jlpt() {
  const level = (code, known, seen, none, missing) => ({
    level: code,
    items: known + seen + none + missing,
    in_dictionary: known + seen + none,
    not_in_dictionary: missing,
    rated_known: known,
    seen_not_rated: seen,
    no_evidence: none,
    other_meaning_only: 0,
  });
  return {
    list_code: 'jlpt_waller',
    version: 1,
    title: 'JLPT',
    edition: 'community lists (unofficial)',
    is_official: false,
    attribution: 'JLPT words: Jonathan Waller (CC BY).',
    allow_export: true,
    built_at: '2026-12-22T00:00:00Z',
    level_codes: ['N5', 'N4', 'N3', 'N2', 'N1'],
    levels: [
      level('N5', 90, 5, 5, 4),
      level('N4', 20, 30, 150, 10),
      level('N3', 10, 40, 1950, 5),
      level('N2', 0, 8, 1682, 102),
      level('N1', 0, 2, 818, 1835),
    ],
  };
}

function withList(list = jlpt()) {
  const s = full();
  s.lists = [list];
  return s;
}

const word = (vocab_id, w, gloss) => ({ vocab_id, word: w, gloss, reading: 'よみ' });

function levelBody(overrides = {}) {
  return {
    status: 'success',
    lists_unavailable: false,
    level: 'N4',
    bucket: 'unseen',
    counts: { unseen: 150, seen: 30, known: 20, missed: 0 },
    total: 150,
    offset: 0,
    rows: [word(1, '猫', 'cat'), word(2, '犬', 'dog')],
    ...overrides,
  };
}

let responses;
let calls;

// Dates as the page formats them (en-GB, day + short month, UTC); CLDR decides "Sep" vs "Sept".
const d = (iso) =>
  new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(
    new Date(iso + 'T00:00:00Z')
  );

const flush = async () => {
  for (let i = 0; i < 12; i++) await new Promise((r) => setTimeout(r, 0));
};

const ROUTES = [
  ['/api/knowledge/summary', 'summary'],
  ['/api/knowledge/prestudy-suggestion', 'prestudy'],
  ['/api/knowledge/activity', 'activity'],
  ['/api/knowledge/read-next', 'tests'],
  ['/api/knowledge/missed', 'missed'],
  ['/api/knowledge/lists/', 'words'],
  ['/api/word-list/submit', 'submit'],
  ['/api/calibration/level/overview', 'levelTest'],
];

async function boot(overrides = {}) {
  responses = {
    summary: respond(200, full()),
    prestudy: respond(200, { status: 'success', suggestion: null }),
    activity: respond(200, { status: 'success', hours: [], rated: [] }),
    tests: respond(200, { status: 'success', tests: [] }),
    missed: respond(200, { status: 'success', total: 0, rows: [] }),
    words: respond(200, levelBody()),
    submit: respond(202, { status: 'success', mode: 'queue', queued: 2, already_queued: 0 }),
    levelTest: respond(200, { status: 'success', levels: [] }),
    ...overrides,
  };
  window.eval(SCRIPT);
  await flush();
}

const $ = (id) => document.getElementById(id);
const visible = (id) => !$(id).classList.contains('d-none');
const text = (id) => $(id).textContent.replace(/\s+/g, ' ').trim();
const levels = () => [...$('knLevels').querySelectorAll('.kn-node')];
const steps = () => [...$('knNextBody').children].map((n) => n.dataset.step);

beforeEach(() => {
  document.body.innerHTML = markup();
  localStorage.clear();
  localStorage.setItem('selectedLanguageId', '3');
  calls = [];
  window.LinguaI18n = { t, init: () => Promise.resolve(), currentLanguage: () => 'en' };
  window.authFetch = vi.fn(async (url, options) => {
    calls.push(options && options.method ? `${options.method} ${url} ${options.body}` : url);
    const route = ROUTES.find(([prefix]) => url.startsWith(prefix));
    return responses[route[1]];
  });
});

afterEach(() => {
  vi.useRealTimers();
  delete window.authFetch;
  delete window.LinguaI18n;
  delete window.LinguaPaywall;
  document.body.innerHTML = '';
});

describe('knowledge page: requests', () => {
  it('asks for every block for the study language', async () => {
    localStorage.setItem('selectedLanguageId', '1');
    await boot();
    expect(calls).toEqual([
      '/api/knowledge/summary?language_id=1',
      '/api/knowledge/prestudy-suggestion?language_id=1',
      '/api/knowledge/activity?language_id=1',
      '/api/knowledge/read-next?language_id=1',
      '/api/knowledge/missed?language_id=1',
    ]);
  });
});

describe('knowledge page: hero', () => {
  it('shows the range, the pool, the frequency groups and the basis', async () => {
    await boot();
    const hero = text('knHero');
    expect(hero).toContain('Estimated · Medium');
    expect(hero).toContain('In the vocabulary check you recognised about850–1,400');
    expect(hero).toContain('of the 3,175 Japanese words it draws from');
    expect(hero).toContain('73–100%Most common words');
    expect(hero).toContain('—Common words · more answers needed');
    expect(hero).toContain(`From 172 check answers, ${d('2026-09-13')} – ${d('2026-11-15')}`);
    // The point estimate is a tick, never printed.
    expect(hero).not.toMatch(/1,?111/);
    expect($('knHero').querySelector('.kn-range__tick')).not.toBeNull();
  });

  it('without an exam list, says what is rated known and tracked', async () => {
    await boot();
    expect(text('knHero')).toContain('Rated known after a direct check: 69 words');
    expect(text('knHero')).toContain('Tracked: 251 words');
    expect(visible('knPath')).toBe(false);
    expect(visible('knLevels')).toBe(false);
  });

  it('upper-only renders "Fewer than {hi}" and no lower bound', async () => {
    const s = full();
    Object.assign(s.estimate, { kind: 'upper_only', lo: null, hi: 510, label: 'low', tick: 240 });
    await boot({ summary: respond(200, s) });
    expect(text('knHero')).toContain('Fewer than 510');
    expect(text('knHero')).toContain('· Rough');
    expect(text('knHero')).not.toContain('0–510');
  });
});

describe('knowledge page: your path', () => {
  it('counts the levels up to the default goal and names the focus level', async () => {
    await boot({ summary: respond(200, withList()) });
    expect($('knGoalOpen').textContent).toBe('Goal: N3');
    const path = text('knPath');
    expect(path).toContain('N5–N3');
    expect($('knPath').querySelector('.kn-ring').textContent).toBe('120of 2,300');
    expect(path).toContain('75 more seen · 2,105 not yet met · 19 not in LinguaDojo yet');
    expect(path).toContain('Focus on N4150 not yet met · 30 still to confirm');
    expect(levels().map((n) => n.dataset.level)).toEqual(['N5', 'N4', 'N3', 'N2', 'N1']);
    expect(levels()[0].textContent).toContain('90% known');
    expect(levels()[2].classList.contains('kn-node--goal')).toBe(true);
    expect(levels()[3].classList.contains('kn-node--beyond')).toBe(true);
    expect(text('knListNote')).toContain('JLPT · community lists (unofficial).');
    expect(text('knListNote')).toContain('JLPT words: Jonathan Waller (CC BY).');
  });

  it('leaves zero counts out', async () => {
    await boot({ summary: respond(200, withList()) });
    const n2 = levels()[3].textContent;
    expect(n2).toContain('8 seen · 1,682 not yet seen · 102 not in app');
    expect(n2).not.toContain('0 known ·');
  });

  it('opens the focus level with its words, not counted as demand', async () => {
    await boot({ summary: respond(200, withList()) });
    expect(calls).toContain(
      '/api/knowledge/lists/jlpt_waller/words?language_id=3&level=N4&limit=50&offset=0&auto=1'
    );
    const open = levels()[1];
    expect([...open.querySelectorAll('.kn-tile__w')].map((n) => n.textContent)).toEqual([
      '猫',
      '犬',
    ]);
    expect([...open.querySelectorAll('.kn-tabs__tab')].map((n) => n.textContent)).toEqual([
      'New 150',
      'Seen 30',
      'Known 20',
    ]);
  });

  it('a tab asks for its bucket, and a level can be closed and another opened', async () => {
    await boot({ summary: respond(200, withList()) });
    levels()[1].querySelector('[data-bucket="seen"]').click();
    await flush();
    expect(calls).toContain(
      '/api/knowledge/lists/jlpt_waller/words?language_id=3&level=N4&limit=50&offset=0&bucket=seen'
    );
    levels()[1].querySelector('.kn-node__head').click();
    expect($('knLevels').querySelector('.kn-exp')).toBeNull();
    levels()[0].querySelector('.kn-node__head').click();
    await flush();
    expect(calls.at(-1)).toBe(
      '/api/knowledge/lists/jlpt_waller/words?language_id=3&level=N5&limit=50&offset=0'
    );
  });

  it('adds the shown words to practice', async () => {
    await boot({ summary: respond(200, withList()) });
    const add = $('knLevels').querySelector('.kn-add');
    expect(add.textContent).toBe('Add 2 to practice');
    add.click();
    await flush();
    expect(calls.at(-1)).toBe('POST /api/word-list/submit {"words":["猫","犬"],"language":"ja"}');
    expect(text('knLevels')).toContain('2 words added to your word list.');
    expect($('knLevels').querySelector('.kn-add').disabled).toBe(true);
  });

  it('says when the daily upload limit is reached', async () => {
    await boot({
      summary: respond(200, withList()),
      submit: respond(429, { status: 'error' }),
    });
    $('knLevels').querySelector('.kn-add').click();
    await flush();
    expect(text('knLevels')).toContain("today's limit");
    expect($('knLevels').querySelector('.kn-add').disabled).toBe(false);
  });

  it('a failed level request offers a retry', async () => {
    await boot({ summary: respond(200, withList()), words: respond(503, { status: 'error' }) });
    expect(text('knLevels')).toContain("Couldn't load these words.");
    responses.words = respond(200, levelBody());
    $('knLevels').querySelector('.kn-exp .kn-link').click();
    await flush();
    expect(levels()[1].querySelectorAll('.kn-tile')).toHaveLength(2);
  });

  it('the goal starts at the level the learner said they are at', async () => {
    await boot({ summary: respond(200, { ...withList(), goal_level: 'N2' }) });
    expect($('knGoalOpen').textContent).toBe('Goal: N2');
    expect(levels()[3].classList.contains('kn-node--goal')).toBe(true);
  });

  it('a goal the learner picked wins over the stated level', async () => {
    localStorage.setItem('kn.goal.3', JSON.stringify({ goal: 'N4', exam: null }));
    await boot({ summary: respond(200, { ...withList(), goal_level: 'N2' }) });
    expect($('knGoalOpen').textContent).toBe('Goal: N4');
  });

  it('does not ask for a placement again after one', async () => {
    const s = withList();
    s.estimate = { ...s.estimate, shown: false, reason: 'need_answers', have: 12 };
    await boot({ summary: respond(200, s) });
    expect(document.querySelector('#knHero a[href="/placement"]')).not.toBeNull();
    await boot({ summary: respond(200, { ...s, placement_done: true }) });
    expect(document.querySelector('#knHero a[href="/placement"]')).toBeNull();
    expect(document.querySelector('#knHero a[href="/calibration"]')).not.toBeNull();
  });

  it('the goal and exam date change the path and are remembered', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-12-22T12:00:00'));
    await boot({ summary: respond(200, withList()) });
    expect(text('knPath')).toContain('Add your exam date');
    $('knGoalOpen').click();
    $('knGoalLevels').querySelector('input[value="N5"]').checked = true;
    $('knGoalDate').value = '2027-07-04';
    $('knGoalForm').dispatchEvent(new window.Event('submit', { cancelable: true }));
    await flush();
    expect($('knGoalOpen').textContent).toBe('Goal: N5');
    expect(text('knPath')).toContain(`N5 exam · ${d('2027-07-04')}`);
    expect(text('knPath')).toContain('in 194 days');
    expect(text('knPath')).toContain('at least 80% rated known');
    expect(JSON.parse(localStorage.getItem('kn.goal.3'))).toEqual({
      goal: 'N5',
      exam: '2027-07-04',
    });
  });

  it('shows what a level test says of a level, as a range until every word was asked', async () => {
    const meaning = (known, margin) => ({
      can: 631,
      asked: 213,
      right: 184,
      idk: 20,
      known,
      margin,
    });
    await boot({
      summary: respond(200, withList()),
      levelTest: respond(200, {
        status: 'success',
        levels: [
          { code: 'N5', meaning: meaning(536, 27) },
          { code: 'N4', meaning: { ...meaning(1595, 0), can: 1700 } },
          { code: 'N3', meaning: meaning(null, null) }, // too few answers yet
          { code: 'N2', meaning: null },
        ],
      }),
    });
    expect(calls).toContain(
      '/api/calibration/level/overview?word_language_id=3&definition_language_id=2'
    );
    const lines = [...$('knPath').querySelectorAll('.kn-leveltest .kn-line')];
    expect(lines.map((n) => n.textContent)).toEqual([
      'EstimatedN5 level test: about 509–563 of 631 meanings known',
      'From your answersN4 level test: 1,595 of 1,700 meanings known',
    ]);
  });

  it('says nothing of level tests when none was taken or the request fails', async () => {
    await boot({ summary: respond(200, withList()) });
    expect($('knPath').querySelector('.kn-leveltest')).toBeNull();
    await boot({ summary: respond(200, withList()), levelTest: respond(503, { status: 'error' }) });
    expect($('knPath').querySelector('.kn-leveltest')).toBeNull();
    expect(visible('knPath')).toBe(true);
  });

  it('names HSK levels and starts at HSK 4', async () => {
    const list = jlpt();
    list.list_code = 'hsk30_2025';
    list.level_codes = ['1', '2', '3', '4', '5'];
    list.levels.forEach((l, i) => (l.level = list.level_codes[i]));
    localStorage.setItem('selectedLanguageId', '1');
    await boot({ summary: respond(200, withList(list)) });
    expect($('knGoalOpen').textContent).toBe('Goal: HSK 4');
    expect(text('knPath')).toContain('HSK 1–4');
  });

  it('says when the lists cannot be read', async () => {
    const s = full();
    s.lists_unavailable = true;
    await boot({ summary: respond(200, s) });
    expect(visible('knPath')).toBe(true);
    expect(text('knPathBody')).toBe('Word lists are unavailable right now');
    expect(visible('knGoalOpen')).toBe(false);
    expect(visible('knHero')).toBe(true);
  });

  it('once plans are enforced, level words and missed words are locked', async () => {
    window.LinguaPaywall = { open: vi.fn() };
    const s = withList();
    s.detail = { level: 0, enforced: true, preview: false };
    await boot({ summary: respond(200, s) });
    expect(calls.some((u) => u.includes('/lists/') || u.includes('/missed'))).toBe(false);
    expect(text('knLevels')).toContain('See these words and add them to practice');
    expect(text('knMissed')).toContain('10 words you missed recently');
    $('knLevels').querySelector('.kn-lockrow').click();
    expect(window.LinguaPaywall.open).toHaveBeenCalledWith({ reason: 'bkt_report_detail' });
    expect(steps()).not.toContain('knowledge.next.learn');
  });
});

describe('knowledge page: activity, missed words and tests', () => {
  it('draws this week and the 13 weeks from the hourly checks', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-12-22T12:00:00'));
    await boot({
      activity: respond(200, {
        status: 'success',
        hours: [
          ['2026-12-22T01:00:00Z', 4, 1],
          ['2026-12-18T12:00:00Z', 6, 0],
          ['2026-11-02T12:00:00Z', 3, 3],
        ],
        rated: [
          ['2026-11-01', 40],
          ['2026-12-20', 69],
        ],
      }),
    });
    expect(text('knWeek')).toContain('10 direct checks · 90% right');
    expect($('knWeekBody').children).toHaveLength(7);
    expect($('knWeeksBody').querySelectorAll('.kn-chart__ok')).toHaveLength(1);
    expect($('knWeeksBody').querySelectorAll('.kn-chart__bad')).toHaveLength(2);
    expect(text('knWeeks')).toContain('Rated known after a direct check: +29');
  });

  it('says when the trend and the checks are not there yet', async () => {
    await boot();
    expect(text('knWeek')).toContain('No direct checks this week');
    expect(text('knWeeks')).toContain('No direct checks in the last 13 weeks.');
    expect(text('knWeeks')).toContain('after two weeks of history');
  });

  it('lists missed words and tests to read next', async () => {
    await boot({
      missed: respond(200, {
        status: 'success',
        total: 10,
        rows: [{ ...word(5, '川', '<b>river</b>'), misses: 4, family: 'form_recognition' }],
      }),
      tests: respond(200, {
        status: 'success',
        tests: [
          {
            slug: 'a-walk',
            title: '散歩',
            test_type: 'reading',
            difficulty: 3,
            total: 21,
            known: 6,
            seen: 7,
            new: 8,
          },
        ],
      }),
    });
    expect(text('knMissed')).toContain('10 words missed last time');
    expect(text('knMissed')).toContain('Missed 4 times in 90 days · last: Recognition');
    // Database text is text, never markup.
    expect($('knMissedBody').querySelector('b')).toBeNull();
    const test = $('knReadBody').querySelector('a');
    expect(test.getAttribute('href')).toBe('/test/a-walk/preview?type=reading');
    expect(test.textContent).toContain('8 new of 21 key words');
  });

  it('a failed block stays hidden and the page stands', async () => {
    const failed = respond(503, { status: 'error' });
    await boot({ activity: failed, tests: failed, missed: failed });
    for (const id of ['knWeek', 'knWeeks', 'knReadNext', 'knMissed']) {
      expect(visible(id)).toBe(false);
    }
    expect(visible('knHero')).toBe(true);
  });
});

describe('knowledge page: skills and word list', () => {
  it('renders skills with tries on words, the not-enough line and the sentence', async () => {
    await boot();
    const skills = text('knSkills');
    expect(skills).toContain('84 tries on 17 words');
    expect(skills).toContain('Not enough producing-words practice yet (9 of 10 words)');
    expect(skills).toContain(
      'Your first-try accuracy is lower in telling-similar-words-apart exercises (53%, 32 tries on 11 words) than in recognition exercises (94%, 84 tries on 17 words).'
    );
    expect(skills).toContain('this compares your own results only');
  });

  it('shows the own word list, or how to start one', async () => {
    await boot();
    expect(text('knWordList')).toContain('Import a textbook chapter');
    document.body.innerHTML = markup();
    const s = full();
    s.watchlist = { items: 12, rated_known: 3, seen_not_rated: 4, no_evidence: 5 };
    await boot({ summary: respond(200, s) });
    expect(text('knWordList')).toContain('3 known · 4 seen · 5 not yet seen');
  });
});

describe('knowledge page: states', () => {
  it('E0: one card with two actions, every other block hidden', async () => {
    const s = withList();
    s.state = 'E0';
    await boot({ summary: respond(200, s) });
    expect(visible('knEmpty')).toBe(true);
    expect(text('knEmpty')).toContain("We don't know your Japanese vocabulary yet.");
    for (const id of ['knHero', 'knPath', 'knLevels', 'knWeek', 'knSkills', 'knNext']) {
      expect(visible(id)).toBe(false);
    }
    expect(document.body.textContent).not.toMatch(/\b0 words\b/);
  });

  it('E1: how many answers so far and a check button', async () => {
    const s = full();
    s.state = 'E1';
    Object.assign(s.estimate, {
      shown: false,
      kind: 'none',
      lo: null,
      hi: null,
      label: null,
      reason: 'too_few_answers',
      have: 41,
      tick: null,
    });
    s.rated_known_words = 0;
    await boot({ summary: respond(200, s) });
    const hero = text('knHero');
    expect(hero).toContain('10 check answers at each of 7 frequency levels: 41 of 70 so far.');
    expect(hero).toContain('No words rated known after a direct check yet.');
    expect($('knHero').querySelector('a[href="/calibration"]')).not.toBeNull();
    expect(hero).not.toMatch(/\d+–\d+%/);
  });

  it('E1b: too uncertain names the answers needed per level', async () => {
    const s = full();
    Object.assign(s.estimate, { shown: false, reason: 'too_uncertain', answers_needed: 32 });
    await boot({ summary: respond(200, s) });
    expect(text('knHero')).toContain('About 32 more answers at each level would.');
  });

  it('E1c: out of date shows the last answer date', async () => {
    const s = full();
    Object.assign(s.estimate, {
      shown: false,
      reason: 'out_of_date',
      last_answer_at: '2026-03-02',
    });
    await boot({ summary: respond(200, s) });
    expect(text('knHero')).toContain(`more than 6 months old (last on ${d('2026-03-02')})`);
  });

  it('E2, E3 and E10 notes', async () => {
    const s = full();
    s.few_tracked = true;
    s.tracked_words = 12;
    s.stale_days = 47;
    s.estimate.disagreement = true;
    await boot({ summary: respond(200, s) });
    const hero = text('knHero');
    expect(hero).toContain('Most of what we know comes from 12 words.');
    expect(hero).toContain('Last practice 47 days ago.');
    expect(hero).toContain('Your practice has rated more words known than this check suggests.');
  });

  it.each([404, 503])('%i → "This page isn\'t available yet."', async (status) => {
    await boot({ summary: respond(status, { status: 'error' }) });
    expect(visible('knUnavailable')).toBe(true);
    expect(visible('knError')).toBe(false);
    expect(visible('knHero')).toBe(false);
    expect(visible('knLoading')).toBe(false);
  });

  it('a server error offers a retry that reloads', async () => {
    await boot({ summary: respond(500, { status: 'error' }) });
    expect(visible('knError')).toBe(true);
    responses.summary = respond(200, full());
    $('knRetry').click();
    await flush();
    expect(visible('knError')).toBe(false);
    expect(visible('knHero')).toBe(true);
  });

  it('a network failure is the error state', async () => {
    window.authFetch = vi.fn(async () => {
      throw new TypeError('network down');
    });
    window.eval(SCRIPT);
    await flush();
    expect(visible('knError')).toBe(true);
  });

  it('never shows raw keys, "0 words", due/fading copy or emoji', async () => {
    await boot({ summary: respond(200, withList()) });
    const page = document.body.textContent;
    expect(page).not.toMatch(/knowledge\.[a-z_]+\.[a-z_]/);
    expect(page).not.toMatch(/\b0 words\b/);
    expect(page.toLowerCase()).not.toMatch(/\bdue\b|fading|forgotten/);
    expect(page).not.toMatch(/\p{Extended_Pictographic}/u);
  });
});

describe('knowledge page: Pro card', () => {
  function enforced() {
    const s = full();
    s.detail = { level: 0, enforced: true, preview: false };
    return s;
  }

  it('shows the neutral preview note in shadow mode, with no upsell', async () => {
    await boot();
    const pro = text('knProTeaser');
    expect(pro).toContain('Word by word will be part of Pro when plans launch.');
    expect(pro).toContain(
      '251 words with their evidence · 10 missed recently · CSV and Anki export'
    );
    expect($('knProTeaser').querySelector('button')).toBeNull();
    expect(pro).not.toContain('Available with Pro');
  });

  it('enforced level 0 shows the Pro card with own counts and "Available with Pro"', async () => {
    await boot({ summary: respond(200, enforced()) });
    const pro = text('knProTeaser');
    expect(pro).toContain('Word by word — Pro');
    expect(pro).toContain('Available with Pro');
    expect($('knProTeaser').querySelector('button')).toBeNull();
    expect(pro).not.toContain('part of Pro when plans launch');
  });

  it('a button opens LinguaPaywall only when it exists', async () => {
    window.LinguaPaywall = { open: vi.fn() };
    await boot({ summary: respond(200, enforced()) });
    const btn = $('knProTeaser').querySelector('button');
    expect(btn.textContent).toBe('See what Pro includes');
    btn.click();
    expect(window.LinguaPaywall.open).toHaveBeenCalledWith({ reason: 'bkt_report_detail' });
  });

  it('omits zero clauses', async () => {
    const s = enforced();
    s.pro_teaser = {
      tracked_meanings: 4,
      missed_recent: null,
      missing_next_level: null,
      next_level: null,
    };
    await boot({ summary: respond(200, s) });
    expect(text('knProBody')).toContain('4 words with their evidence · CSV and Anki export');
    expect(text('knProBody')).not.toContain('missed recently');
  });

  it('Pro (level 1) gets no teaser card', async () => {
    const s = full();
    s.detail = { level: 1, enforced: false, preview: false };
    await boot({ summary: respond(200, s) });
    expect(visible('knProTeaser')).toBe(false);
  });
});

describe('knowledge page: next steps', () => {
  const suggestion = {
    test_id: 't1',
    slug: 'a-day-out',
    title: 'A <b>day</b> out',
    test_type: 'reading',
    unknown: 13,
    n: 50,
    unknown_share: 0.26,
  };
  const suggested = respond(200, { status: 'success', suggestion });
  const review = {
    key: 'knowledge.next.review_practice',
    href: '/session?mode=practice&extra=reviews',
    params: {},
  };
  const takeTest = { key: 'knowledge.next.take_test', href: '/tests', params: {} };

  it('renders the steps from the summary', async () => {
    await boot();
    const links = [...$('knNextBody').querySelectorAll('a')];
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      '/session?mode=practice&extra=reviews',
      '/tests',
    ]);
    expect(links[0].textContent).toBe('Review in Practice');
  });

  it('the focus level adds "learn new words", which opens it on New', async () => {
    await boot({ summary: respond(200, withList()) });
    expect(steps()[0]).toBe('knowledge.next.learn');
    const learn = $('knNextBody').firstElementChild;
    expect(learn.textContent).toBe('Learn 10 new N4 words');
    levels()[1].querySelector('.kn-node__head').click();
    learn.click();
    await flush();
    expect(levels()[1].querySelector('[aria-pressed="true"]').dataset.bucket).toBe('unseen');
  });

  it('puts the check first, then learn, then the prestudy suggestion', async () => {
    const s = withList();
    s.next_steps = [
      { key: 'knowledge.next.check', href: '/calibration', params: { n: 29 } },
      review,
      takeTest,
    ];
    await boot({ summary: respond(200, s), prestudy: suggested });
    expect(steps()).toEqual([
      'knowledge.next.check',
      'knowledge.next.learn',
      'knowledge.next.prestudy',
    ]);
    const pre = $('knNextBody').children[2];
    expect(pre.getAttribute('href')).toBe('/test/a-day-out/prestudy');
    // Database text is text, never markup.
    expect(pre.textContent).toBe(
      'Prepare for A <b>day</b> out: 13 of its 50 key words are new to you'
    );
    expect(pre.querySelector('b')).toBeNull();
  });

  it('a stale learner keeps "Do today\'s session" first', async () => {
    const s = full();
    s.stale_days = 40;
    s.next_steps = [
      { key: 'knowledge.next.session', href: '/session', params: {} },
      review,
      takeTest,
    ];
    await boot({ summary: respond(200, s), prestudy: suggested });
    expect(steps()).toEqual([
      'knowledge.next.session',
      'knowledge.next.prestudy',
      'knowledge.next.review_practice',
    ]);
  });

  it('a failed suggestion changes nothing', async () => {
    await boot({ prestudy: respond(500, { status: 'error' }) });
    expect(steps()).toEqual(['knowledge.next.review_practice', 'knowledge.next.take_test']);
  });
});
