/**
 * The seal calendar on Today, the month-end scroll and the seal press (ADR-081).
 *
 *   GET  /api/study-session/seals?language_id=L&month=YYYY-MM  (services/seals.py)
 *
 * Markup hooks (templates/study_session.html):
 *   #sealCalendar   the month card on Today (hidden until it has loaded); it moves
 *                   between [data-seal-slot="start"] (Today) and
 *                   [data-seal-slot="done"] (under the session seal)
 *   #sessionSeal    today's seal on the "Session complete" screen
 *   #sealScroll     the month-end scroll (a Bootstrap modal)
 *
 * localStorage:
 *   ld-seal-sound           'off' turns the press sound off (Me > Settings)
 *   ld-seal-motion          'off' turns the press and flight animations off
 *                           (Me > Settings); reduced motion turns them off too
 *   ld-seal-seen-<lang>     'YYYY-MM-DD:kind' of the last seal pressed, so a
 *                           seal is pressed once, and again when it turns full
 *   ld-seal-scroll-<lang>   the last month whose scroll opened by itself
 */
import { SEAL_INFO, SEAL_DEFS, ensureDefs, sealBody, sealStyle, sealSvg } from './seal-art.js';

const SOUND_KEY = 'ld-seal-sound';
const SCROLL_KEY = 'ld-seal-scroll'; // the last month whose scroll was asked for on this device
const MONTH_END_DAYS = 7; // services/seals.py MONTH_END_DAYS
const MOTION_KEY = 'ld-seal-motion';

function t(key, fallback, params) {
  const i18n = window.LinguaI18n;
  if (i18n && typeof i18n.t === 'function') {
    const s = i18n.t(key, params);
    if (s && s !== key) return s;
  }
  if (!params) return fallback;
  return fallback.replace(/\{(\w+)\}/g, (_, k) => (k in params ? params[k] : ''));
}

function store(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch {
    /* storage blocked */
  }
  return null;
}

export function soundOn() {
  return store(SOUND_KEY) !== 'off';
}

export function setSound(on) {
  store(SOUND_KEY, on ? 'on' : 'off');
}

/** Seal press and flight animations: off on Me, or when the device asks for less motion. */
export function motionOn() {
  if (store(MOTION_KEY) === 'off') return false;
  try {
    return !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  } catch {
    return true;
  }
}

// ---- data ------------------------------------------------------------------

export function studyLanguage() {
  const id = parseInt(store('selectedLanguageId'), 10) || null;
  const reg = window.LinguaLanguages;
  const lang = id && reg ? reg.find(id) : null;
  return { id, code: lang ? lang.code : null, lang };
}

/** The glyph for a day with no word: the language's own glyph (中, 日) or its initial. */
export function fallbackGlyph(lang) {
  if (!lang) return '·';
  if (lang.glyph) return lang.glyph;
  return Array.from(lang.nativeName || lang.name || '·')[0].toUpperCase();
}

export function monthBefore(ym) {
  const [y, m] = ym.split('-').map(Number);
  const d = new Date(Date.UTC(y, m - 2, 1));
  return d.toISOString().slice(0, 7);
}

async function fetchMonth(languageId, month) {
  const q =
    '/api/study-session/seals?language_id=' +
    encodeURIComponent(languageId) +
    (month ? '&month=' + month : '');
  const res = await window.authFetch(q);
  if (!res || !res.ok) throw new Error('seals ' + (res && res.status));
  return res.json();
}

// ---- drawing ---------------------------------------------------------------

function weekdayLetters(locale) {
  // 2024-01-01 was a Monday.
  const fmt = new Intl.DateTimeFormat(locale || undefined, { weekday: 'narrow', timeZone: 'UTC' });
  return Array.from({ length: 7 }, (_, i) => fmt.format(new Date(Date.UTC(2024, 0, 1 + i))));
}

function longDate(iso, locale) {
  const [y, m, d] = iso.split('-').map(Number);
  return new Intl.DateTimeFormat(locale || undefined, {
    day: 'numeric',
    month: 'long',
    timeZone: 'UTC',
  }).format(new Date(Date.UTC(y, m - 1, d)));
}

function monthTitle(ym, locale) {
  const [y, m] = ym.split('-').map(Number);
  return new Intl.DateTimeFormat(locale || undefined, {
    month: 'long',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(Date.UTC(y, m - 1, 1)));
}

function uiLocale() {
  return (
    (window.LinguaI18n && window.LinguaI18n.currentLanguage) ||
    document.documentElement.lang ||
    undefined
  );
}

function esc(s) {
  return String(s).replace(
    /[&<>"]/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]
  );
}

/** The month grid's HTML: weekday letters, blanks before the 1st, one cell per day. */
export function gridHTML(data, { style, lang, past = false } = {}) {
  const locale = uiLocale();
  const byDate = {};
  (data.days || []).forEach((d) => {
    byDate[d.date] = d;
  });
  let h = '<div class="seal-grid" role="grid">';
  h += weekdayLetters(locale)
    .map((w) => `<span class="seal-grid__h" aria-hidden="true">${esc(w)}</span>`)
    .join('');
  for (let i = 0; i < (data.first_weekday || 0); i++)
    h += '<span class="seal-grid__d is-empty"></span>';
  for (let day = 1; day <= data.days_in_month; day++) {
    const iso = `${data.month}-${String(day).padStart(2, '0')}`;
    const s = byDate[iso];
    const isToday = !past && iso === data.today;
    const tilt = (((day * 7) % 5) - 2) * 1.3;
    if (s) {
      const g = s.glyph || fallbackGlyph(lang);
      const label = t(
        s.kind === 'full' ? 'seals.day_full' : 'seals.day_part',
        s.kind === 'full'
          ? '{date}: whole session, {glyph}'
          : '{date}: at least one activity, {glyph}',
        { date: longDate(iso, locale), glyph: g }
      );
      h +=
        `<button type="button" class="seal-grid__d has-seal is-${s.kind}${isToday ? ' is-today' : ''}" data-date="${iso}" ` +
        `style="--tilt:${tilt}deg" aria-label="${esc(label)}">${sealSvg(style, s.kind, g)}</button>`;
    } else {
      h += `<span class="seal-grid__d${isToday ? ' is-today' : ''}"><span>${day}</span></span>`;
    }
  }
  return h + '</div>';
}

function legendHTML(style) {
  const info = SEAL_INFO[style];
  const row = (kind, name, why) =>
    `<li><span class="seal-legend__mini">${sealSvg(style, kind, '')}</span>` +
    `<span><b>${esc(t(name[0], name[1]))}</b><small>${esc(t(why[0], why[1]))}</small></span></li>`;
  return (
    `<details class="seal-legend"><summary>${esc(t('seals.why', 'Why these colours'))}</summary><ul>` +
    row('full', info.full, info.fullWhy) +
    row('part', info.part, info.partWhy) +
    `</ul></details>`
  );
}

function detailText(s, lang) {
  const locale = uiLocale();
  const g = s.glyph || fallbackGlyph(lang);
  const what =
    s.kind === 'full'
      ? t('seals.whole', 'Whole session')
      : t('seals.activity', 'At least one activity');
  let word = '';
  if (s.word) {
    word =
      s.how === 'learnt'
        ? t('seals.learnt', '{word}, which you learnt that day', { word: s.word })
        : t('seals.met', '{word}, which you practised that day', { word: s.word });
  }
  return [longDate(s.date, locale), what, word || (s.word ? '' : g)].filter(Boolean).join(' · ');
}

// ---- press and sound -------------------------------------------------------

let audioCtx = null;

/** A soft paper-and-wood tap from noise (Web Audio); silent when switched off. */
export function playTap() {
  if (!soundOn()) return;
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return;
  try {
    audioCtx = audioCtx || new AC();
    const ctx = audioCtx;
    const now = ctx.currentTime;
    const len = Math.floor(ctx.sampleRate * 0.09);
    const buf = ctx.createBuffer(1, len, ctx.sampleRate);
    const data = buf.getChannelData(0);
    for (let i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 4);
    const noise = ctx.createBufferSource();
    noise.buffer = buf;
    const band = ctx.createBiquadFilter();
    band.type = 'bandpass';
    band.frequency.value = 900;
    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.35, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.12);
    const thump = ctx.createOscillator();
    thump.frequency.setValueAtTime(140, now);
    thump.frequency.exponentialRampToValueAtTime(60, now + 0.1);
    const tg = ctx.createGain();
    tg.gain.setValueAtTime(0.25, now);
    tg.gain.exponentialRampToValueAtTime(0.001, now + 0.12);
    noise.connect(band).connect(gain).connect(ctx.destination);
    thump.connect(tg).connect(ctx.destination);
    noise.start(now);
    thump.start(now);
    thump.stop(now + 0.13);
  } catch {
    /* no audio: the press still shows */
  }
}

/** True (and remembered) the first time this seal is seen, or when it turns full. */
export function takeNewPress(code, seal) {
  if (!seal) return false;
  const key = 'ld-seal-seen-' + (code || 'x');
  const seen = store(key) || '';
  const [d, k] = seen.split(':');
  const fresh = d !== seal.date || (k !== 'full' && seal.kind === 'full');
  if (fresh) store(key, seal.date + ':' + seal.kind);
  return fresh;
}

function press(el) {
  if (!el) return;
  if (!motionOn()) {
    playTap();
    return;
  }
  el.classList.remove('is-pressing');
  // restart the animation
  void el.offsetWidth;
  el.classList.add('is-pressing');
  playTap();
}

// ---- flight from the session seal to today's square -------------------------

/**
 * Fly a copy of `fromEl` onto `toEl` (both on screen), then resolve. Resolves at
 * once when motion is off or the browser has no Web Animations.
 */
export function flySeal(fromEl, toEl) {
  if (!fromEl || !toEl || !motionOn() || typeof fromEl.animate !== 'function') {
    return Promise.resolve(false);
  }
  const a = fromEl.getBoundingClientRect();
  const b = toEl.getBoundingClientRect();
  if (!a.width || !b.width) return Promise.resolve(false);
  const ghost = fromEl.cloneNode(true);
  ghost.removeAttribute('id');
  ghost.classList.remove('is-pressing');
  ghost.classList.add('seal-flight');
  ghost.setAttribute('aria-hidden', 'true');
  Object.assign(ghost.style, {
    position: 'fixed',
    left: a.left + 'px',
    top: a.top + 'px',
    width: a.width + 'px',
    height: a.height + 'px',
    margin: '0',
    zIndex: '1070',
    pointerEvents: 'none',
  });
  document.body.appendChild(ghost);
  const dx = b.left + b.width / 2 - (a.left + a.width / 2);
  const dy = b.top + b.height / 2 - (a.top + a.height / 2);
  const k = b.width / a.width;
  const anim = ghost.animate(
    [
      { transform: 'translate(0, 0) scale(1) rotate(0deg)', opacity: 1 },
      {
        transform: `translate(${dx * 0.5}px, ${dy * 0.5 - 40}px) scale(${(1 + k) / 2}) rotate(-8deg)`,
        opacity: 1,
        offset: 0.6,
      },
      { transform: `translate(${dx}px, ${dy}px) scale(${k}) rotate(0deg)`, opacity: 0.2 },
    ],
    { duration: 650, easing: 'cubic-bezier(.2,.8,.2,1)' }
  );
  return new Promise((resolve) => {
    const done = () => {
      ghost.remove();
      resolve(true);
    };
    anim.onfinish = done;
    anim.oncancel = done;
  });
}

/** Put the month card in the slot of what the page shows: Today, or "Session complete". */
export function placeCalendar(doc = document) {
  const root = doc.getElementById('sealCalendar');
  const summary = doc.getElementById('sessionSummary');
  if (!root) return null;
  const done = summary && !summary.classList.contains('d-none');
  const slot = doc.querySelector(`[data-seal-slot="${done ? 'done' : 'start'}"]`);
  if (slot && root.parentNode !== slot) slot.appendChild(root);
  return slot;
}

// ---- month-end scroll -------------------------------------------------------

function scrollSummary(data) {
  const full = data.days.filter((d) => d.kind === 'full').length;
  return t('seals.scroll_summary', '{days} days studied, {full} whole sessions', {
    days: data.days.length,
    full,
  });
}

/** A standalone SVG picture of a month's scroll (for "Save as picture"). */
export function scrollPictureSVG(data, { style, lang, title }) {
  const W = 720;
  const cell = 88;
  const gap = 8;
  const left = (W - (cell * 7 + gap * 6)) / 2;
  const rows = Math.ceil(((data.first_weekday || 0) + data.days_in_month) / 7);
  const top = 170;
  const H = top + rows * (cell + gap) + 110;
  const byDate = {};
  data.days.forEach((d) => {
    byDate[d.date] = d;
  });
  let cells = '';
  for (let day = 1; day <= data.days_in_month; day++) {
    const i = (data.first_weekday || 0) + day - 1;
    const x = left + (i % 7) * (cell + gap);
    const y = top + Math.floor(i / 7) * (cell + gap);
    const iso = `${data.month}-${String(day).padStart(2, '0')}`;
    const s = byDate[iso];
    if (s) {
      cells += `<svg x="${x}" y="${y}" width="${cell}" height="${cell}" viewBox="0 0 100 100">${sealBody(style, s.kind, s.glyph || fallbackGlyph(lang))}</svg>`;
    } else {
      cells += `<text x="${x + cell / 2}" y="${y + cell / 2 + 7}" text-anchor="middle" font-family="Georgia,serif" font-size="20" fill="#9A8C78">${day}</text>`;
    }
  }
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${SEAL_DEFS}` +
    `<rect width="${W}" height="${H}" fill="#F5EEE2"/><rect x="18" y="18" width="${W - 36}" height="${H - 36}" fill="none" stroke="#C9B48A" stroke-width="2"/>` +
    `<text x="${W / 2}" y="92" text-anchor="middle" font-family="Georgia,serif" font-size="40" fill="#231D18">${esc(title)}</text>` +
    `<text x="${W / 2}" y="132" text-anchor="middle" font-family="Georgia,serif" font-size="20" fill="#6B6157">${esc(scrollSummary(data))}</text>` +
    cells +
    `<text x="${W / 2}" y="${H - 48}" text-anchor="middle" font-family="Georgia,serif" font-size="18" fill="#9A8C78">LinguaDojo</text></svg>`
  );
}

async function savePicture(data, opts) {
  const svg = scrollPictureSVG(data, opts);
  // A data: URL, not blob:, so the enforced CSP (img-src 'self' data: https:) lets it load.
  const url = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
  const img = new Image();
  await new Promise((resolve, reject) => {
    img.onload = resolve;
    img.onerror = reject;
    img.src = url;
  });
  const canvas = document.createElement('canvas');
  canvas.width = img.width * 2;
  canvas.height = img.height * 2;
  const ctx = canvas.getContext('2d');
  ctx.scale(2, 2);
  ctx.drawImage(img, 0, 0);
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
  const name = `linguadojo-${data.month}.png`;
  const file = typeof File === 'function' ? new File([blob], name, { type: 'image/png' }) : null;
  if (file && navigator.canShare && navigator.canShare({ files: [file] })) {
    await navigator.share({ files: [file], title: opts.title });
    return;
  }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

function openScroll(data, ctx) {
  const modalEl = document.getElementById('sealScroll');
  if (!modalEl || !window.bootstrap) return;
  const title = monthTitle(data.month, uiLocale());
  modalEl.querySelector('[data-seal-scroll-title]').textContent = title;
  modalEl.querySelector('[data-seal-scroll-summary]').textContent = scrollSummary(data);
  modalEl.querySelector('[data-seal-scroll-grid]').innerHTML = gridHTML(data, {
    ...ctx,
    past: true,
  });
  const save = modalEl.querySelector('[data-seal-scroll-save]');
  save.onclick = () => {
    save.disabled = true;
    savePicture(data, { ...ctx, title })
      .catch(() => {})
      .finally(() => {
        save.disabled = false;
      });
  };
  window.bootstrap.Modal.getOrCreateInstance(modalEl).show();
}

// The scroll of last month opens by itself once per learner, in the first week of the new month. The
// server remembers it, so another device or study language does not open it again.
async function openMonthEnd(id, data, ctx) {
  const prev = monthBefore(data.month);
  if (Number(data.today.slice(8, 10)) > MONTH_END_DAYS || store(SCROLL_KEY) === prev) return;
  const past = await fetchMonth(id, prev);
  if (!past.days || !past.days.length) return;
  const res = await window.authFetch('/api/study-session/month-end', {
    method: 'POST',
    body: JSON.stringify({ language_id: id }),
  });
  if (!res || !res.ok) return;
  store(SCROLL_KEY, prev);
  if ((await res.json()).month === prev) openScroll(past, ctx);
}

// ---- Today -------------------------------------------------------------------

export async function renderCalendar(root, { open = true } = {}) {
  const { id, code, lang } = studyLanguage();
  if (!root || !id || typeof window.authFetch !== 'function') return null;
  const style = sealStyle(code);
  ensureDefs();
  const data = await fetchMonth(id);
  const ctx = { style, lang };
  root.querySelector('[data-seal-title]').textContent = monthTitle(data.month, uiLocale());
  root.querySelector('[data-seal-grid]').innerHTML = gridHTML(data, ctx);
  root.querySelector('[data-seal-legend]').innerHTML = legendHTML(style);
  const detail = root.querySelector('[data-seal-detail]');
  const byDate = {};
  data.days.forEach((d) => {
    byDate[d.date] = d;
  });
  root.querySelector('[data-seal-grid]').onclick = (e) => {
    const btn = e.target.closest && e.target.closest('[data-date]');
    if (!btn) return;
    detail.textContent = detailText(byDate[btn.dataset.date], lang);
  };
  root.hidden = false;

  const todaySeal = byDate[data.today];
  if (takeNewPress(code, todaySeal)) press(root.querySelector('.is-today'));

  if (open) openMonthEnd(id, data, ctx).catch(() => {});
  return data;
}

/** "Session complete": record the full seal, then press today's seal on the screen. */
export async function sealSessionDone(languageId) {
  const slot = document.getElementById('sessionSeal');
  if (!slot || typeof window.authFetch !== 'function') return false;
  const res = await window.authFetch('/api/study-session/seal', {
    method: 'POST',
    body: JSON.stringify({ language_id: languageId }),
    keepalive: true,
  });
  if (!res || !res.ok) return false;
  const body = await res.json();
  if (!body.sealed) return false;
  const { id, code, lang } = studyLanguage();
  if (!id) return false;
  const data = await fetchMonth(id);
  const seal = (data.days || []).find((d) => d.date === data.today);
  if (!seal) return false;
  ensureDefs();
  const style = sealStyle(code);
  slot.querySelector('[data-seal-art]').innerHTML = sealSvg(
    style,
    seal.kind,
    seal.glyph || fallbackGlyph(lang)
  );
  slot.querySelector('[data-seal-caption]').textContent = detailText(seal, lang);
  slot.classList.remove('d-none');
  const art = slot.querySelector('[data-seal-art]');
  const fresh = takeNewPress(code, seal);
  if (fresh) press(art);
  // Then the seal flies down to today's square in the month card, which turns full.
  const root = document.getElementById('sealCalendar');
  // Only the first time this seal is pressed: a later visit shows it already in place.
  if (fresh && root && !root.hidden) {
    placeCalendar();
    setTimeout(
      () => {
        const target = root.querySelector('.seal-grid__d.is-today');
        flySeal(art, target)
          .then(() => renderCalendar(root, { open: false }))
          .then(() => press(root.querySelector('.seal-grid__d.is-today')))
          .catch(() => {});
      },
      motionOn() ? 700 : 0
    );
  }
  return true;
}

export function init() {
  const root = document.getElementById('sealCalendar');
  if (root) renderCalendar(root).catch(() => {});
  // The card follows the page between Today and "Session complete".
  const summary = document.getElementById('sessionSummary');
  if (root && summary && typeof MutationObserver === 'function') {
    placeCalendar();
    new MutationObserver(() => placeCalendar()).observe(summary, {
      attributes: true,
      attributeFilter: ['class'],
    });
  }
  document.addEventListener('lingua:session-done', (e) => {
    sealSessionDone(e.detail && e.detail.languageId).catch(() => {});
  });
}

if (typeof document !== 'undefined' && !window.__ldSealCalendarNoInit) {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
}
