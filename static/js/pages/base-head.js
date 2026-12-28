/**
 * Runs synchronously in <head> on every page (templates/base.html), before
 * first paint: theme, CJK web fonts, i18n preload, and the silent session
 * renewal that must start before any page request is sent.
 *
 * Server data arrives in the <script type="application/json" id="lingua-boot">
 * block that precedes this file.
 */
(function () {
  'use strict';

  let boot = {};
  try {
    const el = document.getElementById('lingua-boot');
    if (el) boot = JSON.parse(el.textContent) || {};
  } catch (e) {
    boot = {};
  }
  window.LINGUA_BOOT = boot;
  window.LINGUA_METADATA = boot.metadata || null;
  window.LINGUA_I18N_VERSIONS = boot.i18nVersions || {};

  function stored(key) {
    try {
      return localStorage.getItem(key);
    } catch (e) {
      return null;
    }
  }

  // ---- Theme: applied before first paint to avoid a flash of the default.
  // Mirrors theme-manager.js (which owns these keys): data-theme for a named
  // theme ('default' = no attribute), data-mode for a forced light/dark,
  // data-scheme for the resolved light/dark the token blocks key off, and
  // data-bs-theme for Bootstrap's own dark styles.
  // Every theme has light and dark variants (ADR-081): the mode applies to
  // all. Before that, a named theme was fixed light or dark; until
  // theme-manager.js has stored that scheme as the mode (theme-v 2), use it.
  const LEGACY_SCHEME = {
    stillwater: 'light',
    midnight: 'dark',
    sakura: 'light',
    forest: 'light',
    inkstone: 'light',
  };
  const NAMED_THEMES = Object.keys(LEGACY_SCHEME);
  const theme = stored('linguadojo-theme');
  let mode = stored('linguadojo-theme-mode');
  if (
    stored('linguadojo-theme-v') !== '2' &&
    LEGACY_SCHEME[theme] &&
    mode !== 'light' &&
    mode !== 'dark'
  ) {
    mode = LEGACY_SCHEME[theme];
  }
  const html = document.documentElement;
  if (theme && NAMED_THEMES.indexOf(theme) !== -1) html.setAttribute('data-theme', theme);
  if (mode === 'light' || mode === 'dark') html.setAttribute('data-mode', mode);
  const scheme =
    mode === 'light' || mode === 'dark'
      ? mode
      : window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches
        ? 'dark'
        : 'light';
  html.setAttribute('data-scheme', scheme);
  html.setAttribute('data-bs-theme', scheme);
  // Paper and lacquer grain (ADR-081): on unless Me > Settings turned it off.
  html.setAttribute('data-grain', stored('ld-grain') === 'off' ? 'off' : 'on');

  // ---- CJK web fonts: only the families for the study / UI language.
  // Sans covers UI text in a zh/ja interface; Serif is the redesign's face
  // for target-language text (var(--f-cjk), .ld-tl), so only the study
  // language needs it.
  // The family specs are the language registry's fontSans / fontSerif
  // (js/language-registry.js, loaded just before this file).
  function fontOf(code, field) {
    const lang = code ? window.LinguaLanguages.find(code) : null;
    return lang && lang.code === code ? lang[field] : null;
  }
  const LANGS = (boot.metadata && boot.metadata.languages) || [];
  const requested = {};
  function codeForStudyLanguage(id) {
    for (let i = 0; i < LANGS.length; i++) {
      if (String(LANGS[i].id) === String(id)) return LANGS[i].language_code;
    }
    return null;
  }
  function addFontSheet(key, family) {
    if (requested[key]) return;
    requested[key] = true;
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.media = 'print'; // load without blocking rendering ...
    link.onload = function () {
      this.media = 'all'; // ... then apply
    };
    link.href = 'https://fonts.googleapis.com/css2?family=' + family + '&display=swap';
    document.head.appendChild(link);
  }
  function ensureFont(code) {
    const family = fontOf(code, 'fontSans');
    if (family) addFontSheet(code, family);
  }
  function ensureSerif(code) {
    const family = fontOf(code, 'fontSerif');
    if (family) addFontSheet('serif-' + code, family);
  }
  window.LinguaFonts = {
    ensure: ensureFont,
    ensureSerif: ensureSerif,
    ensureForStudyLanguage: function (id) {
      const code = codeForStudyLanguage(id);
      ensureFont(code);
      ensureSerif(code);
    },
  };
  // Stylesheets loaded without blocking render (<link media="print"
  // data-async-css>): switch them to all media once loaded. This replaces an
  // inline onload="" handler, which the Content-Security-Policy forbids.
  document.querySelectorAll('link[data-async-css]').forEach(function (link) {
    const apply = function () {
      link.media = 'all';
    };
    if (link.sheet) apply();
    else link.addEventListener('load', apply, { once: true });
  });
  window.LinguaFonts.ensureForStudyLanguage(stored('selectedLanguageId'));

  // ---- Study language on <html> (data-study-lang="zh" ...): CSS picks the
  // language's own highlight red (--accent-text, ADR-081) and seal colours
  // from it. html[lang] is the interface language, so it can't be used.
  window.LinguaStudyLang = {
    set: function (id) {
      const code = codeForStudyLanguage(id);
      if (code) html.setAttribute('data-study-lang', code);
      else html.removeAttribute('data-study-lang');
    },
  };
  window.LinguaStudyLang.set(stored('selectedLanguageId'));
  ensureFont(stored('linguadojo-ui-lang'));

  // ---- i18n preload: only the UI language's file (English included when
  // that is the UI language; a non-English UI no longer downloads en.json as
  // a fallback — see i18n-manager.js). Mirrors detectLanguage() and the URL
  // built in i18n-manager.js.
  const versions = window.LINGUA_I18N_VERSIONS;
  let uiLang = stored('linguadojo-ui-lang');
  if (!uiLang || !versions[uiLang]) uiLang = (navigator.language || '').substring(0, 2);
  if (!versions[uiLang]) uiLang = 'en';
  if (versions[uiLang]) {
    const preload = document.createElement('link');
    preload.rel = 'preload';
    preload.as = 'fetch';
    preload.crossOrigin = 'anonymous';
    preload.href = '/static/i18n/' + uiLang + '.json?v=' + versions[uiLang];
    document.head.appendChild(preload);
  }

  // ---- Session renewal -----------------------------------------------------
  const PUBLIC_PATHS = ['/', '/login', '/signup', '/logout'];
  // One budget for "how long may a silent renewal take": the failsafe below
  // and authFetch (pages/base.js) both use it.
  const RENEWAL_BUDGET_MS = 6000;

  /**
   * Expiry of a JWT in epoch ms; 0 when missing or unparseable, Infinity when
   * the token carries no exp claim.
   */
  function tokenExpiryMs(jwt) {
    if (!jwt) return 0;
    try {
      let b64 = jwt.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
      // JWT payloads are unpadded base64url; atob() needs the padding back.
      b64 += '==='.slice((b64.length + 3) % 4);
      const claims = JSON.parse(atob(b64));
      if (!claims.exp) return Infinity;
      return claims.exp * 1000;
    } catch (e) {
      return 0;
    }
  }

  function isPublicPath(path) {
    return PUBLIC_PATHS.indexOf(path) !== -1;
  }

  window.LinguaAuthBoot = {
    RENEWAL_BUDGET_MS: RENEWAL_BUDGET_MS,
    tokenExpiryMs: tokenExpiryMs,
    isPublicPath: isPublicPath,
  };

  // When the user lands on a protected page with no usable JWT in storage, try
  // the HttpOnly cookies (/api/auth/refresh-token, then
  // /api/auth/device-restore) BEFORE bouncing to /login: they are invisible to
  // JS, so they must be tried rather than inferred.
  //
  // Only #main-content is hidden, never <body>: the masthead, nav and
  // skip-link stay reachable, and a polite live region announces the status.
  // The failsafe always settles the flow, so nobody is trapped behind hidden
  // content.
  if (isPublicPath(window.location.pathname)) return;

  let token = null;
  try {
    token = localStorage.getItem('jwt_token') || sessionStorage.getItem('jwt_token');
  } catch (e) {
    token = null;
  }
  // A present token with more than 30 s left is good as it is. An expired one
  // is the restart case (localStorage kept it across a browser close): renew
  // now, before a raw (non-authFetch) request 401s.
  if (token && tokenExpiryMs(token) > Date.now() + 30000) return;

  const paintBlock = document.createElement('style');
  paintBlock.id = '__lingua_block_paint';
  paintBlock.textContent = '#main-content{visibility:hidden}';
  document.documentElement.appendChild(paintBlock);

  function setStatus(message) {
    function build() {
      if (!document.body) return;
      let el = document.getElementById('__lingua_auth_status');
      if (!el) {
        el = document.createElement('div');
        el.id = '__lingua_auth_status';
        el.className = 'auth-restore-status';
        el.setAttribute('role', 'status');
        el.setAttribute('aria-live', 'polite');
        document.body.appendChild(el);
      }
      el.textContent = message;
    }
    if (document.body) build();
    else document.addEventListener('DOMContentLoaded', build);
  }

  function revealContent() {
    const paint = document.getElementById('__lingua_block_paint');
    if (paint) paint.remove();
    const status = document.getElementById('__lingua_auth_status');
    if (status) status.remove();
  }

  setStatus('Checking your session…');

  function bounceToLogin() {
    // Protected content stays hidden; the status message is the non-blank
    // fallback while the redirect happens.
    setStatus('Redirecting to login…');
    window.location.href = '/login';
  }

  let settled = false;
  const timeoutId = setTimeout(function () {
    if (!settled) {
      settled = true;
      bounceToLogin();
    }
  }, RENEWAL_BUDGET_MS);

  function storeToken(jwt, user, remembered) {
    if (remembered) {
      // device-restore always lands a remembered device -> localStorage.
      ['jwt_token', 'refresh_token', 'user_data'].forEach(function (k) {
        sessionStorage.removeItem(k);
      });
      localStorage.setItem('jwt_token', jwt);
      if (user) localStorage.setItem('user_data', JSON.stringify(user));
    } else {
      // Plain refresh preserves the existing storage tier.
      const store = sessionStorage.getItem('jwt_token') ? sessionStorage : localStorage;
      store.setItem('jwt_token', jwt);
      if (user) store.setItem('user_data', JSON.stringify(user));
    }
  }
  // Reveals the page: signed in, or not known to be signed out.
  function succeed() {
    if (settled) return;
    settled = true;
    clearTimeout(timeoutId);
    revealContent();
  }
  function fail() {
    if (settled) return;
    settled = true;
    clearTimeout(timeoutId);
    bounceToLogin();
  }

  // The server could not answer (rate limit, 5xx, no network): the cookies are
  // still good, so show the page and let authFetch try again.
  let unavailable = false;
  const serverBusy = (r) => r.status === 429 || r.status >= 500;

  // Published so authFetch waits for this renewal instead of firing page
  // requests with the stale token and racing it with refreshes of its own
  // (refresh tokens rotate: parallel refreshes collide). Refresh cookie first
  // (cheap, no trusted-device rotation), device cookie second.
  window.__ldAuthRenewal = fetch('/api/auth/refresh-token', {
    method: 'POST',
    credentials: 'include',
  })
    .then(function (r) {
      if (serverBusy(r)) unavailable = true;
      return r.ok ? r.json() : null;
    })
    .then(function (data) {
      if (data && data.success && data.jwt_token) {
        // refresh-token returns no user; existing user_data stays put.
        storeToken(data.jwt_token, null, false);
        succeed();
        return true;
      }
      return false;
    })
    .catch(function () {
      unavailable = true;
      return false;
    })
    .then(function (done) {
      if (done || settled) return;
      return fetch('/api/auth/device-restore', {
        method: 'POST',
        credentials: 'same-origin',
      })
        .then(function (r) {
          if (serverBusy(r)) unavailable = true;
          if (!r.ok) throw new Error('device-restore status ' + r.status);
          return r.json();
        })
        .then(function (data) {
          if (!data || !data.success || !data.jwt_token) {
            throw new Error('device-restore returned no jwt');
          }
          storeToken(data.jwt_token, data.user, true);
          succeed();
        })
        .catch(function (e) {
          if (e instanceof TypeError) unavailable = true; // fetch: no network
          if (unavailable) succeed();
          else fail();
        });
    });
})();
