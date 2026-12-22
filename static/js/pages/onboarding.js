/* Welcome steps (/welcome) — wiki/features/welcome-flow.tech.md, ADR-087.

   Languages → level → daily time → skills → ready. Nothing is stored until the
   last step, where one POST /api/welcome saves every answer; then the learner
   goes to the word check (/placement) or, when brand new or skipping it, to
   the daily session. What a language offers (levels, skills, templates) comes
   from GET /api/welcome/options. */
(function () {
  'use strict';

  const LANGS = window.LinguaLanguages;
  const LANG_CODE = LANGS.idToCode();
  const CODE_TO_ID = LANGS.codeToId();
  const READY = 4;
  const SOUND_SKILLS = ['listening', 'dictation'];
  const SCALE = { zh: 'HSK', ja: 'JLPT', en: 'CEFR' };
  // The older six-level HSK to today's levels, by number of words.
  const OLD_HSK = { 1: 'hsk1', 2: 'hsk1', 3: 'hsk2', 4: 'hsk3', 5: 'hsk4', 6: 'hsk5' };
  // What each skill's stamp shows. Chinese: a character on a square red seal;
  // Japanese: a character on a round purple seal (murasaki, as the seal
  // calendar); English: a picture on a postage stamp, a colour per skill
  // (prototype wiki/demos/welcome-stamp-ideas.html).
  const STAMP = {
    zh: {
      reading: '读',
      listening: '听',
      dictation: '写',
      pinyin: '音',
      classifier_drill: '量',
      flashcards: '卡',
      dual_translation: '译',
      practice: '复',
    },
    ja: {
      reading: '読',
      listening: '聴',
      dictation: '書',
      pitch_accent: '調',
      flashcards: '札',
      dual_translation: '訳',
      practice: '復',
    },
  };
  const CARD_STAMP = {
    zh: ['中', '级', '时', '技'],
    ja: ['日', '級', '時', '技'],
    en: ['En', '✓', '✓', '✓'],
  };

  // Line pictures around 0,0, about 40 units wide.
  const POSTAGE = {
    reading: [
      '#1f4e79',
      'M0-12C-7-17-16-17-21-14V13C-16 10-7 10 0 15C7 10 16 10 21 13V-14C16-17 7-17 0-12ZV15',
    ],
    listening: [
      '#2f6b4f',
      'M-11-3C-11-23 15-22 14-3C14 6 5 8 4 14C2 22-9 20-9 12M-3-3C-3-11 7-11 7-3C7 2 0 1 1 7',
    ],
    dictation: ['#8e2a2a', 'M-17 18L-13 5L10-18L18-10L-5 13ZM-13 5L-5 13M4-12L12-4'],
    flashcards: [
      '#a85a12',
      'M-8-13L12-18L19 9L14 10M-15-11H5Q8-11 8-8V15Q8 18 5 18H-15Q-18 18-18 15V-8Q-18-11-15-11ZM-11-2H1M-11 5H-3',
    ],
    dual_translation: ['#5b3a78', 'M-19-7H17L8-16M19 8H-17L-8 17'],
    practice: ['#1d6a72', 'M15-9A17 17 0 1 0 17 5M17-19V-8H6'],
  };
  // The outline of a postage stamp: half-round bites on every side of 80 x 96.
  const PERFORATED = (function () {
    const corners = [
      [10, 2, 1, 0, 8, 10],
      [90, 2, 0, 1, 10, 9.6],
      [90, 98, -1, 0, 8, 10],
      [10, 98, 0, -1, 10, 9.6],
    ];
    const r = 3.2;
    let d = 'M10 2';
    corners.forEach(function (c) {
      for (let i = 0; i < c[4]; i++) {
        const mid = c[5] * (i + 0.5);
        const at = function (dist) {
          return `${(c[0] + c[2] * dist).toFixed(1)} ${(c[1] + c[3] * dist).toFixed(1)}`;
        };
        d += `L${at(mid - r)}A${r} ${r} 0 0 0 ${at(mid + r)}`;
      }
      d += `L${c[0] + c[2] * c[4] * c[5]} ${c[1] + c[3] * c[4] * c[5]}`;
    });
    return d + 'Z';
  })();

  // `inside` is SVG drawn on the coloured field; without a colour only the
  // outline is left (a skill that is off).
  function postageStamp(color, inside) {
    return (
      `<svg class="wl-post" viewBox="0 0 100 100"><path class="wl-post__edge${color ? '' : ' is-off'}" d="${PERFORATED}"/>` +
      (color
        ? `<rect x="18" y="10" width="64" height="80" fill="${color}"/><rect class="wl-post__line" x="21.5" y="13.5" width="57" height="73"/>`
        : '') +
      `${inside}</svg>`
    );
  }
  // The value on a skill's stamp is its minutes a day.
  function skillPostage(m, on, minutes) {
    const art = POSTAGE[m];
    if (!art) return '';
    return postageStamp(
      on ? art[0] : '',
      `<path class="wl-post__pic" transform="translate(50 ${on ? 45 : 50}) scale(1.08)" d="${art[1]}"/>` +
        (on ? `<text class="wl-post__value" x="50" y="81">${minutes || '½'}</text>` : '')
    );
  }
  function cardStamp(lang, i) {
    if (lang !== 'en') return CARD_STAMP[lang][i];
    const color = Object.values(POSTAGE)[i][0];
    return postageStamp(
      color,
      `<text class="wl-post__mark" x="50" y="63">${CARD_STAMP.en[i]}</text>`
    );
  }

  // ------------------------------------------------------------------
  // Pure helpers (also on window.LinguaWelcome for the unit tests)
  // ------------------------------------------------------------------

  // As services/welcome.pick_template: the largest that fits, else the smallest.
  function pickTemplate(templates, minutes) {
    const byDay = templates.slice().sort(function (a, b) {
      return a.daily_minutes - b.daily_minutes;
    });
    const fitting = byDay.filter(function (t) {
      return t.daily_minutes <= minutes;
    });
    return fitting.length ? fitting[fitting.length - 1] : byDay[0];
  }

  // Whole minutes a day per skill that is on, adding up to `minutes`. As the
  // planner (apply_module_exclusions): flashcards keep their own short round,
  // the other skills share the rest in the template's proportions.
  function dayPlan(options, minutes, off) {
    const template = pickTemplate(options.templates, minutes);
    const on = options.modules.filter(function (m) {
      return off.indexOf(m) < 0;
    });
    const out = {};
    let left = minutes;
    if (on.indexOf('flashcards') >= 0) {
      const week =
        (template.weekly_test_counts.flashcards || 0) * (options.minutes_per_slot.flashcards || 0);
      out.flashcards = Math.min(minutes, Math.max(1, Math.round(week / 7)));
      left -= out.flashcards;
    }
    const shares = on
      .filter(function (m) {
        return m !== 'flashcards';
      })
      .map(function (m) {
        const week =
          m === 'practice'
            ? template.practice_total_minutes
            : (template.weekly_test_counts[m] || 0) * (options.minutes_per_slot[m] || 0);
        return { m: m, week: week };
      });
    const total = shares.reduce(function (sum, s) {
      return sum + s.week;
    }, 0);
    if (!total) return out;
    let spare = left;
    shares.forEach(function (s) {
      const exact = (left * s.week) / total;
      out[s.m] = Math.floor(exact);
      s.rest = exact - out[s.m];
      spare -= out[s.m];
    });
    shares.sort(function (a, b) {
      return b.rest - a.rest;
    });
    for (let i = 0; i < spare; i++) out[shares[i].m] += 1;
    return out;
  }

  // As services/welcome.new_words_for.
  function newWords(minutes) {
    return Math.max(10, Math.floor(minutes / 6));
  }

  window.LinguaWelcome = { pickTemplate: pickTemplate, dayPlan: dayPlan, newWords: newWords };

  // ------------------------------------------------------------------
  // Page
  // ------------------------------------------------------------------

  const $ = function (id) {
    return document.getElementById(id);
  };
  const root = $('welcome');
  if (!root) return;

  const state = {
    step: 0,
    native: null, // a language id, or 0 for "Other"
    lang: null,
    level: null,
    minutes: 30,
    off: [],
    oldHskOpen: false,
    busy: false,
    error: null,
    stamped: 0,
  };
  const optionsByLang = {};

  function tr(key, params) {
    return window.LinguaI18n && window.LinguaI18n.t ? window.LinguaI18n.t(key, params) : key;
  }
  function w(key, params) {
    return esc(tr('welcome.' + key, params));
  }
  function esc(text) {
    return String(text).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function uiLocale() {
    const i18n = window.LinguaI18n;
    const cur = i18n && typeof i18n.currentLanguage === 'function' ? i18n.currentLanguage() : '';
    return String(cur || document.documentElement.lang || 'en').slice(0, 2);
  }
  function fmt(n) {
    return new Intl.NumberFormat(uiLocale()).format(n);
  }
  function duration(m) {
    const h = Math.floor(m / 60);
    if (!h) return tr('welcome.dur_min', { m: m });
    return m % 60 ? tr('welcome.dur_h_min', { h: h, m: m % 60 }) : tr('welcome.dur_h', { h: h });
  }

  function code() {
    return LANG_CODE[state.lang];
  }
  function languageName(c) {
    const name = tr('lang_select.name_' + (c || code()));
    // Language names are lower-case inside a Spanish sentence.
    return uiLocale() === 'es' ? name.toLowerCase() : name;
  }
  function options() {
    return optionsByLang[state.lang];
  }
  function isOn(m) {
    return state.off.indexOf(m) < 0;
  }
  function onlyOneOn() {
    return state.off.length === options().modules.length - 1;
  }
  function levelInfo() {
    return options().levels.find(function (l) {
      return l.code === state.level;
    });
  }
  function levelText() {
    if (!state.level) return '';
    const info = levelInfo();
    return info ? info.label : tr('welcome.' + state.level);
  }
  function hasCheck() {
    return state.level !== 'new' && options().placement_ready;
  }
  function moduleName(m) {
    return tr('study_plan.modules.' + m);
  }

  // ---- steps -------------------------------------------------------

  function head(title, sub) {
    return (
      '<header class="wl-head"><h1 class="ld-h1 wl-h1" id="wlTitle" tabindex="-1">' +
      title +
      '</h1>' +
      (sub ? '<p class="ld-muted">' + sub + '</p>' : '') +
      '</header>'
    );
  }
  function radio(id, on, act, cls, body) {
    return (
      `<button type="button" id="${id}" class="${cls}" role="radio" aria-checked="${on}" ` +
      `data-act="${act}">${body}</button>`
    );
  }

  function languagesStep() {
    const study = Object.keys(LANG_CODE).map(Number);
    const native = study
      .filter(function (id) {
        return id !== state.lang;
      })
      .concat(0);
    return (
      head(w('lang_title'), w('lang_sub')) +
      `<div class="wl-tiles" role="radiogroup" aria-labelledby="wlTitle">` +
      study
        .map(function (id) {
          const c = LANG_CODE[id];
          return radio(
            'wl-lang-' + id,
            state.lang === id,
            'lang:' + id,
            'wl-tile',
            `<b lang="${c}">${esc(LANGS.find(c).nativeName)}</b><small>${esc(tr('lang_select.name_' + c))}</small>`
          );
        })
        .join('') +
      `</div><div class="wl-native"><h2 class="wl-h2" id="wlNative">${w('native_title')}</h2>` +
      `<p class="ld-muted wl-small">${w('native_hint')}</p>` +
      `<div class="wl-chips" role="radiogroup" aria-labelledby="wlNative">` +
      native
        .map(function (id) {
          const label = id
            ? `<span lang="${LANG_CODE[id]}">${esc(LANGS.find(LANG_CODE[id]).nativeName)}</span>`
            : w('native_other');
          return radio(
            'wl-native-' + id,
            state.native === id,
            'native:' + id,
            'ld-chip wl-chip',
            label
          );
        })
        .join('') +
      '</div></div>'
    );
  }

  function levelStep() {
    const plain = function (key) {
      return radio(
        'wl-level-' + key,
        state.level === key,
        'level:' + key,
        'wl-row wl-row--plain',
        `<span><b>${w(key)}</b><small>${w(key + '_hint')}</small></span>`
      );
    };
    let html =
      head(
        w('level_title', { language: languageName() }),
        w('level_sub', { scale: SCALE[code()] })
      ) +
      '<div class="wl-list" role="radiogroup" aria-labelledby="wlTitle">' +
      plain('new') +
      options()
        .levels.map(function (l) {
          return radio(
            'wl-level-' + l.code,
            state.level === l.code,
            'level:' + l.code,
            'wl-row',
            `<b>${esc(l.label)}</b><span>${w('can_' + l.code)}</span>` +
              (l.words ? `<small>${w('words', { n: fmt(l.words) })}</small>` : '')
          );
        })
        .join('') +
      plain('unsure') +
      '</div>';
    if (code() === 'zh') {
      html +=
        `<details class="wl-old" id="wlOld"${state.oldHskOpen ? ' open' : ''}><summary>${w('old_hsk')}</summary>` +
        `<p class="ld-muted wl-small">${w('old_hsk_hint')}</p><div class="wl-chips">` +
        Object.keys(OLD_HSK)
          .map(function (n) {
            return `<button type="button" class="ld-chip wl-chip" id="wl-old-${n}" data-act="level:${OLD_HSK[n]}">${w('old_hsk_level', { n: n })}</button>`;
          })
          .join('') +
        '</div></details>';
    }
    return html;
  }

  function timeNote() {
    return w('time_note', { week: duration(state.minutes * 7), words: newWords(state.minutes) });
  }

  function timeStep() {
    return (
      head(w('time_title'), w('time_sub')) +
      `<p class="wl-mins"><b id="wlMinutes">${state.minutes}</b><span>${w('minutes')}</span></p>` +
      `<input type="range" class="wl-range" id="wlRange" min="10" max="120" step="5" value="${state.minutes}" aria-label="${w('minutes_aria')}">` +
      `<div class="wl-quick" role="group" aria-label="${w('common_aria')}">` +
      [15, 30, 45, 60]
        .map(function (m) {
          return `<button type="button" class="ld-chip wl-chip" id="wl-min-${m}" aria-pressed="${state.minutes === m}" data-act="minutes:${m}">${m}</button>`;
        })
        .join('') +
      `</div><p class="ld-note" id="wlTimeNote">${timeNote()}</p>`
    );
  }

  function skillsStep() {
    const plan = dayPlan(options(), state.minutes, state.off);
    const quiet = SOUND_SKILLS.every(function (m) {
      return !isOn(m);
    });
    let note = 'skills_note';
    if (onlyOneOn()) note = 'last_on';
    else if (!isOn('practice')) note = 'vocab_off_note';
    return (
      head(w('skills_title'), w('skills_sub', { time: duration(state.minutes) })) +
      `<div><button type="button" class="ld-chip wl-chip" id="wlQuiet" data-act="quiet" aria-pressed="${quiet}">${w('no_sound')}</button></div>` +
      `<div class="wl-stamps wl-stamps--${code()}">` +
      options()
        .modules.map(function (m) {
          const on = isOn(m);
          let time = w('off');
          if (on) time = plan[m] ? esc(duration(plan[m])) : w('under_min');
          return (
            `<button type="button" class="wl-stamp" id="wl-skill-${m}" role="switch" aria-checked="${on}"` +
            `${on && onlyOneOn() ? ' aria-disabled="true"' : ''} data-act="skill:${m}">` +
            `<i lang="${code()}" aria-hidden="true">${code() === 'en' ? skillPostage(m, on, plan[m]) : STAMP[code()][m] || ''}</i>` +
            `<span>${esc(moduleName(m))}<small>${time}</small></span></button>`
          );
        })
        .join('') +
      `</div><p class="ld-note" id="wlSkillNote" role="status">${w(note)}</p>`
    );
  }

  function summary() {
    const off = state.off.map(moduleName).join(', ');
    return (
      '<dl class="wl-sum ld-card">' +
      [
        [w('sum_level'), esc(levelText())],
        [w('sum_day'), esc(duration(state.minutes))],
        [w('sum_new'), w('sum_new_value', { n: newWords(state.minutes) })],
        [w('sum_off'), off ? esc(off) : w('sum_none')],
      ]
        .map(function (r) {
          return `<div><dt>${r[0]}</dt><dd>${r[1]}</dd></div>`;
        })
        .join('') +
      '</dl>'
    );
  }

  function readyStep() {
    if (!hasCheck()) {
      const sub = state.level === 'new' ? 'ready_new_sub' : 'ready_none_sub';
      return head(w('ready_title', { language: languageName() }), w(sub)) + summary();
    }
    const info = levelInfo();
    // Languages with a reading part take longer (as placement.js).
    const reading = LANGS.hasFeature(code(), 'pronunciation_calibration');
    const steps = [
      reading ? 'check_1_reading' : 'check_1',
      info ? 'check_2' : 'check_2_unsure',
      'check_3',
    ];
    return (
      head(
        info ? w('check_title', { level: info.label }) : w('check_title_unsure'),
        w('check_sub', { n: reading ? 7 : 5 })
      ) +
      '<ol class="wl-steps">' +
      steps
        .map(function (key, i) {
          return `<li><span class="ld-seal" aria-hidden="true">${i + 1}</span><span>${w(key)}</span></li>`;
        })
        .join('') +
      '</ol>' +
      summary()
    );
  }

  const STEPS = [languagesStep, levelStep, timeStep, skillsStep, readyStep];

  // ---- frame -------------------------------------------------------

  function drawSide() {
    const total = options() ? options().modules.length : 0;
    const rows = [
      [w('card_language'), state.lang ? esc(languageName()) : ''],
      [w('sum_level'), options() ? esc(levelText()) : ''],
      [w('sum_day'), esc(duration(state.minutes))],
      [w('card_skills'), w('card_skills_value', { n: total - state.off.length, total: total })],
    ];
    $('wlSide').innerHTML =
      `<p class="wl-brand">LinguaDojo</p><div class="wl-card wl-card--${code() || 'none'}"><p class="wl-card__title">${w('card_title')}</p>` +
      rows
        .map(function (r, i) {
          const done = state.step > i;
          const cls = done ? (state.stamped <= i ? ' is-new' : '') : ' is-empty';
          return `<div class="wl-card__row"><span>${r[0]}</span><b>${done ? r[1] : ''}</b><i class="wl-card__stamp${cls}">${done ? cardStamp(code(), i) : ''}</i></div>`;
        })
        .join('') +
      `</div><p class="wl-side__note">${w('card_note')}</p>`;
    state.stamped = state.step;
  }

  function drawTop() {
    $('wlBack').hidden = state.step === 0;
    $('wlBack').disabled = state.busy;
    const prog = $('wlProg');
    prog.setAttribute('aria-label', tr('welcome.progress', { n: state.step + 1 }));
    prog.innerHTML = STEPS.map(function (_, i) {
      return `<i${i <= state.step ? ' class="is-on"' : ''}></i>`;
    }).join('');
  }

  function canContinue() {
    if (state.busy) return false;
    if (state.step === 0) return !!state.lang;
    if (state.step === 1) return !!state.level;
    return true;
  }

  function drawDock() {
    let label = 'continue';
    if (state.busy) label = state.step === READY ? 'saving' : 'loading';
    else if (state.step === READY) label = hasCheck() ? 'start_check' : 'start_session';
    $('wlDock').innerHTML =
      '<div class="wl-dock__in">' +
      (state.error
        ? `<p class="ld-note ld-note--bad" id="wlError" role="alert">${w(state.error)}</p>`
        : '') +
      `<button type="button" class="ld-btn ld-btn--block" id="wlNext" data-act="next"${canContinue() ? '' : ' disabled'}>${w(label)}</button>` +
      (state.step === READY && hasCheck()
        ? `<button type="button" class="ld-link ld-link--quiet" id="wlSkip" data-act="skip"${state.busy ? ' disabled' : ''}>${w('skip')}</button>`
        : '') +
      '</div>';
  }

  // One tab stop per radio group: the chosen radio, else the first.
  function setTabStops() {
    $('wlStep')
      .querySelectorAll('[role="radiogroup"]')
      .forEach(function (group) {
        const radios = Array.from(group.querySelectorAll('[role="radio"]'));
        const current =
          radios.find(function (r) {
            return r.getAttribute('aria-checked') === 'true';
          }) || radios[0];
        radios.forEach(function (r) {
          r.tabIndex = r === current ? 0 : -1;
        });
      });
  }

  // Redraws keep the keyboard on the same control; a new step starts at its heading.
  function draw(newStep) {
    const focused = document.activeElement ? document.activeElement.id : '';
    $('wlStep').innerHTML = STEPS[state.step]();
    setTabStops();
    drawTop();
    drawDock();
    drawSide();
    if (newStep) {
      $('wlStage').scrollTop = 0;
      $('wlTitle').focus({ preventScroll: true });
    } else if (focused && $(focused)) {
      $(focused).focus({ preventScroll: true });
    }
  }

  function goTo(step) {
    state.step = step;
    state.error = null;
    draw(true);
  }

  // ---- network -----------------------------------------------------

  async function request(path, init) {
    const res = await window.authFetch(path, init);
    const data = await res.json();
    if (!res.ok || !data || data.status === 'error') throw new Error('HTTP ' + res.status);
    return data;
  }

  // The meanings of the word check: the interface language, as placement.js.
  function definitionLanguageId() {
    return CODE_TO_ID[uiLocale()] || CODE_TO_ID.en;
  }

  async function leaveLanguages() {
    if (!options()) {
      const lang = state.lang;
      state.busy = true;
      state.error = null;
      draw(false);
      try {
        optionsByLang[lang] = await request(
          `/api/welcome/options?language_id=${lang}&definition_language_id=${definitionLanguageId()}`
        );
      } catch (err) {
        console.error('welcome options failed:', err);
        state.error = 'load_failed';
      }
      state.busy = false;
    }
    if (state.error || !options()) return draw(false);
    return goTo(1);
  }

  // What the rest of the app reads in the browser about the study language and
  // the welcome (login.js, base.js, native-language-prompt.js).
  function rememberLocally() {
    try {
      localStorage.setItem('selectedLanguageId', String(state.lang));
      localStorage.removeItem('selectedLanguage');
      localStorage.setItem('nativeLanguagePromptDone', '1');
      const store = sessionStorage.getItem('user_data') ? sessionStorage : localStorage;
      const user = JSON.parse(store.getItem('user_data') || 'null');
      if (user) {
        user.hasSeenWelcome = true;
        store.setItem('user_data', JSON.stringify(user));
      }
    } catch {
      /* storage blocked: the server has everything */
    }
    if (window.LinguaStudyLang) window.LinguaStudyLang.set(state.lang);
    if (window.LinguaLangSheet) window.LinguaLangSheet.remember(state.lang);
  }

  function open(url) {
    window.LinguaWelcome.navigate(url);
  }
  window.LinguaWelcome.navigate = function (url) {
    window.location.assign(url);
  };

  async function save(skipCheck) {
    state.busy = true;
    state.error = null;
    draw(false);
    let saved;
    try {
      saved = await request('/api/welcome', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          language_id: state.lang,
          native_language_id: state.native || null,
          stated_level: state.level,
          daily_minutes: state.minutes,
          excluded_modules: state.off,
          definition_language_id: definitionLanguageId(),
        }),
      });
    } catch (err) {
      console.error('welcome save failed:', err);
      state.busy = false;
      state.error = 'save_failed';
      return draw(false);
    }
    rememberLocally();
    if (saved.next === 'placement' && !skipCheck) {
      return open(
        `${root.dataset.placementUrl}?lang=${state.lang}&def=${saved.definition_language_id}&from=welcome`
      );
    }
    return open(root.dataset.sessionUrl);
  }

  // ---- answers -----------------------------------------------------

  function chooseLanguage(id) {
    if (id === state.lang) return;
    state.lang = id;
    state.level = null;
    state.off = [];
    state.error = null;
    if (state.native === id) state.native = LANG_CODE[id] === 'en' ? 0 : CODE_TO_ID.en;
  }

  function toggleSkill(m) {
    if (!isOn(m)) {
      state.off = state.off.filter(function (x) {
        return x !== m;
      });
    } else if (!onlyOneOn()) {
      state.off = state.off.concat(m);
    }
  }

  function toggleQuiet() {
    const quiet = SOUND_SKILLS.every(function (m) {
      return !isOn(m);
    });
    const rest = state.off.filter(function (m) {
      return SOUND_SKILLS.indexOf(m) < 0;
    });
    if (quiet) state.off = rest;
    else {
      state.off = rest.concat(SOUND_SKILLS);
      // Everything else was off already: turn it back on, one must stay.
      if (state.off.length >= options().modules.length) state.off = SOUND_SKILLS.slice();
    }
  }

  function act(action, value) {
    if (state.busy) return undefined;
    switch (action) {
      case 'next':
        if (!canContinue()) return undefined;
        if (state.step === 0) return leaveLanguages();
        return state.step === READY ? save(false) : goTo(state.step + 1);
      case 'skip':
        return save(true);
      case 'back':
        return goTo(state.step - 1);
      case 'lang':
        chooseLanguage(Number(value));
        break;
      case 'native':
        state.native = Number(value);
        break;
      case 'level':
        state.level = value;
        break;
      case 'minutes':
        state.minutes = Number(value);
        break;
      case 'skill':
        toggleSkill(value);
        break;
      case 'quiet':
        toggleQuiet();
        break;
    }
    return draw(false);
  }

  root.addEventListener('click', function (e) {
    const btn = e.target.closest('[data-act]');
    if (!btn || btn.disabled) return;
    const parts = btn.dataset.act.split(':');
    act(parts[0], parts[1]);
  });

  // Arrow keys move the choice inside a radio group.
  root.addEventListener('keydown', function (e) {
    const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    const group = step && e.target.closest('[role="radiogroup"]');
    if (!group) return;
    e.preventDefault();
    const radios = Array.from(group.querySelectorAll('[role="radio"]'));
    const next = radios[(radios.indexOf(e.target) + step + radios.length) % radios.length];
    next.focus();
    next.click();
  });

  root.addEventListener('input', function (e) {
    if (e.target.id !== 'wlRange') return;
    state.minutes = Number(e.target.value);
    $('wlMinutes').textContent = state.minutes;
    $('wlTimeNote').innerHTML = timeNote();
    $('wlStep')
      .querySelectorAll('.wl-quick button')
      .forEach(function (b) {
        b.setAttribute('aria-pressed', String(b.id === 'wl-min-' + state.minutes));
      });
  });

  // `toggle` does not bubble, so it is caught on the way down.
  root.addEventListener(
    'toggle',
    function (e) {
      if (e.target.id === 'wlOld') state.oldHskOpen = e.target.open;
    },
    true
  );

  document.addEventListener('languageChanged', function () {
    draw(false);
  });

  // Every step is drawn from the translations, so they come first.
  function boot() {
    state.native = CODE_TO_ID[uiLocale()] || 0;
    if (window.LinguaFonts) {
      window.LinguaFonts.ensureSerif('zh');
      window.LinguaFonts.ensureSerif('ja');
    }
    draw(true);
  }
  const i18n = window.LinguaI18n;
  Promise.resolve(i18n && i18n.init ? i18n.init() : null)
    .catch(function () {})
    .then(boot);
})();
