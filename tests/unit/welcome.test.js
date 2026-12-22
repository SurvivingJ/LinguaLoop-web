/** static/js/pages/onboarding.js: the welcome steps (wiki/features/welcome-flow.tech.md, TASK-1365). */
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const read = (p) => readFileSync(join(process.cwd(), p), 'utf8');
const REGISTRY = read('static/js/language-registry.js');
const SCRIPT = read('static/js/pages/onboarding.js');
const EN = JSON.parse(read('static/i18n/en.json'));
const MARKUP = read('templates/onboarding.html')
  .split('{% block content %}')[1]
  .split('{% endblock %}')[0]
  .replace(/\{#[\s\S]*?#\}/g, '')
  .replace("{{ url_for('study_session_page') }}", '/session')
  .replace("{{ url_for('placement_page') }}", '/placement');

const template = (id, minutes, practice) => ({
  template_id: id,
  daily_minutes: minutes,
  practice_total_minutes: practice,
  weekly_test_counts: {
    reading: 6,
    listening: 5,
    dictation: 2,
    pinyin: 1,
    classifier_drill: 1,
    flashcards: 7,
    dual_translation: 2,
  },
});
const ZH = {
  status: 'success',
  levels: [
    { code: 'hsk1', label: 'HSK 1', words: 300 },
    { code: 'hsk2', label: 'HSK 2', words: 500 },
    { code: 'hsk3', label: 'HSK 3', words: 1000 },
  ],
  modules: [
    'reading',
    'listening',
    'dictation',
    'pinyin',
    'classifier_drill',
    'flashcards',
    'dual_translation',
    'practice',
  ],
  templates: [template(101, 30, 90), template(102, 45, 135), template(103, 60, 180)],
  minutes_per_slot: {
    reading: 6,
    listening: 5,
    dictation: 6,
    pinyin: 4,
    classifier_drill: 4,
    flashcards: 0.33,
    dual_translation: 1.99,
  },
  placement_ready: true,
};

const $ = (sel) => document.querySelector(sel);
const click = (sel) => $(sel).click();
const settle = () => new Promise((r) => setTimeout(r, 0));
const reply = (data, ok = true) => ({ ok, status: ok ? 200 : 500, json: async () => data });
let posts, saveReply, optionsReply;

function t(key, params) {
  let text = EN[key] === undefined ? key : EN[key];
  Object.keys(params || {}).forEach((k) => (text = text.replaceAll('{' + k + '}', params[k])));
  return text;
}

async function mount(ui = 'en') {
  localStorage.clear();
  sessionStorage.clear();
  document.body.innerHTML = MARKUP;
  posts = [];
  saveReply = () => reply({ status: 'success', next: 'placement', definition_language_id: 2 });
  optionsReply = () => reply(ZH);
  window.LinguaI18n = { t, init: async () => {}, currentLanguage: () => ui };
  window.authFetch = vi.fn(async (url, init) => {
    if (init && init.method === 'POST') {
      posts.push([url, JSON.parse(init.body)]);
      return saveReply();
    }
    return optionsReply(url);
  });
  window.eval(REGISTRY);
  window.eval(SCRIPT);
  window.LinguaWelcome.navigate = vi.fn();
  await settle();
}

async function toLevels(id = 1) {
  click('#wl-lang-' + id);
  click('#wlNext');
  await settle();
}
async function toReady(level) {
  await toLevels();
  click('#wl-level-' + level);
  for (let i = 0; i < 3; i++) click('#wlNext');
}
const wentTo = () => window.LinguaWelcome.navigate.mock.calls.map((c) => c[0]);

describe('dayPlan', () => {
  const sum = (plan) => Object.values(plan).reduce((a, b) => a + b, 0);
  beforeEach(() => mount());

  it('adds up to the daily time for every length and any one skill off', () => {
    for (let m = 10; m <= 120; m += 5) {
      expect(sum(window.LinguaWelcome.dayPlan(ZH, m, []))).toBe(m);
      ZH.modules.forEach((off) => {
        const plan = window.LinguaWelcome.dayPlan(ZH, m, [off]);
        expect(plan[off]).toBeUndefined();
        expect(sum(plan)).toBe(m);
      });
    }
  });

  it('keeps flashcards fixed while the others share the freed time', () => {
    const all = window.LinguaWelcome.dayPlan(ZH, 30, []);
    const less = window.LinguaWelcome.dayPlan(ZH, 30, ['practice']);
    expect(less.flashcards).toBe(all.flashcards);
    expect(less.reading).toBeGreaterThan(all.reading);
  });

  it('picks the template the server picks', () => {
    const days = [10, 30, 44, 45, 120].map(
      (m) => window.LinguaWelcome.pickTemplate(ZH.templates, m).daily_minutes
    );
    expect(days).toEqual([30, 30, 30, 45, 60]);
  });
});

describe('the steps', () => {
  beforeEach(() => mount());

  it('needs a language and a level, and starts each step at its heading', async () => {
    expect($('#wlNext').disabled).toBe(true);
    expect($('#wlBack').hidden).toBe(true);
    await toLevels();
    expect($('#wlTitle').textContent).toBe('How much Chinese do you have?');
    expect(document.activeElement.id).toBe('wlTitle');
    expect($('#wlNext').disabled).toBe(true);
    click('#wl-level-hsk2');
    expect($('#wlNext').disabled).toBe(false);
  });

  it('never offers the study language as the learner’s own', async () => {
    expect($('#wl-native-2').getAttribute('aria-checked')).toBe('true');
    click('#wl-lang-2');
    expect($('#wl-native-2')).toBeNull();
    expect($('#wl-native-0').getAttribute('aria-checked')).toBe('true');
  });

  it('forgets the level and skills when the language changes, not when it stays', async () => {
    await toReady('hsk2');
    for (let i = 0; i < 4; i++) click('#wlBack');
    click('#wl-lang-1');
    click('#wlNext');
    expect($('#wl-level-hsk2').getAttribute('aria-checked')).toBe('true');
    click('#wlBack');
    click('#wl-lang-3');
    click('#wlNext');
    await settle();
    expect($('#wlStep [aria-checked="true"]')).toBeNull();
  });

  it('moves the choice with the arrow keys', async () => {
    await toLevels();
    $('#wl-level-hsk1').focus();
    $('#wl-level-hsk1').dispatchEvent(
      new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true })
    );
    expect($('#wl-level-hsk2').getAttribute('aria-checked')).toBe('true');
    expect(document.activeElement.id).toBe('wl-level-hsk2');
    expect($('#wl-level-hsk2').tabIndex).toBe(0);
    expect($('#wl-level-hsk1').tabIndex).toBe(-1);
  });

  it('converts an older HSK level', async () => {
    await toLevels();
    click('#wl-old-4');
    expect($('#wl-level-hsk3').getAttribute('aria-checked')).toBe('true');
  });

  it('turns skills off with the word Off, but never the last one', async () => {
    await toLevels();
    click('#wl-level-new');
    click('#wlNext');
    click('#wlNext');
    ZH.modules.forEach((m) => click('#wl-skill-' + m));
    expect($('#wl-skill-reading').textContent).toContain('Off');
    expect(document.querySelectorAll('.wl-stamp[aria-checked="true"]').length).toBe(1);
    const last = $('.wl-stamp[aria-checked="true"]');
    expect(last.getAttribute('aria-disabled')).toBe('true');
    expect($('#wlSkillNote').textContent).toBe('At least one skill has to stay on.');
    // Only vocabulary review was left, so "no sound" turns the others back on.
    click('#wl-skill-listening');
    click('#wl-skill-practice');
    click('#wlQuiet');
    expect($('#wl-skill-listening').getAttribute('aria-checked')).toBe('false');
    expect(document.querySelectorAll('.wl-stamp[aria-checked="true"]').length).toBe(6);
  });

  it('shows a failed load and tries again', async () => {
    optionsReply = () => reply({ status: 'error' }, false);
    await toLevels();
    expect($('#wlError').textContent).toContain('Please try again');
    expect($('#wlTitle').textContent).toContain('Welcome');
    optionsReply = () => reply(ZH);
    click('#wlNext');
    await settle();
    expect($('#wl-level-hsk1')).not.toBeNull();
  });
});

describe('the stamps of each language', () => {
  beforeEach(() => mount());
  const toSkills = async (id, modules) => {
    optionsReply = () => reply({ ...ZH, modules });
    await toLevels(id);
    click('#wl-level-unsure');
    click('#wlNext');
    click('#wlNext');
  };
  const art = (m) => $(`#wl-skill-${m} i`);

  it('Chinese and Japanese show a character', async () => {
    await toSkills(1, ZH.modules);
    expect($('.wl-stamps--zh')).not.toBeNull();
    ZH.modules.forEach((m) => expect(art(m).textContent).not.toBe(''));
    await mount();
    await toSkills(3, ['reading', 'pitch_accent', 'practice']);
    expect($('.wl-stamps--ja')).not.toBeNull();
    expect(art('pitch_accent').textContent).toBe('調');
  });

  it('English shows a postage stamp worth its minutes, and only its outline when off', async () => {
    const en = ['reading', 'listening', 'dictation', 'flashcards', 'dual_translation', 'practice'];
    await toSkills(2, en);
    en.forEach((m) => expect(art(m).querySelector('.wl-post__pic')).not.toBeNull());
    const minutes = parseInt($('#wl-skill-reading small').textContent, 10);
    expect(art('reading').querySelector('.wl-post__value').textContent).toBe(String(minutes));
    click('#wl-skill-reading');
    expect(art('reading').querySelector('.wl-post__edge.is-off')).not.toBeNull();
    expect(art('reading').querySelector('.wl-post__value')).toBeNull();
    expect($('#wl-skill-reading').textContent).toContain('Off');
  });
});

describe('saving', () => {
  beforeEach(() => mount());

  it('sends every answer, remembers them here and opens the word check', async () => {
    await toLevels();
    click('#wl-level-hsk3');
    click('#wlNext');
    click('#wl-min-45');
    click('#wlNext');
    click('#wlQuiet');
    click('#wlNext');
    expect($('#wlTitle').textContent).toBe('Now a word check, starting around HSK 3');
    localStorage.setItem('user_data', JSON.stringify({ hasSeenWelcome: false }));
    click('#wlNext');
    await settle();
    expect(posts).toEqual([
      [
        '/api/welcome',
        {
          language_id: 1,
          native_language_id: 2,
          stated_level: 'hsk3',
          daily_minutes: 45,
          excluded_modules: ['listening', 'dictation'],
          definition_language_id: 2,
        },
      ],
    ]);
    expect(wentTo()).toEqual(['/placement?lang=1&def=2&from=welcome']);
    expect(localStorage.getItem('selectedLanguageId')).toBe('1');
    expect(localStorage.getItem('nativeLanguagePromptDone')).toBe('1');
    expect(JSON.parse(localStorage.getItem('user_data')).hasSeenWelcome).toBe(true);
  });

  it('"Skip" saves the plan and opens the session', async () => {
    await toReady('hsk1');
    click('#wlSkip');
    await settle();
    expect(posts.length).toBe(1);
    expect(wentTo()).toEqual(['/session']);
  });

  it('brand new has no word check', async () => {
    saveReply = () => reply({ status: 'success', next: 'session', definition_language_id: null });
    await toReady('new');
    expect($('#wlSkip')).toBeNull();
    expect($('#wlNext').textContent).toBe('Start today’s session');
    click('#wlNext');
    await settle();
    expect(posts[0][1].stated_level).toBe('new');
    expect(wentTo()).toEqual(['/session']);
  });

  it('"Other" is saved as no native language', async () => {
    click('#wl-native-0');
    await toReady('unsure');
    expect($('#wlTitle').textContent).toBe('Now a short word check');
    click('#wlNext');
    await settle();
    expect(posts[0][1].native_language_id).toBeNull();
  });

  it('a failed save keeps the answers and can be repeated', async () => {
    saveReply = () => reply({ status: 'error' }, false);
    await toReady('hsk2');
    click('#wlNext');
    click('#wlNext'); // a second press while saving does nothing
    await settle();
    expect(posts.length).toBe(1);
    expect($('#wlError').getAttribute('role')).toBe('alert');
    expect($('.wl-sum').textContent).toContain('HSK 2');
    expect(wentTo()).toEqual([]);
    expect(localStorage.getItem('selectedLanguageId')).toBeNull();
    saveReply = () => reply({ status: 'success', next: 'placement', definition_language_id: 2 });
    click('#wlNext');
    await settle();
    expect(wentTo().length).toBe(1);
  });
});
