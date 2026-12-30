// static/js/session/players/shadowing.js
// Hands-free shadowing (TASK-1331, ADR-080): the app says a sentence, the
// learner says it back, the app hears them finish, waits a moment and moves on
// to the next sentence by itself.
//
// Mount contract as the other players: mount(container, ctx) -> { destroy() }.
//   ctx.item.slug       the test
//   ctx.ready           promise for language metadata + UI strings
//   ctx.frame           task header of the page (optional)
//   ctx.pageHeader      fill the header (standalone page)
//   ctx.backHref        where "Back to the test" goes
//   ctx.onComplete(r)   called once at the end: { lines, said, skipped, seconds }
//
// Data: GET /api/tests/<slug>/shadowing (routes/tests/shadowing.py). Each line
// may have recorded clips; without them the device's own voice reads it, and
// without that the learner reads the line off the screen.
// Listening: shadow-mic.js (loudness only, nothing recorded) feeding
// shadow-endpointer.js. Without a mic the drill runs in tap mode: the learner
// taps Next once they have said the line.
// Styles: static/css/redesign/tests.css (.shadow-player).

import { T, escapeHtml, nativeName, showLoading as setLoading } from '../dom.js';
import { createEndpointer, estimateDurationMs, turnLimits } from '../shadow-endpointer.js';
import { openMic, micSupported } from '../shadow-mic.js';
import { createVoice, findTtsVoice, chooseClip } from '../shadow-voice.js';

const t = (key, fallback, params) => T(key, params || null, fallback);

// Header seal per study language: 跟 (跟读, read along), 影 (shadow).
const SEALS = { zh: '跟', ja: '影' };

const LISTEN_DELAY_MS = 200; // after the line ends, before the mic counts
const CALIBRATE_MS = 800;
const NO_SPEECH_MS = 8000;

export const SILENCE_MS = { short: 500, normal: 700, long: 1200 };
export const PAUSE_CHOICES = [500, 1000, 1500, 2000, 3000];
export const DEFAULT_SETTINGS = Object.freeze({
  pauseMs: 1500, // the wait after the learner finishes, before the next line
  slow: false,
  repeats: 1, // times through each line
  showText: 'after', // never | after (you speak) | always
  reading: true, // pinyin / furigana over the text
  translation: false,
  silence: 'normal', // how long a pause ends a turn
  handsFree: true, // listen for the learner; off = tap Next
});

const SETTINGS_KEY = 'ld_shadow_settings';

/** Settings for a study language, from localStorage, cleaned. */
export function loadSettings(lang) {
  let raw = null;
  try {
    raw = JSON.parse(localStorage.getItem(`${SETTINGS_KEY}:${lang || 'any'}`) || 'null');
  } catch {
    raw = null;
  }
  return cleanSettings(raw);
}

export function saveSettings(lang, settings) {
  try {
    localStorage.setItem(
      `${SETTINGS_KEY}:${lang || 'any'}`,
      JSON.stringify(cleanSettings(settings))
    );
  } catch {
    /* storage full or blocked: settings last for this visit */
  }
}

export function cleanSettings(raw) {
  const s = Object.assign({}, DEFAULT_SETTINGS);
  if (!raw || typeof raw !== 'object') return s;
  if (PAUSE_CHOICES.includes(Number(raw.pauseMs))) s.pauseMs = Number(raw.pauseMs);
  if ([1, 2, 3].includes(Number(raw.repeats))) s.repeats = Number(raw.repeats);
  if (['never', 'after', 'always'].includes(raw.showText)) s.showText = raw.showText;
  if (raw.silence in SILENCE_MS) s.silence = raw.silence;
  for (const k of ['slow', 'reading', 'translation', 'handsFree']) {
    if (typeof raw[k] === 'boolean') s[k] = raw[k];
  }
  return s;
}

/**
 * Whether the line's text shows now. `spoken`: the learner has said this
 * pass of the line. A line nobody can say out loud (no clip, no device voice)
 * always shows: it is the only way to know what to say.
 */
export function textVisible(showText, spoken, voiceless) {
  if (voiceless || showText === 'always') return true;
  if (showText === 'never') return false;
  return !!spoken;
}

/** Text of a line as HTML, with ruby readings when asked for. */
export function lineHtml(line, withReading) {
  if (withReading && Array.isArray(line.reading) && line.reading.length) {
    return line.reading
      .map((tok) =>
        'b' in tok
          ? `<ruby>${escapeHtml(tok.b)}<rt>${escapeHtml(tok.r)}</rt></ruby>`
          : escapeHtml(tok.t)
      )
      .join('');
  }
  return escapeHtml(line.text);
}

const shadowUrl = (slug) => `/api/tests/${encodeURIComponent(slug)}/shadowing`;

export function mount(container, ctx) {
  const state = {
    slug: ctx.item && ctx.item.slug,
    data: null,
    lines: [],
    lang: '',
    settings: Object.assign({}, DEFAULT_SETTINGS),
    i: 0,
    pass: 0,
    phase: 'loading',
    pauseReason: '',
    spoken: false,
    voiceless: false,
    lineDurationMs: 0,
    misses: 0,
    floor: -60,
    mic: null,
    micNote: '',
    voice: null,
    ttsVoice: null,
    token: 0,
    stopListen: null,
    finishListen: null,
    wakeLock: null,
    startedAt: 0,
    stats: { said: 0, skipped: 0, replays: 0 },
    completed: false,
  };

  const cleanup = [];
  const on = (el, ev, fn, opts) => {
    el.addEventListener(ev, fn, opts);
    cleanup.push(() => el.removeEventListener(ev, fn, opts));
  };
  const q = (id) => container.querySelector('#' + id);
  const frame = ctx.frame || null;

  container.innerHTML = MARKUP;
  // In a task frame the header shows the title; the in-stage head is for screen readers.
  if (frame) container.querySelector('.shadow-player').classList.add('shadow-player--framed');
  localize(container);
  container.querySelectorAll('[data-sh-skip]').forEach((b) => {
    if (typeof ctx.onSkip === 'function') on(b, 'click', skipItem);
    else b.hidden = true;
  });
  init();

  return {
    destroy() {
      stopRun();
      if (state.voice) state.voice.destroy();
      if (state.mic) state.mic.close();
      releaseWakeLock();
      cleanup.forEach((fn) => {
        try {
          fn();
        } catch {
          /* already gone */
        }
      });
    },
  };

  // ------------------------------------------------------------------
  // Loading
  // ------------------------------------------------------------------
  async function init() {
    try {
      setLoading(container, true);
      if (!state.slug) throw new Error('No test slug');
      await ctx.ready;
      localize(container);
      const resp = await window.authFetch(shadowUrl(state.slug));
      const body = await resp.json().catch(() => ({}));
      if (resp.status === 409 && body.error_code === 'DICTATION_PENDING') {
        throw new Error(
          t(
            'shadowing.error.dictation_pending',
            'This test is in today’s plan as a dictation. Do the dictation first, then come back to shadow it.'
          )
        );
      }
      if (!resp.ok) throw new Error(body.error || `HTTP ${resp.status}`);
      state.data = body;
      state.lines = Array.isArray(body.lines) ? body.lines.filter((l) => l && l.text) : [];
      if (!state.lines.length) {
        throw new Error(t('shadowing.error.no_lines', 'This test has no sentences to shadow.'));
      }
      state.lang = window.LinguaLanguages
        ? window.LinguaLanguages.codeOf(body.language, body.language)
        : body.language;
      state.settings = loadSettings(state.lang);
      state.ttsVoice = await findTtsVoice(state.lang, 1200);
      state.voice = createVoice(state.lang, state.ttsVoice);

      fillHeader();
      renderIntro();
      setupControls();
      setLoading(container, false);
      showView('intro');
    } catch (err) {
      console.error('Shadowing init error:', err);
      setLoading(container, false);
      q('errorMessage').textContent =
        err.message || t('shadowing.error.load', 'Could not load this test.');
      showView('error');
    }
  }

  function fillHeader() {
    const title = (state.data && state.data.title) || t('shadowing.badge', 'Shadowing');
    const titleEl = q('shTitle');
    titleEl.textContent = title;
    if (state.lang) titleEl.setAttribute('lang', state.lang);
    q('shLanguage').textContent = nativeName(state.lang);
    if (!frame || typeof frame.setHeader !== 'function' || !ctx.pageHeader) return;
    const type = t('shadowing.badge', 'Shadowing');
    frame.setHeader({
      title,
      subtitle: [nativeName(state.lang), type].filter(Boolean).join(' · '),
      glyph: SEALS[state.lang] || type.charAt(0),
      end: '',
    });
  }

  function renderIntro() {
    const n = state.lines.length;
    q('shCount').textContent = t('shadowing.intro.count', '{count} sentences', { count: n });
    const withClips = state.lines.filter((l) => chooseClip(l, false)).length;
    const note = q('shVoiceNote');
    if (withClips === n) {
      note.hidden = true;
    } else if (state.ttsVoice) {
      note.hidden = false;
      note.textContent = t(
        'shadowing.intro.device_voice',
        'Recordings for these sentences are not ready yet, so your device’s own voice reads them. It may sound less natural.'
      );
    } else {
      note.hidden = false;
      note.textContent = t(
        'shadowing.intro.no_voice',
        'Recordings for these sentences are not ready yet and this device has no voice for this language. You can still practise: read each sentence aloud from the screen.'
      );
    }
    if (!micSupported()) {
      state.settings.handsFree = false;
      q('shMicNoteIntro').hidden = false;
      q('shMicNoteIntro').textContent = t(
        'shadowing.mic.unsupported',
        'This browser can’t listen through the microphone, so tap Next after you say each sentence.'
      );
    }
    renderSettings();
  }

  // ------------------------------------------------------------------
  // Settings
  // ------------------------------------------------------------------
  function renderSettings() {
    const s = state.settings;
    container.querySelectorAll('[data-sh-setting]').forEach((el) => {
      const key = el.dataset.shSetting;
      if (el.type === 'checkbox') el.checked = !!s[key];
      else el.value = String(s[key]);
    });
    const hasReading = state.lines.some((l) => Array.isArray(l.reading) && l.reading.length);
    container.querySelectorAll('[data-sh-reading-row]').forEach((el) => (el.hidden = !hasReading));
    const label =
      state.lang === 'ja'
        ? t('shadowing.settings.furigana', 'Furigana')
        : t('shadowing.settings.pinyin', 'Pinyin');
    container.querySelectorAll('[data-sh-reading-label]').forEach((el) => (el.textContent = label));
    if (!micSupported()) {
      container
        .querySelectorAll('[data-sh-setting="handsFree"]')
        .forEach((el) => (el.disabled = true));
    }
  }

  function onSettingChange(e) {
    const el = e.target.closest('[data-sh-setting]');
    if (!el) return;
    const key = el.dataset.shSetting;
    let value = el.type === 'checkbox' ? el.checked : el.value;
    if (key === 'pauseMs' || key === 'repeats') value = Number(value);
    state.settings = cleanSettings(Object.assign({}, state.settings, { [key]: value }));
    saveSettings(state.lang, state.settings);
    renderSettings();
    if (key === 'handsFree' && state.phase !== 'intro' && state.phase !== 'done') {
      // Takes effect from the line now on screen: say it again in the new mode.
      if (value && !state.mic) {
        pause('settings');
        return;
      }
      restartLine();
      return;
    }
    renderLine();
  }

  // ------------------------------------------------------------------
  // Controls
  // ------------------------------------------------------------------
  function setupControls() {
    on(q('shStart'), 'click', start);
    on(q('shPause'), 'click', togglePause);
    on(q('shReplay'), 'click', replay);
    on(q('shBack'), 'click', back);
    on(q('shNext'), 'click', next);
    on(q('shDone'), 'click', done);
    on(q('shTextToggle'), 'click', toggleText);
    on(q('shTransToggle'), 'click', toggleTranslation);
    on(q('shAgain'), 'click', () => {
      state.i = 0;
      state.pass = 0;
      state.stats = { said: 0, skipped: 0, replays: 0 };
      state.completed = false;
      state.startedAt = Date.now();
      showView('run');
      requestWakeLock();
      runLine();
    });
    container.querySelectorAll('.sh-settings').forEach((el) => on(el, 'change', onSettingChange));
    on(document, 'keydown', onKey);
    on(document, 'visibilitychange', () => {
      if (document.hidden && isRunning()) pause('hidden');
    });
    const backLink = q('shBackToTest');
    if (backLink) backLink.href = ctx.backHref || `/test/${encodeURIComponent(state.slug)}/preview`;
  }

  function onKey(e) {
    if (!container.isConnected || state.phase === 'intro' || state.phase === 'loading') return;
    const tag = (e.target && e.target.tagName) || '';
    if (/^(INPUT|SELECT|TEXTAREA)$/.test(tag) || (e.target && e.target.isContentEditable)) return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key;
    let handled = true;
    if (k === ' ' || k === 'Spacebar') togglePause();
    else if (k === 'r' || k === 'R') replay();
    else if (k === 'ArrowLeft') back();
    else if (k === 'ArrowRight') next();
    else if (k === 'Enter') done();
    else if (k === 't' || k === 'T') toggleText();
    else handled = false;
    if (handled) e.preventDefault();
  }

  function skipItem() {
    stopRun();
    if (typeof ctx.onSkip === 'function') ctx.onSkip();
  }

  // ------------------------------------------------------------------
  // The run
  // ------------------------------------------------------------------
  async function start() {
    const btn = q('shStart');
    btn.disabled = true;
    state.startedAt = Date.now();
    // Inside the tap: iOS only opens the mic and plays audio from a gesture.
    if (state.settings.handsFree && micSupported()) {
      const opened = await openMic();
      if (opened.ok) {
        state.mic = opened.mic;
      } else {
        state.settings.handsFree = false;
        renderSettings();
        state.micNote =
          opened.reason === 'denied'
            ? t(
                'shadowing.mic.denied',
                'The microphone is blocked, so tap Next after you say each sentence. You can allow it in your browser’s site settings.'
              )
            : t(
                'shadowing.mic.failed',
                'The microphone could not start, so tap Next after you say each sentence.'
              );
      }
    }
    showView('run');
    requestWakeLock();
    if (state.mic) {
      setPhase('calibrate');
      state.floor = await state.mic.calibrate(CALIBRATE_MS);
    }
    btn.disabled = false;
    runLine();
  }

  function isRunning() {
    return ['play', 'listen', 'speaking', 'gap', 'tap', 'calibrate'].includes(state.phase);
  }

  function stopRun() {
    state.token += 1;
    if (state.voice) state.voice.stop();
    if (state.stopListen) state.stopListen();
  }

  async function runLine() {
    stopRun();
    const token = state.token;
    const live = () => token === state.token;
    const line = state.lines[state.i];
    if (!line) return finish();
    state.spoken = false;
    renderLine();
    setPhase('play');
    const nextLine = state.lines[state.i + 1];
    if (nextLine) state.voice.preload(nextLine, { slow: state.settings.slow });

    const played = await state.voice.play(line, { slow: state.settings.slow });
    if (!live() || (played && played.stopped)) return;
    state.voiceless = played.mode === 'none';
    const clip = chooseClip(line, state.settings.slow);
    state.lineDurationMs =
      (played.durationMs > 0 && played.durationMs) ||
      (clip && clip.durationMs) ||
      estimateDurationMs(line.text, state.lang);
    renderLine();

    if (!state.settings.handsFree || !state.mic) {
      setPhase('tap');
      return;
    }
    await sleep(LISTEN_DELAY_MS);
    if (!live()) return;
    setPhase('listen');
    const ev = await listen(state.lineDurationMs);
    if (!live() || !ev || ev.type === 'cancelled') return;

    if (ev.type === 'no-speech') {
      state.misses += 1;
      if (state.misses === 1) {
        state.stats.replays += 1;
        runLine(); // say it once more
      } else {
        pause('no-speech');
      }
      return;
    }
    state.misses = 0;
    lineSaid(token);
  }

  /** The learner has said the line: show it (if set), wait, move on. */
  async function lineSaid(token) {
    const live = () => token === state.token;
    state.spoken = true;
    state.stats.said += 1;
    renderLine();
    setPhase('gap');
    await sleep(state.settings.pauseMs);
    if (!live()) return;
    advance();
  }

  function listen(durationMs) {
    return new Promise((resolve) => {
      const limits = turnLimits(durationMs, SILENCE_MS[state.settings.silence]);
      const ep = createEndpointer(
        Object.assign({ floorDb: state.floor, noSpeechMs: NO_SPEECH_MS }, limits)
      );
      const meter = q('shMeter');
      let off = () => {};
      const settle = (ev) => {
        off();
        state.floor = ep.floor;
        state.stopListen = null;
        state.finishListen = null;
        meter.style.setProperty('--level', '0');
        resolve(ev);
      };
      off = state.mic.onFrame((db) => {
        // 0..1 for the level bar: -60 dBFS empty, -15 dBFS full.
        const level = Math.max(0, Math.min(1, (db + 60) / 45));
        meter.style.setProperty('--level', level.toFixed(2));
        const ev = ep.push(db);
        if (!ev) return;
        if (ev.type === 'start') setPhase('speaking');
        else settle(ev);
      });
      state.stopListen = () => settle({ type: 'cancelled' });
      state.finishListen = () => settle(ep.finish() || { type: 'done', reason: 'manual' });
    });
  }

  function advance() {
    if (state.pass + 1 < state.settings.repeats) {
      state.pass += 1;
    } else {
      state.pass = 0;
      state.i += 1;
    }
    if (state.i >= state.lines.length) finish();
    else runLine();
  }

  function restartLine() {
    state.pass = 0;
    runLine();
  }

  function pause(reason) {
    stopRun();
    state.pauseReason = reason || '';
    setPhase('paused');
  }

  async function resume() {
    if (state.settings.handsFree && !state.mic && micSupported()) {
      const opened = await openMic();
      if (opened.ok) {
        state.mic = opened.mic;
        state.floor = await state.mic.calibrate(CALIBRATE_MS);
      } else {
        state.settings.handsFree = false;
        renderSettings();
      }
    }
    if (state.mic) state.mic.resume();
    state.misses = 0;
    requestWakeLock();
    runLine();
  }

  function togglePause() {
    if (state.phase === 'paused') resume();
    else if (isRunning()) pause('user');
  }

  function replay() {
    if (state.phase === 'done' || state.phase === 'intro') return;
    state.stats.replays += 1;
    state.misses = 0;
    runLine();
  }

  function back() {
    if (state.phase === 'done' || state.phase === 'intro') return;
    state.pass = 0;
    state.misses = 0;
    state.i = Math.max(0, state.i - 1);
    runLine();
  }

  function next() {
    if (state.phase === 'done' || state.phase === 'intro') return;
    if (state.phase === 'tap') {
      // Tap mode: Next means "I said it".
      stopRun();
      lineSaid(state.token);
      return;
    }
    if (!state.spoken) state.stats.skipped += 1;
    stopRun();
    state.misses = 0;
    state.pass = state.settings.repeats; // leave the line
    advance();
  }

  /** "I'm done": end the turn now (or move on from the pause). */
  function done() {
    if (state.phase === 'listen' || state.phase === 'speaking') {
      if (state.finishListen) state.finishListen();
    } else if (state.phase === 'tap') {
      next();
    } else if (state.phase === 'gap') {
      stopRun();
      advance();
    }
  }

  function toggleText() {
    const order = ['after', 'always', 'never'];
    const s = state.settings;
    s.showText = order[(order.indexOf(s.showText) + 1) % order.length];
    saveSettings(state.lang, s);
    renderSettings();
    renderLine();
  }

  function toggleTranslation() {
    state.settings.translation = !state.settings.translation;
    saveSettings(state.lang, state.settings);
    renderSettings();
    renderLine();
  }

  function finish() {
    stopRun();
    releaseWakeLock();
    const seconds = Math.round((Date.now() - (state.startedAt || Date.now())) / 1000);
    const result = {
      lines: state.lines.length,
      said: state.stats.said,
      skipped: state.stats.skipped,
      seconds,
    };
    q('shSumSaid').textContent = String(result.said);
    q('shSumLines').textContent = String(result.lines);
    q('shSumTime').textContent = formatSeconds(seconds);
    state.phase = 'done';
    showView('done');
    if (!state.completed && typeof ctx.onComplete === 'function') {
      state.completed = true;
      ctx.onComplete(result);
    }
  }

  // ------------------------------------------------------------------
  // Rendering
  // ------------------------------------------------------------------
  function showView(name) {
    ['intro', 'run', 'done', 'error'].forEach((v) => {
      const el = q('sh_' + v);
      if (el) el.hidden = v !== name;
    });
    const dockFor = { intro: 'shDockIntro', run: 'shDockRun', done: 'shDockDone' };
    ['shDockIntro', 'shDockRun', 'shDockDone'].forEach(
      (id) => (q(id).hidden = dockFor[name] !== id)
    );
    if (name === 'intro') state.phase = 'intro';
  }

  function setPhase(phase) {
    state.phase = phase;
    const p = PHASES[phase];
    const player = container.querySelector('.shadow-player');
    player.dataset.phase = phase;
    if (!p) return;
    q('shPhaseIcon').className = 'bi ' + p.icon;
    let label = t(p.key, p.en);
    if (phase === 'play' && state.voiceless) label = t('shadowing.phase.read', 'Read it aloud');
    q('shPhaseLabel').textContent = label;

    const reason = q('shPauseReason');
    if (phase === 'paused' && state.pauseReason === 'no-speech') {
      reason.hidden = false;
      reason.textContent = t(
        'shadowing.paused.no_speech',
        'I didn’t hear you, so I paused. Press Resume to try the sentence again, or Skip to move on.'
      );
    } else if (phase === 'paused' && state.pauseReason === 'settings') {
      reason.hidden = false;
      reason.textContent = t(
        'shadowing.paused.settings',
        'Press Resume to carry on with the new setting.'
      );
    } else {
      reason.hidden = true;
    }
    const pauseBtn = q('shPause');
    const paused = phase === 'paused';
    pauseBtn.querySelector('i').className = 'bi ' + (paused ? 'bi-play-fill' : 'bi-pause-fill');
    pauseBtn.querySelector('span').textContent = paused
      ? t('shadowing.control.resume', 'Resume')
      : t('shadowing.control.pause', 'Pause');
    q('shDone').hidden = !(phase === 'listen' || phase === 'speaking');
    q('shNext').querySelector('span').textContent =
      phase === 'tap'
        ? t('shadowing.control.said_it', 'Next')
        : t('shadowing.control.next', 'Skip');
    q('shMicNote').hidden = !state.micNote;
    if (state.micNote) q('shMicNote').textContent = state.micNote;
    if (phase === 'gap' || phase === 'paused') renderLine();
  }

  function renderLine() {
    const line = state.lines[state.i];
    if (!line) return;
    const n = state.lines.length;
    q('shProgress').textContent = t('shadowing.progress', '{current} / {total}', {
      current: state.i + 1,
      total: n,
    });
    q('shProgressBar').style.width = `${Math.round((state.i / n) * 100)}%`;
    const passEl = q('shPass');
    if (state.settings.repeats > 1) {
      passEl.hidden = false;
      passEl.textContent = t('shadowing.pass', 'Time {pass} of {repeats}', {
        pass: state.pass + 1,
        repeats: state.settings.repeats,
      });
    } else {
      passEl.hidden = true;
    }
    if (line.chunk_count > 1) {
      passEl.hidden = false;
      passEl.textContent =
        t('shadowing.part', 'Part {part} of {parts}', {
          part: line.chunk_idx + 1,
          parts: line.chunk_count,
        }) + (state.settings.repeats > 1 ? ` · ${passEl.textContent}` : '');
    }

    const textEl = q('shText');
    const shown = textVisible(state.settings.showText, state.spoken, state.voiceless);
    textEl.classList.toggle('is-hidden', !shown);
    if (shown) {
      textEl.innerHTML = lineHtml(line, state.settings.reading);
      if (state.lang) textEl.setAttribute('lang', state.lang);
    } else {
      textEl.innerHTML = `<span class="sh-text-mask" aria-hidden="true"></span><span class="visually-hidden">${escapeHtml(
        t('shadowing.text_hidden', 'The text shows after you say it.')
      )}</span>`;
    }
    const trans = q('shTranslation');
    trans.hidden = !(state.settings.translation && line.reference && shown);
    trans.textContent = line.reference || '';
    q('shTransToggle').hidden = !state.lines.some((l) => l.reference);
    q('shTransToggle').setAttribute('aria-pressed', String(!!state.settings.translation));
    q('shTextToggle').querySelector('span').textContent = t(
      'shadowing.text_mode.' + state.settings.showText,
      { after: 'Text after', always: 'Text on', never: 'Text off' }[state.settings.showText]
    );
  }

  // ------------------------------------------------------------------
  // Screen wake lock: the phone should not sleep in the middle of a drill.
  // ------------------------------------------------------------------
  async function requestWakeLock() {
    try {
      if (state.wakeLock || !('wakeLock' in navigator)) return;
      state.wakeLock = await navigator.wakeLock.request('screen');
      state.wakeLock.addEventListener('release', () => (state.wakeLock = null));
    } catch {
      state.wakeLock = null; // not allowed (battery saver, iframe): carry on
    }
  }

  function releaseWakeLock() {
    if (state.wakeLock) state.wakeLock.release().catch(() => {});
    state.wakeLock = null;
  }
}

const sleep = (ms) => new Promise((r) => window.setTimeout(r, ms));

const PHASES = {
  calibrate: {
    icon: 'bi-soundwave',
    key: 'shadowing.phase.calibrate',
    en: 'Checking your mic. Stay quiet a moment.',
  },
  play: { icon: 'bi-volume-up', key: 'shadowing.phase.listen', en: 'Listen' },
  listen: { icon: 'bi-mic', key: 'shadowing.phase.your_turn', en: 'Your turn: say it back' },
  speaking: { icon: 'bi-mic-fill', key: 'shadowing.phase.speaking', en: 'Listening…' },
  gap: { icon: 'bi-check2', key: 'shadowing.phase.got_it', en: 'Got it' },
  tap: { icon: 'bi-hand-index', key: 'shadowing.phase.tap', en: 'Say it, then tap Next' },
  paused: { icon: 'bi-pause-fill', key: 'shadowing.phase.paused', en: 'Paused' },
};

function formatSeconds(s) {
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, '0')}`;
}

/** Text for [data-t] nodes: the translation when the bundle has one, else the English in place. */
function localize(root) {
  root.querySelectorAll('[data-t]').forEach((el) => {
    if (!el.dataset.tEn) el.dataset.tEn = el.textContent;
    el.textContent = T(el.getAttribute('data-t'), null, el.dataset.tEn);
  });
  root.querySelectorAll('[data-t-aria]').forEach((el) => {
    const en = el.dataset.tAriaEn || el.getAttribute('aria-label') || '';
    if (!el.dataset.tAriaEn) el.dataset.tAriaEn = en;
    el.setAttribute('aria-label', T(el.getAttribute('data-t-aria'), null, en));
  });
}

const SETTINGS_FIELDS = `
<div class="sh-field">
  <label data-t="shadowing.settings.hands_free">Listen for me</label>
  <input type="checkbox" class="form-check-input" data-sh-setting="handsFree">
</div>
<div class="sh-field">
  <label data-t="shadowing.settings.pause">Pause before the next sentence</label>
  <select class="form-select form-select-sm" data-sh-setting="pauseMs">
    <option value="500">0.5 s</option><option value="1000">1 s</option><option value="1500">1.5 s</option><option value="2000">2 s</option><option value="3000">3 s</option>
  </select>
</div>
<div class="sh-field">
  <label data-t="shadowing.settings.silence">Silence that ends your turn</label>
  <select class="form-select form-select-sm" data-sh-setting="silence">
    <option value="short" data-t="shadowing.settings.silence_short">Short</option>
    <option value="normal" data-t="shadowing.settings.silence_normal">Normal</option>
    <option value="long" data-t="shadowing.settings.silence_long">Long</option>
  </select>
</div>
<div class="sh-field">
  <label data-t="shadowing.settings.repeats">Times through each sentence</label>
  <select class="form-select form-select-sm" data-sh-setting="repeats">
    <option value="1">1</option><option value="2">2</option><option value="3">3</option>
  </select>
</div>
<div class="sh-field">
  <label data-t="shadowing.settings.slow">Slower audio</label>
  <input type="checkbox" class="form-check-input" data-sh-setting="slow">
</div>
<div class="sh-field">
  <label data-t="shadowing.settings.show_text">Show the text</label>
  <select class="form-select form-select-sm" data-sh-setting="showText">
    <option value="after" data-t="shadowing.settings.text_after">After you say it</option>
    <option value="always" data-t="shadowing.settings.text_always">Always</option>
    <option value="never" data-t="shadowing.settings.text_never">Never</option>
  </select>
</div>
<div class="sh-field" data-sh-reading-row>
  <label data-sh-reading-label>Pinyin</label>
  <input type="checkbox" class="form-check-input" data-sh-setting="reading">
</div>`;

// ========================================================================
// MARKUP — one .ld-screen: intro, run and summary stages, each with its dock.
// ========================================================================
const MARKUP = `
<div class="ld-screen shadow-player" data-phase="loading">
<div id="loadingOverlay" class="loading-overlay" style="display:none;">
  <div class="loading-spinner" role="status"><div class="spinner-icon"></div><p class="mb-0" data-t="shadowing.loading">Loading…</p></div>
</div>

<div id="sh_error" class="ld-stage" hidden>
  <div class="alert alert-danger ld-col" role="alert">
    <p id="errorMessage" class="mb-0"></p>
    <button class="ld-btn ld-btn--sm ld-btn--ghost" type="button" data-sh-skip data-t="session.skip_for_now">Skip for now</button>
  </div>
</div>

<section id="sh_intro" class="ld-stage sh-stage" hidden>
  <div class="sh-head">
    <h1 class="ld-h2 mb-0" id="shTitle">Shadowing</h1>
    <div class="ld-wrap"><span class="ld-tag" id="shLanguage"></span><span class="ld-tag ld-tag--brand" data-t="shadowing.badge">Shadowing</span><span class="ld-tag" id="shCount"></span></div>
  </div>
  <div class="ld-card sh-how">
    <ol class="sh-steps">
      <li><i class="bi bi-volume-up" aria-hidden="true"></i><span data-t="shadowing.intro.step_listen">Listen to a sentence.</span></li>
      <li><i class="bi bi-mic" aria-hidden="true"></i><span data-t="shadowing.intro.step_say">Say it back the way you heard it.</span></li>
      <li><i class="bi bi-arrow-right-circle" aria-hidden="true"></i><span data-t="shadowing.intro.step_next">When you stop, the next sentence starts by itself.</span></li>
    </ol>
    <p class="ld-hint mb-0" data-t="shadowing.intro.privacy">The app only listens for when you start and stop talking. Nothing is recorded or saved.</p>
  </div>
  <p id="shVoiceNote" class="ld-note sh-note" hidden></p>
  <p id="shMicNoteIntro" class="ld-note sh-note" hidden></p>
  <details class="ld-card sh-settings">
    <summary data-t="shadowing.settings.title">Settings</summary>
    <div class="sh-fields">${SETTINGS_FIELDS}</div>
  </details>
  <p class="ld-hint mb-0 sh-keys" data-t="shadowing.intro.keys">Keys: Space pause, R replay, ← back, → skip, Enter I’m done, T text.</p>
</section>

<section id="sh_run" class="ld-stage sh-stage" hidden>
  <div class="sh-progress">
    <span class="ld-num" id="shProgress"></span>
    <span class="ld-tag" id="shPass" hidden></span>
    <div class="sh-progress-track" aria-hidden="true"><div class="sh-progress-bar" id="shProgressBar"></div></div>
  </div>
  <div class="sh-ring" aria-live="polite">
    <div class="sh-ring-core"><i id="shPhaseIcon" class="bi bi-volume-up" aria-hidden="true"></i></div>
    <div class="sh-meter" id="shMeter" aria-hidden="true"><span></span></div>
    <p class="sh-phase" id="shPhaseLabel"></p>
    <p class="ld-note sh-note" id="shPauseReason" hidden></p>
    <p class="ld-note sh-note" id="shMicNote" hidden></p>
  </div>
  <div class="ld-card sh-line">
    <p class="sh-text" id="shText"></p>
    <p class="sh-translation" id="shTranslation" hidden></p>
    <div class="sh-line-tools">
      <button type="button" class="ld-chip" id="shTextToggle"><i class="bi bi-eye" aria-hidden="true"></i><span>Text after</span></button>
      <button type="button" class="ld-chip" id="shTransToggle" aria-pressed="false"><i class="bi bi-translate" aria-hidden="true"></i><span data-t="shadowing.translation">Translation</span></button>
    </div>
  </div>
  <details class="ld-card sh-settings">
    <summary data-t="shadowing.settings.title">Settings</summary>
    <div class="sh-fields">${SETTINGS_FIELDS}</div>
  </details>
</section>

<section id="sh_done" class="ld-stage sh-stage" hidden>
  <div class="ld-card sh-summary">
    <i class="bi bi-check2-circle sh-summary-icon" aria-hidden="true"></i>
    <h2 class="ld-h2" data-t="shadowing.done.title">Well done</h2>
    <div class="sh-stats">
      <div><span class="ld-num sh-stat" id="shSumSaid">0</span><span class="ld-small" data-t="shadowing.done.said">sentences said</span></div>
      <div><span class="ld-num sh-stat" id="shSumLines">0</span><span class="ld-small" data-t="shadowing.done.lines">in the test</span></div>
      <div><span class="ld-num sh-stat" id="shSumTime">0:00</span><span class="ld-small" data-t="shadowing.done.time">time</span></div>
    </div>
  </div>
</section>

<div class="ld-dock sh-dock" id="shDockIntro" hidden>
  <button class="ld-btn sh-start" type="button" id="shStart"><i class="bi bi-play-fill" aria-hidden="true"></i><span data-t="shadowing.start">Start shadowing</span></button>
</div>
<div class="ld-dock sh-dock" id="shDockRun" hidden>
  <div class="sh-controls">
    <button class="ld-btn ld-btn--ghost sh-ctl" type="button" id="shBack" aria-label="Back" data-t-aria="shadowing.control.back"><i class="bi bi-skip-backward-fill" aria-hidden="true"></i></button>
    <button class="ld-btn ld-btn--ghost sh-ctl" type="button" id="shReplay" aria-label="Replay" data-t-aria="shadowing.control.replay"><i class="bi bi-arrow-counterclockwise" aria-hidden="true"></i></button>
    <button class="ld-btn sh-ctl sh-ctl--main" type="button" id="shPause"><i class="bi bi-pause-fill" aria-hidden="true"></i><span>Pause</span></button>
    <button class="ld-btn ld-btn--ghost sh-ctl" type="button" id="shDone" hidden><i class="bi bi-check2" aria-hidden="true"></i><span data-t="shadowing.control.done">I’m done</span></button>
    <button class="ld-btn ld-btn--ghost sh-ctl" type="button" id="shNext"><i class="bi bi-skip-forward-fill" aria-hidden="true"></i><span>Skip</span></button>
  </div>
</div>
<div class="ld-dock sh-dock" id="shDockDone" hidden>
  <button class="ld-btn ld-btn--ghost" type="button" id="shAgain"><i class="bi bi-arrow-repeat" aria-hidden="true"></i><span data-t="shadowing.done.again">Shadow it again</span></button>
  <a class="ld-btn" id="shBackToTest" href="/tests"><span data-t="shadowing.done.back">Back to the test</span></a>
</div>
</div>
`;
