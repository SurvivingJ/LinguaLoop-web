// Ask for today's session now, in parallel with the scripts and modules the
// page still has to load; controller.js takes the response from
// window.__ldSessionEarly. A token that is missing or being renewed is left
// to authFetch (pages/session-early-request-retry.js); a 401 here is simply
// discarded and the controller asks again through authFetch.
// Loaded synchronously in the <head> of study_session.html (no inline script:
// the Content-Security-Policy allows none).
(function () {
    try {
        const lang = parseInt(localStorage.getItem('selectedLanguageId') || '0', 10);
        if (!lang) return;
        const practice = new URLSearchParams(window.location.search).get('mode') === 'practice';
        const early = {
            url: '/api/study-session?language_id=' + lang + (practice ? '&scope=practice' : ''),
            promise: null
        };
        window.__ldSessionEarly = early;
        const token = sessionStorage.getItem('jwt_token') || localStorage.getItem('jwt_token');
        if (!token || window.__ldAuthRenewal) return;
        early.promise = fetch(early.url, {
            headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token }
        });
        early.promise.catch(function () {});
    } catch (e) { /* storage unavailable: the controller loads the session itself */ }
})();
