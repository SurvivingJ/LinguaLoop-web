/* Level test (/level-test) — wiki/features/level-test.tech.md.
   Every word of one exam level (HSK, JLPT): its meaning, then its reading.
   The server draws, grades and counts (/api/calibration/level/*); no payload
   carries an answer key. A test is resumed by starting it again. */
(function () {
  'use strict';

  const API = '/api/calibration/level';
  const LANGS = window.LinguaLanguages;
  const LOCALE_TO_LANGUAGE_ID = LANGS.codeToId();
  const CORRECT_PAUSE_MS = 450;
  const MISSED_PAGE = 50;

  const $ = (id) => document.getElementById(id);
  const el = {
    strip: $('lvlStrip'),
    progress: $('lvlProgress'),
    bar: $('lvlBar'),
    stop: $('lvlStopBtn'),
    loading: $('lvlLoading'),
    levels: $('lvlLevels'),
    item: $('lvlItem'),
    prompt: $('lvlPrompt'),
    instruction: $('lvlInstruction'),
    options: $('lvlOptions'),
    saveError: $('lvlSaveError'),
    reveal: $('lvlReveal'),
    missed: $('lvlMissed'),
    message: $('lvlMessage'),
    listName: $('lvlListName'),
    dock: $('lvlDock'),
    itemActions: $('lvlItemActions'),
    revealActions: $('lvlRevealActions'),
    backActions: $('lvlBackActions'),
    idk: $('lvlIdkBtn'),
    next: $('lvlNextBtn'),
    back: $('lvlBackBtn'),
  };

  const state = {
    lang: 3,
    defLang: 2,
    overview: null,
    // The level under test: {code, scope, since, done, total}
    run: null,
    sessionId: null,
    item: null,
    locked: false,
    awaitingAdvance: false,
    advanceTimer: null,
    nextPromise: null,
    shownAt: 0,
    view: 'loading',
    // Bumped whenever the learner leaves a screen, so a late response is dropped.
    turn: 0,
  };

  function tr(key, params) {
    return window.LinguaI18n && window.LinguaI18n.t ? window.LinguaI18n.t(key, params) : key;
  }

  function fmt(n) {
    try {
      return new Intl.NumberFormat(uiLanguage()).format(n);
    } catch {
      return String(n);
    }
  }

  function node(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function button(cls, text, onClick) {
    const b = node('button', cls, text);
    b.type = 'button';
    b.addEventListener('click', onClick);
    return b;
  }

  function wordLanguageId() {
    const id = parseInt(localStorage.getItem('selectedLanguageId'), 10);
    return LANGS.find(id) ? id : 3;
  }

  function uiLanguage() {
    return window.LinguaI18n && window.LinguaI18n.currentLanguage
      ? window.LinguaI18n.currentLanguage()
      : 'en';
  }

  // `es` is a UI language with no dictionary of its own: English meanings.
  function definitionLanguageId() {
    return LOCALE_TO_LANGUAGE_ID[uiLanguage()] || 2;
  }

  function levelName(code) {
    const list = state.overview && state.overview.list;
    return list && list.code.indexOf('hsk') === 0
      ? tr('knowledge.path.level_hsk', { code: code })
      : code;
  }

  async function api(path, body) {
    const opts = body
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }
      : undefined;
    const resp = await window.authFetch(API + path, opts);
    const data = await resp.json();
    if (!resp.ok || (data && data.status === 'error')) {
      const err = new Error((data && data.error) || 'request failed');
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  // Which screen is up, and the dock actions that belong to it.
  const DOCKS = { item: 'itemActions', reveal: 'revealActions', missed: 'backActions' };

  function show(view) {
    state.view = view;
    ['loading', 'levels', 'item', 'reveal', 'missed', 'message'].forEach(function (v) {
      el[v].hidden = v !== view;
    });
    const actions = DOCKS[view];
    ['itemActions', 'revealActions', 'backActions'].forEach(function (a) {
      el[a].hidden = a !== actions;
    });
    el.dock.hidden = !actions;
    el.strip.hidden = view !== 'item' && view !== 'reveal';
    const stage = el.loading.closest('.ld-stage');
    if (stage) stage.scrollTop = 0;
  }

  function showMessage(key, params, retry) {
    el.message.textContent = '';
    el.message.appendChild(node('p', null, tr(key, params)));
    if (retry) {
      el.message.appendChild(button('ld-btn ld-btn--sm', tr('level_test.retry'), retry));
    }
    show('message');
  }

  // ---- the levels ---------------------------------------------------------

  async function loadOverview(focusCode) {
    const turn = ++state.turn;
    clearAdvance();
    state.run = null;
    state.item = null;
    state.nextPromise = null;
    state.awaitingAdvance = false;
    show('loading');
    let data;
    try {
      data = await api(
        '/overview?word_language_id=' +
          state.lang +
          '&definition_language_id=' +
          definitionLanguageId()
      );
    } catch (err) {
      if (turn !== state.turn) return;
      if (err.status === 404) return showMessage('level_test.no_list');
      return showMessage('level_test.load_error', null, function () {
        loadOverview(focusCode);
      });
    }
    if (turn !== state.turn) return;
    state.overview = data;
    state.defLang = data.definition_language_id;
    el.listName.textContent = data.list.name;
    renderLevels(focusCode);
  }

  function line(label, text, cls) {
    const p = node('p', 'lvl-line' + (cls ? ' ' + cls : ''));
    if (label) p.appendChild(node('b', null, label + ' '));
    p.appendChild(document.createTextNode(text));
    return p;
  }

  // What the answers say about one question kind of a level.
  function measureLines(box, labelKey, m) {
    if (!m || !m.can) return;
    const label = tr(labelKey);
    if (!m.asked) {
      box.appendChild(line(label, tr('level_test.to_test', { n: fmt(m.can) })));
      return;
    }
    box.appendChild(
      line(
        label,
        tr('level_test.answers', {
          right: fmt(m.right),
          wrong: fmt(m.wrong),
          idk: fmt(m.idk),
          asked: fmt(m.asked),
          can: fmt(m.can),
        })
      )
    );
    let known;
    if (m.known == null) {
      known = tr('level_test.more_needed');
    } else if (!m.margin) {
      known = tr('level_test.known_exact', { known: fmt(m.known), can: fmt(m.can) });
    } else {
      known = tr('level_test.known_range', {
        lo: fmt(Math.max(0, m.known - m.margin)),
        hi: fmt(Math.min(m.can, m.known + m.margin)),
        can: fmt(m.can),
      });
    }
    box.appendChild(line(null, known, 'lvl-known'));
    if (m.tone_only) {
      box.appendChild(line(null, tr('level_test.tone_only', { n: fmt(m.tone_only) }), 'ld-muted'));
    }
  }

  function levelCard(l) {
    const askable = l.words - l.not_askable;
    const done = Math.max(0, askable - l.left);
    const card = node('section', 'ld-card lvl-card');
    card.dataset.level = l.code;

    const head = node('div', 'lvl-card__head');
    head.appendChild(node('h2', 'lvl-card__title', levelName(l.code)));
    head.appendChild(
      node('span', 'ld-small ld-muted', tr('level_test.words', { n: fmt(l.total) }))
    );
    card.appendChild(head);

    const bar = node('div', 'ld-bar');
    bar.setAttribute('aria-hidden', 'true');
    const fill = node('i');
    fill.style.width = (askable ? (done / askable) * 100 : 0) + '%';
    bar.appendChild(fill);
    card.appendChild(bar);

    measureLines(card, 'level_test.meanings', l.meaning);
    measureLines(card, 'level_test.readings', l.reading);

    const gaps = [];
    if (l.not_in_dictionary) {
      gaps.push(tr('level_test.not_in_dictionary', { n: fmt(l.not_in_dictionary) }));
    }
    if (l.not_askable) gaps.push(tr('level_test.not_askable', { n: fmt(l.not_askable) }));
    const noMeaning = askable - ((l.meaning && l.meaning.can) || 0);
    if (noMeaning > 0) gaps.push(tr('level_test.no_meaning', { n: fmt(noMeaning) }));
    if (gaps.length) card.appendChild(node('p', 'ld-small ld-muted lvl-line', gaps.join(' · ')));

    const actions = node('div', 'lvl-card__actions');
    if (l.left) {
      actions.appendChild(
        button('ld-btn ld-btn--sm', tr(l.tested ? 'level_test.continue' : 'level_test.start'), () =>
          startRun(l, 'new')
        )
      );
    } else if (askable) {
      actions.appendChild(node('span', 'ld-tag ld-tag--info', tr('level_test.all_asked')));
    }
    if (l.missed) {
      actions.appendChild(
        button(
          'ld-btn ld-btn--sm ld-btn--ghost',
          tr('level_test.retest', { n: fmt(l.missed) }),
          () => startRun(l, 'missed')
        )
      );
      actions.appendChild(
        button('ld-btn ld-btn--sm ld-btn--ghost', tr('level_test.see_missed'), () =>
          loadMissed(l, 0)
        )
      );
    }
    if (actions.childNodes.length) card.appendChild(actions);
    return card;
  }

  function renderLevels(focusCode) {
    const data = state.overview;
    el.levels.textContent = '';
    el.levels.appendChild(node('p', 'ld-small ld-muted lvl-intro', tr('level_test.intro')));
    let focus = null;
    data.levels.forEach(function (l) {
      const card = levelCard(l);
      if (l.code === focusCode) focus = card;
      el.levels.appendChild(card);
    });
    el.levels.appendChild(node('p', 'ld-small ld-muted', data.list.attribution));
    show('levels');
    if (focus && focus.scrollIntoView) focus.scrollIntoView({ block: 'start' });
  }

  // ---- testing ------------------------------------------------------------

  function startRun(level, scope) {
    const askable = level.words - level.not_askable;
    state.run =
      scope === 'new'
        ? { code: level.code, scope, since: null, done: askable - level.left, total: askable }
        : { code: level.code, scope, since: null, done: 0, total: level.missed };
    state.turn += 1;
    show('loading');
    goOn(fetchNext());
  }

  // The next question of the run. A run of words that cannot be built answers
  // `retry`; ask again a few times before giving up.
  async function fetchNext() {
    const run = state.run;
    for (let i = 0; i < 5; i++) {
      const data = await api('/next', {
        word_language_id: state.lang,
        definition_language_id: definitionLanguageId(),
        level: run.code,
        scope: run.scope,
        since: run.since,
      });
      run.since = data.since;
      if (!data.retry) return data;
    }
    throw new Error('no question could be built');
  }

  async function goOn(promise) {
    const turn = state.turn;
    let data;
    try {
      data = await promise;
    } catch {
      if (turn !== state.turn) return;
      return showMessage('level_test.load_error', null, function () {
        show('loading');
        goOn(fetchNext());
      });
    }
    if (turn !== state.turn) return;
    state.sessionId = data.session_id;
    if (data.item) return renderItem(data.item);
    // Every word of the level (or of the second round) has been asked.
    return loadOverview(state.run && state.run.code);
  }

  function updateProgress() {
    const run = state.run;
    if (!run) return;
    const done = Math.min(run.done, run.total);
    el.progress.textContent = tr(
      run.scope === 'missed' ? 'level_test.progress_missed' : 'level_test.progress',
      { level: levelName(run.code), done: fmt(done), total: fmt(run.total) }
    );
    el.bar.style.width = (run.total ? (done / run.total) * 100 : 0) + '%';
  }

  function instructionKey(item) {
    if (item.kind !== 'reading') return 'level_test.choose_meaning';
    return LANGS.hasFeature(state.lang, 'pinyin')
      ? 'level_test.choose_pinyin'
      : 'level_test.choose_reading';
  }

  function renderItem(item) {
    clearAdvance();
    state.awaitingAdvance = false;
    state.locked = false;
    state.item = item;
    el.saveError.hidden = true;
    el.idk.disabled = false;

    const wordLang = LANGS.codeOf(state.lang);
    el.prompt.textContent = item.lemma || '';
    el.prompt.lang = wordLang;
    el.instruction.textContent = tr(instructionKey(item));

    const reading = item.kind === 'reading';
    el.options.classList.toggle('pron', reading);
    el.options.classList.remove('answered');
    el.options.textContent = '';
    (item.options || []).forEach(function (text, i) {
      const btn = button('cal-option', null, () => answer(i));
      const key = node('span', 'cal-key', String(i + 1));
      key.setAttribute('aria-hidden', 'true');
      const label = node('span', 'cal-option-text', text);
      label.lang = reading ? wordLang : LANGS.codeOf(state.defLang);
      btn.appendChild(key);
      btn.appendChild(label);
      el.options.appendChild(btn);
    });
    updateProgress();
    show('item');
    state.shownAt = Date.now();
  }

  function lockOptions(locked) {
    el.options.querySelectorAll('.cal-option').forEach(function (b) {
      b.disabled = locked;
    });
    el.idk.disabled = locked;
  }

  async function answer(position) {
    if (state.locked || !state.item) return;
    state.locked = true;
    lockOptions(true);
    const picked = position == null ? null : el.options.querySelectorAll('.cal-option')[position];
    if (picked) picked.classList.add('picked');
    const turn = state.turn;
    let data;
    try {
      data = await api('/answer', {
        session_id: state.sessionId,
        response_id: state.item.response_id,
        position: position,
        latency_ms: Math.max(0, Date.now() - state.shownAt),
      });
    } catch (err) {
      if (turn !== state.turn) return;
      // 4xx: already graded (a lost response). Ask for where things stand.
      if (err.status >= 400 && err.status < 500) return goOn(fetchNext());
      if (picked) picked.classList.remove('picked');
      el.saveError.hidden = false;
      state.locked = false;
      lockOptions(false);
      return;
    }
    if (turn !== state.turn) return;
    // No feedback between the two questions of a word.
    if (data.next_item) return renderItem(data.next_item);
    if (data.reveal) return showReveal(data.reveal);
    return goOn(fetchNext());
  }

  // ---- reveal ---------------------------------------------------------------

  function partRow(p) {
    const skipped = !p.is_correct && p.chosen_text == null;
    const status = p.is_correct ? 'right' : skipped ? 'skipped' : 'wrong';
    const reading = p.kind === 'reading';
    const li = node('li', 'plc-part plc-part--' + status);
    li.appendChild(
      node('span', 'plc-part__mark', { right: '✓', wrong: '✗', skipped: '–' }[status])
    );
    const body = node('div', 'plc-part__body');
    const labelKey = !reading
      ? 'level_test.meaning'
      : LANGS.hasFeature(state.lang, 'pinyin')
        ? 'level_test.pinyin'
        : 'level_test.reading';
    body.appendChild(node('span', 'plc-part__label', tr(labelKey)));
    if (status === 'wrong') {
      const chose = node('div', 'plc-part__chose', tr('level_test.you_chose') + ' ');
      const t = node('span', 'plc-part__chosen', p.chosen_text);
      t.lang = LANGS.codeOf(reading ? state.lang : state.defLang);
      chose.appendChild(t);
      body.appendChild(chose);
      if (p.tone_only_miss) {
        body.appendChild(node('div', 'plc-part__tones', tr('level_test.tone_miss')));
      }
    } else if (status === 'skipped') {
      body.appendChild(node('div', 'plc-part__chose', tr('level_test.idk')));
    }
    li.appendChild(body);
    return li;
  }

  function showReveal(reveal) {
    const wordLang = LANGS.codeOf(state.lang);
    const card = el.reveal;
    card.textContent = '';
    const head = node('div', 'plc-reveal__head');
    const word = node('div', 'plc-reveal__word', reveal.lemma);
    word.lang = wordLang;
    head.appendChild(word);
    if (reveal.reading) {
      const rd = node('div', 'plc-reveal__reading', reveal.reading);
      rd.lang = wordLang;
      head.appendChild(rd);
    }
    if (reveal.meaning) {
      const m = node('div', 'plc-reveal__meaning', reveal.meaning);
      m.lang = LANGS.codeOf(state.defLang);
      head.appendChild(m);
    }
    card.appendChild(head);
    const parts = reveal.parts || [];
    const list = node('ul', 'plc-reveal__parts');
    parts.forEach((p) => list.appendChild(partRow(p)));
    card.appendChild(list);

    if (state.run) state.run.done += 1;
    updateProgress();
    state.awaitingAdvance = true;
    show('reveal');
    // Fetched while the answer is read, so Next word does not wait. A question
    // left unanswered is sent again the next time the level is opened.
    state.nextPromise = fetchNext();
    state.nextPromise.catch(function () {
      /* shown by goOn on advance */
    });
    if (parts.every((p) => p.is_correct)) {
      state.advanceTimer = setTimeout(advance, CORRECT_PAUSE_MS);
    }
  }

  function clearAdvance() {
    if (state.advanceTimer) {
      clearTimeout(state.advanceTimer);
      state.advanceTimer = null;
    }
  }

  function advance() {
    if (!state.awaitingAdvance) return;
    state.awaitingAdvance = false;
    clearAdvance();
    const promise = state.nextPromise || fetchNext();
    state.nextPromise = null;
    show('loading');
    goOn(promise);
  }

  // ---- missed words ---------------------------------------------------------

  async function loadMissed(level, offset) {
    const turn = ++state.turn;
    if (!offset) show('loading');
    let data;
    try {
      data = await api(
        '/missed?word_language_id=' +
          state.lang +
          '&definition_language_id=' +
          definitionLanguageId() +
          '&level=' +
          encodeURIComponent(level.code) +
          '&offset=' +
          offset +
          '&limit=' +
          MISSED_PAGE
      );
    } catch {
      if (turn !== state.turn) return;
      return showMessage('level_test.load_error', null, () => loadMissed(level, 0));
    }
    if (turn !== state.turn) return;
    if (!offset) {
      el.missed.textContent = '';
      el.missed.appendChild(
        node(
          'h2',
          'lvl-card__title',
          tr('level_test.missed_title', { level: levelName(level.code), n: fmt(data.total) })
        )
      );
      el.missed.appendChild(node('ul', 'lvl-words'));
    }
    const list = el.missed.querySelector('.lvl-words');
    data.rows.forEach(function (w) {
      const li = node('li', 'lvl-word');
      const word = node('span', 'lvl-word__w', w.word);
      word.lang = LANGS.codeOf(state.lang);
      li.appendChild(word);
      const reading = node('span', 'lvl-word__r', w.reading || '');
      reading.lang = word.lang;
      li.appendChild(reading);
      const gloss = node('span', 'lvl-word__g', w.gloss || '');
      li.appendChild(gloss);
      const tags = node('span', 'lvl-word__tags');
      if (w.meaning_missed) tags.appendChild(node('span', 'ld-tag', tr('level_test.tag_meaning')));
      if (w.reading_missed) tags.appendChild(node('span', 'ld-tag', tr('level_test.tag_reading')));
      li.appendChild(tags);
      list.appendChild(li);
    });
    const old = el.missed.querySelector('.lvl-more');
    if (old) old.remove();
    const loaded = offset + MISSED_PAGE;
    if (loaded < data.total) {
      el.missed.appendChild(
        button('ld-btn ld-btn--sm ld-btn--ghost lvl-more', tr('level_test.more'), () =>
          loadMissed(level, loaded)
        )
      );
    }
    if (!offset) show('missed');
  }

  // ---- wiring ---------------------------------------------------------------

  el.idk.addEventListener('click', () => answer(null));
  el.next.addEventListener('click', advance);
  el.stop.addEventListener('click', () => loadOverview(state.run && state.run.code));
  el.back.addEventListener('click', () => loadOverview());

  document.addEventListener('keydown', function (e) {
    if (state.view === 'reveal') {
      if (e.key === 'Enter' || e.key === ' ' || e.key === 'ArrowRight') {
        e.preventDefault();
        advance();
      }
      return;
    }
    if (state.view !== 'item' || state.locked) return;
    const n = parseInt(e.key, 10);
    if (n >= 1 && n <= 4) {
      const btn = el.options.querySelectorAll('.cal-option')[n - 1];
      if (btn) btn.click();
    }
  });

  function boot() {
    state.lang = wordLanguageId();
    loadOverview(new URLSearchParams(window.location.search).get('level') || undefined);
  }

  // A UI-language switch: the meanings follow it, so the levels are read again;
  // mid-word, only the written-by-script strings are redrawn.
  document.addEventListener('languageChanged', function () {
    if (state.view === 'levels') loadOverview();
    else if (state.view === 'item' && state.item) {
      el.instruction.textContent = tr(instructionKey(state.item));
      updateProgress();
    } else if (state.view === 'reveal') updateProgress();
  });

  // Every screen is rendered from the translations, so they come first. The
  // loading line until then is the template's own (data-i18n) text.
  async function start() {
    const i18n = window.LinguaI18n;
    if (i18n && typeof i18n.init === 'function') {
      await Promise.resolve(i18n.init()).catch(function () {});
    }
    boot();
  }

  // Exactly once, whether this runs before DOMContentLoaded or after it.
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
