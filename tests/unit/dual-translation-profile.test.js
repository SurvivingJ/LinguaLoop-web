/**
 * Unit tests for static/js/dual_translation_profile.js (the error profile page): one section
 * per study language, plain names and meanings, types seen once folded away, plain status and
 * trend words, and the detail loaded on first open (own mistakes with corrections, words to
 * learn, correct examples, sentences from the learner's tests). The markup is the real
 * template's content block; the script is evaluated and started by its DOMContentLoaded handler.
 */
import { describe, it, expect, beforeEach } from 'vitest';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const TEMPLATE = readFileSync(join(root, 'templates/dual_translation_profile.html'), 'utf8');
const SCRIPT = readFileSync(join(root, 'static/js/dual_translation_profile.js'), 'utf8');

function contentBlock() {
  const start = TEMPLATE.indexOf('{% block content %}') + '{% block content %}'.length;
  const end = TEMPLATE.indexOf('{% endblock %}', start);
  return TEMPLATE.slice(start, end);
}

const flush = () => new Promise((r) => setTimeout(r, 0));
const settle = async (n = 6) => {
  for (let i = 0; i < n; i++) await flush();
};
const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

const ENTRIES = [
  {
    subtype: 'word_choice',
    l1_language: 'en',
    l2_language: 'ja',
    count: 6,
    remediation_status: 'drilling',
    trend: { delta_pct: -40 },
    title: 'Wrong word',
    what: 'The word you used is not right here.',
    text_lang: 'en',
    word_level: true,
  },
  {
    subtype: 'tam',
    l1_language: 'en',
    l2_language: 'ja',
    count: 1,
    remediation_status: 'watching',
    trend: null,
    title: 'Past, present or ongoing',
    what: 'Wrong time.',
    text_lang: 'en',
    word_level: false,
  },
  {
    subtype: 'measure_word',
    l1_language: 'en',
    l2_language: 'zh',
    count: 2,
    remediation_status: 'watching',
    trend: { delta_pct: 10 },
    title: 'Measure words',
    what: 'Wrong measure word.',
    text_lang: 'en',
    word_level: true,
  },
  {
    subtype: 'omission',
    l1_language: 'en',
    l2_language: 'zh',
    count: 3,
    remediation_status: 'resolved',
    trend: null,
    title: 'Something left out',
    what: 'Missing.',
    text_lang: 'en',
    word_level: false,
  },
];

const DETAIL = {
  subtype: 'word_choice',
  l2: 'ja',
  title: 'Wrong word',
  what: 'x',
  tip: 'Learn these one by one.',
  lang: 'en',
  word_level: true,
  mistakes: [
    {
      learner_sentence: 'スキルを学ぶ。',
      learner_marks: [[0, 3]],
      corrected_sentence: '技法を学ぶ。',
      corrected_marks: [[0, 2]],
      missing: false,
      explanation: 'Use 技法 here.',
      times: 2,
    },
    {
      learner_sentence: '',
      learner_marks: [],
      corrected_sentence: 'この中の頭脳は。',
      corrected_marks: [],
      missing: true,
      explanation: null,
      times: 1,
    },
  ],
  words: [{ wrote: 'スキル', use: '技法', times: 2 }],
  examples: [
    {
      text: '駅までの道を教えてください。',
      marks: [[6, 9]],
      not: '駅までの道を習ってください。',
      gloss: 'Please tell me the way.',
      gloss_lang: 'en',
    },
  ],
  from_your_tests: [
    {
      text: '新しい技法を試す。',
      marks: [[3, 5]],
      gloss: 'Try a new technique.',
      gloss_lang: 'en',
    },
  ],
};

let calls;
let posts = [];
let detailOk;

async function boot(entries = ENTRIES) {
  document.body.innerHTML = contentBlock();
  calls = [];
  window.LinguaI18n = undefined;
  posts = [];
  window.authFetch = async (url, o) => {
    calls.push(url);
    if (o && o.method === 'POST') {
      posts.push({ url, body: JSON.parse(o.body) });
      return { ok: true, status: 200, json: async () => ({}) };
    }
    if (url === '/api/dual-translation/profile') {
      return { ok: true, status: 200, json: async () => ({ entries }) };
    }
    if (!detailOk) return { ok: false, status: 500, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => DETAIL };
  };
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
  await settle(4);
}

async function open(card) {
  card.open = true;
  card.dispatchEvent(new Event('toggle'));
  await settle();
}

beforeEach(() => {
  detailOk = true;
});

describe('error profile list', () => {
  it('groups by study language with plain names, meanings and words, never a score', async () => {
    await boot();
    expect($$('#dtpActiveList .dtp-lang').map((s) => s.dataset.l2)).toEqual(['ja', 'zh']);
    expect($$('.dtp-lang-name').map((h) => h.textContent)).toEqual(['Japanese', 'Chinese']);
    const first = $('.dtp-lang[data-l2="ja"] .dtp-type');
    expect(first.querySelector('.dtp-subtype').textContent).toBe('Wrong word');
    expect(first.querySelector('.dtp-what').textContent).toBe(
      'The word you used is not right here.'
    );
    expect(first.querySelector('.dtp-meta').textContent).toBe(
      '6 times recently · Fewer than before'
    );
    expect(first.querySelector('.dtp-status').textContent).toBe('In your practice');
    expect(document.body.textContent).not.toContain('%');
  });

  it('folds types seen once and lists sorted ones last, with their language', async () => {
    await boot();
    const once = $('.dtp-lang[data-l2="ja"] .dtp-once');
    expect(once.querySelector('summary').textContent).toBe('Seen once (1)');
    expect(once.querySelector('.dtp-subtype').textContent).toBe('Past, present or ongoing');
    expect(once.querySelector('.dtp-meta').textContent).toBe('Once recently');
    const sorted = $('#dtpResolvedList .dtp-type');
    expect(sorted.querySelector('.dtp-subtype').textContent).toBe('Something left out');
    expect(sorted.querySelector('.dtp-meta').textContent).toContain('Chinese');
    expect($('#dtpResolvedBanner').textContent).toContain('1 sorted');
  });

  it('a single study language has no language heading', async () => {
    await boot(ENTRIES.filter((e) => e.l2_language === 'ja'));
    expect($('.dtp-lang-name')).toBeNull();
  });

  it('escapes what it is given', async () => {
    await boot([{ ...ENTRIES[0], title: '<img src=x>' }]);
    expect($('.dtp-subtype img')).toBeNull();
    expect($('.dtp-subtype').textContent).toBe('<img src=x>');
  });
});

describe('opening a mistake type', () => {
  it('loads the detail once: mistakes, words, examples and test sentences', async () => {
    await boot();
    const card = $('.dtp-type[data-subtype="word_choice"]');
    await open(card);
    expect(calls).toContain('/api/dual-translation/profile/ja/word_choice');
    const box = card.querySelector('.dtp-detail');
    expect(box.querySelector('.dtp-tip').textContent).toContain('Learn these one by one.');

    const [first, missing] = box.querySelectorAll('.dtp-mistakes li');
    expect(first.querySelector('.dtp-mine del').textContent).toBe('スキル');
    expect(first.querySelector('.dtp-mine .dtp-tag').textContent).toContain('×2');
    expect(first.querySelector('.dtp-better b').textContent).toBe('技法');
    expect(first.querySelector('.dtp-sent').getAttribute('lang')).toBe('ja');
    expect(first.querySelector('.dtp-why').textContent).toBe('Use 技法 here.');
    expect(missing.querySelector('.dtp-mine')).toBeNull();
    expect(missing.querySelector('.dtp-tag').textContent).toBe('You left out');

    expect(box.querySelector('.dtp-words').textContent).toContain('スキル → 技法');
    const [ex, tests] = box.querySelectorAll('.dtp-examples');
    expect(ex.querySelector('b').textContent).toBe('教えて');
    expect(ex.querySelector('.dtp-gloss').textContent).toBe('Please tell me the way.');
    expect(ex.querySelector('.dtp-not s').textContent).toBe('駅までの道を習ってください。');
    expect(tests.querySelector('b').textContent).toBe('技法');

    const n = calls.length;
    card.open = false;
    card.dispatchEvent(new Event('toggle'));
    await open(card);
    expect(calls.length).toBe(n);
  });

  it('wrong words split into new and mixed-up; moving one saves the answer', async () => {
    const original = DETAIL.words;
    DETAIL.words = [
      { wrote: 'スキル', use: '技法', times: 2, error_ids: [7, 3], group: 'new' },
      { wrote: '習って', use: '教えて', times: 1, error_ids: [5], group: 'mixed' },
    ];
    try {
      await boot();
      const card = $('.dtp-type[data-subtype="word_choice"]');
      await open(card);
      expect(card.querySelector('.dtp-words--new').textContent).toContain('スキル → 技法');
      expect(card.querySelector('.dtp-words--mixed').textContent).toContain('習って → 教えて');
      const btn = card.querySelector('.dtp-words--new .dtp-move');
      expect(btn.textContent).toBe('I knew it, I mixed them up');
      posts.length = 0;
      btn.click();
      await settle();
      expect(posts).toEqual([
        { url: '/api/dual-translation/word-known', body: { error_ids: [7, 3], answer: 'mixed' } },
      ]);
      expect(card.querySelector('.dtp-words--new')).toBeNull();
      expect(card.querySelectorAll('.dtp-words--mixed li').length).toBe(2);
    } finally {
      DETAIL.words = original;
    }
  });

  it('a failed load offers a retry that loads it', async () => {
    detailOk = false;
    await boot();
    const card = $('.dtp-type[data-subtype="tam"]');
    await open(card);
    const retry = card.querySelector('.dtp-retry');
    expect(retry.textContent).toContain('Try again');
    detailOk = true;
    retry.click();
    await settle();
    expect(card.querySelector('.dtp-mistakes')).not.toBeNull();
  });
});
