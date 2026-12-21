/**
 * LinguaDojo Internationalization Manager
 * Handles UI language switching, translation loading, and live DOM updates.
 * Mirrors the theme-manager.js IIFE + localStorage + dropdown pattern.
 */
(function () {
  'use strict';

  const STORAGE_KEY = 'linguadojo-ui-lang';
  const DEFAULT_LANG = 'en';
  const SUPPORTED_LANGS = {
    en: { name: 'English', nativeName: 'English', flag: '\uD83C\uDDFA\uD83C\uDDF8' },
    zh: { name: 'Chinese', nativeName: '\u4E2D\u6587', flag: '\uD83C\uDDE8\uD83C\uDDF3' },
    ja: { name: 'Japanese', nativeName: '\u65E5\u672C\u8A9E', flag: '\uD83C\uDDEF\uD83C\uDDF5' },
    es: { name: 'Spanish', nativeName: 'Espa\u00F1ol', flag: '\uD83C\uDDEA\uD83C\uDDF8' },
  };

  let currentLang = DEFAULT_LANG;
  let translations = {};
  let fallbackTranslations = {};
  let isLoaded = false;
  let loadPromise = null;

  // Known server error messages mapped to i18n keys
  const ERROR_MAP = {
    'Server error occurred': 'error.server',
    'Valid email is required': 'login.error.invalid_email',
    'Invalid or expired OTP': 'login.error.invalid_code',
    'Invalid category': 'error.invalid_category',
    'Description too short': 'error.description_short',
    'User ID not found': 'error.unauthorized',
    'Please log in': 'error.unauthorized',
    'Submission failed': 'report.error.failed',
  };

  /**
   * Detect language from localStorage or browser setting.
   */
  function detectLanguage() {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved && SUPPORTED_LANGS[saved]) return saved;

    const browserLang = (navigator.language || '').substring(0, 2);
    if (SUPPORTED_LANGS[browserLang]) return browserLang;

    return DEFAULT_LANG;
  }

  /**
   * Fetch a translation JSON file.
   */
  function loadTranslationFile(lang) {
    // base.html passes content hashes: a versioned URL is cached for a year and
    // changes whenever the file does. Without one, revalidate as before.
    const versions = window.LINGUA_I18N_VERSIONS || {};
    const url = '/static/i18n/' + lang + '.json' + (versions[lang] ? '?v=' + versions[lang] : '');
    const opts = versions[lang] ? {} : { cache: 'no-cache' };
    return fetch(url, opts).then(function (res) {
      if (!res.ok) throw new Error('Failed to load ' + lang + ' translations');
      return res.json();
    });
  }

  function domReady() {
    if (document.readyState !== 'loading') return Promise.resolve();
    return new Promise(function (resolve) {
      document.addEventListener('DOMContentLoaded', resolve, { once: true });
    });
  }

  // English is the fallback bundle, loaded only when it is actually needed:
  // an English UI, a locale file that failed to load, or a switch to English.
  // Every locale carries exactly the English keys (tests/
  // test_i18n_locale_parity.py), so a non-English UI never needs en.json
  // up front — it used to download both files on every first visit.
  let englishPromise = null;
  function loadEnglish() {
    if (!englishPromise) {
      englishPromise = loadTranslationFile('en').then(
        function (data) {
          fallbackTranslations = data;
          return data;
        },
        function (err) {
          englishPromise = null; // let a later call retry
          throw err;
        }
      );
    }
    return englishPromise;
  }

  /**
   * Initialize: load the current language (English only if that is the UI
   * language, or as the fallback when its file fails to load).
   * Returns a Promise that resolves when translations are ready.
   */
  function init() {
    if (loadPromise) return loadPromise;

    currentLang = detectLanguage();

    const bundle =
      currentLang === 'en'
        ? loadEnglish()
        : loadTranslationFile(currentLang).catch(function (err) {
            console.error('[i18n] Init error:', err);
            return loadEnglish();
          });
    loadPromise = bundle
      .then(function (data) {
        translations = data;
        return domReady();
      })
      .then(function () {
        isLoaded = true;
        applyToDOM();
        updateSwitcherUI();
      })
      .catch(function (err) {
        console.error('[i18n] Init error:', err);
        // Ensure we at least have fallback
        return domReady().then(function () {
          if (Object.keys(fallbackTranslations).length > 0) {
            translations = fallbackTranslations;
            isLoaded = true;
            applyToDOM();
          }
        });
      });

    return loadPromise;
  }

  /**
   * Core translation function.
   * @param {string} key - Translation key (e.g. 'common.nav.profile')
   * @param {Object} [params] - Interpolation values. Use {name} placeholders.
   *   For pluralization: "1 skill|{count} skills" with params.count
   * @returns {string} Translated string, or the key itself if not found.
   */
  function t(key, params) {
    const hit = translations[key] || fallbackTranslations[key];
    // Only once the bundles are in: pages localise early and again on load,
    // so a lookup before then is not a missing key.
    if (hit === undefined && isLoaded && key) {
      // Warn once per missing key so locale drift surfaces in the
      // console instead of silently rendering the key string itself.
      if (!t._warned) t._warned = {};
      if (!t._warned[key]) {
        t._warned[key] = true;
        try {
          console.warn('[i18n] missing key:', key);
        } catch {
          /* console may be unavailable — ignore */
        }
      }
    }
    let text = hit !== undefined ? hit : key;

    // Simple pluralization via | separator
    if (params && typeof params.count === 'number' && text.indexOf('|') !== -1) {
      const parts = text.split('|');
      text = params.count === 1 ? parts[0] : parts[1];
    }

    // Interpolation: replace {variableName} with params
    if (params) {
      const paramKeys = Object.keys(params);
      for (let i = 0; i < paramKeys.length; i++) {
        const pKey = paramKeys[i];
        text = text.replace(new RegExp('\\{' + pKey + '\\}', 'g'), params[pKey]);
      }
    }

    return text;
  }

  /**
   * Translate known server error messages to the current locale.
   * Falls back to the original message if no mapping exists.
   */
  function tError(serverMessage) {
    if (!serverMessage) return '';
    const key = ERROR_MAP[serverMessage];
    return key ? t(key) : serverMessage;
  }

  /**
   * Scan the DOM for data-i18n attributes and apply translations.
   * @param {Element|Document} [root] - Optional subtree to scan; defaults to
   *   the whole document. Pass a freshly-injected container (e.g. a
   *   single-page session player's markup) to translate just that subtree.
   */
  function applyToDOM(root) {
    if (!isLoaded) return;
    const scope = root || document;

    // One scan for every translatable attribute (this used to be four
    // full-document querySelectorAll passes). Per element the order is the
    // same as before: text, then HTML, then placeholder, then aria-label.
    const els = scope.querySelectorAll(
      '[data-i18n],[data-i18n-html],[data-i18n-placeholder],[data-i18n-aria]'
    );
    for (let i = 0; i < els.length; i++) {
      const el = els[i];
      const paramsAttr = el.getAttribute('data-i18n-params');
      const params = paramsAttr ? JSON.parse(paramsAttr) : undefined;
      if (el.hasAttribute('data-i18n')) {
        el.textContent = t(el.getAttribute('data-i18n'), params);
      }
      if (el.hasAttribute('data-i18n-html')) {
        el.innerHTML = t(el.getAttribute('data-i18n-html'), params);
      }
      if (el.hasAttribute('data-i18n-placeholder')) {
        el.placeholder = t(el.getAttribute('data-i18n-placeholder'));
      }
      if (el.hasAttribute('data-i18n-aria')) {
        el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria')));
      }
    }

    // Update document lang attribute
    document.documentElement.lang = currentLang;
  }

  /**
   * Switch the UI language. No page reload needed.
   * Fires a 'languageChanged' CustomEvent for JS-rendered pages to re-render.
   */
  function setLanguage(lang) {
    if (!SUPPORTED_LANGS[lang]) lang = DEFAULT_LANG;
    if (lang === currentLang && isLoaded) return Promise.resolve();

    currentLang = lang;
    localStorage.setItem(STORAGE_KEY, lang);
    // A zh/ja interface needs its CJK web font (base.html loads it lazily).
    if (window.LinguaFonts && typeof window.LinguaFonts.ensure === 'function') {
      window.LinguaFonts.ensure(lang);
    }

    let promise;
    if (lang === 'en') {
      // English may not be loaded yet (a non-English UI never fetched it).
      promise = loadEnglish().then(function (data) {
        translations = data;
      });
    } else {
      promise = loadTranslationFile(lang).then(function (data) {
        translations = data;
      });
    }

    return promise.then(function () {
      applyToDOM();
      updateSwitcherUI();
      document.dispatchEvent(
        new CustomEvent('languageChanged', {
          detail: { language: lang },
        })
      );
    });
  }

  /**
   * Build the language switcher dropdown items.
   * Mirrors theme-manager.js setupSwitcher() exactly.
   */
  function setupSwitcher() {
    const dropdown = document.getElementById('langSwitcherMenu');
    if (!dropdown) return;

    dropdown.innerHTML = '';

    Object.keys(SUPPORTED_LANGS).forEach(function (code) {
      const info = SUPPORTED_LANGS[code];
      const li = document.createElement('li');
      const btn = document.createElement('button');
      btn.className = 'dropdown-item d-flex align-items-center gap-2';
      btn.type = 'button';
      btn.dataset.lang = code;
      btn.innerHTML = info.flag + ' ' + info.nativeName;
      btn.addEventListener('click', function () {
        setLanguage(code);
      });
      li.appendChild(btn);
      dropdown.appendChild(li);
    });

    // Inline pickers (e.g. the Me page): <div data-ld-ui-lang-picker></div>
    document.querySelectorAll('[data-ld-ui-lang-picker]').forEach(renderPicker);

    updateSwitcherUI();
  }

  /**
   * Fill an element with one chip per UI language (aria-pressed marks the
   * current one). Public as LinguaI18n.renderPicker(el).
   */
  function renderPicker(el) {
    if (!el) return;
    el.classList.add('ld-wrap');
    el.setAttribute('role', 'group');
    el.innerHTML = '';
    Object.keys(SUPPORTED_LANGS).forEach(function (code) {
      const info = SUPPORTED_LANGS[code];
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'ld-chip';
      btn.dataset.lang = code;
      btn.lang = code;
      btn.textContent = info.flag + ' ' + info.nativeName;
      btn.addEventListener('click', function () {
        setLanguage(code);
      });
      el.appendChild(btn);
    });
    updateSwitcherUI();
  }

  /**
   * Update active state on the language switcher dropdown items.
   */
  function updateSwitcherUI() {
    const items = document.querySelectorAll('#langSwitcherMenu .dropdown-item');
    items.forEach(function (item) {
      if (item.dataset.lang === currentLang) {
        item.classList.add('active');
      } else {
        item.classList.remove('active');
      }
    });
    document.querySelectorAll('[data-ld-ui-lang-picker] [data-lang]').forEach(function (btn) {
      btn.setAttribute('aria-pressed', btn.dataset.lang === currentLang ? 'true' : 'false');
    });

    const triggerBtn = document.querySelector('#langSwitcherBtn .lang-flag');
    if (triggerBtn && SUPPORTED_LANGS[currentLang]) {
      triggerBtn.textContent = SUPPORTED_LANGS[currentLang].flag;
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    setupSwitcher();
  });
  // Start fetching translations now (not at DOMContentLoaded); they are
  // applied once the DOM is ready, after the switcher is set up.
  init();

  // Public API
  window.LinguaI18n = {
    t: t,
    tError: tError,
    setLanguage: setLanguage,
    currentLanguage: function () {
      return currentLang;
    },
    isReady: function () {
      return isLoaded;
    },
    applyToDOM: applyToDOM,
    renderPicker: renderPicker,
    init: init,
    SUPPORTED_LANGS: SUPPORTED_LANGS,
  };
})();
