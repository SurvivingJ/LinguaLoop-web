// static/js/session/classic_assets.js
// On-demand loading for the session's classic (non-module) scripts.
//
// Three big scripts used to load on every /session visit, whether or not
// today's queue needed them: prestudy.js (only its reading graders, for the
// new-word drill), exercise-renderers.js (practice / speed round) and
// dt-repair-sheet.js + dt-repair.css (the repair block, and dual
// translation's repair pass). They are classic scripts that publish a
// window global, so they cannot be dynamic-import()ed like the players;
// this loads them with a <script>/<link> tag the first time a queue item
// actually needs one. player_registry.js preloads them alongside the
// players a queue needs, and awaits them before mounting a player that
// reads the global at mount time.
//
// The versioned URLs come from the #session-asset-urls JSON block in
// templates/study_session.html (url_for adds the ?v= content hash). With no
// block (unit tests, other pages) or a failed load this resolves anyway:
// every caller already degrades when its global is missing, exactly as it
// did when a deferred script failed to load.

const ASSETS = {
  prestudy: { global: 'LinguaPrestudy', urlKey: 'prestudy' },
  exerciseRenderers: { global: 'ExRenderers', urlKey: 'exerciseRenderers' },
  dtRepair: { global: 'DTRepairSheet', urlKey: 'dtRepairSheet', cssKey: 'dtRepairCss' },
};

const pending = {}; // name -> Promise<void>, cleared on failure so a retry can reload

function assetUrls() {
  try {
    const el = document.getElementById('session-asset-urls');
    return el ? JSON.parse(el.textContent) || {} : {};
  } catch {
    return {};
  }
}

function loadTag(tagName, attrs) {
  return new Promise((resolve, reject) => {
    const el = document.createElement(tagName);
    Object.assign(el, attrs);
    el.onload = () => resolve();
    el.onerror = () => reject(new Error(`failed to load ${attrs.src || attrs.href}`));
    document.head.appendChild(el);
  });
}

/**
 * Load a classic asset (and its stylesheet, if any) once. Resolves when the
 * global is ready — or when it cannot be loaded, so callers fall back the
 * same way they did before. Never rejects.
 */
export function ensureClassicAsset(name) {
  const asset = ASSETS[name];
  if (!asset || window[asset.global]) return Promise.resolve();
  if (pending[name]) return pending[name];
  const urls = assetUrls();
  const src = urls[asset.urlKey];
  if (!src) return Promise.resolve();
  const loads = [loadTag('script', { src })];
  if (asset.cssKey && urls[asset.cssKey]) {
    loads.push(loadTag('link', { rel: 'stylesheet', href: urls[asset.cssKey] }));
  }
  pending[name] = Promise.all(loads).then(
    () => {},
    (err) => {
      console.error('[session] classic asset failed to load:', name, err);
      delete pending[name]; // let a later item retry
    }
  );
  return pending[name];
}
