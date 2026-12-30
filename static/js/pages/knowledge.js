/* Knowledge Report, "My vocabulary" (wiki/features/knowledge-report.tech.md §3.1, §4, §10).
 *
 * The goal-path layout: the vocabulary range, the exam levels up to the learner's goal, then next
 * steps, this week, missed words, tests to read next, skills and the last 13 weeks.
 *
 * GET /api/knowledge/summary renders the page. /prestudy-suggestion, /activity, /read-next,
 * /missed, /lists/<code>/words and /api/calibration/level/overview (the level test's own range, on
 * the path card) fill their own blocks when they arrive; a failed one leaves its block hidden. "Add to practice" posts headwords to /api/word-list/submit.
 *
 * Copy rules (§2.14): every number carries a prefix or a line that says where it comes from; a
 * range uses an en dash and names the pool; the point estimate is drawn only as a tick, never
 * printed; "0 words" is never shown; no "due", "fading", praise, streaks or emoji. All text is set
 * with textContent. localStorage holds only the goal and exam date (kn.goal.<language id>), always
 * inside try/catch.
 */
(function () {
  'use strict';

  const LANG_CODES = window.LinguaLanguages.idToCode();
  const LANG_IDS = window.LinguaLanguages.codeToId();
  const GLYPHS = { 1: '词', 2: 'Aa', 3: '語' };
  const GOAL_KEY = 'kn.goal.';
  const DEFAULT_GOAL = { 1: '4', 3: 'N3' }; // HSK 4, JLPT N3: for a learner who has not said their level
  const FOCUS_SHARE = 0.8; // the same threshold as the server's next_level (§2.8)
  const GROUPS = ['most_common', 'common', 'mid', 'rare'];
  const BUCKETS = ['unseen', 'seen', 'known', 'missed'];
  const TILES_SHOWN = 9;
  const PAGE_SIZE = 50; // also the word-list upload limit
  const LEARN_STEP = 10;
  const WEEKS = 13;
  const OLD_ANSWERS_DAYS = 60;
  const DAY_MS = 86400000;
  const SVG_NS = 'http://www.w3.org/2000/svg';
  // Next-step order (§2.13); "learn" is the goal path's own step, from the focus level.
  const STEP_RANK = {
    'knowledge.next.check': 1,
    'knowledge.next.learn': 2,
    'knowledge.next.prestudy': 3,
    'knowledge.next.session': 4,
    'knowledge.next.review_practice': 5,
    'knowledge.next.refresh_check': 6,
    'knowledge.next.take_test': 7,
  };
  const MAX_STEPS = 3;

  const state = {
    languageId: 3,
    summary: null,
    prestudy: null,
    activity: null,
    missed: null,
    tests: null,
    levelTest: null, // /api/calibration/level/overview: what the level tests say, per level
    goal: null, // level code the learner chose
    exam: null, // 'YYYY-MM-DD'
    open: undefined, // open level: undefined = the focus level, null = none
    bucket: null, // null = the server's first non-empty bucket
    showAll: false,
    words: {}, // 'level|bucket' -> {status, bucket, total, counts, rows}
    added: {}, // 'level|bucket' -> message under the "Add to practice" button
  };
  const el = {};

  // ---------------------------------------------------------------- helpers

  function tr(key, params) {
    return window.LinguaI18n && window.LinguaI18n.t ? window.LinguaI18n.t(key, params) : key;
  }

  // Intl locale for the UI language. English copy is British ("13 Sep", "recognised").
  const INTL_LOCALES = { en: 'en-GB', es: 'es', ja: 'ja', zh: 'zh-CN' };

  function locale() {
    const lang =
      window.LinguaI18n && window.LinguaI18n.currentLanguage
        ? window.LinguaI18n.currentLanguage()
        : 'en';
    return INTL_LOCALES[lang] || lang || 'en-GB';
  }

  function fmt(n) {
    try {
      return new Intl.NumberFormat(locale()).format(n);
    } catch {
      return String(n);
    }
  }

  // A "1 word|{count} words" string: the raw count picks the plural form, then the number is
  // shown in the locale's format (1,234).
  function trCount(key, count, params) {
    const text = tr(key, Object.assign({}, params || {}, { count: count }));
    const pretty = fmt(count);
    return pretty === String(count) ? text : text.split(String(count)).join(pretty);
  }

  function parseDay(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
    return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])) : null;
  }

  // "13 Sep" (the year is added when it is not the report's year).
  function fmtDate(iso) {
    const d = parseDay(iso);
    if (!d) return '';
    const ref = parseDay(state.summary && state.summary.as_of) || new Date();
    const opts = { day: 'numeric', month: 'short', timeZone: 'UTC' };
    if (d.getUTCFullYear() !== ref.getUTCFullYear()) opts.year = 'numeric';
    try {
      return new Intl.DateTimeFormat(locale(), opts).format(d);
    } catch {
      return String(iso).slice(0, 10);
    }
  }

  // The learner's own calendar day of a Date, as a day number (safe across clock changes).
  function localDay(date) {
    return Math.floor(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / DAY_MS);
  }

  function isoOfDay(day) {
    return new Date(day * DAY_MS).toISOString().slice(0, 10);
  }

  function readLanguageId() {
    const id = parseInt(localStorage.getItem('selectedLanguageId'), 10);
    return LANG_CODES[id] ? id : 3;
  }

  function languageName() {
    const code = LANG_CODES[state.languageId];
    const name = tr('lang_select.name_' + code);
    if (name && name !== 'lang_select.name_' + code) return name;
    const lang = state.summary && state.summary.language;
    return (lang && lang.name) || code;
  }

  function node(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function svg(tag, attrs, text) {
    const n = document.createElementNS(SVG_NS, tag);
    Object.keys(attrs || {}).forEach(function (k) {
      n.setAttribute(k, attrs[k]);
    });
    if (text != null) n.textContent = text;
    return n;
  }

  function add(parent) {
    for (let i = 1; i < arguments.length; i++) {
      if (arguments[i]) parent.appendChild(arguments[i]);
    }
    return parent;
  }

  // A word of the study language, so the browser picks the right CJK font.
  function wordSpan(cls, text) {
    const n = node('span', cls, text);
    n.lang = LANG_CODES[state.languageId];
    return n;
  }

  // A line that leads with its claim prefix: "Model · Rated known after a direct check: 69 words".
  function prefixed(prefix, text, cls) {
    return add(
      node('p', 'kn-line' + (cls ? ' ' + cls : '')),
      node('span', 'kn-prefix', tr('knowledge.prefix.' + prefix)),
      node('span', 'kn-line__text', text)
    );
  }

  function show(n, on) {
    if (n) n.classList.toggle('d-none', !on);
  }

  function clear(n) {
    while (n && n.firstChild) n.removeChild(n.firstChild);
  }

  function linkButton(href, text, ghost) {
    const a = node('a', 'ld-btn' + (ghost ? ' ld-btn--ghost' : ''), text);
    a.href = href;
    return a;
  }

  function button(cls, text, onClick) {
    const b = node('button', cls, text);
    b.type = 'button';
    if (onClick) b.addEventListener('click', onClick);
    return b;
  }

  function opensModal(btn, id) {
    btn.setAttribute('data-bs-toggle', 'modal');
    btn.setAttribute('data-bs-target', '#' + id);
    btn.setAttribute('aria-haspopup', 'dialog');
    return btn;
  }

  function pct(x) {
    return Math.max(0, Math.min(100, x * 100));
  }

  // A stacked bar: parts is [[count, modifier]], drawn as shares of total.
  function stackBar(parts, total) {
    const bar = node('div', 'kn-stackbar');
    bar.setAttribute('aria-hidden', 'true');
    parts.forEach(function (p) {
      if (!p[0] || !total) return;
      const seg = node('i', 'kn-seg--' + p[1]);
      seg.style.width = pct(p[0] / total) + '%';
      bar.appendChild(seg);
    });
    return bar;
  }

  function legend(items) {
    const box = node('div', 'kn-legend');
    items.forEach(function (name) {
      add(
        box,
        add(
          node('span'),
          node('i', 'kn-seg--' + name),
          node('span', null, tr('knowledge.legend.' + name))
        )
      );
    });
    return box;
  }

  // Non-zero counts only, joined: "29 known · 51 seen · 616 not yet seen".
  function countsLine(pairs) {
    return pairs
      .filter(function (p) {
        return p[1] > 0;
      })
      .map(function (p) {
        return tr(p[0], { n: fmt(p[1]) });
      })
      .join(' · ');
  }

  // ---------------------------------------------------------------- loading

  function cacheEls() {
    [
      'knLoading',
      'knError',
      'knRetry',
      'knUnavailable',
      'knEmpty',
      'knEmptyTitle',
      'knHero',
      'knHeroBody',
      'knPath',
      'knPathBody',
      'knGoalOpen',
      'knLevels',
      'knListNote',
      'knNext',
      'knNextBody',
      'knWeek',
      'knWeekSummary',
      'knWeekBody',
      'knMissed',
      'knMissedBody',
      'knReadNext',
      'knReadBody',
      'knSkills',
      'knSkillsBody',
      'knWeeks',
      'knWeeksBody',
      'knWordList',
      'knWordListBody',
      'knProTeaser',
      'knProTitle',
      'knProBody',
      'knSubtitle',
      'knGoalForm',
      'knGoalLevels',
      'knGoalDate',
    ].forEach(function (id) {
      el[id.charAt(2).toLowerCase() + id.slice(3)] = document.getElementById(id);
    });
  }

  async function getJson(url, options) {
    try {
      const res = await window.authFetch(url, options);
      if (!res) return { status: 0, body: null };
      let body = null;
      try {
        body = await res.json();
      } catch {
        body = null;
      }
      return { status: res.status, body: body };
    } catch {
      return { status: 0, body: null };
    }
  }

  function initI18n() {
    try {
      if (window.LinguaI18n && window.LinguaI18n.init) {
        return Promise.resolve(window.LinguaI18n.init()).catch(function () {});
      }
    } catch {
      /* i18n is best-effort; the template keeps its English text */
    }
    return Promise.resolve();
  }

  function readGoal() {
    try {
      const stored = JSON.parse(localStorage.getItem(GOAL_KEY + state.languageId) || 'null');
      if (stored) {
        state.goal = stored.goal || null;
        state.exam = stored.exam || null;
      }
    } catch {
      /* storage blocked or unreadable: the default goal */
    }
  }

  function storeGoal() {
    try {
      localStorage.setItem(
        GOAL_KEY + state.languageId,
        JSON.stringify({ goal: state.goal, exam: state.exam })
      );
    } catch {
      /* storage blocked: the goal lasts for this page view */
    }
  }

  // A side block: stores the body on success and draws it if the page is already up.
  function fill(request, key, draw) {
    request.then(function (res) {
      if (res.status !== 200 || !res.body) return;
      state[key] = res.body;
      if (state.summary && state.summary.state !== 'E0') draw(state.summary);
    });
  }

  async function load() {
    show(el.loading, true);
    show(el.error, false);
    show(el.unavailable, false);
    const q = '?language_id=' + state.languageId;
    const summaryReq = getJson('/api/knowledge/summary' + q);
    const prestudyReq = getJson('/api/knowledge/prestudy-suggestion' + q);
    const activityReq = getJson('/api/knowledge/activity' + q);
    const testsReq = getJson('/api/knowledge/read-next' + q);
    const results = await Promise.all([summaryReq, initI18n()]);
    handleSummary(results[0]);
    fill(prestudyReq, 'prestudy', function (s) {
      renderNext(s);
    });
    fill(activityReq, 'activity', function () {
      renderWeek();
      renderWeeks();
    });
    fill(testsReq, 'tests', function () {
      renderReadNext();
    });
    if (state.summary && !locked(state.summary)) {
      fill(getJson('/api/knowledge/missed' + q), 'missed', renderMissed);
    }
    if (primaryList(state.summary)) {
      fill(getJson(levelTestUrl()), 'levelTest', renderPath);
    }
  }

  // The same question as /level-test asks, so both pages show the same range.
  function levelTestUrl() {
    const ui =
      window.LinguaI18n && window.LinguaI18n.currentLanguage
        ? window.LinguaI18n.currentLanguage()
        : 'en';
    return (
      '/api/calibration/level/overview?word_language_id=' +
      state.languageId +
      '&definition_language_id=' +
      (LANG_IDS[ui] || 2)
    );
  }

  function handleSummary(res) {
    show(el.loading, false);
    if (res.status === 200 && res.body && res.body.status === 'success') {
      state.summary = res.body;
      render(res.body);
      return;
    }
    hideCards();
    if (res.status === 404 || res.status === 503) {
      show(el.unavailable, true); // E8
    } else {
      show(el.error, true); // E9
    }
  }

  function hideCards() {
    [
      el.empty,
      el.hero,
      el.path,
      el.levels,
      el.listNote,
      el.next,
      el.week,
      el.missed,
      el.readNext,
      el.skills,
      el.weeks,
      el.wordList,
      el.proTeaser,
    ].forEach(function (n) {
      show(n, false);
    });
  }

  // ---------------------------------------------------------------- render

  function render(s) {
    hideCards();
    const list = primaryList(s);
    if (el.subtitle) {
      el.subtitle.textContent = languageName() + (list ? ' · ' + list.title : '');
    }
    if (s.state === 'E0') {
      // E0: one card, two actions, no zeros anywhere.
      el.emptyTitle.textContent = tr('knowledge.state.empty_title', { language: languageName() });
      show(el.empty, true);
      return;
    }
    renderHero(s);
    renderPath(s);
    renderNext(s);
    renderWeek();
    renderMissed(s);
    renderReadNext();
    renderSkills(s);
    renderWeeks();
    renderWordList(s);
    renderPro(s);
  }

  // Pro detail is refused only once plans are enforced (§3.3).
  function locked(s) {
    const detail = s.detail || {};
    return !!detail.enforced && detail.level !== 1;
  }

  function openPaywall() {
    if (window.LinguaPaywall && typeof window.LinguaPaywall.open === 'function') {
      window.LinguaPaywall.open({ reason: 'bkt_report_detail' });
    }
  }

  function lockRow(title, sub) {
    return add(
      button('kn-lockrow', null, openPaywall),
      node('b', null, title),
      node('small', 'ld-muted', sub)
    );
  }

  // ---------------------------------------------------------------- hero: the vocabulary range

  function rangeBar(est) {
    const n = est.universe_words || 0;
    const bar = node('div', 'kn-range');
    bar.setAttribute('role', 'img');
    const lo = est.kind === 'range' ? est.lo : 0;
    bar.setAttribute(
      'aria-label',
      tr(est.kind === 'range' ? 'knowledge.estimate.headline' : 'knowledge.estimate.upper_only', {
        lo: fmt(est.lo),
        hi: fmt(est.hi),
        n: fmt(n),
        language: languageName(),
      })
    );
    if (n > 0) {
      const fill = node('span', 'kn-range__fill');
      fill.style.left = pct(lo / n) + '%';
      fill.style.width = Math.max(0.5, pct((Math.min(est.hi, n) - lo) / n)) + '%';
      bar.appendChild(fill);
      if (est.tick != null) {
        const tick = node('i', 'kn-range__tick');
        tick.style.left = pct(est.tick / n) + '%';
        bar.appendChild(tick);
      }
    }
    return bar;
  }

  function groupTiles(s) {
    const by = {};
    (s.groups || []).forEach(function (g) {
      by[g.group] = g;
    });
    const grid = node('div', 'kn-freq');
    GROUPS.forEach(function (key) {
      const g = by[key];
      if (!g) return;
      const share = g.shown
        ? tr('knowledge.group.share', {
            lo: Math.round(g.share_lo * 100),
            hi: Math.round(g.share_hi * 100),
          })
        : '—';
      const name = tr('knowledge.group.' + key);
      add(
        grid,
        add(
          node('div', 'kn-freq__tile'),
          node('b', 'ld-num', share),
          node(
            'span',
            null,
            tr(g.shown ? 'knowledge.hero.group_words' : 'knowledge.hero.group_more', {
              group: name,
            })
          )
        )
      );
    });
    return grid;
  }

  function renderHero(s) {
    const body = el.heroBody;
    clear(body);
    const est = s.estimate || {};
    if (est.shown) {
      const upper = est.kind !== 'range';
      add(
        body,
        node(
          'span',
          'kn-hero__tag',
          tr('knowledge.prefix.estimated') + ' · ' + tr('knowledge.confidence.' + est.label)
        ),
        node('p', 'kn-hero__text', tr(upper ? 'knowledge.hero.lead_upper' : 'knowledge.hero.lead')),
        node(
          'p',
          'kn-hero__big ld-num',
          upper
            ? tr('knowledge.hero.fewer_than', { hi: fmt(est.hi) })
            : fmt(est.lo) + '–' + fmt(est.hi)
        ),
        node(
          'p',
          'kn-hero__text',
          tr('knowledge.hero.of_pool', { n: fmt(est.universe_words), language: languageName() })
        ),
        rangeBar(est),
        groupTiles(s)
      );
      const asOf = parseDay(s.as_of);
      const last = parseDay(est.last_answer_at);
      const old = !!(asOf && last && (asOf - last) / DAY_MS > OLD_ANSWERS_DAYS);
      let basis = tr('knowledge.estimate.basis', {
        answers: fmt(est.answers),
        first: fmtDate(est.first_answer_at),
        last: fmtDate(est.last_answer_at),
      });
      if (old) basis += ' · ' + tr('knowledge.hero.old_answers');
      add(body, node('p', 'kn-hero__small', basis));
      add(
        body,
        add(
          node('div', 'kn-actions'),
          linkButton(
            '/calibration',
            tr(old ? 'knowledge.hero.retake' : 'knowledge.hero.add_answers'),
            true
          )
        )
      );
    } else {
      let text;
      if (est.reason === 'out_of_date') {
        text = tr('knowledge.estimate.out_of_date', { date: fmtDate(est.last_answer_at) });
      } else if (est.reason === 'too_uncertain') {
        text = tr('knowledge.estimate.too_uncertain', { k: fmt(est.answers_needed || 0) });
      } else {
        text = tr(
          s.placement_done
            ? 'knowledge.estimate.need_answers_placed'
            : 'knowledge.estimate.need_answers',
          { have: fmt(est.have || 0) }
        );
      }
      add(
        body,
        node('p', 'kn-hero__lead', text),
        add(
          node('div', 'kn-actions'),
          // One placement is enough: after it only the check adds to this estimate.
          s.placement_done ? null : linkButton('/placement', tr('knowledge.state.empty_placement')),
          linkButton('/calibration', tr('knowledge.state.empty_check'), !s.placement_done)
        )
      );
    }

    // With an exam path the ring below says what is rated known; without one these lines do.
    if (!primaryList(s)) {
      const rated = s.rated_known_words || 0;
      const tracked = s.tracked_words || 0;
      add(
        body,
        prefixed(
          'model',
          rated > 0
            ? trCount('knowledge.rated_known.line', rated)
            : tr('knowledge.rated_known.none')
        ),
        prefixed(
          'answers',
          tracked > 0 ? trCount('knowledge.tracked.line', tracked) : tr('knowledge.tracked.none')
        )
      );
    }
    if (est.disagreement) {
      add(body, node('p', 'kn-hero__note', tr('knowledge.estimate.disagreement')));
    }
    if (s.few_tracked) {
      add(
        body,
        node(
          'p',
          'kn-hero__note',
          tr('knowledge.state.few_words', { t: fmt(s.tracked_words || 0) })
        )
      );
    }
    if (s.stale_days != null) {
      add(body, node('p', 'kn-hero__note', tr('knowledge.state.stale', { d: fmt(s.stale_days) })));
    }
    show(el.hero, true);
  }

  // ---------------------------------------------------------------- your path

  function primaryList(s) {
    return (s && s.lists && s.lists[0]) || null;
  }

  function levelName(list, code) {
    return list.list_code.indexOf('hsk') === 0
      ? tr('knowledge.path.level_hsk', { code: code })
      : code;
  }

  function goalIndex(list) {
    let i = list.level_codes.indexOf(state.goal);
    if (i === -1) i = list.level_codes.indexOf(state.summary && state.summary.goal_level);
    if (i === -1) i = list.level_codes.indexOf(DEFAULT_GOAL[state.languageId]);
    return i === -1 ? list.levels.length - 1 : i;
  }

  // The lowest level up to the goal that is under 80% rated known.
  function focusIndex(list) {
    const goal = goalIndex(list);
    for (let i = 0; i <= goal; i++) {
      const l = list.levels[i];
      if (l.in_dictionary && l.rated_known / l.in_dictionary < FOCUS_SHARE) return i;
    }
    return null;
  }

  function openIndex(list) {
    return state.open === undefined ? focusIndex(list) : state.open;
  }

  function ring(known, seen, total) {
    const C = 2 * Math.PI * 52;
    const chart = svg('svg', {
      class: 'kn-ring',
      viewBox: '0 0 132 132',
      role: 'img',
      'aria-label': tr('knowledge.path.ring_label', { known: fmt(known), total: fmt(total) }),
    });
    const circle = function (cls, share) {
      const attrs = { class: cls, cx: 66, cy: 66, r: 52 };
      if (share != null) {
        attrs['stroke-dasharray'] = share * C + ' ' + C;
        attrs.transform = 'rotate(-90 66 66)';
      }
      return svg('circle', attrs);
    };
    return add(
      chart,
      circle('kn-ring__track'),
      circle('kn-ring__seen', total ? (known + seen) / total : 0),
      circle('kn-ring__known', total ? known / total : 0),
      svg('text', { x: 66, y: 68, class: 'kn-ring__n' }, fmt(known)),
      svg(
        'text',
        { x: 66, y: 87, class: 'kn-ring__of' },
        tr('knowledge.path.of_total', {
          n: fmt(total),
        })
      )
    );
  }

  function countdown(level) {
    const day = parseDay(state.exam);
    if (!day) {
      return opensModal(button('kn-link', tr('knowledge.path.add_date'), fillGoalForm), 'knGoal');
    }
    const left = Math.round(day.getTime() / DAY_MS) - localDay(new Date());
    const params = { level: level, date: fmtDate(state.exam) };
    let text;
    if (left > 0) text = trCount('knowledge.path.countdown', left, params);
    else if (left === 0) text = tr('knowledge.path.countdown_today', params);
    else text = tr('knowledge.path.countdown_past', params);
    return node('p', 'kn-countdown', text);
  }

  // One line per level with enough level-test answers: how many of the meanings it can ask are
  // known (services/calibration_level.measure). A range until every one has been asked.
  function levelTestLines(list) {
    const rows = ((state.levelTest && state.levelTest.levels) || []).filter(function (l) {
      return l.meaning && l.meaning.known != null;
    });
    if (!rows.length) return null;
    const box = node('div', 'kn-stack kn-leveltest');
    rows.forEach(function (l) {
      const m = l.meaning;
      const params = { level: levelName(list, l.code), can: fmt(m.can) };
      let line;
      if (m.margin) {
        params.lo = fmt(Math.max(0, m.known - m.margin));
        params.hi = fmt(Math.min(m.can, m.known + m.margin));
        line = prefixed('estimated', tr('knowledge.path.level_test_range', params));
      } else {
        params.known = fmt(m.known);
        line = prefixed('answers', tr('knowledge.path.level_test_exact', params));
      }
      line.dataset.level = l.code;
      box.appendChild(line);
    });
    return box;
  }

  function renderPath(s) {
    const body = el.pathBody;
    clear(body);
    const list = primaryList(s);
    show(el.levels, false);
    show(el.listNote, false);
    show(el.goalOpen, !!list);
    if (!list) {
      // No list file for this language hides the path; an unreadable one says so.
      if (s.lists_unavailable) {
        add(body, node('p', 'ld-note', tr('knowledge.lists.unavailable')));
      }
      show(el.path, !!s.lists_unavailable);
      return;
    }
    const goal = goalIndex(list);
    const goalName = levelName(list, list.level_codes[goal]);
    el.goalOpen.textContent = tr('knowledge.path.goal', { level: goalName });
    fillGoalForm();

    const sum = { rated_known: 0, seen_not_rated: 0, no_evidence: 0, not_in_dictionary: 0 };
    let total = 0;
    list.levels.slice(0, goal + 1).forEach(function (l) {
      Object.keys(sum).forEach(function (k) {
        sum[k] += l[k] || 0;
      });
      total += l.in_dictionary || 0;
    });
    let span = goalName;
    if (goal > 0) {
      span = levelName(list, list.level_codes[0]) + '–' + list.level_codes[goal];
    }
    const text = add(
      node('div', 'kn-stack'),
      node('p', 'kn-headline', span),
      prefixed('model', tr('knowledge.path.rated')),
      node(
        'p',
        'ld-small ld-muted kn-flush',
        countsLine([
          ['knowledge.path.seen_more', sum.seen_not_rated],
          ['knowledge.path.not_met', sum.no_evidence],
          ['knowledge.path.not_in_app', sum.not_in_dictionary],
        ])
      )
    );
    add(
      body,
      countdown(goalName),
      add(node('div', 'kn-ringwrap'), ring(sum.rated_known, sum.seen_not_rated, total), text),
      levelTestLines(list)
    );

    const focus = focusIndex(list);
    const callout = node('div', 'kn-callout');
    if (focus == null) {
      add(
        callout,
        node('span', null, tr('knowledge.path.all_done')),
        opensModal(button('kn-link', tr('knowledge.path.raise'), fillGoalForm), 'knGoal')
      );
    } else {
      const l = list.levels[focus];
      add(
        callout,
        node('b', null, tr('knowledge.path.focus', { level: levelName(list, l.level) })),
        node(
          'span',
          null,
          countsLine([
            ['knowledge.path.not_met', l.no_evidence],
            ['knowledge.path.to_confirm', l.seen_not_rated],
          ])
        )
      );
    }
    add(body, callout);
    show(el.path, true);
    renderLevels(s);
    renderListNote(list);
  }

  function renderListNote(list) {
    clear(el.listNote);
    add(
      el.listNote,
      legend(['known', 'seen', 'unseen', 'notin']),
      node(
        'p',
        'ld-small ld-muted kn-flush',
        tr('knowledge.lists.note', {
          name: list.title,
          edition: list.edition,
          date: fmtDate(list.built_at),
        })
      ),
      node('p', 'ld-small ld-muted kn-flush', list.attribution || '')
    );
    show(el.listNote, true);
  }

  function renderLevels(s) {
    const list = primaryList(s);
    const box = el.levels;
    clear(box);
    if (!list) return;
    const goal = goalIndex(list);
    const focus = focusIndex(list);
    const open = openIndex(list);
    list.levels.forEach(function (l, i) {
      const share = l.in_dictionary ? l.rated_known / l.in_dictionary : 0;
      const item = node(
        'div',
        'kn-node' + (i === goal ? ' kn-node--goal' : '') + (i > goal ? ' kn-node--beyond' : '')
      );
      item.dataset.level = l.level;

      const disc = node('span', 'kn-disc');
      disc.style.background =
        'conic-gradient(var(--good) ' + share * 360 + 'deg, var(--surface-2) 0)';
      add(disc, node('span', null, l.level));

      const head = button('kn-node__head', null, function () {
        state.open = open === i ? null : i;
        state.bucket = null;
        state.showAll = false;
        renderLevels(state.summary);
      });
      head.setAttribute('aria-expanded', String(open === i));
      const title = add(node('span', 'kn-node__title'), node('b', null, levelName(list, l.level)));
      if (i === goal)
        add(title, node('span', 'ld-tag ld-tag--brand', tr('knowledge.path.goal_pill')));
      if (i === focus)
        add(title, node('span', 'ld-tag ld-tag--info', tr('knowledge.path.focus_pill')));
      add(
        head,
        add(
          node('span', 'kn-head'),
          title,
          node(
            'span',
            'ld-small ld-muted ld-num',
            l.in_dictionary ? tr('knowledge.path.pct_known', { pct: Math.round(share * 100) }) : '—'
          )
        ),
        stackBar(
          [
            [l.rated_known, 'known'],
            [l.seen_not_rated, 'seen'],
            [l.no_evidence, 'unseen'],
            [l.not_in_dictionary, 'notin'],
          ],
          l.items
        ),
        node(
          'span',
          'ld-small ld-muted',
          countsLine([
            ['knowledge.count.known', l.rated_known],
            ['knowledge.count.seen', l.seen_not_rated],
            ['knowledge.count.unseen', l.no_evidence],
            ['knowledge.count.missing', l.not_in_dictionary],
          ])
        )
      );
      add(
        item,
        add(node('div', 'kn-node__rail'), disc),
        add(node('div', 'kn-node__body'), head, open === i ? levelDetail(s, list, l) : null)
      );
      box.appendChild(item);
    });
    show(box, true);
  }

  function wordsKey(level, bucket) {
    return state.languageId + '|' + level + '|' + (bucket || '');
  }

  async function loadWords(list, level, bucket, auto, offset) {
    const key = wordsKey(level, bucket);
    const had = state.words[key];
    state.words[key] = Object.assign({ rows: [] }, had, { status: 'loading' });
    let url =
      '/api/knowledge/lists/' +
      encodeURIComponent(list.list_code) +
      '/words?language_id=' +
      state.languageId +
      '&level=' +
      encodeURIComponent(level) +
      '&limit=' +
      PAGE_SIZE +
      '&offset=' +
      offset;
    if (bucket) url += '&bucket=' + bucket;
    if (auto) url += '&auto=1'; // opened by the page, not asked for: not counted as demand
    const res = await getJson(url);
    const body = res.body;
    if (res.status !== 200 || !body || body.lists_unavailable) {
      state.words[key].status = 'error';
    } else {
      state.words[key] = {
        status: 'ready',
        bucket: body.bucket,
        total: body.total,
        counts: body.counts,
        rows: offset ? state.words[key].rows.concat(body.rows) : body.rows,
      };
    }
    renderLevels(state.summary);
  }

  function levelDetail(s, list, l) {
    const box = node('div', 'kn-exp');
    // Direct counts for the whole level (/level-test), free for everyone.
    const test = node('a', 'ld-link kn-level-test', tr('knowledge.level.test_all'));
    test.href = '/level-test?level=' + encodeURIComponent(l.level);
    box.appendChild(test);
    if (locked(s)) {
      const counts = node('div', 'kn-kv');
      [
        ['knowledge.level.not_yet_seen', l.no_evidence],
        ['knowledge.level.seen_not_rated', l.seen_not_rated],
      ].forEach(function (p) {
        add(counts, add(node('div'), node('b', 'ld-num', fmt(p[1])), node('span', null, tr(p[0]))));
      });
      return add(
        box,
        counts,
        lockRow(tr('knowledge.level.locked'), tr('knowledge.level.locked_sub'))
      );
    }

    const key = wordsKey(l.level, state.bucket);
    if (!state.words[key]) {
      loadWords(list, l.level, state.bucket, state.open === undefined, 0);
    }
    const data = state.words[key];
    const known = Object.keys(state.words)
      .filter(function (k) {
        return k.indexOf(state.languageId + '|' + l.level + '|') === 0 && state.words[k].counts;
      })
      .map(function (k) {
        return state.words[k].counts;
      })[0];
    const current = state.bucket || data.bucket;

    if (known) {
      const tabs = node('div', 'kn-tabs');
      BUCKETS.filter(function (b) {
        return known[b] > 0 || b === current;
      }).forEach(function (b) {
        const tab = button('kn-tabs__tab', null, function () {
          state.open = openIndex(list); // the learner's own choice from here on
          state.bucket = b;
          state.showAll = false;
          renderLevels(state.summary);
        });
        tab.dataset.bucket = b;
        tab.setAttribute('aria-pressed', String(b === current));
        add(
          tab,
          node('span', null, tr('knowledge.bucket.' + b) + ' '),
          node('span', 'ld-num', fmt(known[b]))
        );
        tabs.appendChild(tab);
      });
      box.appendChild(tabs);
    }

    if (data.status === 'error') {
      return add(
        box,
        node('p', 'ld-note ld-note--bad kn-flush', tr('knowledge.level.error')),
        button('kn-link', tr('knowledge.state.retry'), function () {
          delete state.words[key];
          renderLevels(state.summary);
        })
      );
    }
    if (!data.rows.length) {
      const msg = data.status === 'loading' ? 'knowledge.level.loading' : 'knowledge.level.empty';
      return add(box, node('p', 'ld-small ld-muted kn-flush', tr(msg)));
    }

    const tiles = node('div', 'kn-tiles');
    (state.showAll ? data.rows : data.rows.slice(0, TILES_SHOWN)).forEach(function (w) {
      const tile = add(
        node('div', 'kn-tile kn-tile--' + current),
        wordSpan('kn-tile__w', w.word),
        node('small', null, w.gloss || w.reading || '')
      );
      tile.title = [w.reading, w.gloss].filter(Boolean).join(' · ');
      tiles.appendChild(tile);
    });
    box.appendChild(tiles);

    const actions = node('div', 'kn-head');
    if (!state.showAll && data.total > TILES_SHOWN) {
      add(
        actions,
        button('kn-link', tr('knowledge.level.all', { n: fmt(data.total) }), function () {
          state.showAll = true;
          renderLevels(state.summary);
        })
      );
    } else if (state.showAll && data.rows.length < data.total) {
      add(
        actions,
        button('kn-link', tr('knowledge.level.more'), function () {
          loadWords(list, l.level, state.bucket, false, data.rows.length);
        })
      );
    }
    if (current === 'unseen' || current === 'seen') {
      const words = data.rows.slice(0, PAGE_SIZE).map(function (w) {
        return w.word;
      });
      const btn = button(
        'ld-btn ld-btn--sm kn-add',
        trCount('knowledge.level.add', words.length),
        function () {
          addToPractice(key, words);
        }
      );
      btn.disabled = !!state.added[key];
      add(actions, btn);
    }
    add(box, actions);
    if (state.added[key]) {
      const status = node('p', 'ld-note kn-flush', state.added[key].text);
      status.setAttribute('role', 'status');
      box.appendChild(status);
    }
    return box;
  }

  async function addToPractice(key, words) {
    state.added[key] = { text: tr('knowledge.level.adding') };
    renderLevels(state.summary);
    const res = await getJson('/api/word-list/submit', {
      method: 'POST',
      body: JSON.stringify({ words: words, language: LANG_CODES[state.languageId] }),
    });
    if (res.status === 200 || res.status === 202) {
      const queued = (res.body && res.body.queued) || 0;
      state.added[key] = {
        text: queued
          ? trCount('knowledge.level.added', queued)
          : tr('knowledge.level.already_added'),
      };
      renderLevels(state.summary);
      return;
    }
    const failed = tr(
      res.status === 429 ? 'knowledge.level.add_limit' : 'knowledge.level.add_error'
    );
    delete state.added[key];
    renderLevels(state.summary);
    const open = el.levels.querySelector('.kn-exp');
    if (open) {
      const note = node('p', 'ld-note ld-note--bad kn-flush', failed);
      note.setAttribute('role', 'alert');
      open.appendChild(note);
    }
  }

  // The goal sheet is filled when the path is drawn and again each time it is opened.
  function fillGoalForm() {
    const list = primaryList(state.summary);
    if (!list || !el.goalLevels) return;
    const legendEl = el.goalLevels.querySelector('legend');
    clear(el.goalLevels);
    if (legendEl) el.goalLevels.appendChild(legendEl);
    const goal = goalIndex(list);
    list.level_codes.forEach(function (code, i) {
      const input = node('input');
      input.type = 'radio';
      input.name = 'knGoalLevel';
      input.value = code;
      input.checked = i === goal;
      add(
        el.goalLevels,
        add(node('label', 'kn-option'), input, node('span', null, levelName(list, code)))
      );
    });
    el.goalDate.value = state.exam || '';
  }

  function saveGoal(e) {
    e.preventDefault();
    const picked = el.goalLevels.querySelector('input[name="knGoalLevel"]:checked');
    if (picked) state.goal = picked.value;
    state.exam = el.goalDate.value || null;
    storeGoal();
    state.open = undefined;
    state.bucket = null;
    state.showAll = false;
    renderPath(state.summary);
    renderNext(state.summary);
  }

  // ---------------------------------------------------------------- next steps

  // The server's steps, the goal path's "learn" step and rule 2 from /prestudy-suggestion, in
  // rule order, at most three. A stale learner (E3) keeps "Do today's session" first.
  function nextSteps(s) {
    const steps = (s.next_steps || []).slice();
    const pre = state.prestudy && state.prestudy.suggestion;
    if (pre && pre.slug) {
      steps.push({
        key: 'knowledge.next.prestudy',
        href: '/test/' + encodeURIComponent(pre.slug) + '/prestudy',
        params: { title: pre.title || '', u: pre.unknown, n: pre.n },
      });
    }
    const list = primaryList(s);
    const focus = list && !locked(s) ? focusIndex(list) : null;
    if (focus != null && list.levels[focus].no_evidence > 0) {
      steps.push({
        key: 'knowledge.next.learn',
        focus: focus,
        params: {
          count: Math.min(LEARN_STEP, list.levels[focus].no_evidence),
          level: levelName(list, list.level_codes[focus]),
        },
      });
    }
    const stale = s.stale_days != null;
    const rank = function (st) {
      if (stale && st.key === 'knowledge.next.session') return 0;
      return STEP_RANK[st.key] || 99;
    };
    return steps
      .map(function (st, i) {
        return { st: st, i: i };
      })
      .sort(function (a, b) {
        return rank(a.st) - rank(b.st) || a.i - b.i;
      })
      .map(function (x) {
        return x.st;
      })
      .slice(0, MAX_STEPS);
  }

  function stepLabel(step) {
    const p = Object.assign({}, step.params || {});
    if (step.key === 'knowledge.next.learn') return trCount(step.key, p.count, p);
    if (p.n != null && step.key === 'knowledge.next.check') p.n = fmt(p.n);
    if (step.key === 'knowledge.next.prestudy') {
      p.u = fmt(p.u || 0);
      p.n = fmt(p.n || 0);
    }
    return tr(step.key, p);
  }

  // "Learn new words" opens the focus level on its new words.
  function showNewWords(index) {
    state.open = index;
    state.bucket = 'unseen';
    state.showAll = false;
    renderLevels(state.summary);
    const target = el.levels.children[index];
    if (target && target.scrollIntoView) target.scrollIntoView({ block: 'start' });
  }

  function renderNext(s) {
    const body = el.nextBody;
    clear(body);
    const steps = nextSteps(s);
    steps.forEach(function (step, i) {
      const item =
        step.focus == null
          ? linkButton(step.href, stepLabel(step), i > 0)
          : button('ld-btn' + (i > 0 ? ' ld-btn--ghost' : ''), stepLabel(step), function () {
              showNewWords(step.focus);
            });
      item.dataset.step = step.key;
      body.appendChild(item);
    });
    show(el.next, steps.length > 0);
  }

  // ---------------------------------------------------------------- this week, last 13 weeks

  // Direct checks per local day, from the UTC hours of /activity: {day number: [checks, wrong]}.
  function checksByDay() {
    const days = {};
    ((state.activity && state.activity.hours) || []).forEach(function (h) {
      const day = localDay(new Date(h[0]));
      const sum = days[day] || (days[day] = [0, 0]);
      sum[0] += h[1];
      sum[1] += h[2];
    });
    return days;
  }

  function weekdayName(day) {
    try {
      return new Intl.DateTimeFormat(locale(), { weekday: 'short', timeZone: 'UTC' }).format(
        new Date(day * DAY_MS)
      );
    } catch {
      return isoOfDay(day).slice(8);
    }
  }

  function renderWeek() {
    if (!state.activity) return;
    const byDay = checksByDay();
    const today = localDay(new Date());
    const body = el.weekBody;
    clear(body);
    let checks = 0;
    let wrong = 0;
    for (let day = today - 6; day <= today; day++) {
      const sum = byDay[day] || [0, 0];
      checks += sum[0];
      wrong += sum[1];
      const cell = node(
        'span',
        'kn-day' + (sum[0] ? ' kn-day--on' : '') + (day === today ? ' kn-day--today' : ''),
        sum[0] ? fmt(sum[0]) : ''
      );
      cell.title = fmtDate(isoOfDay(day));
      add(body, add(node('div'), cell, node('small', 'ld-muted', weekdayName(day))));
    }
    el.weekSummary.textContent = checks
      ? trCount('knowledge.week.summary', checks, {
          pct: Math.round((1 - wrong / checks) * 100),
        })
      : tr('knowledge.week.none');
    show(el.week, true);
  }

  // Thirteen 7-day columns ending today, oldest first.
  function weekColumns() {
    const today = localDay(new Date());
    const byDay = checksByDay();
    const cols = [];
    for (let w = WEEKS - 1; w >= 0; w--) {
      const col = { end: isoOfDay(today - w * 7), right: 0, wrong: 0 };
      for (let d = 0; d < 7; d++) {
        const sum = byDay[today - w * 7 - d];
        if (!sum) continue;
        col.right += sum[0] - sum[1];
        col.wrong += sum[1];
      }
      cols.push(col);
    }
    return cols;
  }

  function checksChart(cols) {
    const W = 340;
    const H = 130;
    const left = 30;
    const bottom = 20;
    const top = 8;
    const step = (W - left - 4) / cols.length;
    const max = Math.max.apply(
      null,
      [4].concat(
        cols.map(function (c) {
          return c.right + c.wrong;
        })
      )
    );
    const y = function (v) {
      return top + (1 - v / max) * (H - top - bottom);
    };
    const chart = svg('svg', {
      class: 'kn-chart',
      viewBox: '0 0 ' + W + ' ' + H,
      role: 'img',
      'aria-label': tr('knowledge.weeks.chart_label'),
    });
    [0, max].forEach(function (v) {
      add(
        chart,
        svg('line', { class: 'kn-chart__grid', x1: left, x2: W - 4, y1: y(v), y2: y(v) }),
        svg('text', { x: left - 4, y: y(v) + 3, class: 'kn-chart__y' }, fmt(v))
      );
    });
    const bar = function (cls, x, from, to) {
      return svg('rect', {
        class: cls,
        x: x,
        y: y(to),
        width: step - 4,
        height: y(from) - y(to),
        rx: 2,
      });
    };
    cols.forEach(function (c, i) {
      const x = left + i * step + 2;
      if (c.right) chart.appendChild(bar('kn-chart__ok', x, 0, c.right));
      if (c.wrong) chart.appendChild(bar('kn-chart__bad', x, c.right, c.right + c.wrong));
      if (i % 4 === 0) {
        chart.appendChild(
          svg('text', { x: x + (step - 4) / 2, y: H - 5, class: 'kn-chart__x' }, fmtDate(c.end))
        );
      }
    });
    return chart;
  }

  // The rated-known trend needs snapshots at least two weeks apart.
  function ratedTrend() {
    const points = ((state.activity && state.activity.rated) || [])
      .map(function (p) {
        const day = parseDay(p[0]);
        return day ? [day.getTime() / DAY_MS, p[1]] : null;
      })
      .filter(Boolean)
      .sort(function (a, b) {
        return a[0] - b[0];
      });
    const box = node('div', 'kn-stack');
    if (points.length < 2 || points[points.length - 1][0] - points[0][0] < 14) {
      return add(box, node('p', 'ld-small ld-muted kn-flush', tr('knowledge.weeks.trend_later')));
    }
    const first = points[0];
    const last = points[points.length - 1];
    const values = points.map(function (p) {
      return p[1];
    });
    const min = Math.min.apply(null, values);
    const range = Math.max(1, Math.max.apply(null, values) - min);
    const x = function (p) {
      return 30 + ((p[0] - first[0]) / (last[0] - first[0])) * 302;
    };
    const y = function (p) {
      return 8 + (1 - (p[1] - min) / range) * 46;
    };
    const chart = svg('svg', {
      class: 'kn-chart',
      viewBox: '0 0 340 64',
      role: 'img',
      'aria-label': tr('knowledge.weeks.trend'),
    });
    add(
      chart,
      svg('polyline', {
        class: 'kn-chart__line',
        points: points
          .map(function (p) {
            return x(p) + ',' + y(p);
          })
          .join(' '),
      }),
      svg('circle', { class: 'kn-chart__dot', cx: x(last), cy: y(last), r: 4 })
    );
    const change = last[1] - first[1];
    return add(
      box,
      prefixed('model', tr('knowledge.weeks.trend') + ': ' + (change > 0 ? '+' : '') + fmt(change)),
      chart
    );
  }

  function renderWeeks() {
    if (!state.activity) return;
    const body = el.weeksBody;
    clear(body);
    const cols = weekColumns();
    const any = cols.some(function (c) {
      return c.right + c.wrong > 0;
    });
    if (any) {
      const key = node('div', 'kn-legend');
      [
        ['known', 'knowledge.weeks.right'],
        ['wrong', 'knowledge.weeks.wrong'],
      ].forEach(function (p) {
        add(key, add(node('span'), node('i', 'kn-seg--' + p[0]), node('span', null, tr(p[1]))));
      });
      add(body, prefixed('answers', tr('knowledge.weeks.chart_label')), checksChart(cols), key);
    } else {
      add(body, node('p', 'ld-small ld-muted kn-flush', tr('knowledge.weeks.none')));
    }
    add(body, ratedTrend());
    show(el.weeks, true);
  }

  // ---------------------------------------------------------------- missed words, read next

  function familyName(family) {
    const key = 'knowledge.skills.family.' + family;
    const name = tr(key);
    return name === key ? String(family).replace(/_/g, ' ') : name;
  }

  function familyKind(family) {
    const key = 'knowledge.skills.kind.' + family;
    const kind = tr(key);
    return kind === key ? String(family).replace(/_/g, ' ') : kind;
  }

  function renderMissed(s) {
    const body = el.missedBody;
    clear(body);
    if (locked(s)) {
      const count = (s.missed_recent && s.missed_recent.meanings) || 0;
      if (count) {
        add(
          body,
          lockRow(trCount('knowledge.missed.locked', count), tr('knowledge.missed.locked_sub'))
        );
      }
      show(el.missed, count > 0);
      return;
    }
    const rows = (state.missed && state.missed.rows) || [];
    if (!rows.length) {
      show(el.missed, false);
      return;
    }
    const list = node('div', 'kn-words');
    rows.forEach(function (w) {
      const head = add(wordSpan('kn-word__w', w.word), node('small', 'ld-muted', w.reading || ''));
      let lead = trCount('knowledge.missed.times', w.misses || 1);
      if (w.family) {
        lead += ' · ' + tr('knowledge.missed.last', { kind: familyName(w.family) });
      }
      add(
        list,
        add(
          node('div', 'kn-word'),
          head,
          add(
            node('span', 'kn-word__md'),
            node('span', null, w.gloss || ''),
            node('small', 'ld-muted', lead)
          )
        )
      );
    });
    add(body, prefixed('answers', trCount('knowledge.missed.total', state.missed.total)), list);
    show(el.missed, true);
  }

  function renderReadNext() {
    const tests = (state.tests && state.tests.tests) || [];
    const body = el.readBody;
    clear(body);
    if (!tests.length) {
      show(el.readNext, false);
      return;
    }
    const card = node('div', 'ld-card ld-card--list');
    tests.forEach(function (t) {
      const a = node('a', 'kn-test');
      a.href =
        '/test/' + encodeURIComponent(t.slug) + '/preview?type=' + encodeURIComponent(t.test_type);
      add(
        a,
        add(
          node('span', 'kn-head'),
          wordSpan('kn-test__title', t.title),
          node('span', 'ld-tag', tr('knowledge.read.level', { n: t.difficulty }))
        ),
        stackBar(
          [
            [t.known, 'known'],
            [t.seen, 'seen'],
            [t.new, 'new'],
          ],
          t.total
        ),
        node(
          'span',
          'ld-small ld-muted',
          tr('knowledge.read.new', { new: fmt(t.new), total: fmt(t.total) })
        )
      );
      card.appendChild(a);
    });
    add(body, card, legend(['known', 'seen', 'new']));
    show(el.readNext, true);
  }

  // ---------------------------------------------------------------- skills, word list, Pro

  function shareBar(lo, hi, tickAt) {
    const bar = node('div', 'kn-range kn-range--thin');
    bar.setAttribute('aria-hidden', 'true');
    const fill = node('span', 'kn-range__fill');
    fill.style.left = pct(lo) + '%';
    fill.style.width = Math.max(0.5, pct(hi - lo)) + '%';
    bar.appendChild(fill);
    const tick = node('i', 'kn-range__tick');
    tick.style.left = pct(tickAt) + '%';
    bar.appendChild(tick);
    return bar;
  }

  function renderSkills(s) {
    const skills = s.skills || {};
    const families = skills.families || [];
    const body = el.skillsBody;
    clear(body);
    if (!families.length) {
      show(el.skills, false);
      return;
    }
    add(body, node('p', 'kn-prefix kn-flush', tr('knowledge.prefix.answers')));
    families.forEach(function (f) {
      const row = node('div', 'kn-skill');
      const head = add(node('div', 'kn-head'), node('b', null, familyName(f.family)));
      row.appendChild(head);
      if (f.shown) {
        const p = f.n ? f.correct / f.n : 0;
        head.appendChild(node('span', 'kn-skill__pct ld-num', Math.round(p * 100) + '%'));
        add(
          row,
          shareBar(f.lo, f.hi, p),
          node(
            'p',
            'ld-small ld-muted kn-flush',
            tr('knowledge.skills.tries', { n: fmt(f.n), m: fmt(f.meanings) })
          )
        );
      } else {
        add(
          row,
          node(
            'p',
            'ld-small ld-muted kn-flush',
            tr('knowledge.skills.not_enough', { kind: familyKind(f.family), m: fmt(f.meanings) })
          )
        );
      }
      body.appendChild(row);
    });
    const sentence = skills.sentence;
    if (sentence) {
      const by = {};
      families.forEach(function (f) {
        by[f.family] = f;
      });
      const weak = by[sentence.weak];
      const strong = by[sentence.strong];
      if (weak && strong) {
        add(
          body,
          node(
            'p',
            'kn-insight',
            tr('knowledge.skills.sentence', {
              weak: familyKind(weak.family),
              weak_pct: Math.round((weak.correct / weak.n) * 100),
              weak_n: fmt(weak.n),
              weak_m: fmt(weak.meanings),
              strong: familyKind(strong.family),
              strong_pct: Math.round((strong.correct / strong.n) * 100),
              strong_n: fmt(strong.n),
              strong_m: fmt(strong.meanings),
            })
          ),
          node('p', 'ld-small ld-muted kn-flush', tr('knowledge.skills.footnote'))
        );
      }
    }
    show(el.skills, true);
  }

  function renderWordList(s) {
    const body = el.wordListBody;
    clear(body);
    const w = s.watchlist;
    if (w && w.items) {
      add(
        body,
        stackBar(
          [
            [w.rated_known, 'known'],
            [w.seen_not_rated, 'seen'],
            [w.no_evidence, 'unseen'],
          ],
          w.items
        ),
        prefixed(
          'answers',
          countsLine([
            ['knowledge.count.known', w.rated_known],
            ['knowledge.count.seen', w.seen_not_rated],
            ['knowledge.count.unseen', w.no_evidence],
          ])
        )
      );
    } else {
      add(body, node('p', 'ld-small ld-muted kn-flush', tr('knowledge.wordlist.empty')));
    }
    show(el.wordList, true);
  }

  function renderPro(s) {
    const detail = s.detail || {};
    const body = el.proBody;
    clear(body);
    if (detail.level === 1) {
      show(el.proTeaser, false);
      return;
    }
    const t = s.pro_teaser || {};
    const clauses = [];
    if (t.tracked_meanings) {
      clauses.push(trCount('knowledge.pro.teaser_words', t.tracked_meanings));
    }
    if (t.missed_recent) {
      clauses.push(tr('knowledge.pro.teaser_missed', { count: fmt(t.missed_recent) }));
    }
    const list = primaryList(s);
    if (list && t.missing_next_level && t.next_level) {
      clauses.push(
        tr('knowledge.pro.teaser_next_level', {
          count: fmt(t.missing_next_level),
          level: levelName(list, t.next_level),
        })
      );
    }
    clauses.push(tr('knowledge.pro.teaser_export'));
    add(body, node('p', 'kn-flush', clauses.join(' · ')));

    if (detail.preview) {
      // Shadow mode (§3.3): a neutral note, no upsell.
      el.proTitle.textContent = tr('knowledge.pro.preview_title');
      add(body, node('p', 'ld-note kn-flush', tr('knowledge.pro.preview_note')));
    } else {
      el.proTitle.textContent = tr('knowledge.pro.title');
      if (window.LinguaPaywall && typeof window.LinguaPaywall.open === 'function') {
        add(body, button('ld-btn ld-btn--ghost', tr('knowledge.pro.see'), openPaywall));
      } else {
        add(body, node('p', 'ld-small ld-muted kn-flush', tr('knowledge.pro.available_with_pro')));
      }
    }
    show(el.proTeaser, true);
  }

  // ---------------------------------------------------------------- boot

  function bind() {
    if (el.retry) el.retry.addEventListener('click', load);
    if (el.goalOpen) el.goalOpen.addEventListener('click', fillGoalForm);
    if (el.goalForm) el.goalForm.addEventListener('submit', saveGoal);
    document.addEventListener('languageChanged', function () {
      if (state.summary) render(state.summary);
    });
  }

  function boot() {
    cacheEls();
    state.languageId = readLanguageId();
    readGoal();
    if (window.LinguaShell && window.LinguaShell.setTaskHeader) {
      window.LinguaShell.setTaskHeader({ glyph: GLYPHS[state.languageId] });
    }
    bind();
    load();
  }

  // Exactly once, whether this runs before DOMContentLoaded (deferred) or after it.
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
