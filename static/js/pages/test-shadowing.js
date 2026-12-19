// Standalone shadowing page (/test/<slug>/shadowing): mounts the shadowing
// player (static/js/session/players/shadowing.js) with this page's navigation.
// TASK-1331, ADR-080.
import { mount } from '../session/players/shadowing.js';
import { applyI18n } from '../session/dom.js';

const parts = window.location.pathname.split('/');
const slug = parts[parts.indexOf('test') + 1];

const stage = document.getElementById('testStage');
const ready = window.LinguaMetadata.load();
// The task header (templates/base.html), as the session runner's ctx.frame.
const shell = window.LinguaShell;
const frame = shell
  ? {
      stage,
      setHeader: (opts) => shell.setTaskHeader(opts || {}),
      onBack: (fn) => shell.onBack(fn),
    }
  : null;

mount(stage, {
  item: { slug },
  languageId: parseInt(localStorage.getItem('selectedLanguageId')) || 0,
  ready,
  backHref: `/test/${encodeURIComponent(slug)}/preview`,
  frame,
  pageHeader: true,
  // v1 keeps no score or progress (ADR-080); the summary screen is the result.
  onComplete() {},
});
ready.then(() => applyI18n(stage));
