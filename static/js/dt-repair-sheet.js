/**
 * DT guided self-repair: the app-style pop-up (wiki/features/dt-guided-self-repair.tech.md §8).
 *
 * After Submit the feedback opens as a full-screen sheet over the exercise (a centred 420 px card
 * on wide screens). One step per screen, three fixed zones (header with progress and close, stage,
 * action area), no scrolling. Each flagged sentence is a "fix" step: the learner's own sentence in
 * an editable field, an optional hint ladder, and a Check button that asks the server to re-check
 * the revision. The answer is only ever shown after the server hands it over (reveal).
 *
 * Exposed as a plain global (window.DTRepairSheet) because the standalone
 * DT page is a classic script while the session players are ES modules.
 *
 *   DTRepairSheet.open({ mode: 'pass'|'daily', session, items, fetch, returnFocus, onDone,
 *                        l1, l2, animate, autoAdvance, resume }) -> { close() }
 *
 * Daily practice ("Review past mistakes") works a step as a re-translation when the server says
 * `flow: 'retranslate'`: first a "your mistake" screen (the learner's own sentence with the flagged
 * parts marked), then, on Next, the sentence in their own language and an EMPTY box to translate it
 * again, then Check. A step with `flow: 'edit'` (the repair pass, or an item without a sentence-level
 * prompt) is the pre-filled "fix your sentence" box.
 *
 * Every request and response shape is the contract in tech §4. Nothing here invents a field.
 * Every failure degrades to a usable path (retry, the answer screen, or the host's own result view).
 */
(function () {
  'use strict';

  const BASE = '/api/dual-translation/repair';
  const WORD_KNOWN = '/api/dual-translation/word-known';
  const DEFAULT_AUTO_MS = 1600;
  const CHECK_TIMEOUT_MS = 7000;
  const CALL_TIMEOUT_MS = 10000;
  const FINISH_TIMEOUT_MS = 6000;
  const SURFACE = { pass: 'repair_pass', daily: 'daily_practice' };

  const ICON = {
    pen: '<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 17l1-4L14 3l3 3L7 16l-4 1z"/></svg>',
    bulb: '<svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 14a5.5 5.5 0 116 0v2H7v-2zM8 19h4"/></svg>',
    again:
      '<svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M16 10a6 6 0 11-2-4.5M14 2v4h-4"/></svg>',
    tick: '<svg width="44" height="44" viewBox="0 0 44 44" fill="none" stroke="currentColor" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 23l8 8 14-17"/></svg>',
    dash: '<svg width="44" height="44" viewBox="0 0 44 44" fill="none" stroke="currentColor" stroke-width="4.5" stroke-linecap="round" aria-hidden="true"><path d="M12 22h20"/></svg>',
    close:
      '<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M4 4l12 12M16 4L4 16"/></svg>',
  };

  // ------------------------------------------------------------------ helpers
  function fill(text, params) {
    return params
      ? String(text).replace(/\{(\w+)\}/g, (m, k) => (k in params ? params[k] : m))
      : String(text);
  }

  // LinguaI18n.t echoes the key on a miss, so a miss falls back to the English text.
  function tr(key, params, fallback) {
    const i18n = typeof window !== 'undefined' ? window.LinguaI18n : null;
    if (i18n && typeof i18n.t === 'function') {
      const v = i18n.t(key, params);
      if (v && v !== key) return v;
    }
    return fill(fallback || key, params);
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(
      /[&<>"']/g,
      (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
    );
  }

  // The client-side twin of the server's revision normalisation (tech §4.6).
  function norm(s) {
    return String(s == null ? '' : s)
      .normalize('NFC')
      .replace(/\r\n|\n|\t/g, ' ')
      .replace(/ {2,}/g, ' ')
      .trim();
  }

  function uuid() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') {
      try {
        return window.crypto.randomUUID();
      } catch {
        /* insecure context: fall through */
      }
    }
    if (window.ActiveTimer && typeof window.ActiveTimer.newEventId === 'function') {
      return window.ActiveTimer.newEventId();
    }
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
      const r = Math.floor(Math.random() * 16);
      return (c === 'x' ? r : (r & 3) | 8).toString(16);
    });
  }

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  // server counts go into markup: never anything but a non-negative integer
  const count = (v) => Math.max(0, Math.floor(Number(v) || 0));

  function mq(query) {
    try {
      return !!(window.matchMedia && window.matchMedia(query).matches);
    } catch {
      return false;
    }
  }

  // Server offsets are Python code points; JS strings are UTF-16. These two helpers keep marks
  // right for characters outside the BMP.
  function cpToIdx(str, n) {
    let idx = 0;
    let seen = 0;
    while (idx < str.length && seen < n) {
      idx += str.codePointAt(idx) > 0xffff ? 2 : 1;
      seen += 1;
    }
    return idx;
  }

  function mergeRanges(ranges) {
    const sorted = (ranges || [])
      .filter((r) => Array.isArray(r) && r[1] > r[0])
      .map((r) => [r[0], r[1]])
      .sort((a, b) => a[0] - b[0]);
    const out = [];
    sorted.forEach((r) => {
      const last = out[out.length - 1];
      if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
      else out.push(r);
    });
    return out;
  }

  // Wrap each code-point range of `text` in <tag>, escaping everything.
  function markup(text, ranges, tag) {
    const chars = Array.from(String(text || ''));
    const merged = mergeRanges(ranges);
    if (!merged.length) return esc(chars.join(''));
    let html = '';
    let pos = 0;
    merged.forEach((r) => {
      const s = Math.max(pos, Math.min(r[0], chars.length));
      const e = Math.min(r[1], chars.length);
      if (e <= s) return;
      html += esc(chars.slice(pos, s).join(''));
      html += `<${tag}>${esc(chars.slice(s, e).join(''))}</${tag}>`;
      pos = e;
    });
    return html + esc(chars.slice(pos).join(''));
  }

  // The "your mistake" marks: a wrong part is struck through (as on the answer screen), a
  // zero-width mark (a word left out) is a caret where it belongs. Nothing but the learner's own text.
  function markMistake(text, ranges) {
    const chars = Array.from(String(text || ''));
    const marks = (ranges || [])
      .filter((r) => Array.isArray(r) && r.length === 2 && r[1] >= r[0])
      .map((r) => [Math.max(0, r[0] | 0), Math.min(chars.length, r[1] | 0)])
      .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    let html = '';
    let pos = 0;
    marks.forEach((r) => {
      if (r[1] <= pos && r[0] < pos) return; // wholly inside what is already marked
      const from = Math.max(pos, r[0]);
      const to = Math.max(from, r[1]);
      html += esc(chars.slice(pos, from).join(''));
      if (to > from) {
        html += `<del>${esc(chars.slice(from, to).join(''))}</del>`;
      } else {
        const alt = esc(tr('dt_repair.gap_here', null, 'Something is missing here'));
        html += `<span class="dtr-gap" role="img" aria-label="${alt}"></span>`;
      }
      pos = to;
    });
    return html + esc(chars.slice(pos).join(''));
  }

  function uiLang() {
    const i18n = window.LinguaI18n;
    if (i18n && typeof i18n.currentLanguage === 'function') return i18n.currentLanguage() || 'en';
    return (document.documentElement && document.documentElement.lang) || 'en';
  }

  // "From your translation on {day}": a weekday within the last 6 days, else "Nov 3".
  function dayLabel(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
    if (!m) return '';
    const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const diff = Math.round((today - d) / 86400000);
    const opts = diff >= 0 && diff <= 6 ? { weekday: 'long' } : { month: 'short', day: 'numeric' };
    try {
      return new Intl.DateTimeFormat(uiLang(), opts).format(d);
    } catch {
      return String(iso);
    }
  }

  // The nearest occurrence of the "where" text to its reported offset, as a UTF-16 index (or -1).
  function locate(value, where) {
    if (!where || !where.text) return -1;
    const near = cpToIdx(value, where.start || 0);
    let best = -1;
    let from = 0;
    for (;;) {
      const k = value.indexOf(where.text, from);
      if (k < 0) break;
      if (best < 0 || Math.abs(k - near) < Math.abs(best - near)) best = k;
      from = k + 1;
    }
    return best;
  }

  // ------------------------------------------------- lock-in drill helpers (tech §18)
  // Equality for the drill's exact copies. The client twin of the server's Tier 0 equality
  // (§4.6 step 4): the sheet's own `norm` (NFC, spaces collapsed, trimmed) and then NFKC, so a
  // full-width letter or digit matches its half-width form. Case, ordinary punctuation and (for
  // Japanese) the kana script are NOT folded: a copy has to be a copy. The one exception is the
  // typographic quotes, dashes and ellipsis a keyboard cannot type: they match their plain forms, or
  // a reference sentence containing one could never be copied (review, 2026-12-04).
  const foldChar = (c) =>
    c
      .normalize('NFKC')
      .replace(/[\u2018\u2019\u201A\u201B\u2032]/g, "'")
      .replace(/[\u201C\u201D\u201E\u201F\u2033]/g, '"')
      .replace(/[\u2010-\u2015\u2212]/g, '-');
  const foldText = (s) => foldChar(s).replace(/\u2026/g, '...');
  function sameText(a, b) {
    return foldText(norm(a)) === foldText(norm(b));
  }

  const isSpace = (c) => /\s/.test(c);

  // The first place `typed` stops being `target`: {at, end}. `at` is a code-point index into
  // `typed`; `end` means the text is merely too short (the mark sits after its last character).
  // null when the two are the same. Extra spaces (leading, doubled, trailing) are skipped, as
  // `norm` does not count them.
  function firstDiff(typed, target) {
    const t = Array.from(String(typed == null ? '' : typed));
    const g = Array.from(String(target == null ? '' : target));
    let j = 0;
    for (let i = 0; i < t.length; i++) {
      const c = t[i];
      if (isSpace(c) && (i === 0 || isSpace(t[i - 1]) || j >= g.length)) continue;
      if (j >= g.length) return { at: i, end: false };
      if (foldChar(c) !== foldChar(g[j])) return { at: i, end: false };
      j += 1;
    }
    while (j < g.length && isSpace(g[j])) j += 1;
    return j < g.length ? { at: t.length, end: true } : null;
  }

  // The mirror under a drill box with the first wrong character marked (dotted underline).
  function markDiffHtml(value, diff) {
    if (!diff) return null;
    const chars = Array.from(String(value || ''));
    const at = Math.min(diff.at, chars.length);
    if (diff.end || at >= chars.length) {
      return `${esc(chars.join(''))}<span class="dtr-miss dtr-miss-end"></span>`;
    }
    return `${esc(chars.slice(0, at).join(''))}<span class="dtr-miss">${esc(chars[at])}</span>${esc(chars.slice(at + 1).join(''))}`;
  }

  // Gap spans from the server: sorted, inside the sentence, not overlapping, never empty.
  function cleanSpans(spans, len) {
    const out = [];
    (Array.isArray(spans) ? spans : [])
      .filter((r) => Array.isArray(r) && Number.isInteger(r[0]) && Number.isInteger(r[1]))
      .map((r) => [Math.max(0, r[0]), Math.min(len, r[1])])
      .filter((r) => r[1] > r[0])
      .sort((a, b) => a[0] - b[0])
      .forEach((r) => {
        const last = out[out.length - 1];
        if (!last || r[0] >= last[1]) out.push(r);
      });
    return out;
  }

  // Width of a gap in em, from the text it takes: a CJK character is one em, anything else less.
  function gapWidthEm(text) {
    let w = 0;
    Array.from(text).forEach((c) => {
      const n = c.codePointAt(0);
      w += n >= 0x2e80 && n <= 0xffef ? 1 : 0.6;
    });
    return Math.max(2.2, w + 0.8);
  }

  // The drill object from an answer response, checked and trimmed to what the sheet uses.
  // Anything unusable is "no drill": the learner just gets Next.
  function readDrill(d) {
    if (!d || typeof d !== 'object' || typeof d.copy_text !== 'string' || !norm(d.copy_text)) {
      return null;
    }
    const text = d.copy_text;
    const len = Array.from(text).length;
    const rounds = (Array.isArray(d.rounds) ? d.rounds : [])
      .slice(0, 3)
      .map((r) => ({
        gaps: cleanSpans(r && r.gaps, len),
        retry: cleanSpans(r && r.retry_gaps, len),
      }))
      .filter((r) => r.gaps.length);
    const prompt = typeof d.prompt_l1 === 'string' ? d.prompt_l1.trim() : '';
    return {
      trigger: d.trigger || null,
      text,
      marks: cleanSpans(d.copy_marks, len),
      copies: d.copies == null ? 5 : Math.min(20, count(d.copies)),
      rounds,
      full: d.full === 'retranslate' && prompt ? 'retranslate' : 'recall',
      prompt,
      gapMisses: Math.max(1, count(d.gap_misses) || 2),
    };
  }

  const NO_PASTE = ['insertFromPaste', 'insertFromDrop', 'insertFromYank'];
  // A phone keyboard must not touch a copy: no correction, no capitals, no suggestions.
  const PLAIN_INPUT =
    'autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false"';

  // ---------------------------------------------------------------- the sheet
  let current = null; // the one open sheet

  function open(opts) {
    if (current) current.dispose();
    const inst = createSheet(opts || {});
    current = inst;
    return { close: () => inst.requestClose(), dispose: () => inst.dispose() };
  }

  function createSheet(opts) {
    const mode = opts.mode === 'daily' ? 'daily' : 'pass';
    const surface = SURFACE[mode];
    const session = mode === 'pass' ? opts.session || {} : null;
    const doFetch = opts.fetch || (typeof window !== 'undefined' && window.authFetch);
    const animate =
      opts.animate !== false &&
      !mq('(prefers-reduced-motion: reduce)') &&
      !document.documentElement.classList.contains('dtr-noanim');
    const reduced = mq('(prefers-reduced-motion: reduce)');
    const autoMs =
      opts.autoAdvance === false || reduced
        ? 0
        : session && session.auto_advance_ms != null
          ? session.auto_advance_ms
          : DEFAULT_AUTO_MS;
    const l2 = (session && session.l2) || opts.l2 || '';
    const l1 = (session && session.l1) || opts.l1 || '';
    // The header seal (redesign mockup): 改 / 直 in the study language, none otherwise.
    const seal = { zh: '改', ja: '直' }[String(l2).toLowerCase().split(/[-_]/)[0]] || '';

    const S = {
      mode,
      view: null,
      i: 0,
      tk: 0,
      busy: false,
      closed: false,
      finishP: null,
      summary: null,
      timer: null,
      steps: (mode === 'pass' ? session.steps || [] : opts.items || []).map(makeStep),
    };

    function makeStep(st) {
      const level = st.hint_level | 0;
      // Re-translation (daily practice only): the box starts empty and the step opens on the
      // "your mistake" screen, unless a check was already made this sitting (a resume).
      const retranslate =
        mode === 'daily' && st.flow === 'retranslate' && st.step_kind !== 'unsure';
      const checked = st.last_text != null;
      const start = checked ? st.last_text : retranslate ? '' : st.learner_sentence || '';
      return Object.assign({}, st, {
        unsure: st.step_kind === 'unsure',
        direct: st.step_kind === 'direct',
        retranslate,
        stage: retranslate && !checked ? 'mistake' : 'fix',
        marks: Array.isArray(st.learner_marks) ? st.learner_marks : [],
        // true once the server holds a checked text for this sitting: only then do the offsets of
        // a `where` describe what is in the box (before that they describe the original sentence)
        serverText: checked,
        sameBefore: false,
        rungs: Array.isArray(st.hint_rungs) ? st.hint_rungs : [],
        value: start,
        checkedText: retranslate && !checked ? st.learner_sentence || '' : start,
        where: retranslate && !checked ? null : st.where || null,
        hintLevel: level,
        maxLevel: level,
        baseHints:
          mode === 'daily'
            ? (Array.isArray(st.hint_rungs) ? st.hint_rungs : []).filter((r) => r <= level).length
            : 0,
        hintsAsked: 0,
        noMore: false,
        hint: null,
        msg: '',
        errStreak: 0,
        hintFails: 0,
        pendingCheck: null,
        pointStale: false,
        closedNow: st.state === 'closed',
        outcome: st.outcome || null,
        answer: null,
        issueKind: null, // the kind of the mistake in the text just checked, once the server names it
        attempts: null, // {attempts, common}: every try this sitting, sent when the step closes
        reviewFrom: null,
        drill: null, // the lock-in drill the answer response offered (tech §18), or null
        dr: null, // its run state once the learner starts it
        openP: null,
        tShown: 0,
        tPrev: 0,
        tFirstEdit: 0,
        activeAcc: 0,
        eventId: null,
        timer: null,
        timerAcc: 0,
      });
    }

    // ------------------------------------------------------------- DOM shell
    const scrim = document.createElement('div');
    scrim.className = 'dtr-scrim';
    scrim.innerHTML = `
      <section class="dtr-sheet" id="dtr-sheet" role="dialog" aria-modal="true" aria-labelledby="dtr-h" data-mode="${mode}">
        <header class="dtr-hd">
          <button class="dtr-x ld-back" id="dtr-close" type="button" data-act="close"><span class="ld-back__chev" aria-hidden="true">‹</span><span>${esc(tr('common.back', null, 'Back'))}</span></button>
          <div class="dtr-title">${seal ? `<span class="ld-seal dtr-seal" lang="${esc(l2)}" aria-hidden="true">${seal}</span>` : ''}<div class="dtr-title__text"><b>${esc(tr('session.dt_repair_heading', null, 'Fix your sentences'))}</b><small>${esc(mode === 'daily' ? tr('dt_repair.subtitle_daily', null, 'Daily practice') : tr('dt_repair.subtitle_pass', null, 'Before your full feedback'))}</small></div></div>
          <div class="dtr-dots" id="dtr-dots"></div>
        </header>
        <div class="dtr-stage" id="dtr-stage"></div>
        <footer class="dtr-act" id="dtr-act"></footer>
        <div class="dtr-sr" id="dtr-live" role="status" aria-live="polite"></div>
      </section>`;
    const sheet = scrim.firstElementChild;
    const stageEl = sheet.querySelector('#dtr-stage');
    const actEl = sheet.querySelector('#dtr-act');
    const dotsEl = sheet.querySelector('#dtr-dots');
    const liveEl = sheet.querySelector('#dtr-live');
    const liveNode = document.createTextNode('');
    liveEl.appendChild(liveNode);
    let liveToggle = false;
    const $ = (sel) => sheet.querySelector(sel);

    // Whole-session timer (pass): one credit for the repair time at finish.
    const passTimer =
      mode === 'pass' && window.ActiveTimer && typeof window.ActiveTimer.create === 'function'
        ? window.ActiveTimer.create()
        : null;
    const passEventId = uuid();

    const cur = () => S.steps[S.i];

    function live(text) {
      liveToggle = !liveToggle;
      liveNode.nodeValue = String(text || '') + (liveToggle ? '' : ' ');
    }

    // -------------------------------------------------------------- network
    // Resolves {ok, status, data, network}; never rejects.
    async function api(path, body, timeoutMs) {
      const ctl = typeof AbortController !== 'undefined' ? new AbortController() : null;
      const timer = ctl ? setTimeout(() => ctl.abort(), timeoutMs || CALL_TIMEOUT_MS) : null;
      try {
        const res = await doFetch(BASE + path, {
          method: 'POST',
          body: JSON.stringify(body || {}),
          signal: ctl ? ctl.signal : undefined,
        });
        let data = await res.json().catch(() => ({}));
        if (data && data.data && typeof data.data === 'object' && !('status' in data)) {
          data = data.data;
        }
        return { ok: !!res.ok, status: res.status, data: data || {}, network: false };
      } catch {
        return { ok: false, status: 0, data: {}, network: true };
      } finally {
        if (timer) clearTimeout(timer);
      }
    }

    function sincePrev(s) {
      const now = Date.now();
      const ms = s.tPrev ? Math.max(0, Math.min(3600000, now - s.tPrev)) : 0;
      s.tPrev = now;
      return ms;
    }

    // Per-item active time (daily practice credits it on the call that closes the sitting).
    function startItemTimer(s) {
      s.eventId = uuid();
      s.timerAcc = 0;
      if (window.ActiveTimer && typeof window.ActiveTimer.create === 'function') {
        s.timer = window.ActiveTimer.create();
        s.timer.start();
      }
    }

    function activeFields(s) {
      if (mode !== 'daily' || !s.timer) return {};
      s.timerAcc += s.timer.stop();
      s.timer.start();
      return { active_ms: s.timerAcc, client_event_id: s.eventId };
    }

    function itemBody(s, extra) {
      return Object.assign({ surface, since_prev_ms: sincePrev(s) }, activeFields(s), extra || {});
    }

    // open / hint / check / reveal / dispute / skip share the "sitting must be open" wrapper.
    async function itemCall(s, action, body, timeoutMs) {
      if (s.openP) await s.openP;
      let r = await api(`/items/${s.item_id}/${action}`, body, timeoutMs);
      if (mode === 'daily' && r.status === 409 && r.data.error_code === 'NOT_OPENED') {
        s.openP = openItem(s);
        await s.openP;
        r = await api(`/items/${s.item_id}/${action}`, body, timeoutMs);
      }
      return r;
    }

    async function openItem(s) {
      const r = await api(`/items/${s.item_id}/open`, itemBodyLite(s));
      if (!r.ok) {
        // Open is bookkeeping: carry on to the fix view (tech §8.9).
        console.warn('dt-repair: open failed', r.status);
        return null;
      }
      const st = r.data && r.data.step;
      if (st && S.steps[S.i] === s && !s.hintsAsked && !s.touched) {
        if (st.hint_level != null) {
          s.hintLevel = st.hint_level | 0;
          s.maxLevel = Math.max(s.maxLevel, s.hintLevel);
          if (mode === 'daily') s.baseHints = s.rungs.filter((x) => x <= s.hintLevel).length;
        }
        // a re-translation's first `where` points into the original sentence, not into the box
        if (st.where && (!s.retranslate || st.last_text != null)) s.where = st.where;
        if (
          st.last_text != null &&
          (s.value === s.learner_sentence || (s.retranslate && !s.value))
        ) {
          s.value = st.last_text;
          s.checkedText = st.last_text;
          s.serverText = true;
        }
        if (S.view === 'fix') refreshField();
      }
      return st || null;
    }

    function itemBodyLite(s) {
      return { surface, since_prev_ms: sincePrev(s) };
    }

    // ---------------------------------------------------------------- views
    function dots() {
      const showDots =
        [
          'mistake',
          'fix',
          'ok',
          'kept',
          'reveal',
          'alt',
          'answer_loading',
          'review',
          'drill_copy',
          'drill_gaps',
          'drill_full',
        ].includes(S.view) && S.steps.length > 1;
      dotsEl.innerHTML = showDots
        ? S.steps
            .map((_, k) => `<i class="${k < S.i ? 'dtr-done' : k === S.i ? 'dtr-cur' : ''}"></i>`)
            .join('') +
          `<span class="dtr-sr">${esc(tr('dt_repair.progress', { i: S.i + 1, n: S.steps.length }, 'Sentence {i} of {n}'))}</span>`
        : '';
    }

    function isLast() {
      for (let k = S.i + 1; k < S.steps.length; k++) if (!S.steps[k].closedNow) return false;
      return true;
    }

    function nextLabel() {
      return isLast() ? tr('dt_repair.finish', null, 'Finish') : tr('dt_repair.next', null, 'Next');
    }

    function primaryBtn(id, label, act) {
      return `<button class="dtr-btn dtr-primary" id="${id}" type="button" data-act="${act}">${esc(label)}</button>`;
    }

    function viewHtml(view) {
      const s = cur();
      if (view === 'result') {
        const n = S.steps.length;
        const q = S.steps.every((x) => x.unsure || x.direct);
        const key = `dt_repair.result_${q ? 'look' : 'fix'}_${n === 1 ? 'one' : 'many'}`;
        const fall = {
          one: q ? 'sentence to look at' : 'sentence to fix',
          many: q ? 'sentences to look at' : 'sentences to fix',
        };
        const nClean = session && session.n_clean > 0 ? session.n_clean : 0;
        return {
          stage: `<div class="dtr-moment"><div class="dtr-big" aria-hidden="true">${n}</div><h2 id="dtr-h" tabindex="-1"><span class="dtr-sr">${n} </span>${esc(tr(key, null, fall[n === 1 ? 'one' : 'many']))}</h2>${
            nClean
              ? `<p>${esc(tr('dt_repair.result_others_fine', { n: nClean }, 'The other {n} look fine.'))}</p>`
              : ''
          }</div>`,
          act: primaryBtn('dtr-go', tr('dt_repair.start', null, 'Start'), 'go'),
        };
      }
      if (view === 'clean') {
        return {
          stage: `<div class="dtr-moment"><div class="dtr-badge dtr-pop">${ICON.tick}</div><h2 id="dtr-h" tabindex="-1">${esc(tr('dt_repair.clean_title', null, 'No issues found'))}</h2><p>${esc(tr('dt_repair.clean_body', null, 'Nothing was flagged in your translation.'))}</p></div>`,
          act: primaryBtn('dtr-done', tr('dt_repair.done', null, 'Done'), 'done'),
        };
      }
      if (view === 'mistake') return mistakeHtml(s);
      if (view === 'fix') return fixHtml(s);
      if (view === 'ok') {
        const sub = fixedSub(s);
        return {
          stage: `<div class="dtr-moment"><div class="dtr-badge dtr-pop">${ICON.tick}</div><h2 id="dtr-h" tabindex="-1">${esc(tr('dt_repair.fixed', null, 'Fixed'))}</h2><p>${esc(sub)}</p></div>`,
          act: primaryBtn('dtr-next', nextLabel(), 'next'),
        };
      }
      if (view === 'kept') {
        return {
          stage: `<div class="dtr-moment"><div class="dtr-badge dtr-n dtr-pop">${ICON.dash}</div><h2 id="dtr-h" tabindex="-1">${esc(tr('dt_repair.kept_title', null, 'Kept as written'))}</h2><p>${esc(tr('dt_repair.kept_body', null, 'We’ll leave this one alone.'))}</p></div>`,
          act: primaryBtn('dtr-next', nextLabel(), 'next'),
        };
      }
      if (view === 'reveal' || view === 'alt') return answerHtml(s);
      if (view === 'review') return reviewHtml(s);
      if (view === 'drill_copy') return copyHtml(s);
      if (view === 'drill_gaps') return gapsHtml(s);
      if (view === 'drill_full') return fullHtml(s);
      if (view === 'answer_loading') {
        return {
          stage: `<div class="dtr-moment"><h2 id="dtr-h" class="dtr-sr" tabindex="-1">${esc(tr('dt_repair.loading', null, 'Loading…'))}</h2><span class="dtr-spin dtr-spinner-big" aria-hidden="true"></span></div>`,
          act: '',
        };
      }
      if (view === 'answer_failed') {
        return {
          stage: `<div class="dtr-moment"><h2 id="dtr-h" tabindex="-1">${esc(tr('dt_repair.answer_failed', null, 'Couldn’t load the answer.'))}</h2></div>`,
          act:
            primaryBtn('dtr-retry', tr('dt_repair.retry', null, 'Try again'), 'retry') +
            `<div class="dtr-quiet"><button class="dtr-txt" id="dtr-skip" type="button" data-act="skip">${esc(tr('dt_repair.skip_sentence', null, 'Skip this sentence'))}</button></div>`,
        };
      }
      if (view === 'summary') {
        const c = S.summary || clientTally();
        const title =
          mode === 'daily'
            ? tr('dt_repair.summary_daily_title', null, 'Practice done')
            : tr('dt_repair.summary_title', null, 'All done');
        const third =
          mode === 'daily'
            ? tr('dt_repair.summary_later', null, 'Back in practice later')
            : tr('dt_repair.summary_saved', null, 'Saved to practice');
        return {
          stage: `<div class="dtr-moment"><h2 id="dtr-h" tabindex="-1">${esc(title)}</h2><ul class="dtr-tally"><li><span>${esc(tr('dt_repair.summary_fixed', null, 'Fixed yourself'))}</span> <b>${count(c.fixed_yourself)}</b></li><li><span>${esc(tr('dt_repair.summary_help', null, 'Needed help'))}</span> <b>${count(c.needed_help)}</b></li><li><span>${esc(third)}</span> <b>${count(c.saved_to_practice)}</b></li></ul></div>`,
          act: primaryBtn('dtr-done', tr('dt_repair.done', null, 'Done'), 'done'),
        };
      }
      return { stage: '', act: '' };
    }

    function fixedSub(s) {
      // hints_used already excludes the free "where" level a daily sitting opens with
      const n = s.hintsUsedNow != null ? s.hintsUsedNow : s.hintsAsked;
      return n === 0
        ? mode === 'daily'
          ? tr('dt_repair.fixed_no_more', null, 'Without any more help')
          : tr('dt_repair.fixed_own', null, 'On your own')
        : n === 1
          ? tr('dt_repair.fixed_hints_one', null, 'With 1 hint')
          : tr('dt_repair.fixed_hints_many', { n }, 'With {n} hints');
    }

    function promptText(s) {
      // daily items carry their own whole-passage fallback; the pass sends it once on the session
      return s.prompt_l1 || s.prompt_l1_passage || (session && session.prompt_l1_passage) || '';
    }

    // A daily set can mix passages: each step says its own languages (tech §4.2).
    const l1Of = (s) => (s && s.l1) || l1;
    const l2Of = (s) => (s && s.l2) || l2;

    function promptHtml(s) {
      // The "look at the underlined part" cue on the prompt is not in the contract (no L1 span).
      return esc(promptText(s));
    }

    function hintLabel(s) {
      if (s.hintFails >= 2 || s.noMore || !nextRung(s))
        return tr('dt_repair.show_answer', null, 'Show answer');
      return s.hintsAsked > 0
        ? tr('dt_repair.hint_another', null, 'Another hint')
        : tr('dt_repair.hint_need', null, 'Need a hint?');
    }

    function nextRung(s) {
      return s.rungs.find((r) => r > s.hintLevel);
    }

    function eyebrowHtml(s) {
      return s.from_date != null && s.from_date !== ''
        ? `<p class="dtr-eyebrow">${esc(tr('dt_repair.from_date', { day: dayLabel(s.from_date) }, 'From your translation on {day}'))}</p>`
        : '';
    }

    // Daily practice, first screen of a re-translation: the learner's own sentence as it was
    // flagged, and why (the server never sends a reason that names the correct words: those
    // would hand over the answer to the next screen).
    function mistakeHtml(s) {
      const L = l2Of(s);
      const lang = L ? ` lang="${esc(L)}"` : '';
      const fine = tr('dt_repair.mine_fine', null, 'Mine is fine');
      const why = (Array.isArray(s.reasons) ? s.reasons : [])
        .map(
          (r) =>
            `<p class="dtr-why dtr-reason" ${r.lang ? `lang="${esc(r.lang)}"` : ''}><strong>${esc(r.kind)}</strong> ${esc(r.text)}</p>`
        )
        .join('');
      return {
        stage:
          eyebrowHtml(s) +
          `<div class="dtr-orig" id="dtr-orig"><h2 id="dtr-h" tabindex="-1">${esc(tr('dt_repair.mistake_title', null, 'Your mistake'))}</h2>` +
          `<div class="dtr-cmp dtr-mine" id="dtr-cmp-mine"><span class="dtr-tag">${esc(tr('dt_repair.you_wrote', null, 'You wrote'))}</span><span class="dtr-sent"${lang}>${markMistake(s.learner_sentence, s.marks)}</span></div>${why}</div>`,
        act:
          `<div class="dtr-quiet"><button class="dtr-txt" id="dtr-fine" type="button" data-act="fine">${esc(fine)}</button></div>` +
          primaryBtn('dtr-translate', tr('dt_repair.next', null, 'Next'), 'translate'),
      };
    }

    function fixHtml(s) {
      const retr = s.retranslate;
      const label = s.unsure
        ? tr('dt_repair.label_unsure', null, 'This part may need another look')
        : retr
          ? tr('dt_repair.label_translate', null, 'Your translation')
          : tr('dt_repair.label_fix', null, 'Fix your sentence');
      // a re-translation had its "from your translation on ..." line on the mistake screen
      const eyebrow = retr ? '' : eyebrowHtml(s);
      const pText = promptText(s);
      const prompt = pText
        ? `<button class="dtr-prompt${retr ? ' dtr-source' : ''}" id="dtr-prompt" type="button" data-act="prompt" ${l1Of(s) ? `lang="${esc(l1Of(s))}"` : ''} tabindex="-1"><span>${promptHtml(s)}</span></button>`
        : '';
      const fine = tr('dt_repair.mine_fine', null, 'Mine is fine');
      const check = tr('dt_repair.check', null, 'Check');
      // "Mine is fine" defends a sentence the learner has in front of them: a re-translation
      // offers it on the mistake screen, where the flag is shown, not over an empty box.
      const fineBtn = retr
        ? ''
        : `<button class="dtr-txt" id="dtr-fine" type="button" data-act="fine">${esc(fine)}</button>`;
      const act = s.unsure
        ? `<div class="dtr-pair"><button class="dtr-btn dtr-plain" id="dtr-fine" type="button" data-act="fine">${esc(fine)}</button><button class="dtr-btn dtr-plain" id="dtr-check" type="button" data-act="check">${esc(check)}</button></div>`
        : `<div class="dtr-quiet"><button class="dtr-txt" id="dtr-hint" type="button" data-act="hint">${esc(hintLabel(s))}</button>${fineBtn}</div>${primaryBtn('dtr-check', s.errStreak >= 2 ? tr('dt_repair.show_answer', null, 'Show answer') : check, 'check')}`;
      const placeholder = retr
        ? ` placeholder="${esc(tr('dt_repair.placeholder_translate', null, 'Type your translation'))}"`
        : '';
      return {
        stage:
          eyebrow +
          prompt +
          `<label class="dtr-lab" id="dtr-lab" for="dtr-ta" tabindex="-1">${ICON.pen}<span>${esc(label)}</span></label>` +
          `<div class="dtr-field" id="dtr-field" ${l2Of(s) ? `lang="${esc(l2Of(s))}"` : ''}><div class="dtr-mirror" id="dtr-mirror" aria-hidden="true"></div><textarea id="dtr-ta" rows="1" spellcheck="false" autocapitalize="off" autocomplete="off" autocorrect="off" enterkeyhint="done"${placeholder} aria-describedby="dtr-slot">${esc(s.value)}</textarea></div>` +
          `<div class="dtr-slot" id="dtr-slot"></div>`,
        act,
      };
    }

    function answerHtml(s) {
      const a = s.answer || {};
      const heading =
        a.heading === 'no_issue'
          ? tr('dt_repair.compare_no_issue', null, 'No issue found. Compare:')
          : a.heading === 'disputed'
            ? tr('dt_repair.compare_disputed', null, 'Noted. Compare:')
            : tr('dt_repair.compare', null, 'Compare');
      const L = a.l2 || l2Of(s);
      // A re-translation that was accepted as another good wording shows that wording; one that
      // ended with the answer shows the mistake it was practising (the sentence in the box was
      // never the one the marks belong to).
      const accepted = s.retranslate && a.heading === 'no_issue' && s.checkedText;
      const mine = accepted
        ? esc(s.checkedText)
        : markup(
            a.learner_sentence != null ? a.learner_sentence : s.learner_sentence,
            a.learner_marks,
            'del'
          );
      const mineTag =
        s.retranslate && !accepted
          ? tr('dt_repair.mistake_tag', null, 'Your mistake')
          : tr('dt_repair.you_wrote', null, 'You wrote');
      const ans = markup(a.answer_sentence, a.answer_marks, 'b');
      const lang = L ? ` lang="${esc(L)}"` : '';
      const why = a.explanation
        ? `<p class="dtr-why" ${a.explanation_lang ? `lang="${esc(a.explanation_lang)}"` : ''}>${esc(a.explanation)}</p>`
        : '';
      // After at least one check the comparison starts from the attempt just submitted, not the
      // original sentence: that attempt with its flagged part marked, then the same attempt with
      // only that part corrected (when the correction is local), then the model answer.
      const last = !accepted && a.last_sentence ? a.last_sentence : null;
      const mineBlock = last
        ? `<div class="dtr-cmp dtr-mine" id="dtr-cmp-mine"><span class="dtr-tag">${esc(tr('dt_repair.last_try', null, 'Your last try'))}</span><span class="dtr-sent"${lang}>${markMistake(last, a.last_marks)}</span></div>` +
          (a.corrected_sentence
            ? `<div class="dtr-cmp dtr-fixd" id="dtr-cmp-fixd"><span class="dtr-tag">${esc(tr('dt_repair.corrected', null, 'Corrected'))}</span><span class="dtr-sent"${lang}>${markup(a.corrected_sentence, a.corrected_marks, 'b')}</span></div>`
            : '')
        : `<div class="dtr-cmp dtr-mine" id="dtr-cmp-mine"><span class="dtr-tag">${esc(mineTag)}</span><span class="dtr-sent"${lang}>${mine}</span></div>`;
      const ansTag = last
        ? tr('dt_repair.model_answer', null, 'Model answer')
        : tr('dt_repair.answer', null, 'Answer');
      const review = hasAttempts(s, 1)
        ? `<div class="dtr-quiet"><button class="dtr-txt" id="dtr-review" type="button" data-act="review">${esc(tr('dt_repair.see_attempts', null, 'See your attempts'))}</button></div>`
        : '';
      return {
        stage:
          `<div class="dtr-orig" id="dtr-orig"><h2 id="dtr-h" tabindex="-1">${esc(heading)}</h2>` +
          mineBlock +
          `<div class="dtr-cmp dtr-ans" id="dtr-cmp-ans"><span class="dtr-tag">${esc(ansTag)}</span><span class="dtr-sent"${lang}>${ans}</span></div>` +
          `${why}${askHtml(s, L)}</div>`,
        act:
          review +
          (s.drill
            ? primaryBtn('dtr-drill', tr('dt_repair.drill_start', null, 'Practise it'), 'drill')
            : primaryBtn('dtr-next', nextLabel(), 'next')),
      };
    }

    // "Did you know this word?" under the answer, for each wrong-word mistake in the sentence.
    // Optional: Next works without an answer. The answer is kept on the step (s.asked).
    function askHtml(s, L) {
      const words = (s.answer && Array.isArray(s.answer.ask_words) && s.answer.ask_words) || [];
      if (!words.length) return '';
      return `<div class="dtr-ask" id="dtr-ask">${words.map((w) => askWordHtml(s, w, L)).join('')}</div>`;
    }

    function askWordHtml(s, w, L) {
      const state = (s.asked || {})[w.error_id];
      const word = `<b${L ? ` lang="${esc(L)}"` : ''}>${esc(w.word)}</b>`;
      let body;
      if (state === 'new' || state === 'mixed') {
        body = `<p class="dtr-ask-q" role="status">${word} · ${esc(
          state === 'new'
            ? tr('dt_repair.ask_saved_new', null, 'Noted: a new word')
            : tr('dt_repair.ask_saved_mixed', null, 'Noted: you mixed up two words')
        )}</p>`;
      } else {
        const busy = state === 'saving' ? ' disabled' : '';
        const err =
          state === 'error'
            ? `<p class="dtr-ask-err">${esc(tr('dt_repair.ask_error', null, "Couldn't save that. Try again."))}</p>`
            : '';
        body =
          `<p class="dtr-ask-q">${esc(tr('dt_repair.ask_known', null, 'Did you know this word?'))} ${word}</p>` +
          `<div class="dtr-ask-btns"><button class="dtr-btn dtr-plain dtr-ask-b" type="button" data-act="known" data-ans="new" data-eid="${esc(w.error_id)}"${busy}>${esc(tr('dt_repair.ask_new', null, 'New to me'))}</button>` +
          `<button class="dtr-btn dtr-plain dtr-ask-b" type="button" data-act="known" data-ans="mixed" data-eid="${esc(w.error_id)}"${busy}>${esc(tr('dt_repair.ask_mixed', null, 'Knew it, mixed them up'))}</button></div>` +
          err;
      }
      return `<div class="dtr-askw" data-eid="${esc(w.error_id)}">${body}</div>`;
    }

    async function answerKnown(btn) {
      const s = cur();
      const eid = Number(btn.dataset.eid);
      const ans = btn.dataset.ans;
      const words = (s && s.answer && s.answer.ask_words) || [];
      const w = words.find((x) => x.error_id === eid);
      if (!w || (ans !== 'new' && ans !== 'mixed')) return;
      s.asked = s.asked || {};
      const redraw = () => {
        const box = $(`.dtr-askw[data-eid="${eid}"]`);
        if (box) box.outerHTML = askWordHtml(s, w, (s.answer && s.answer.l2) || l2Of(s));
      };
      s.asked[eid] = 'saving';
      redraw();
      let ok = false;
      try {
        const res = await doFetch(WORD_KNOWN, {
          method: 'POST',
          body: JSON.stringify({ error_ids: [eid], answer: ans }),
        });
        ok = !!(res && res.ok);
      } catch {
        ok = false;
      }
      s.asked[eid] = ok ? ans : 'error';
      redraw();
      if (ok)
        live(
          ans === 'new'
            ? tr('dt_repair.ask_saved_new', null, 'Noted: a new word')
            : tr('dt_repair.ask_saved_mixed', null, 'Noted: you mixed up two words')
        );
    }

    // At least `n` checked attempts this sitting (the original sentence is not one).
    function hasAttempts(s, n) {
      const list = s && s.attempts && Array.isArray(s.attempts.attempts) ? s.attempts.attempts : [];
      return list.filter((x) => x && x.result !== 'original').length >= n;
    }

    // Every try at the sentence this sitting, oldest first, with what was flagged in each, and the
    // kinds of mistake that came up more than once.
    function reviewHtml(s) {
      const data = s.attempts || {};
      const list = Array.isArray(data.attempts) ? data.attempts : [];
      const L = l2Of(s);
      const lang = L ? ` lang="${esc(L)}"` : '';
      const kindsHtml = (kinds) =>
        (kinds || [])
          .map(
            (k) =>
              `<span class="dtr-kind" ${k.lang ? `lang="${esc(k.lang)}"` : ''}>${esc(k.text)}</span>`
          )
          .join('');
      let tryNo = 0;
      const rows = list
        .map((x) => {
          const original = x.result === 'original';
          if (!original) tryNo += 1;
          const ok = x.result === 'fixed' || x.result === 'no_issue_found';
          const tag = original
            ? tr('dt_repair.attempt_original', null, 'Original')
            : tr('dt_repair.attempt_n', { n: tryNo }, 'Try {n}');
          const icon = ok ? '✓' : '✗';
          const state = ok
            ? tr('dt_repair.attempt_ok', null, 'Accepted')
            : tr('dt_repair.attempt_flagged', null, 'Flagged');
          return (
            `<li class="dtr-att${ok ? ' dtr-att-ok' : ''}"><span class="dtr-tag"><span aria-hidden="true">${icon}</span> ${esc(tag)}<span class="dtr-sr"> (${esc(state)})</span></span>` +
            `<span class="dtr-sent"${lang}>${ok ? esc(x.text) : markMistake(x.text, x.marks)}</span>` +
            (ok ? '' : `<span class="dtr-kinds">${kindsHtml(x.kinds)}</span>`) +
            '</li>'
          );
        })
        .join('');
      const common = Array.isArray(data.common) ? data.common : [];
      const commonHtml = common.length
        ? `<p class="dtr-common"><b>${esc(tr('dt_repair.keeps_coming_up', null, 'Keeps coming up:'))}</b> ${common
            .map(
              (k) =>
                `<span class="dtr-kind" ${k.lang ? `lang="${esc(k.lang)}"` : ''}>${esc(k.text)} ×${count(k.count)}</span>`
            )
            .join(' ')}</p>`
        : '';
      const fromAnswer = s.reviewFrom === 'reveal' || s.reviewFrom === 'alt';
      const title = fromAnswer
        ? tr('dt_repair.attempts_title', null, 'Your attempts')
        : tr('dt_repair.fixed', null, 'Fixed');
      const badge = fromAnswer
        ? ''
        : `<div class="dtr-badge dtr-badge-sm dtr-pop">${ICON.tick}</div>`;
      return {
        stage:
          `<div class="dtr-review">${badge}<h2 id="dtr-h" tabindex="-1">${esc(title)}</h2>` +
          (fromAnswer ? '' : `<p class="dtr-sub">${esc(fixedSub(s))}</p>`) +
          commonHtml +
          `<ol class="dtr-atts">${rows}</ol></div>`,
        act: fromAnswer
          ? primaryBtn(
              'dtr-back',
              tr('dt_repair.back_to_answer', null, 'Back to the answer'),
              'unreview'
            )
          : primaryBtn('dtr-next', nextLabel(), 'next'),
      };
    }

    // ------------------------------------------------------------ rendering
    function render(view, opt) {
      clearTimeout(S.timer);
      S.view = view;
      S.tk += 1;
      const html = viewHtml(view);
      S.rendering = true; // a focused input going away is not a blur to judge
      stageEl.innerHTML = html.stage;
      actEl.innerHTML = html.act;
      S.rendering = false;
      const dr = DRILL_VIEWS.includes(view) && cur() ? cur().dr : null;
      sheet.dataset.view = view;
      sheet.dataset.fieldState = '';
      sheet.dataset.drill = dr ? dr.phase : '';
      sheet.dataset.i = String(S.i);
      sheet.setAttribute(
        'aria-labelledby',
        view === 'fix' || (dr && dr.phase === 'full') ? 'dtr-lab' : 'dtr-h'
      );
      stageEl.classList.remove('dtr-hinted');
      dots();
      if (animate && !(opt && opt.quiet)) {
        [stageEl, actEl].forEach((el) => {
          el.classList.remove('dtr-in');
          void el.offsetWidth;
          el.classList.add('dtr-in');
        });
      }
      if (view === 'fix') {
        const s = cur();
        s.tShown = s.tShown || Date.now();
        refreshField();
        focusField();
      } else if (dr) {
        initDrill(dr);
      } else {
        const h = stageEl.querySelector('h2');
        if (h) h.focus({ preventScroll: true });
        if (view === 'reveal' || view === 'alt' || view === 'mistake') fitAnswer();
      }
      if (
        ((view === 'ok' || view === 'kept') && autoMs > 0) ||
        (dr && dr.phase === 'end' && dr.ended === 'completed' && !dr.end.showAnswer && autoMs > 0)
      ) {
        S.timer = setTimeout(() => next(), autoMs);
      }
      const ann =
        view === 'ok'
          ? tr('dt_repair.fixed', null, 'Fixed')
          : view === 'kept'
            ? tr('dt_repair.kept_title', null, 'Kept as written')
            : '';
      if (ann) live(ann);
      else if (
        view === 'review' &&
        !(cur() && (cur().reviewFrom === 'reveal' || cur().reviewFrom === 'alt'))
      )
        live(tr('dt_repair.fixed', null, 'Fixed'));
    }

    function focusField() {
      const ta = $('#dtr-ta');
      if (!ta) return;
      if (mq('(pointer: fine)')) {
        ta.focus({ preventScroll: true });
        ta.setSelectionRange(ta.value.length, ta.value.length);
      } else {
        const lab = $('#dtr-lab');
        if (lab) lab.focus({ preventScroll: true });
      }
    }

    // Everything on the fix view that depends on the step's runtime state.
    function refreshField() {
      slot(false);
      const hb = $('#dtr-hint');
      if (hb) hb.textContent = hintLabel(cur());
      const cb = $('#dtr-check');
      if (cb && !S.busy)
        cb.textContent =
          cur().errStreak >= 2 && !cur().unsure
            ? tr('dt_repair.show_answer', null, 'Show answer')
            : tr('dt_repair.check', null, 'Check');
      const pr = $('#dtr-prompt');
      if (pr) {
        pr.firstElementChild.innerHTML = promptHtml(cur());
      }
      paint();
    }

    // The mirror layer under the textarea draws the "where" underline.
    // paint() runs on every keystroke, so it caches the field elements
    // (re-queried only when the view re-renders them) and skips the mirror
    // rewrite + type-size steps when the underline HTML is unchanged.
    // A viewport change can change what fits without changing the HTML,
    // so vv() forces a repaint.
    let paintEls = null;
    let paintHtml = null;
    let paintPrompt = null;
    function paint(force) {
      const s = cur();
      if (!s) return;
      if (!paintEls || !paintEls.ta.isConnected) {
        const ta = $('#dtr-ta');
        const m = $('#dtr-mirror');
        const f = $('#dtr-field');
        if (!ta || !m || !f) return;
        paintEls = { ta, m, f, pr: $('#dtr-prompt') };
        paintHtml = null;
        paintPrompt = null;
      }
      const { ta, m, f, pr } = paintEls;
      const v = ta.value;
      const w = s.where;
      let html = null;
      if (w && w.point) {
        if (!s.pointStale) {
          const at = Math.min(cpToIdx(v, w.start || 0), v.length);
          html = `${esc(v.slice(0, at))}<span class="dtr-pt"></span>${esc(v.slice(at))}`;
        }
      } else if (w && w.text) {
        const k = locate(v, w);
        if (k >= 0) {
          html = `${esc(v.slice(0, k))}<mark${s.unsure ? ' class="dtr-maybe"' : ''}>${esc(w.text)}</mark>${esc(v.slice(k + w.text.length))}`;
        }
      }
      const mirrorHtml = (html == null ? esc(v) : html) + '\u200b';
      // Prompt overflow is a layout read: take it before the writes below,
      // and only when the prompt text changed (or a repaint is forced).
      const sp = pr && pr.firstElementChild;
      const promptText = sp ? sp.textContent : null;
      const promptMore =
        sp && (force || promptText !== paintPrompt) ? sp.scrollHeight > sp.clientHeight + 1 : null;
      if (force || mirrorHtml !== paintHtml) {
        paintHtml = mirrorHtml;
        m.innerHTML = mirrorHtml;
        // Long sentence: step the type down until it fits; past the last step the field scrolls itself.
        f.classList.remove('dtr-f1', 'dtr-f2', 'dtr-f3');
        for (const c of ['dtr-f1', 'dtr-f2', 'dtr-f3']) {
          if (m.scrollHeight <= m.clientHeight + 1) break;
          f.classList.add(c);
        }
      }
      m.scrollTop = ta.scrollTop;
      if (pr && promptMore !== null) {
        paintPrompt = promptText;
        pr.classList.toggle('dtr-more', promptMore);
        pr.tabIndex = promptMore ? 0 : -1;
      }
    }

    // The single hint slot: a new hint or message replaces what was there.
    function slot(anim) {
      const s = cur();
      const el = $('#dtr-slot');
      if (!s || !el) return;
      let h = '';
      const msg = (key, fb) => `${ICON.again}<p>${esc(tr(key, null, fb))}</p>`;
      if (s.msg === 'still') {
        h =
          s.issueKind && s.issueKind.text
            ? `${ICON.again}<p>${esc(tr('dt_repair.still_kind', null, 'Still not quite. Look at the marked part:'))} <b ${s.issueKind.lang ? `lang="${esc(s.issueKind.lang)}"` : ''}>${esc(s.issueKind.text)}</b></p>`
            : nextRung(s) && !s.noMore
              ? msg('dt_repair.still', 'Still not quite. Try again, or take a hint.')
              : msg('dt_repair.still_last', 'Still not quite. Try again.');
      } else if (s.msg === 'same')
        h = s.sameBefore
          ? msg(
              'dt_repair.same_before',
              'That’s what you wrote before. Try a different translation.'
            )
          : msg('dt_repair.same', 'That’s the same sentence. Change something first.');
      else if (s.msg === 'error')
        h = msg('dt_repair.check_failed', 'Couldn’t check just now — try again.');
      else if (s.msg === 'hint_failed')
        h = msg('dt_repair.hint_failed', 'Couldn’t load a hint — try again.');
      else if (s.hint) {
        const small = `<small>${esc(tr('dt_repair.hint_n_of', { n: s.hint.n, total: s.hint.total }, 'Hint {n} of {total}'))}</small>`;
        const body =
          s.hint.type === 'where'
            ? esc(tr('dt_repair.hint_where', null, 'Look at the underlined part.'))
            : `<span ${s.hint.lang ? `lang="${esc(s.hint.lang)}"` : ''}>${esc(s.hint.text)}</span>`;
        h = `${ICON.bulb}<p>${small}${body}</p>`;
      }
      el.innerHTML = h;
      stageEl.classList.toggle('dtr-hinted', !!h);
      if (anim && animate) {
        el.classList.remove('dtr-in');
        void el.offsetWidth;
        el.classList.add('dtr-in');
      }
    }

    function shake() {
      const f = $('#dtr-field');
      if (!f || !animate) return;
      f.classList.remove('dtr-shake');
      void f.offsetWidth;
      f.classList.add('dtr-shake');
    }

    // Answer view: type steps down, then clamp (tap to read the whole sentence).
    function fitAnswer() {
      const o = $('#dtr-orig');
      if (!o) return;
      const over = () => stageEl.scrollHeight > stageEl.clientHeight;
      for (const c of ['dtr-f1', 'dtr-f2', 'dtr-f3']) {
        if (!over()) break;
        o.classList.add(c);
      }
      for (const n of [3, 2, 1]) {
        if (!over()) break;
        o.classList.add('dtr-clamp');
        o.style.setProperty('--dtr-cl', n);
      }
      if (over()) {
        o.classList.add('dtr-tt');
        for (const n of [2, 1]) {
          if (!over()) break;
          o.style.setProperty('--dtr-cl', n);
        }
      }
      o.querySelectorAll('.dtr-cmp').forEach((b) => {
        const sp = b.querySelector('.dtr-sent');
        const more = o.classList.contains('dtr-clamp') && sp.scrollHeight > sp.clientHeight + 1;
        b.classList.toggle('dtr-more', more);
        if (more) {
          b.setAttribute('role', 'button');
          b.tabIndex = 0;
        }
      });
    }

    function showFull(html, lang, tagText) {
      const full = document.createElement('button');
      full.type = 'button';
      full.className = 'dtr-full';
      full.dataset.act = 'full-close';
      if (lang) full.lang = lang;
      full.innerHTML = `<span>${tagText ? `<span class="dtr-tag">${esc(tagText)}</span>` : ''}<span class="dtr-sent">${html}</span></span><small>${esc(tr('dt_repair.tap_close', null, 'Tap to close'))}</small>`;
      sheet.appendChild(full);
      full.focus({ preventScroll: true });
      return full;
    }

    // ---------------------------------------------------------------- flow
    function start() {
      sheet.dataset.view = '';
      if (mode === 'pass' && session.clean) return render('clean');
      if (!S.steps.length) {
        // Nothing to do: hand control straight back to the host.
        setTimeout(() => guard(requestClose), 0);
        return undefined;
      }
      if (mode === 'daily') return enter(0);
      // a reopened pass (opts.resume, after a reload) goes straight to its first open step
      const resumed = !!opts.resume || S.steps.some((x) => x.closedNow);
      if (resumed) {
        const k = S.steps.findIndex((x) => !x.closedNow);
        return k < 0 ? finishUp() : enter(k);
      }
      return render('result');
    }

    function enter(i) {
      S.i = i;
      const s = cur();
      S.busy = false;
      // A "direct" step (a word the learner does not know) is shown as an answer in the repair
      // pass; in a re-translation it is practised like any other, with the answer one tap away.
      if (s.direct && !s.retranslate) {
        s.touched = true;
        return reveal('direct');
      }
      startItemTimer(s);
      s.tPrev = Date.now();
      s.openP = openItem(s);
      render(s.retranslate && s.stage === 'mistake' ? 'mistake' : 'fix');
    }

    // Next on the mistake screen: the sentence in the learner's language and an empty box.
    function toTranslate() {
      const s = cur();
      if (!s || S.view !== 'mistake') return;
      s.stage = 'fix';
      s.tShown = 0;
      render('fix');
    }

    function next() {
      if (S.closed) return;
      clearTimeout(S.timer);
      let k = S.i + 1;
      while (k < S.steps.length && S.steps[k].closedNow) k += 1;
      if (k < S.steps.length) return enter(k);
      return finishUp();
    }

    // Finish the pass (or the daily set) and show the summary.
    async function finishUp() {
      render('answer_loading');
      if (mode === 'pass' && session.status === 'open') {
        const r = await finishPass(false);
        if (S.closed) return;
        S.summary = r && r.summary ? r.summary : null;
      }
      render('summary');
    }

    function finishPass(closedEarly) {
      if (mode !== 'pass' || session.status !== 'open') return Promise.resolve(null);
      if (!S.finishP) {
        const body = { closed_early: !!closedEarly };
        if (passTimer) {
          body.active_ms = passTimer.stop();
          body.client_event_id = passEventId;
        }
        S.finishP = api(`/sessions/${session.session_id}/finish`, body, FINISH_TIMEOUT_MS).then(
          (r) => (r.ok ? r.data : null)
        );
      }
      return S.finishP;
    }

    // Pass: the fallback when finish fails. Daily (no finish call): the server says per item,
    // on the call that closed it, whether it comes back (`back_later`); the rule below is only
    // used when that answer is missing.
    function clientTally() {
      const c = { fixed_yourself: 0, needed_help: 0, saved_to_practice: 0 };
      S.steps.forEach((s) => {
        const fixed = s.outcome === 'self_repaired' || s.outcome === 'repaired_alternative';
        if (fixed) c.fixed_yourself += 1;
        if (s.outcome === 'answer_shown') c.needed_help += 1;
        if (typeof s.backLater === 'boolean') {
          if (s.backLater) c.saved_to_practice += 1;
          return;
        }
        if (s.unsure) return;
        if (
          ['answer_shown', 'shown_directly', 'skipped'].includes(s.outcome) ||
          (fixed && s.maxLevel >= 2) ||
          (!s.outcome && !s.closedNow)
        ) {
          c.saved_to_practice += 1;
        }
      });
      return c;
    }

    // ------------------------------------------------------------- actions
    function noteBackLater(s, data) {
      if (data && typeof data.back_later === 'boolean') s.backLater = data.back_later;
    }

    function applyAnswer(s, data) {
      s.closedNow = true;
      s.outcome = data.outcome || s.outcome;
      if (data.answer) s.answer = data.answer;
      if (data.attempts) s.attempts = data.attempts;
      // The drill rides only on an answer the learner was shown (tech §18.1); anything else, or
      // a payload that cannot be used, is today's Next.
      s.drill =
        s.outcome === 'answer_shown' || s.outcome === 'shown_directly'
          ? readDrill(data.drill)
          : null;
      noteBackLater(s, data);
    }

    async function reveal(reason) {
      const s = cur();
      if (!s || S.view === 'answer_loading') return;
      S.busy = true;
      s.revealReason = reason;
      render('answer_loading');
      const tk = S.tk;
      const r = await itemCall(s, 'reveal', itemBody(s, { reason }));
      if (S.closed || S.tk !== tk) return;
      S.busy = false;
      if (r.ok && r.data && r.data.answer) {
        applyAnswer(s, r.data);
        s.maxLevel = Math.max(s.maxLevel, 4);
        render(s.answer.heading === 'no_issue' ? 'alt' : 'reveal');
      } else {
        s.retryAction = () => reveal(reason === 'direct' ? 'direct' : reason);
        render('answer_failed');
      }
    }

    async function hint() {
      const s = cur();
      if (S.busy || S.view !== 'fix') return;
      s.touched = true;
      const r = s.hintFails >= 2 || s.noMore ? null : nextRung(s);
      if (!r) return reveal(s.hintFails >= 2 ? 'grader_failed' : 'asked');
      S.busy = true;
      const hb = $('#dtr-hint');
      if (hb) hb.disabled = true;
      const tk = S.tk;
      const res = await itemCall(s, 'hint', itemBody(s, { expected_level: r }));
      if (S.closed || S.tk !== tk) return;
      S.busy = false;
      if (hb) hb.disabled = false;
      if (res.ok && res.data && res.data.hint) {
        const d = res.data;
        s.hintLevel = d.hint_level | 0;
        s.maxLevel = Math.max(s.maxLevel, s.hintLevel);
        s.hintsAsked += 1;
        s.hintFails = 0;
        s.msg = '';
        s.hint = {
          type: d.hint.type,
          text: d.hint.text,
          lang: d.hint.lang,
          n: d.hint_number,
          total: d.hint_total,
        };
        if (d.where && (!s.retranslate || s.serverText)) s.where = d.where;
        if (d.next === 'answer') s.noMore = true;
        s.pointStale = false;
        refreshField();
        slot(true);
        const ta = $('#dtr-ta');
        if (s.hint.type === 'where')
          live(tr('dt_repair.hint_where', null, 'Look at the underlined part.'));
        else live(s.hint.text);
        if (ta && mq('(pointer: fine)')) ta.focus({ preventScroll: true });
      } else if (res.status === 409 && res.data.error_code === 'NO_MORE_HINTS') {
        s.noMore = true;
        return reveal('asked');
      } else {
        s.hintFails += 1;
        s.msg = 'hint_failed';
        refreshField();
        slot(true);
        live(tr('dt_repair.hint_failed', null, 'Couldn’t load a hint — try again.'));
      }
    }

    function setChecking(on) {
      const cb = $('#dtr-check');
      const ta = $('#dtr-ta');
      if (cb) {
        cb.setAttribute('aria-busy', on ? 'true' : 'false');
        cb.disabled = false;
        cb.innerHTML = on
          ? `<span class="dtr-spin" aria-hidden="true"></span>${esc(tr('dt_repair.checking', null, 'Checking…'))}`
          : esc(
              cur().errStreak >= 2 && !cur().unsure
                ? tr('dt_repair.show_answer', null, 'Show answer')
                : tr('dt_repair.check', null, 'Check')
            );
      }
      if (ta) ta.readOnly = on;
      actEl.querySelectorAll('.dtr-txt, #dtr-fine').forEach((b) => {
        b.disabled = on;
      });
      sheet.dataset.fieldState = on ? 'checking' : '';
    }

    async function check(viaKey) {
      const s = cur();
      if (!s || S.busy || S.view !== 'fix' || s.closedNow) return;
      if (!viaKey && s.errStreak >= 2 && !s.unsure && s.showAnswerArmed)
        return reveal('grader_failed');
      const ta = $('#dtr-ta');
      const text = norm(ta ? ta.value : s.value);
      s.touched = true;
      if (!text) {
        if (ta) ta.focus({ preventScroll: true });
        return;
      }
      if (text === norm(s.checkedText)) {
        s.msg = 'same';
        s.sameBefore = s.retranslate && text === norm(s.learner_sentence);
        slot(true);
        shake();
        live(
          s.sameBefore
            ? tr(
                'dt_repair.same_before',
                null,
                'That’s what you wrote before. Try a different translation.'
              )
            : tr('dt_repair.same', null, 'That’s the same sentence. Change something first.')
        );
        return;
      }
      S.busy = true;
      setChecking(true);
      live(tr('dt_repair.checking', null, 'Checking…'));
      const tk = S.tk;
      // The idempotency key is reused when the same text is re-sent after a network failure.
      if (!s.pendingCheck || s.pendingCheck.text !== text) s.pendingCheck = { text, id: uuid() };
      const body = itemBody(s, { text, client_check_id: s.pendingCheck.id });
      if (!s.firstCheckSent && s.tFirstEdit) {
        body.first_edit_ms = Math.max(0, s.tFirstEdit - s.tShown);
      }
      let r = await itemCall(s, 'check', body, CHECK_TIMEOUT_MS);
      if (S.closed || S.tk !== tk) return;
      if (r.status === 409 && r.data.error_code === 'CHECK_IN_PROGRESS') {
        await sleep(1000);
        if (S.closed || S.tk !== tk) return;
        r = await itemCall(s, 'check', body, CHECK_TIMEOUT_MS);
        if (S.closed || S.tk !== tk) return;
      }
      s.firstCheckSent = true;
      S.busy = false;
      onCheckResult(s, text, r);
    }

    function checkFailed(s) {
      s.errStreak += 1;
      s.msg = 'error';
      setChecking(false);
      if (s.errStreak >= 2 && !s.unsure) {
        s.showAnswerArmed = true;
        const cb = $('#dtr-check');
        if (cb) cb.textContent = tr('dt_repair.show_answer', null, 'Show answer');
      }
      slot(true);
      shake();
      live(tr('dt_repair.check_failed', null, 'Couldn’t check just now — try again.'));
      const ta = $('#dtr-ta');
      if (ta) ta.focus({ preventScroll: true });
    }

    function onCheckResult(s, text, r) {
      const d = r.data || {};
      if (
        r.status === 409 &&
        (d.error_code === 'ITEM_CLOSED' || d.error_code === 'SESSION_CLOSED')
      ) {
        // Closed elsewhere (another tab): ask for the answer, which is idempotent for closed items.
        s.pendingCheck = null;
        return reveal('asked');
      }
      if (!r.ok || !d.result) {
        // Network failure, timeout or non-2xx: keep the text and the idempotency key.
        return checkFailed(s);
      }
      if (d.result === 'error') {
        s.pendingCheck = null; // the server stored this result under the key; use a new one
        return checkFailed(s);
      }
      s.pendingCheck = null;
      s.errStreak = 0;
      s.showAnswerArmed = false;
      s.msg = '';
      s.checkedText = text;
      s.checksUsed = d.checks_used != null ? d.checks_used : s.checksUsed;
      if (d.hints_used != null) s.hintsUsedNow = d.hints_used;
      if (d.result === 'unchanged') {
        s.msg = 'same';
        s.sameBefore = s.retranslate && text === norm(s.learner_sentence);
        setChecking(false);
        slot(true);
        shake();
        return;
      }
      s.serverText = true; // from here on the server's `where` describes the text in the box
      s.sameBefore = false;
      if (d.result === 'fixed') {
        s.closedNow = true;
        s.outcome = d.outcome || 'self_repaired';
        if (d.attempts) s.attempts = d.attempts;
        noteBackLater(s, d);
        // right after at least one wrong try: show every try and what kept coming up
        if (hasAttempts(s, 2)) {
          s.reviewFrom = 'ok';
          return render('review');
        }
        return render('ok');
      }
      if (d.closed && d.answer) {
        // no_issue_found, auto reveal at the check cap, or the budget ran out
        applyAnswer(s, d);
        return render(
          s.answer.heading === 'no_issue' || d.result === 'no_issue_found' ? 'alt' : 'reveal'
        );
      }
      if (d.result === 'no_issue_found') {
        // no answer came with it: fetch it through reveal, which is idempotent
        return reveal('asked');
      }
      // still_flagged, not closed
      s.where = d.where || null;
      s.issueKind = d.kind || null;
      s.pointStale = false;
      s.msg = 'still';
      setChecking(false);
      refreshField();
      slot(true);
      shake();
      live(
        s.issueKind && s.issueKind.text
          ? `${tr('dt_repair.still_kind', null, 'Still not quite. Look at the marked part:')} ${s.issueKind.text}`
          : tr('dt_repair.still', null, 'Still not quite. Try again, or take a hint.')
      );
      const ta = $('#dtr-ta');
      if (ta) ta.focus({ preventScroll: true });
    }

    function dispute() {
      if (S.busy || (S.view !== 'fix' && S.view !== 'mistake')) return undefined;
      cur().touched = true;
      return runDispute();
    }

    async function runDispute() {
      const s = cur();
      S.busy = true;
      render('answer_loading');
      const tk = S.tk;
      const r = await itemCall(s, 'dispute', itemBody(s));
      if (S.closed || S.tk !== tk) return;
      S.busy = false;
      const d = r.data || {};
      if (r.ok && d.closed && !d.answer) {
        s.closedNow = true;
        s.outcome = d.outcome || 'unsure_dismissed';
        noteBackLater(s, d);
        return render('kept');
      }
      if (r.ok && d.answer) {
        applyAnswer(s, d);
        if (!s.outcome) s.outcome = 'disputed';
        return render('reveal');
      }
      s.retryAction = () => runDispute();
      render('answer_failed');
    }

    async function skipItem() {
      const s = cur();
      if (!s) return;
      if (mode === 'daily') {
        // Best effort: the sitting stays due and is not counted as failed.
        const r = await itemCall(s, 'skip', itemBody(s), 5000);
        noteBackLater(s, r.data);
      }
      s.closedNow = true;
      s.outcome = s.outcome || 'skipped';
      next();
    }

    // ------------------------------------------------------ lock-in drill (tech §18)
    // After an answer the server offered a drill (`s.drill`): copy it five times, fill the gaps of
    // up to three rounds, then write it in full. Nothing here changes the item's outcome, the
    // queue or any score; the only requests are drill/check (phase 3) and one drill/finish.
    const DRILL_VIEWS = ['drill_copy', 'drill_gaps', 'drill_full'];
    const ROUND_PAUSE_MS = 700;
    const langAttr = (L) => (L ? ` lang="${esc(L)}"` : '');

    // the drill that is running on the current step (none once it has ended)
    function drillOf() {
      const s = cur();
      return s && s.dr && !s.dr.finished ? s.dr : null;
    }

    function drActive(dr, stop) {
      if (dr.timer) {
        dr.acc += dr.timer.stop();
        if (!stop) dr.timer.start();
        return dr.acc;
      }
      return Math.max(0, Math.min(3600000, Date.now() - dr.t0));
    }

    function shakeEl(el) {
      if (!el || !animate) return;
      el.classList.remove('dtr-shake');
      void el.offsetWidth;
      el.classList.add('dtr-shake');
    }

    function startDrill() {
      const s = cur();
      if (!s || !s.drill || s.dr) return undefined;
      const timer =
        window.ActiveTimer && typeof window.ActiveTimer.create === 'function'
          ? window.ActiveTimer.create()
          : null;
      if (timer) timer.start();
      s.dr = {
        d: s.drill,
        phase: 'copy',
        copyDone: 0,
        copyMisses: 0,
        miss: null,
        rIdx: 0,
        attempt: 0,
        rs: null,
        rlog: [],
        full: {
          mode: s.drill.full,
          checks: 0,
          tries: 0,
          result: null,
          text: '',
          last: '',
          msg: '',
          where: null,
          errStreak: 0,
          busy: false,
        },
        finished: false,
        sent: false,
        ended: null,
        end: null,
        timer,
        acc: 0,
        t0: Date.now(),
      };
      return s.dr.d.copies > 0 ? render('drill_copy') : enterGaps(s);
    }

    // ---- views
    const copyCount = (dr) =>
      tr(
        'dt_repair.drill_copy_count',
        { i: Math.min(dr.copyDone + 1, dr.d.copies), n: dr.d.copies },
        'Copy {i} of {n}'
      );

    function copyHtml(s) {
      const dr = s.dr;
      const d = dr.d;
      const lg = langAttr(l2Of(s));
      const pips = Array.from(
        { length: d.copies },
        (_, k) =>
          `<i class="${k < dr.copyDone ? 'dtr-done' : k === dr.copyDone ? 'dtr-cur' : ''}"></i>`
      ).join('');
      return {
        stage:
          `<div class="dtr-drill" id="dtr-dwrap"><h2 id="dtr-h" tabindex="-1">${esc(tr('dt_repair.drill_copy_title', null, 'Write it out'))}</h2>` +
          `<div class="dtr-dprog"><span class="dtr-dcount" id="dtr-dcount">${esc(copyCount(dr))}</span><span class="dtr-pips" id="dtr-pips" aria-hidden="true">${pips}</span></div>` +
          `<div class="dtr-cmp dtr-ans" id="dtr-dsent"><span class="dtr-sent"${lg}>${markup(d.text, d.marks, 'b')}</span></div>` +
          `<div class="dtr-field" id="dtr-dfield"${lg}><div class="dtr-mirror" id="dtr-dmirror" aria-hidden="true"></div><textarea id="dtr-dbox" rows="1" ${PLAIN_INPUT} enterkeyhint="done" data-nopaste aria-labelledby="dtr-dcount" aria-describedby="dtr-dslot"></textarea></div>` +
          `<div class="dtr-slot" id="dtr-dslot"></div></div>`,
        act: '',
      };
    }

    function gapInputHtml(g, m) {
      const label = tr('dt_repair.drill_gap_label', { j: g.j + 1, m }, 'Gap {j} of {m}');
      const shown = tr('dt_repair.drill_gap_shown', null, 'shown');
      return (
        `<span class="dtr-gw"><input class="dtr-gin" type="text" id="dtr-g${g.j}" data-gap="${g.j}" data-nopaste ${PLAIN_INPUT} enterkeyhint="${g.j < m - 1 ? 'next' : 'done'}" aria-label="${esc(label)}" aria-describedby="dtr-g${g.j}e dtr-g${g.j}m">` +
        `<small class="dtr-gtag" id="dtr-g${g.j}m" hidden>${esc(shown)}</small><span class="dtr-sr" id="dtr-g${g.j}e"></span></span>`
      );
    }

    function gapsHtml(s) {
      const dr = s.dr;
      const d = dr.d;
      const rs = dr.rs;
      const chars = Array.from(d.text);
      let sentence = '';
      let pos = 0;
      rs.spans.forEach((sp, j) => {
        sentence += esc(chars.slice(pos, sp[0]).join(''));
        sentence += gapInputHtml(rs.gaps[j], rs.gaps.length);
        pos = sp[1];
      });
      sentence += esc(chars.slice(pos).join(''));
      const top = d.prompt || s.learner_sentence || '';
      const topLang = d.prompt ? l1Of(s) : l2Of(s);
      const title = tr(
        'dt_repair.drill_gaps_title',
        { round: dr.rIdx + 1, rounds: d.rounds.length },
        'Fill the gaps · round {round} of {rounds}'
      );
      return {
        stage:
          `<div class="dtr-drill" id="dtr-dwrap"><h2 id="dtr-h" tabindex="-1">${esc(title)}</h2>` +
          `<div class="dtr-gsrc" id="dtr-gsrc"${langAttr(topLang)}><span>${esc(top)}</span></div>` +
          `<div class="dtr-cmp dtr-ans dtr-gapsent" id="dtr-dsent"><span class="dtr-sent"${langAttr(l2Of(s))}>${sentence}</span></div>` +
          `<div class="dtr-slot" id="dtr-dslot"></div></div>`,
        act: '',
      };
    }

    function fullHtml(s) {
      const dr = s.dr;
      if (dr.phase === 'end') return endHtml(s);
      const recall = dr.full.mode === 'recall';
      const lg = langAttr(l2Of(s));
      const label = recall
        ? tr('dt_repair.drill_recall_label', null, 'Type the sentence from memory')
        : tr('dt_repair.label_translate', null, 'Your translation');
      const placeholder = recall
        ? ''
        : ` placeholder="${esc(tr('dt_repair.placeholder_translate', null, 'Type your translation'))}"`;
      // the sentence in the learner's own language, as in a daily re-translation (§17); with no
      // such sentence the answer is asked for from memory and nothing is shown
      const prompt = recall
        ? ''
        : `<button class="dtr-prompt dtr-source" id="dtr-dprompt" type="button" data-act="dprompt"${langAttr(l1Of(s))} tabindex="-1"><span>${esc(dr.d.prompt)}</span></button>`;
      return {
        stage:
          `<p class="dtr-eyebrow" id="dtr-deye">${esc(tr('dt_repair.drill_full_title', null, 'Now in full'))}</p>` +
          prompt +
          `<label class="dtr-lab" id="dtr-lab" for="dtr-dfull" tabindex="-1">${ICON.pen}<span>${esc(label)}</span></label>` +
          `<div class="dtr-field" id="dtr-dfield"${lg}><div class="dtr-mirror" id="dtr-dmirror" aria-hidden="true"></div><textarea id="dtr-dfull" rows="1" ${PLAIN_INPUT} enterkeyhint="done" data-nopaste${placeholder} aria-describedby="dtr-dslot"></textarea></div>` +
          `<div class="dtr-slot" id="dtr-dslot"></div>`,
        act: primaryBtn('dtr-dcheck', tr('dt_repair.check', null, 'Check'), 'dcheck'),
      };
    }

    // The drill is over. With an answer to show (a failed or unchecked full phase, or the
    // learner's own good wording) it is the answer view's blocks again; else a short "well
    // practised".
    function endHtml(s) {
      const dr = s.dr;
      const o = dr.end || {};
      const title = tr('dt_repair.drill_done', null, 'Well practised');
      const act = primaryBtn('dtr-next', nextLabel(), 'next');
      const a = o.showAnswer ? o.answer || s.answer : null;
      if (a) {
        const lg = langAttr(a.l2 || l2Of(s));
        const own = o.ownText
          ? `<div class="dtr-cmp dtr-mine" id="dtr-cmp-mine"><span class="dtr-tag">${esc(tr('dt_repair.you_wrote', null, 'You wrote'))}</span><span class="dtr-sent"${lg}>${esc(o.ownText)}</span></div>`
          : '';
        const sentence = a.answer_sentence != null ? a.answer_sentence : dr.d.text;
        const marks = a.answer_marks != null ? a.answer_marks : dr.d.marks;
        return {
          stage:
            `<div class="dtr-orig" id="dtr-orig"><h2 id="dtr-h" tabindex="-1">${esc(title)}</h2>${own}` +
            `<div class="dtr-cmp dtr-ans" id="dtr-cmp-ans"><span class="dtr-tag">${esc(tr('dt_repair.answer', null, 'Answer'))}</span><span class="dtr-sent"${lg}>${markup(sentence, marks, 'b')}</span></div></div>`,
          act,
        };
      }
      const done = dr.ended === 'completed';
      return {
        stage: `<div class="dtr-moment"><div class="dtr-badge${done ? '' : ' dtr-n'} dtr-pop">${done ? ICON.tick : ICON.dash}</div><h2 id="dtr-h" tabindex="-1">${esc(title)}</h2></div>`,
        act,
      };
    }

    // ---- fitting (the sheet never scrolls; long sentences step down like the answer view)
    function paintCopy() {
      const dr = drillOf();
      const ta = $('#dtr-dbox');
      const m = $('#dtr-dmirror');
      if (!dr || !ta || !m) return;
      const html = dr.miss ? markDiffHtml(ta.value, dr.miss) : null;
      m.innerHTML = (html == null ? esc(ta.value) : html) + '​';
      m.scrollTop = ta.scrollTop;
    }

    function fitCopy() {
      const dr = drillOf();
      const w = $('#dtr-dwrap');
      const sent = $('#dtr-dsent');
      const m = $('#dtr-dmirror');
      if (!dr || !w || !sent || !m) return;
      w.classList.remove('dtr-f1', 'dtr-f2', 'dtr-f3', 'dtr-clamp', 'dtr-tt');
      w.style.removeProperty('--dtr-cl');
      // size for the fullest the box will get: as long as the sentence it copies
      m.innerHTML = esc(dr.d.text) + '​';
      const over = () =>
        stageEl.scrollHeight > stageEl.clientHeight + 1 || m.scrollHeight > m.clientHeight + 1;
      for (const c of ['dtr-f1', 'dtr-f2', 'dtr-f3']) {
        if (!over()) break;
        w.classList.add(c);
      }
      for (const n of [3, 2, 1]) {
        if (!over()) break;
        w.classList.add('dtr-clamp');
        w.style.setProperty('--dtr-cl', n);
      }
      if (over()) w.classList.add('dtr-tt');
      const sp = sent.querySelector('.dtr-sent');
      const more = w.classList.contains('dtr-clamp') && sp.scrollHeight > sp.clientHeight + 1;
      sent.classList.toggle('dtr-more', more);
      if (more) {
        sent.setAttribute('role', 'button');
        sent.tabIndex = 0;
      } else {
        sent.removeAttribute('role');
        sent.removeAttribute('tabindex');
      }
      paintCopy();
    }

    function fitGaps() {
      const w = $('#dtr-dwrap');
      if (!w) return;
      w.classList.remove(
        'dtr-f1',
        'dtr-f2',
        'dtr-f3',
        'dtr-f4',
        'dtr-pc',
        'dtr-tt',
        'dtr-np',
        'dtr-cp'
      );
      w.style.removeProperty('--dtr-cl');
      const card = $('#dtr-dsent');
      // too tall for the stage, or running under the buttons by even a pixel
      const over = () =>
        stageEl.scrollHeight > stageEl.clientHeight + 1 ||
        (!!card && card.getBoundingClientRect().bottom > actEl.getBoundingClientRect().top + 0.5);
      for (const c of ['dtr-f1', 'dtr-f2', 'dtr-f3']) {
        if (!over()) break;
        w.classList.add(c);
      }
      for (const n of [2, 1]) {
        if (!over()) break;
        w.classList.add('dtr-pc');
        w.style.setProperty('--dtr-cl', n);
      }
      if (over()) w.classList.add('dtr-tt');
      if (over()) w.classList.add('dtr-np'); // the prompt steps aside, as in the edit flow
      if (over()) w.classList.add('dtr-cp'); // tighter lines and gaps
      if (over()) w.classList.add('dtr-f4'); // and, last of all, smaller type
    }

    function paintFull() {
      const dr = drillOf();
      const ta = $('#dtr-dfull');
      const m = $('#dtr-dmirror');
      const f = $('#dtr-dfield');
      if (!dr || !ta || !m || !f) return;
      const v = ta.value;
      const w = dr.full.where;
      let html = null;
      if (w && w.text && !w.point) {
        const k = locate(v, w);
        if (k >= 0) {
          html = `${esc(v.slice(0, k))}<mark>${esc(w.text)}</mark>${esc(v.slice(k + w.text.length))}`;
        }
      }
      m.innerHTML = (html == null ? esc(v) : html) + '​';
      f.classList.remove('dtr-f1', 'dtr-f2', 'dtr-f3');
      const pr = $('#dtr-dprompt');
      if (pr) pr.classList.remove('dtr-p1', 'dtr-pn');
      const tooLong = () => m.scrollHeight > m.clientHeight + 1;
      for (const c of ['dtr-f1', 'dtr-f2', 'dtr-f3']) {
        if (!tooLong()) break;
        f.classList.add(c);
      }
      // a long translation on a short screen: the sentence to translate gives way, one line and
      // then not at all, before the box has to scroll inside itself
      if (pr && tooLong()) pr.classList.add('dtr-p1');
      if (pr && tooLong()) pr.classList.add('dtr-pn');
      m.scrollTop = ta.scrollTop;
      if (pr) {
        const sp = pr.firstElementChild;
        const more = sp.scrollHeight > sp.clientHeight + 1;
        pr.classList.toggle('dtr-more', more);
        pr.tabIndex = more ? 0 : -1;
      }
    }

    function fitDrillView() {
      const dr = cur() && cur().dr;
      if (!dr) return;
      if (S.view === 'drill_copy') fitCopy();
      else if (S.view === 'drill_gaps') fitGaps();
      else if (dr.phase === 'end') {
        const o = $('#dtr-orig');
        if (o) {
          o.classList.remove('dtr-f1', 'dtr-f2', 'dtr-f3', 'dtr-clamp', 'dtr-tt');
          fitAnswer();
        }
      } else paintFull();
    }

    function drillSlot(html) {
      const el = $('#dtr-dslot');
      if (!el) return;
      el.innerHTML = html || '';
      if (html && animate) {
        el.classList.remove('dtr-in');
        void el.offsetWidth;
        el.classList.add('dtr-in');
      }
    }

    const slotMsg = (key, fb) => `${ICON.again}<p>${esc(tr(key, null, fb))}</p>`;

    // After a drill view is drawn: size it and put the cursor where the typing is.
    function initDrill(dr) {
      if (dr.phase === 'copy') {
        fitCopy();
        const ta = $('#dtr-dbox');
        if (ta) ta.focus({ preventScroll: true });
      } else if (dr.phase === 'gaps') {
        fitGaps();
        const first = $('#dtr-g0');
        if (first) first.focus({ preventScroll: true });
      } else if (dr.phase === 'full') {
        paintFull();
        const ta = $('#dtr-dfull');
        if (ta && mq('(pointer: fine)')) {
          ta.focus({ preventScroll: true });
        } else {
          const lab = $('#dtr-lab');
          if (lab) lab.focus({ preventScroll: true });
        }
      } else {
        const h = stageEl.querySelector('h2');
        if (h) h.focus({ preventScroll: true });
        fitDrillView();
        live(tr('dt_repair.drill_done', null, 'Well practised'));
      }
    }

    // ---- phase 1: copies
    function countCopy(ta) {
      const s = cur();
      const dr = drillOf();
      dr.copyDone += 1;
      dr.miss = null;
      ta.value = '';
      drillSlot('');
      if (dr.copyDone >= dr.d.copies) return enterGaps(s);
      const c = $('#dtr-dcount');
      if (c) c.textContent = copyCount(dr);
      sheet.querySelectorAll('#dtr-pips i').forEach((el, k) => {
        el.className = k < dr.copyDone ? 'dtr-done' : k === dr.copyDone ? 'dtr-cur' : '';
      });
      paintCopy();
      live(copyCount(dr));
      return undefined;
    }

    function tryCopy(ta) {
      const dr = drillOf();
      if (dr && dr.phase === 'copy' && sameText(ta.value, dr.d.text)) countCopy(ta);
    }

    function copyMiss(ta) {
      const dr = drillOf();
      if (!norm(ta.value) || sameText(ta.value, dr.d.text)) return;
      dr.copyMisses += 1;
      dr.miss = firstDiff(ta.value, dr.d.text);
      paintCopy();
      const hint = tr('dt_repair.drill_copy_mark', null, 'Check the marked character');
      drillSlot(`<p class="dtr-sr">${esc(hint)}</p>`);
      shakeEl($('#dtr-dfield'));
      live(hint);
    }

    // ---- phase 2: gaps
    function enterGaps(s) {
      const dr = s.dr;
      if (dr.rIdx >= dr.d.rounds.length) return enterFull(s);
      const r = dr.d.rounds[dr.rIdx];
      const spans = dr.attempt && r.retry.length ? r.retry : r.gaps;
      const chars = Array.from(dr.d.text);
      dr.phase = 'gaps';
      dr.rs = {
        spans,
        gaps: spans.map((sp, j) => ({
          j,
          text: chars.slice(sp[0], sp[1]).join(''),
          status: 'open',
          misses: 0,
          judged: null,
        })),
        misses: 0,
        shown: 0,
        done: false,
        again: false,
      };
      render('drill_gaps');
      // each gap is as wide as the text it takes
      dr.rs.gaps.forEach((g) => {
        const inp = $(`#dtr-g${g.j}`);
        if (inp) inp.style.width = `${gapWidthEm(g.text)}em`;
      });
      fitGaps();
      return undefined;
    }

    const gapEl = (j) => $(`#dtr-g${j}`);

    function resolveGap(dr, j, status) {
      const g = dr.rs.gaps[j];
      const inp = gapEl(j);
      g.status = status;
      if (status === 'shown') {
        dr.rs.shown += 1;
        inp.value = g.text;
      }
      inp.readOnly = true;
      inp.tabIndex = -1;
      inp.classList.remove('dtr-miss');
      inp.removeAttribute('aria-invalid');
      inp.classList.add(status === 'ok' ? 'dtr-ok' : 'dtr-shown');
      const tag = $(`#dtr-g${j}m`);
      if (tag && status === 'shown') tag.hidden = false;
      const er = $(`#dtr-g${j}e`);
      if (er) er.textContent = '';
    }

    function nextOpenGap(dr, from) {
      const gs = dr.rs.gaps;
      for (let k = 1; k <= gs.length; k++) {
        const g = gs[(from + k) % gs.length];
        if (g.status === 'open') return g.j;
      }
      return -1;
    }

    // Judge one gap. how: 'type' (the text changed: only an exact match counts), 'enter', 'blur'.
    function judgeGap(j, how) {
      const s = cur();
      const dr = drillOf();
      if (!dr || dr.phase !== 'gaps' || !dr.rs || dr.rs.done) return;
      const g = dr.rs.gaps[j];
      const inp = g && gapEl(j);
      if (!inp || !inp.isConnected || g.status !== 'open') return;
      const v = inp.value;
      if (!norm(v)) return;
      if (sameText(v, g.text)) {
        resolveGap(dr, j, 'ok');
      } else if (how === 'type' || g.judged === v) {
        return; // not finished typing, or the same wrong text again: not a new attempt
      } else {
        g.judged = v;
        g.misses += 1;
        dr.rs.misses += 1;
        if (g.misses >= dr.d.gapMisses) {
          resolveGap(dr, j, 'shown');
          live(`${tr('dt_repair.drill_gap_shown', null, 'shown')}: ${g.text}`);
        } else {
          const msg = tr('dt_repair.still_last', null, 'Still not quite. Try again.');
          inp.classList.add('dtr-miss');
          inp.setAttribute('aria-invalid', 'true');
          const er = $(`#dtr-g${j}e`);
          if (er) er.textContent = msg;
          shakeEl(inp.parentNode);
          live(msg);
          return;
        }
      }
      const rest = nextOpenGap(dr, j);
      if (rest < 0) {
        roundDone(s);
        return;
      }
      if (how !== 'blur') gapEl(rest).focus({ preventScroll: true });
      fitGaps();
    }

    // Every gap of the round is typed or shown. A round with no gap shown is clean. One that is
    // not goes round once more with its retry gaps; after that the learner moves on whatever the
    // result.
    function roundDone(s) {
      const dr = s.dr;
      const rs = dr.rs;
      rs.done = true;
      const clean = rs.shown === 0;
      const prev = dr.rlog[dr.rIdx];
      const log =
        prev ||
        (dr.rlog[dr.rIdx] = {
          round: dr.rIdx + 1,
          gaps: rs.gaps.length,
          misses: 0,
          shown: 0,
          repeated: false,
        });
      if (prev) log.repeated = true;
      log.misses += rs.misses;
      log.shown += rs.shown;
      rs.again = !clean && dr.attempt === 0;
      if (rs.again) {
        drillSlot(slotMsg('dt_repair.drill_again', 'We’ll go through this round once more.'));
        live(tr('dt_repair.drill_again', null, 'We’ll go through this round once more.'));
      }
      actEl.innerHTML = primaryBtn('dtr-dnext', tr('dt_repair.next', null, 'Next'), 'dnext');
      fitGaps();
      const b = $('#dtr-dnext');
      if (b) b.focus({ preventScroll: true });
      if (clean && autoMs > 0) S.timer = setTimeout(() => guard(roundNext), ROUND_PAUSE_MS);
    }

    function roundNext() {
      const s = cur();
      const dr = drillOf();
      if (!dr || dr.phase !== 'gaps' || !dr.rs || !dr.rs.done) return undefined;
      if (dr.rs.again) {
        dr.attempt = 1;
      } else {
        dr.rIdx += 1;
        dr.attempt = 0;
      }
      return enterGaps(s);
    }

    // ---- phase 3: in full
    function enterFull(s) {
      s.dr.phase = 'full';
      s.dr.rs = null;
      render('drill_full');
    }

    function setFullChecking(on) {
      const dr = drillOf();
      if (dr) dr.full.busy = on;
      const cb = $('#dtr-dcheck');
      const ta = $('#dtr-dfull');
      if (cb) {
        cb.setAttribute('aria-busy', on ? 'true' : 'false');
        cb.innerHTML = on
          ? `<span class="dtr-spin" aria-hidden="true"></span>${esc(tr('dt_repair.checking', null, 'Checking…'))}`
          : esc(tr('dt_repair.check', null, 'Check'));
      }
      if (ta) ta.readOnly = on;
      sheet.dataset.fieldState = on ? 'checking' : '';
    }

    function fullMessage(dr, key, fb, say) {
      dr.full.msg = key;
      drillSlot(slotMsg(key, fb));
      paintFull(); // the message takes room: the box is sized again
      shakeEl($('#dtr-dfield'));
      if (say) live(tr(key, null, fb));
      const ta = $('#dtr-dfull');
      if (ta) ta.focus({ preventScroll: true });
    }

    async function drillFullCheck() {
      const s = cur();
      const dr = drillOf();
      if (!dr || dr.phase !== 'full' || S.view !== 'drill_full' || dr.full.busy) return;
      const f = dr.full;
      const ta = $('#dtr-dfull');
      const text = norm(ta ? ta.value : '');
      if (!text) {
        if (ta) ta.focus({ preventScroll: true });
        return;
      }
      f.text = text;
      if (f.mode === 'recall') {
        // from memory: compared exactly here, no request
        f.checks += 1;
        if (sameText(text, dr.d.text)) {
          f.result = 'fixed';
          endDrill(s, 'completed');
          return;
        }
        f.tries += 1;
        f.result = 'still_flagged';
        if (f.tries >= 2) {
          endDrill(s, 'full_failed', { showAnswer: true });
          return;
        }
        fullMessage(dr, 'dt_repair.still_last', 'Still not quite. Try again.', true);
        return;
      }
      // re-translation: the learner's old sentence, or what was just checked, is not a new try
      const before = text === norm(s.learner_sentence);
      if (before || text === norm(f.last)) {
        fullMessage(
          dr,
          before ? 'dt_repair.same_before' : 'dt_repair.same',
          before
            ? 'That’s what you wrote before. Try a different translation.'
            : 'That’s the same sentence. Change something first.',
          true
        );
        return;
      }
      setFullChecking(true);
      live(tr('dt_repair.checking', null, 'Checking…'));
      const tk = S.tk;
      const body = { surface, text, since_prev_ms: sincePrev(s), active_ms: drActive(dr) };
      const path = `/items/${s.item_id}/drill/check`;
      let r = await api(path, body, CHECK_TIMEOUT_MS);
      if (S.closed || S.tk !== tk) return;
      if (r.status === 409 && r.data.error_code === 'CHECK_IN_PROGRESS') {
        await sleep(1000);
        if (S.closed || S.tk !== tk) return;
        r = await api(path, body, CHECK_TIMEOUT_MS);
        if (S.closed || S.tk !== tk) return;
      }
      setFullChecking(false);
      onDrillCheck(s, dr, text, r);
    }

    // The answer to show once more: the one the check returned, else the one already held.
    const answerOnce = (s, d) => (d && d.answer) || s.answer;

    function onDrillCheck(s, dr, text, r) {
      const d = r.data || {};
      const f = dr.full;
      if (r.status === 409 && d.error_code === 'NO_DRILL') {
        endDrill(s, 'full_unchecked');
        return;
      }
      const res = r.ok ? d.result : null;
      if (
        !res ||
        !['fixed', 'no_issue_found', 'still_flagged', 'unchanged', 'budget_exhausted'].includes(res)
      ) {
        // an error, a timeout, a failed request: the text stays; a second one ends the drill
        f.errStreak += 1;
        f.result = 'error';
        if (d.drill_over || f.errStreak >= 2) {
          endDrill(s, 'full_unchecked');
          return;
        }
        fullMessage(dr, 'dt_repair.check_failed', 'Couldn’t check just now — try again.', true);
        return;
      }
      f.errStreak = 0;
      f.result = res;
      if (d.full_checks_used != null) f.checks = count(d.full_checks_used);
      else if (res !== 'unchanged') f.checks += 1;
      f.last = text;
      if (res === 'unchanged') {
        const before = text === norm(s.learner_sentence);
        fullMessage(
          dr,
          before ? 'dt_repair.same_before' : 'dt_repair.same',
          before
            ? 'That’s what you wrote before. Try a different translation.'
            : 'That’s the same sentence. Change something first.',
          true
        );
        return;
      }
      if (res === 'fixed') {
        endDrill(s, 'completed');
        return;
      }
      if (res === 'no_issue_found') {
        // another good wording: show it beside the answer
        endDrill(s, 'completed', { showAnswer: true, ownText: text, answer: answerOnce(s, d) });
        return;
      }
      if (res === 'budget_exhausted') {
        endDrill(s, 'full_unchecked', { showAnswer: true, answer: answerOnce(s, d) });
        return;
      }
      // still_flagged
      if (d.drill_over) {
        endDrill(s, 'full_failed', { showAnswer: true, answer: answerOnce(s, d) });
        return;
      }
      f.where = d.where || null;
      paintFull();
      fullMessage(dr, 'dt_repair.still_last', 'Still not quite. Try again.', true);
    }

    // ---- the end, and the one drill/finish
    function drillFinish(s, ended, keepalive) {
      const dr = s && s.dr;
      if (!dr || dr.sent) return;
      dr.sent = true;
      const f = dr.full;
      const rounds = dr.rlog.filter(Boolean).map((r) => Object.assign({}, r));
      if (dr.rs && !dr.rs.done && dr.phase === 'gaps') {
        // the round that was under way when the sheet was closed
        const at = rounds.find((r) => r.round === dr.rIdx + 1);
        if (at) {
          at.misses += dr.rs.misses;
          at.shown += dr.rs.shown;
          at.repeated = true;
        } else {
          rounds.push({
            round: dr.rIdx + 1,
            gaps: dr.rs.gaps.length,
            misses: dr.rs.misses,
            shown: dr.rs.shown,
            repeated: dr.attempt > 0,
          });
        }
      }
      const body = {
        surface,
        client_check_id: uuid(),
        ended,
        copies_done: dr.copyDone,
        copy_misses: dr.copyMisses,
        rounds,
        full: { mode: f.mode, checks: f.checks, result: f.result, text: f.text.slice(0, 400) },
        active_ms: drActive(dr, true),
      };
      const path = `/items/${s.item_id}/drill/finish`;
      if (!keepalive) {
        // a lost log never blocks the learner (api never rejects)
        api(path, body, FINISH_TIMEOUT_MS);
        return;
      }
      // the sheet is going away: the request has to outlive it
      try {
        const p = doFetch(BASE + path, {
          method: 'POST',
          body: JSON.stringify(body),
          keepalive: true,
        });
        if (p && typeof p.catch === 'function') p.catch(() => {});
      } catch {
        /* best effort */
      }
    }

    function endDrill(s, ended, extra) {
      const dr = s.dr;
      if (!dr || dr.finished) return;
      dr.finished = true;
      dr.ended = ended;
      dr.end = extra || {};
      dr.phase = 'end';
      drillFinish(s, ended, false);
      render('drill_full');
    }

    // ---- events
    function onDrillInput(e) {
      const t = e.target;
      const dr = drillOf();
      if (!t || !dr) return;
      if (t.id === 'dtr-dbox' && dr.phase === 'copy') {
        const clean = t.value.replace(/[\r\n]+/g, ' ');
        if (clean !== t.value) t.value = clean;
        if (dr.miss) {
          dr.miss = null;
          drillSlot('');
        }
        paintCopy();
        if (!e.isComposing) tryCopy(t); // not while an IME is still composing
      } else if (t.dataset && t.dataset.gap != null && dr.phase === 'gaps') {
        if (t.classList.contains('dtr-miss')) {
          t.classList.remove('dtr-miss');
          t.removeAttribute('aria-invalid');
          const er = $(`#dtr-g${t.dataset.gap}e`);
          if (er) er.textContent = '';
        }
        if (!e.isComposing) judgeGap(Number(t.dataset.gap), 'type');
      } else if (t.id === 'dtr-dfull' && dr.phase === 'full') {
        const clean = t.value.replace(/[\r\n]+/g, ' ');
        if (clean !== t.value) t.value = clean;
        if (dr.full.msg) {
          dr.full.msg = '';
          drillSlot('');
        }
        paintFull();
      }
    }

    function onDrillKey(e) {
      if (e.key !== 'Enter') return;
      const t = e.target;
      const dr = drillOf();
      if (!t || !dr) return;
      const copy = t.id === 'dtr-dbox' && dr.phase === 'copy';
      const gap = t.dataset && t.dataset.gap != null && dr.phase === 'gaps';
      const full = t.id === 'dtr-dfull' && dr.phase === 'full';
      if (!copy && !gap && !full) return;
      e.preventDefault(); // one line
      if (e.isComposing || e.keyCode === 229 || S.composing) return;
      if (copy) {
        if (sameText(t.value, dr.d.text)) countCopy(t);
        else copyMiss(t);
      } else if (gap) judgeGap(Number(t.dataset.gap), 'enter');
      else guard(drillFullCheck);
    }

    function onDrillCompositionEnd(e) {
      const t = e.target;
      const dr = drillOf();
      if (!t || !dr) return;
      if (t.id === 'dtr-dbox' && dr.phase === 'copy') tryCopy(t);
      else if (t.dataset && t.dataset.gap != null && dr.phase === 'gaps') {
        judgeGap(Number(t.dataset.gap), 'type');
      }
    }

    // No pasting, dropping or yanking into a copy, a gap or a recall box: that is the exercise.
    function blockPaste(e) {
      if (e.target && e.target.closest && e.target.closest('[data-nopaste]')) e.preventDefault();
    }

    // -------------------------------------------------------------- closing
    async function requestClose() {
      if (S.closed) return;
      const early = S.view !== 'summary';
      const s = cur();
      S.closed = true;
      clearTimeout(S.timer);
      // A drill left unfinished is logged as abandoned, best effort, outliving the sheet.
      if (s && s.dr && !s.dr.finished) drillFinish(s, 'abandoned', true);
      teardownUi();
      let summary = null;
      let completed = 0;
      try {
        if (mode === 'pass') {
          const r = await finishPass(early);
          summary = r && r.summary ? r.summary : S.summary;
        } else {
          completed = S.steps.filter((x) => x.closedNow).length;
          if (early && s && !s.closedNow && (!s.direct || s.retranslate) && s.item_id != null) {
            // Closing the sheet on a sentence is not choosing to skip it: closed_early
            // keeps the item queued (an explicit "Skip this sentence" retires it).
            await itemCall(s, 'skip', itemBody(s, { closed_early: true }), 4000);
          }
        }
      } catch (e) {
        console.warn('dt-repair: close failed', e);
      }
      if (typeof opts.onDone === 'function') {
        opts.onDone(
          mode === 'pass'
            ? {
                summary,
                closedEarly: early && S.view !== 'clean',
                clean: !!(session && session.clean),
              }
            : { completed, closedEarly: early }
        );
      }
    }

    // Close without any callbacks (a second open(), or the host being destroyed).
    function dispose() {
      if (S.closed) return;
      S.closed = true;
      clearTimeout(S.timer);
      teardownUi();
    }

    function fatal(err) {
      console.error('dt-repair: sheet error', err);
      if (S.closed) return;
      S.closed = true;
      clearTimeout(S.timer);
      if (cur() && cur().dr && !cur().dr.finished) drillFinish(cur(), 'abandoned', true);
      teardownUi();
      const done = () => {
        if (typeof opts.onDone === 'function') opts.onDone({ closedEarly: true, error: true });
      };
      if (mode === 'pass') finishPass(true).then(done, done);
      else done();
    }

    function teardownUi() {
      document.removeEventListener('keydown', onDocKey, true);
      if (window.visualViewport) {
        window.visualViewport.removeEventListener('resize', vv);
        window.visualViewport.removeEventListener('scroll', vv);
      }
      window.removeEventListener('resize', vv);
      host.restore();
      scrim.classList.remove('dtr-on');
      sheet.classList.remove('dtr-on');
      const gone = () => {
        if (scrim.parentNode) scrim.parentNode.removeChild(scrim);
      };
      if (animate) setTimeout(gone, 340);
      else gone();
      const rf = opts.returnFocus;
      if (rf && typeof rf.focus === 'function' && document.contains(rf)) {
        try {
          rf.focus({ preventScroll: true });
        } catch {
          /* ignore */
        }
      }
      if (current && current.dispose === dispose) current = null;
    }

    // ----------------------------------------------- viewport and host page
    // The page under the sheet must not scroll at all - not even on iOS, where overflow:hidden
    // on the body does not stop touch scrolling. The body is pinned in place (position: fixed,
    // shifted by the current scroll offset, so nothing visibly moves) and the scroll position is
    // put back on close. With that, the document is exactly one viewport tall while the sheet is
    // open (tech §8.3: scrollHeight <= innerHeight, scrollY == 0), on the real pages too.
    const PIN = ['overflow', 'position', 'top', 'left', 'right', 'width'];
    const host = {
      inerted: [],
      saved: null,
      lock() {
        Array.from(document.body.children).forEach((el) => {
          if (el === scrim || el.inert) return;
          el.inert = true;
          this.inerted.push(el);
        });
        const de = document.documentElement;
        const bs = document.body.style;
        const x = window.scrollX || 0;
        const y = window.scrollY || 0;
        this.saved = { de: de.style.overflow, body: PIN.map((k) => bs[k]), x, y };
        de.style.overflow = 'hidden';
        bs.overflow = 'hidden';
        bs.position = 'fixed';
        bs.top = `${-y}px`;
        bs.left = `${-x}px`;
        bs.right = '0';
        bs.width = '100%';
      },
      restore() {
        this.inerted.forEach((el) => {
          el.inert = false;
        });
        this.inerted = [];
        const sv = this.saved;
        if (sv) {
          this.saved = null;
          document.documentElement.style.overflow = sv.de;
          PIN.forEach((k, i) => {
            document.body.style[k] = sv.body[i];
          });
          if (sv.x || sv.y) {
            try {
              window.scrollTo(sv.x, sv.y);
            } catch {
              /* not supported (tests) */
            }
          }
        }
      },
    };

    // Follow the visual viewport so the action bar rides above an open keyboard.
    function vv() {
      const v = window.visualViewport;
      const h = v ? v.height : window.innerHeight;
      if (window.innerWidth < 600) {
        sheet.style.setProperty('--dtr-vvh', `${h}px`);
        sheet.style.setProperty('--dtr-vvt', `${v ? v.offsetTop : 0}px`);
      } else {
        sheet.style.removeProperty('--dtr-vvh');
        sheet.style.removeProperty('--dtr-vvt');
      }
      sheet.classList.toggle('dtr-kb', window.innerWidth < 600 && h < 560);
      sheet.classList.toggle('dtr-tight', h < 400);
      if (S.view === 'fix') paint(true);
      else if (DRILL_VIEWS.includes(S.view)) fitDrillView();
      else if (S.view === 'reveal' || S.view === 'alt' || S.view === 'mistake') {
        const o = $('#dtr-orig');
        if (o) {
          o.classList.remove('dtr-f1', 'dtr-f2', 'dtr-f3', 'dtr-clamp', 'dtr-tt');
          fitAnswer();
        }
      }
    }

    // -------------------------------------------------------------- events
    function onDocKey(e) {
      if (S.closed) return;
      if (e.key === 'Escape') {
        // Escape cancels an IME composition; it must not also close the sheet
        if (e.isComposing) return;
        const full = sheet.querySelector('.dtr-full');
        e.preventDefault();
        if (full) closeFull(full);
        else guard(requestClose);
        return;
      }
      if (e.key === 'Tab') {
        const items = Array.from(
          sheet.querySelectorAll(
            'button:not(:disabled), textarea:not([readonly]), input:not([readonly]):not(:disabled), [tabindex="0"]'
          )
        ).filter((el) => !el.closest('[hidden]') && el.getClientRects().length);
        if (!items.length) return;
        const first = items[0];
        const last = items[items.length - 1];
        const a = document.activeElement;
        if (!sheet.contains(a)) {
          e.preventDefault();
          first.focus();
        } else if (e.shiftKey && a === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && a === last) {
          e.preventDefault();
          first.focus();
        }
      }
    }

    function closeFull(full) {
      const prev = full.dataset.returnTo;
      full.remove();
      const target = prev && sheet.querySelector(prev);
      if (target) target.focus({ preventScroll: true });
    }

    function guard(fn) {
      try {
        const r = fn();
        if (r && typeof r.catch === 'function') r.catch(fatal);
      } catch (e) {
        fatal(e);
      }
    }

    sheet.addEventListener('click', (e) => {
      if (S.closed) return;
      // any pointer interaction cancels the success auto-advance
      if (S.timer) {
        clearTimeout(S.timer);
        S.timer = null;
      }
      const cmp = e.target.closest && e.target.closest('.dtr-cmp.dtr-more');
      if (cmp) {
        const sp = cmp.querySelector('.dtr-sent');
        const tag = cmp.querySelector('.dtr-tag');
        const full = showFull(sp.innerHTML, sp.lang, tag ? tag.textContent : '');
        full.dataset.returnTo = `#${cmp.id}`;
        return;
      }
      const btn = e.target.closest && e.target.closest('[data-act]');
      if (!btn || btn.disabled) return;
      const act = btn.dataset.act;
      guard(() => {
        if (act === 'close') return requestClose();
        if (act === 'go')
          return enter(
            S.steps.findIndex((x) => !x.closedNow) < 0 ? 0 : S.steps.findIndex((x) => !x.closedNow)
          );
        if (act === 'done') return requestClose();
        if (act === 'next') return next();
        if (act === 'check') return check();
        if (act === 'translate') return toTranslate();
        if (act === 'drill') return startDrill();
        if (act === 'dcheck') return drillFullCheck();
        if (act === 'dnext') return roundNext();
        if (act === 'hint') return hint();
        if (act === 'fine') return dispute();
        if (act === 'retry') {
          const s = cur();
          return s && s.retryAction ? s.retryAction() : undefined;
        }
        if (act === 'skip') return skipItem();
        if (act === 'known') return answerKnown(btn);
        if (act === 'review') {
          const s = cur();
          if (!s || !s.attempts) return undefined;
          s.reviewFrom = S.view;
          return render('review');
        }
        if (act === 'unreview') {
          const s = cur();
          return render(s && s.reviewFrom ? s.reviewFrom : 'reveal');
        }
        if (act === 'full-close') return closeFull(btn);
        if (act === 'dprompt') {
          const pr = $('#dtr-dprompt');
          const dr = drillOf();
          if (!pr || !dr || !pr.classList.contains('dtr-more')) return undefined;
          const full = showFull(esc(dr.d.prompt), l1Of(cur()));
          full.dataset.returnTo = '#dtr-dprompt';
          return undefined;
        }
        if (act === 'prompt') {
          const pr = $('#dtr-prompt');
          if (!pr || !pr.classList.contains('dtr-more')) return undefined;
          const full = showFull(promptHtml(cur()), l1Of(cur()));
          full.dataset.returnTo = '#dtr-prompt';
          return undefined;
        }
        return undefined;
      });
    });

    sheet.addEventListener('keydown', (e) => {
      if (S.timer) {
        clearTimeout(S.timer);
        S.timer = null;
      }
      const t = e.target;
      if (t && t.id === 'dtr-ta' && e.key === 'Enter') {
        // Never submit while an IME composition is active (Safari fires keydown after compositionend).
        if (e.isComposing || e.keyCode === 229 || S.composing) return;
        e.preventDefault();
        guard(() => check(true));
        return;
      }
      // role=button blocks (a clamped sentence) activate with Enter / Space
      if (
        t &&
        t.getAttribute &&
        t.getAttribute('role') === 'button' &&
        (e.key === 'Enter' || e.key === ' ')
      ) {
        e.preventDefault();
        t.click();
      }
    });

    sheet.addEventListener('compositionstart', () => {
      S.composing = true;
    });
    sheet.addEventListener('compositionend', () => {
      setTimeout(() => {
        S.composing = false;
      }, 0);
    });
    // the lock-in drill's boxes (tech §18)
    sheet.addEventListener('input', onDrillInput);
    sheet.addEventListener('keydown', onDrillKey);
    sheet.addEventListener('compositionend', onDrillCompositionEnd);
    sheet.addEventListener('paste', blockPaste);
    sheet.addEventListener('drop', blockPaste);
    sheet.addEventListener('beforeinput', (e) => {
      if (NO_PASTE.includes(e.inputType)) blockPaste(e);
    });
    sheet.addEventListener('focusout', (e) => {
      const t = e.target;
      if (S.rendering || S.closed || S.composing || !t || !t.dataset || t.dataset.gap == null)
        return;
      judgeGap(Number(t.dataset.gap), 'blur');
    });

    sheet.addEventListener('input', (e) => {
      const t = e.target;
      if (!t || t.id !== 'dtr-ta') return;
      const s = cur();
      s.touched = true;
      if (!s.tFirstEdit) s.tFirstEdit = Date.now();
      const clean = t.value.replace(/[\r\n]+/g, ' ');
      if (clean !== t.value) t.value = clean;
      s.value = clean;
      s.pointStale = true;
      if (s.msg) {
        s.msg = '';
        slot(false);
      }
      paint();
      if (s.unsure) {
        const cb = $('#dtr-check');
        if (cb) {
          const changed = norm(clean) !== norm(s.learner_sentence);
          cb.classList.toggle('dtr-primary', changed);
          cb.classList.toggle('dtr-plain', !changed);
        }
      }
    });

    stageEl.addEventListener(
      'scroll',
      () => {
        stageEl.scrollTop = 0; // the stage never scrolls
      },
      { passive: true }
    );
    sheet.addEventListener(
      'scroll',
      (e) => {
        if (e.target && e.target.id === 'dtr-ta') {
          const m = $('#dtr-mirror');
          if (m) m.scrollTop = e.target.scrollTop;
        }
      },
      true
    );

    // ---------------------------------------------------------------- mount
    document.body.appendChild(scrim);
    host.lock();
    document.addEventListener('keydown', onDocKey, true);
    (window.visualViewport || window).addEventListener('resize', vv);
    if (window.visualViewport) window.visualViewport.addEventListener('scroll', vv);
    window.addEventListener('resize', vv);
    vv();
    if (passTimer) passTimer.start();
    if (animate) {
      requestAnimationFrame(() =>
        requestAnimationFrame(() => {
          scrim.classList.add('dtr-on');
          sheet.classList.add('dtr-on');
        })
      );
    } else {
      scrim.classList.add('dtr-on');
      sheet.classList.add('dtr-on');
    }
    try {
      start();
    } catch (e) {
      fatal(e);
    }

    return { requestClose: () => guard(requestClose), dispose, _state: S };
  }

  window.DTRepairSheet = { open, norm, dayLabel };
})();
