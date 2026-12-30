/**
 * Install as an app (ADR-081): Me > Settings > Install as an app.
 *
 *  - keeps the browser's install prompt (beforeinstallprompt, Chrome and
 *    Edge) and shows an Install button in the sheet when there is one;
 *  - puts the steps for this device first (iPhone / iPad or Android);
 *  - hides the Me row when LinguaDojo already runs from the Home Screen.
 *
 * window.LinguaInstall = { isStandalone, platform, init } for tests.
 */
(function () {
  'use strict';

  let deferred = null;

  function isStandalone(win) {
    const w = win || window;
    return Boolean(
      (w.matchMedia && w.matchMedia('(display-mode: standalone)').matches) ||
      (w.navigator && w.navigator.standalone === true)
    );
  }

  function platform(ua) {
    const s = ua || (navigator && navigator.userAgent) || '';
    if (/iPhone|iPad|iPod/.test(s) || (/Macintosh/.test(s) && /Mobile/.test(s))) return 'ios';
    if (/Android/.test(s)) return 'android';
    return 'other';
  }

  function sync(doc) {
    const d = doc || document;
    const btn = d.getElementById('ldInstallNow');
    if (btn) btn.hidden = !deferred;
  }

  function init(doc, win) {
    const d = doc || document;
    const w = win || window;
    const row = d.getElementById('meInstallRow');
    if (row && isStandalone(w)) row.hidden = true;

    // The steps for this device go first.
    const os = platform(w.navigator && w.navigator.userAgent);
    const mine = d.querySelector('.ld-install__how[data-install-os="' + os + '"]');
    if (mine && mine.parentNode)
      mine.parentNode.insertBefore(mine, mine.parentNode.querySelector('.ld-install__how'));

    const btn = d.getElementById('ldInstallNow');
    if (btn) {
      btn.addEventListener('click', function () {
        const prompt = deferred;
        if (!prompt) return;
        deferred = null;
        sync(d);
        prompt.prompt();
        Promise.resolve(prompt.userChoice).then(
          function (choice) {
            const done = d.getElementById('ldInstallDone');
            if (done && choice && choice.outcome === 'accepted') done.hidden = false;
          },
          function () {}
        );
      });
    }
    sync(d);
  }

  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault();
    deferred = e;
    sync(document);
  });
  window.addEventListener('appinstalled', function () {
    deferred = null;
    sync(document);
    const row = document.getElementById('meInstallRow');
    if (row) row.hidden = true;
  });

  window.LinguaInstall = { isStandalone, platform, init };

  if (!window.__ldInstallNoInit) {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', function () {
        init();
      });
    } else {
      init();
    }
  }
})();
