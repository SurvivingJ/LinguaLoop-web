// The head could not send the session request (token being renewed): send it
// through authFetch, which base.js has defined by the time this runs.
(function () {
    const early = window.__ldSessionEarly;
    if (early && !early.promise && typeof window.authFetch === 'function') {
        early.promise = window.authFetch(early.url);
        early.promise.catch(function () {});
    }
})();
