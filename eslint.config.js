import js from '@eslint/js';
import globals from 'globals';

// Flat config (ESLint 9). Scope: static/js only. Page scripts live in
// static/js/pages (one per template) so they are linted too; the few templates
// that still carry inline <script> blocks are not.
export default [
  {
    ignores: ['node_modules/**', 'venv/**', 'Portal/**'],
  },
  js.configs.recommended,
  {
    files: ['static/js/**/*.js'],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'script',
      globals: {
        ...globals.browser,
        // Cross-file globals defined by sibling static/js modules and CDN libs.
        LINGUADOJO: 'readonly',
        LinguaUtils: 'writable',
        LinguaMetadata: 'writable',
        LinguaLanguages: 'readonly',
        authFetch: 'readonly',
        bootstrap: 'readonly',
      },
    },
    rules: {
      // Best-effort cleanup (audio.pause, storage, etc.) deliberately swallows errors.
      'no-empty': ['error', { allowEmptyCatch: true }],
      'no-var': 'error',
      'prefer-const': 'error',
      // debugLog() wraps console; allow intentional warn/error, flag stray log/debug/info.
      'no-console': ['warn', { allow: ['warn', 'error'] }],
      eqeqeq: ['warn', 'smart'],
      'no-unused-vars': ['warn', { argsIgnorePattern: '^_', caughtErrors: 'none' }],
    },
  },
  {
    // Page scripts: classic scripts loaded after utils.js, i18n-manager.js and
    // pages/base.js, whose top-level declarations they read as globals.
    files: ['static/js/pages/**/*.js'],
    languageOptions: {
      globals: {
        LinguaI18n: 'readonly',
        LinguaFonts: 'readonly',
        showToast: 'readonly',
        debugLog: 'readonly',
        escapeHtml: 'readonly',
        getDifficultyInfo: 'readonly',
        getDifficultyText: 'readonly',
      },
    },
  },
  {
    // ES modules (import/export) — everything else in static/js is a classic script.
    files: ['static/js/session/**/*.js', 'static/js/seals/**/*.js'],
    // LinguaI18n is declared by dt-error-card.js / exercise-renderers.js; the session modules read it as a global.
    languageOptions: { sourceType: 'module', globals: { LinguaI18n: 'readonly' } },
  },
  {
    // Page scripts that are ES modules (they mount a session player).
    files: [
      'static/js/pages/test.js',
      'static/js/pages/test-dictation.js',
      'static/js/pages/test-shadowing.js',
      'static/js/pages/test-prestudy.js',
    ],
    languageOptions: { sourceType: 'module' },
  },
  {
    // Page scripts that are ES modules: a session player mounted as a page.
    files: [
      'static/js/pages/test-pinyin.js',
      'static/js/pages/test-pitch-accent.js',
      'static/js/pages/classifier-drill.js',
      'static/js/pages/counter-drill.js',
      'static/js/pages/grammar-drill.js',
      'static/js/grammar/**/*.js',
    ],
    languageOptions: { sourceType: 'module', globals: { escapeHtml: 'off' } },
  },
  {
    // Particle drill: ES modules (engine in static/js/particles, page in pages/particle-drill.js).
    files: [
      'static/js/particles/**/*.js',
      'static/js/pages/particle-drill.js',
      'static/js/idioms/**/*.js',
      'static/js/pages/idiom-trainer.js',
    ],
    languageOptions: { sourceType: 'module', globals: { escapeHtml: 'off' } },
  },
  {
    // Tooling and tests run under Node / vitest (jsdom), not the browser-script environment.
    files: ['playwright.config.js', 'tests/**/*.js'],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'module',
      globals: { ...globals.node, ...globals.browser, ...globals.vitest },
    },
  },
];
