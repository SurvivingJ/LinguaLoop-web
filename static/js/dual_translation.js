/* Dual Translation — diff-centric result UI (TASK-608).
 *
 * One page, two phases:
 *   1. Reproduce (feed-up): show the L1 reference + the rubric the learner will
 *      be graded against + an optional, client-only pre-reveal self-rating.
 *   2. Result (feed-back / feed-forward): the diff is the centrepiece (aligned
 *      reference-vs-reproduction, token-level from the cascade's diff opcodes),
 *      per-dimension bands, and the eager per-error explanation with a
 *      "drill this" hook (disabled until TASK-613 cards exist).
 *
 * Contract shapes it consumes:
 *   GET /next  -> { submission_id, l1_text, age_tier, rubric_descriptors }
 *   POST /submit -> { scores{dim:1-4}, overall_band, diff[{op,correct,user}],
 *                     errors[{category,subtype,source,severity,learner_form,
 *                             corrected_form,explanation,confidence,is_mistake,
 *                             explanation_parts{rule,application|null}}],
 *                     highlights[{span_reproduction:[a,b],reason}],
 *                     provisional, grader_trace }
 *
 * TASK-631 (Result UI v2) surfaces the v2 signal the contract now carries:
 * positive-evidence highlights on the diff, client-derived per-dimension "because"
 * lines, three-level severity chips, the provisional banner, a feed-forward "next
 * focus" line, and Rule/Application as distinct explanation layers. `highlights`
 * and `explanation_parts` are absent on v1/cached grades and degrade gracefully.
 */
(function () {
  'use strict';

  // Dimension order for the score panel. Naturalness is deliberately last —
  // it is low-stakes (ADR-018) and hidden outright at age tiers 1-2, matching
  // routes/dual_translation.py::_rubric_descriptors_for.
  const DIMENSIONS = ['accuracy', 'understandability', 'fidelity', 'range', 'naturalness'];
  const NATURALNESS_HIDDEN_TIERS = [1, 2];

  // TASK-639/TASK-631: single source of truth for how a severity presents. The MQM
  // triad (TASK-625) now styles all three levels distinctly — `chipClass` on the
  // severity chip, `cardClass` on the error card's left border (minor was previously
  // unstyled; the three-level chips are a TASK-631 acceptance criterion).
  const SEVERITY_META = {
    minor: {
      chipClass: 'sev-minor',
      cardClass: 'sev-card-minor',
      i18nKey: 'dual_translation.severity.minor',
    },
    major: {
      chipClass: 'sev-major',
      cardClass: 'sev-card-major',
      i18nKey: 'dual_translation.severity.major',
    },
    critical: {
      chipClass: 'sev-critical',
      cardClass: 'sev-card-critical',
      i18nKey: 'dual_translation.severity.critical',
    },
  };

  // Ascending impact — used to pick the "worst" severity that drives a because-line.
  const SEVERITY_ORDER = ['minor', 'major', 'critical'];

  // Pre-triad vocabulary. dt_severity_triad.sql backfilled the live rows, but an
  // un-migrated environment (or a _cached_grade row served verbatim) can still
  // carry these, and their i18n keys are gone from the locale files.
  const LEGACY_SEVERITY = { global: 'major', local: 'minor' };

  function canonicalSeverity(severity) {
    return LEGACY_SEVERITY[severity] || severity;
  }

  function severityMeta(severity) {
    const canonical = canonicalSeverity(severity);
    return (
      SEVERITY_META[canonical] || {
        chipClass: '',
        cardClass: '',
        i18nKey: 'dual_translation.severity.' + canonical,
      }
    );
  }

  // TASK-631: client-side proxy mapping the model's per-error `category` axis
  // (grammatical/lexical/pragmatic_expressional) onto the scored *dimension* a
  // because-line describes. The authoritative subtype->dimension map lives in the
  // taxonomy `subtype_meta`, which is NOT in the /submit contract (the AC forbids
  // new API surface), so a because-line attributes errors by this correlation —
  // approximate, but the error-profile trend stays the headline (anti-gamification).
  // accuracy <- grammatical; fidelity <- lexical. understandability draws on ALL
  // errors (severity axis); range/naturalness are model-judged, not error-derived.
  const CATEGORY_DIMENSION = {
    grammatical: 'accuracy',
    lexical: 'fidelity',
    pragmatic_expressional: 'naturalness',
  };

  // Dims scored by a judgment of the whole reproduction rather than by discrete
  // error instances (mirrors scoring.JUDGE_DIMENSIONS) — their because-line is the
  // "judged from your whole translation" phrase, not an error tally.
  const JUDGED_DIMS = ['range', 'naturalness'];

  const BECAUSE_KEY = {
    minor: 'dual_translation.because_minor',
    major: 'dual_translation.because_major',
    critical: 'dual_translation.because_critical',
  };

  // TASK-617 seam. Default keeps the eager, direct+metalinguistic feedback the
  // rest of the feature was designed around; 'flag_only' hides the correction
  // behind a reveal. The A/B assignment/logging is TASK-617, not built here.
  let CORRECTION_STYLE = 'direct_metalinguistic';

  const state = {
    // TASK-989: true after "Translate an earlier passage again" (GET /next?reserve=1).
    reserve: false,
    // 2026-12-01: whether the entry choice's review button pulls queued items
    // forward (nothing is due, or a batch was just finished).
    reviewAhead: false,
    submissionId: null,
    ageTier: null,
    selfRating: null,
    submitting: false,
    naturalnessShown: false,
    lastContract: null,
    // TASK-631: the reproduction the learner just submitted, kept so highlight
    // spans (char offsets into this string) can slice out their evidence text.
    reproduction: '',
    // TASK-731: handle to a mounted DT error card, torn down before the next
    // one mounts so a stale card's callbacks can't fire into a new item.
    errorCard: null,
    // Weekly-minutes: active time for this passage. The measurement and event
    // id are fixed on the first submit attempt and reused on retry.
    timer: null,
    activeMs: null,
    eventId: null,
    // TASK-909/910: the prestudy Produce stage opens this page with a session
    // stashed under PRODUCE_STORAGE_KEY by the runner (the passage-from-sentences
    // API route that once produced it was removed in TASK-1221).
    // The signed primed-sense token is echoed on submit so the grader
    // reports one row per primed word.
    primedToken: null,
  };

  // sessionStorage key the prestudy runner writes the produce session to:
  // {submission_id, l1_text, age_tier, rubric_descriptors,
  // correction_style, primed_token}. Consumed (removed) on first read.
  const PRODUCE_STORAGE_KEY = 'dt_produce_session';

  // localStorage key the daily-session player writes when the learner taps
  // "See full feedback": {at, submission_id, l1_text, reproduction, contract}.
  // Rendered once (removed on read) instead of pulling a new passage.
  const FEEDBACK_STORAGE_KEY = 'dt_feedback_view';
  const FEEDBACK_MAX_AGE_MS = 30 * 60 * 1000;

  const el = {};

  function tr(key, params) {
    return window.LinguaI18n && window.LinguaI18n.t ? window.LinguaI18n.t(key, params) : key;
  }

  // Like tr(), but returns `fallback` when the key is missing (LinguaI18n.t
  // echoes the key back on a miss). Used for the enum-derived labels so a
  // not-yet-translated key never renders as a raw "dual_translation.x" string.
  function label(key, fallback) {
    const v = tr(key);
    return v == null || v === key ? fallback : v;
  }

  function escapeHtml(s) {
    if (window.LinguaUtils && window.LinguaUtils.escapeHtml) {
      return window.LinguaUtils.escapeHtml(String(s == null ? '' : s));
    }
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // Subtypes are an open-ended per-pair taxonomy axis (18+ values); rather than
  // ship 18×4 i18n rows we humanize the canonical slug ("subject_verb_agreement"
  // -> "Subject verb agreement"). Full localisation rides with TASK-616.
  function humanize(slug) {
    if (!slug) return '';
    return String(slug)
      .replace(/_/g, ' ')
      .replace(/^\w/, (c) => c.toUpperCase());
  }

  // ------------------------------------------------------------------ init
  async function init() {
    cacheEls();
    try {
      if (window.LinguaI18n && window.LinguaI18n.init) {
        await window.LinguaI18n.init();
      }
    } catch (e) {
      /* i18n is best-effort; fall back to embedded defaults */
    }

    const wrap = document.querySelector('.dt-wrap');
    if (wrap && wrap.dataset.correctionStyle) {
      CORRECTION_STYLE = wrap.dataset.correctionStyle;
    }

    translateRedesignLabels();
    applyStudyLanguage();
    bindSelfRate();
    bindTabs();
    el.submit.addEventListener('click', onSubmit);
    el.tryAnother.addEventListener('click', loadNext);
    if (el.skip) el.skip.addEventListener('click', onSkip);
    // TASK-989: on the all-done screen the learner may translate an earlier
    // passage again (least recently graded first); "Try another" then stays
    // in that mode.
    if (el.reserve) {
      el.reserve.addEventListener('click', function () {
        state.reserve = true;
        loadNext();
      });
    }
    el.naturalnessToggle.addEventListener('click', function () {
      state.naturalnessShown = true;
      renderDims(state.lastContract.scores || {});
      el.naturalnessToggleWrap.style.display = 'none';
    });
    if (el.hubTranslate) el.hubTranslate.addEventListener('click', loadNext);
    if (el.hubReview) {
      el.hubReview.addEventListener('click', function () {
        startReview(state.reviewAhead);
      });
    }

    await showEntry();
  }

  // ------------------------------------------------------- entry choice (2026-12-01)
  // A plain visit opens on two choices: go to translation, or review the
  // sentences queued from earlier mistakes (the daily-practice items, in the
  // same sheet the daily session uses). After a batch the learner can keep
  // reviewing past mistakes or move on to new translations. A visit for one
  // test, or one that carries a handoff (prestudy Produce, "See full feedback",
  // an open repair pass), goes straight to the passage as before.
  async function showEntry() {
    if (pageTestId() || hasPendingHandoff()) return loadNext();
    showPhase('loading');
    const counts = await fetchPracticeSummary();
    // Guided repair off, no study language yet, or the call failed: no choice to offer.
    if (!counts) return loadNext();
    renderHub(counts, false, false);
  }

  function selectedLanguageId() {
    try {
      const id = parseInt(window.localStorage.getItem('selectedLanguageId'), 10);
      return id > 0 ? id : 0;
    } catch {
      return 0;
    }
  }

  // True when another page left something for this one to show: consuming it is
  // loadNext's job, so only look.
  function hasPendingHandoff() {
    try {
      if (window.sessionStorage && window.sessionStorage.getItem(PRODUCE_STORAGE_KEY)) return true;
      if (window.localStorage && window.localStorage.getItem(FEEDBACK_STORAGE_KEY)) return true;
      const raw = window.localStorage && window.localStorage.getItem(OPEN_REPAIR_KEY);
      if (raw) {
        const open = JSON.parse(raw);
        if (open && open.submission_id != null && Date.now() - open.at < OPEN_REPAIR_MAX_AGE_MS) {
          return true;
        }
      }
    } catch {
      /* storage blocked or unreadable: no handoff */
    }
    return false;
  }

  // {due, more} or null. `due`: queued sentences due now; `more`: queued ones
  // that could be reviewed early.
  async function fetchPracticeSummary() {
    const id = selectedLanguageId();
    if (!id) return null;
    try {
      const res = await window.authFetch(
        '/api/dual-translation/repair/practice/summary?language_id=' + encodeURIComponent(id)
      );
      if (!res.ok) return null;
      const body = await res.json();
      const d = (body && body.data) || body || {};
      return { due: Math.max(0, d.due | 0), more: Math.max(0, d.more | 0) };
    } catch {
      return null;
    }
  }

  function labelN(key, n, fallback) {
    const v = window.LinguaI18n && window.LinguaI18n.t ? window.LinguaI18n.t(key, { n: n }) : key;
    return v == null || v === key ? fallback.replace('{n}', String(n)) : v;
  }

  // afterReview: a batch was just finished (the choice is "keep reviewing" or
  // "new translations"); failed: the review items could not be loaded.
  function renderHub(counts, afterReview, failed) {
    const queued = counts.due + counts.more;
    el.hubTitle.textContent = afterReview
      ? label('dual_translation.hub_done_title', 'Practice done')
      : label('dual_translation.hub_title', 'What would you like to do?');
    let text;
    if (failed) {
      text = label(
        'dual_translation.hub_error',
        "Couldn't load your review items. You can still translate."
      );
    } else if (afterReview) {
      text =
        queued > 0
          ? label(
              'dual_translation.hub_done_text',
              'Keep going with more of your past mistakes, or move on to new translations.'
            )
          : label(
              'dual_translation.hub_done_text_none',
              'Nothing else is waiting. Move on to new translations.'
            );
    } else {
      text =
        queued > 0
          ? label(
              'dual_translation.hub_text',
              'Translate a new passage, or practise the sentences you got wrong before.'
            )
          : label(
              'dual_translation.hub_none_queued',
              'No mistakes are queued for review yet. Sentences you get wrong will appear here.'
            );
    }
    el.hubText.textContent = text;

    el.hubTranslateTitle.textContent = label(
      'dual_translation.hub_translate',
      'Translate something new'
    );
    el.hubTranslateSub.textContent = afterReview
      ? label('dual_translation.hub_translate_sub_after', 'Move on to a fresh passage')
      : label('dual_translation.hub_translate_sub', 'A fresh passage, graded with feedback');

    el.hubReviewTitle.textContent = afterReview
      ? label('dual_translation.hub_keep_reviewing', 'Keep reviewing past mistakes')
      : label('dual_translation.hub_review', 'Review past mistakes');
    let sub;
    if (afterReview) {
      sub = label('dual_translation.hub_keep_sub', 'More of your past mistakes are waiting');
    } else if (counts.due > 0) {
      sub = label(
        'dual_translation.hub_review_sub',
        'The sentences you got wrong, ready to practise'
      );
    } else if (counts.more > 0) {
      sub = label(
        'dual_translation.hub_review_sub_early',
        'Nothing due yet. You can review ahead.'
      );
    } else {
      sub = label('dual_translation.hub_review_sub_none', 'Nothing queued yet');
    }
    el.hubReviewSub.textContent = sub;
    // The count pill: what is due, what is left after a batch, or what is queued.
    let badge = '';
    let quiet = false;
    if (afterReview) {
      if (queued > 0) badge = labelN('dual_translation.hub_badge_left', queued, '{n} left');
    } else if (counts.due > 0) {
      badge = labelN('dual_translation.hub_badge_due', counts.due, '{n} due');
    } else if (counts.more > 0) {
      badge = labelN('dual_translation.hub_badge_queued', counts.more, '{n} queued');
      quiet = true;
    }
    el.hubReviewBadge.textContent = badge;
    el.hubReviewBadge.hidden = !badge;
    el.hubReviewBadge.classList.toggle('dt-choice__badge--quiet', quiet);
    el.hubReview.hidden = !!failed || (afterReview && queued === 0);
    el.hubReview.disabled = queued === 0;
    state.reviewAhead = afterReview || counts.due === 0;
    showPhase('hub');
  }

  // One batch of review items in the same sheet the daily session uses. `ahead`
  // continues past what is due (queued items not due yet are pulled forward).
  async function startReview(ahead) {
    showPhase('loading');
    const id = selectedLanguageId();
    let items = [];
    try {
      const res = await window.authFetch(
        '/api/dual-translation/repair/practice/due?language_id=' +
          encodeURIComponent(id) +
          (ahead ? '&ahead=1' : '')
      );
      if (!res.ok) throw new Error('practice/due ' + res.status);
      const body = await res.json();
      items = ((body && body.data) || body || {}).items || [];
    } catch (e) {
      return renderHub({ due: 0, more: 0 }, false, true);
    }
    if (!items.length) {
      return renderHub((await fetchPracticeSummary()) || { due: 0, more: 0 }, true, false);
    }
    if (!window.DTRepairSheet) return renderHub({ due: 0, more: 0 }, false, true);
    window.DTRepairSheet.open({
      mode: 'daily',
      items: items,
      l1: items[0].l1 || '',
      l2: items[0].l2 || '',
      fetch: window.authFetch,
      returnFocus: el.hub,
      onDone: async function (r) {
        const counts = (await fetchPracticeSummary()) || { due: 0, more: 0 };
        // Closed part-way (or the sheet failed): back to the choice as it was.
        const early = !!(r && (r.closedEarly || r.error));
        renderHub(counts, !early, false);
      },
    });
  }

  function cacheEls() {
    [
      'dtLoading',
      'dtHub',
      'dtHubTitle',
      'dtHubText',
      'dtHubTranslate',
      'dtHubTranslateTitle',
      'dtHubTranslateSub',
      'dtHubReview',
      'dtHubReviewTitle',
      'dtHubReviewSub',
      'dtHubReviewBadge',
      'dtError',
      'dtErrorCard',
      'dtReproduce',
      'dtReference',
      'dtRubricList',
      'dtSelfRateCard',
      'dtSelfRate',
      'dtReproduction',
      'dtUnavailableNotice',
      'dtSubmit',
      'dtResult',
      'dtProvisionalNotice',
      'dtOverallBand',
      'dtSelfRateRecall',
      'dtDiff',
      'dtHighlights',
      'dtTargetWords',
      'dtDims',
      'dtNaturalnessToggleWrap',
      'dtNaturalnessToggle',
      'dtNextFocus',
      'dtErrors',
      'dtTryAnother',
      'dtScreen',
      'dtStage',
      'dtDock',
      'dtErrorCardDock',
      'dtTabs',
      'dtEmpty',
      'dtEmptyMsg',
      'dtPassageNote',
      'dtReserve',
      'dtBrowseTests',
      'dtSkip',
    ].forEach(function (id) {
      // strip the 'dt' prefix + lowercase first char for a tidy key
      const key = id.charAt(2).toLowerCase() + id.slice(3);
      el[key] = document.getElementById(id);
    });
  }

  function showPhase(phase) {
    el.loading.style.display = phase === 'loading' ? 'block' : 'none';
    if (el.hub) el.hub.style.display = phase === 'hub' ? 'flex' : 'none';
    el.error.style.display = phase === 'error' ? 'block' : 'none';
    el.errorCard.style.display = phase === 'errorCard' ? 'block' : 'none';
    el.reproduce.style.display = phase === 'reproduce' ? 'flex' : 'none';
    el.result.style.display = phase === 'result' ? 'flex' : 'none';
    if (el.empty) el.empty.style.display = phase === 'empty' ? 'block' : 'none';
    syncFrame(phase);
  }

  // ------------------------------------------------- redesign frame (2026-11)
  // The page is one task screen: the shell's header (Back pill, title), a
  // scrolling stage and a pinned dock. The dock shows only the action of the
  // current phase (Submit / the error card's buttons / Try another).
  function syncFrame(phase) {
    if (el.screen) el.screen.dataset.dtPhase = phase;
    if (el.dock) {
      let any = false;
      el.dock.querySelectorAll('[data-dt-dock]').forEach(function (node) {
        const on = node.dataset.dtDock === phase && (phase !== 'errorCard' || !!node.firstChild);
        node.hidden = !on;
        if (on) any = true;
      });
      el.dock.hidden = !any;
    }
    if (el.stage) el.stage.scrollTop = 0;
    setSubtitle(phase === 'result' ? label('dual_translation.your_feedback', 'Your feedback') : '');
  }

  function shell() {
    return window.LinguaShell && typeof window.LinguaShell.setTaskHeader === 'function'
      ? window.LinguaShell
      : null;
  }

  function setSubtitle(text) {
    const sh = shell();
    if (sh) sh.setTaskHeader({ subtitle: text });
  }

  // Labels whose keys are not in the locale files yet (static/i18n/_redesign/
  // translation.json): English fallback until they are merged.
  function translateRedesignLabels() {
    document.querySelectorAll('[data-dt-t]').forEach(function (node) {
      node.textContent = label(node.dataset.dtT, node.textContent);
    });
  }

  // Seal glyph (the mockup's 译 / 訳) and the textarea's lang, from the study
  // language. Best effort: without metadata the header just has no seal.
  const SEALS = { zh: '译', ja: '訳' };
  function applyStudyLanguage() {
    const id = parseInt(localStorage.getItem('selectedLanguageId'), 10);
    if (!id || !window.LinguaMetadata || typeof window.LinguaMetadata.load !== 'function') return;
    Promise.resolve(window.LinguaMetadata.load())
      .then(function (meta) {
        const row = ((meta && meta.languages) || []).find(function (l) {
          return l.id === id;
        });
        const code = row && row.language_code;
        if (!code) return;
        if (el.reproduction) el.reproduction.lang = code;
        if (el.diff) el.diff.lang = code;
        if (el.errors) el.errors.dataset.l2 = code;
        const sh = shell();
        if (sh && SEALS[code]) sh.setTaskHeader({ glyph: SEALS[code] });
      })
      .catch(function () {
        /* decorative only */
      });
  }

  // Result tabs (Scores / Compare / Points to notice): a WAI-ARIA tablist.
  function bindTabs() {
    if (!el.tabs) return;
    el.tabs.addEventListener('click', function (e) {
      const btn = e.target.closest('[data-dt-tab]');
      if (btn) selectTab(btn.dataset.dtTab, true);
    });
    el.tabs.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft' && e.key !== 'Home' && e.key !== 'End')
        return;
      const tabs = Array.from(el.tabs.querySelectorAll('[data-dt-tab]'));
      const i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      e.preventDefault();
      const n = tabs.length;
      const k =
        e.key === 'Home'
          ? 0
          : e.key === 'End'
            ? n - 1
            : (i + (e.key === 'ArrowRight' ? 1 : n - 1)) % n;
      selectTab(tabs[k].dataset.dtTab, true);
    });
  }

  function selectTab(name, focus) {
    if (!el.tabs) return;
    el.tabs.querySelectorAll('[data-dt-tab]').forEach(function (btn) {
      const on = btn.dataset.dtTab === name;
      btn.setAttribute('aria-selected', on ? 'true' : 'false');
      btn.tabIndex = on ? 0 : -1;
      const panel = document.getElementById(btn.getAttribute('aria-controls'));
      if (panel) panel.hidden = !on;
      if (on && focus) btn.focus();
    });
    if (el.stage) el.stage.scrollTop = 0;
  }

  // -------------------------------------------------------------- GET /next
  // TASK-909: a Produce session handed over by the prestudy runner replaces the
  // GET /next pull for one passage. Returns null when there is none.
  function takeProduceSession() {
    try {
      const raw = window.sessionStorage && window.sessionStorage.getItem(PRODUCE_STORAGE_KEY);
      if (!raw) return null;
      window.sessionStorage.removeItem(PRODUCE_STORAGE_KEY);
      const data = JSON.parse(raw);
      return data && data.submission_id ? data : null;
    } catch {
      return null;
    }
  }

  // The grade handed over by the daily-session player, or null.
  function takeFeedbackView() {
    try {
      const raw = window.localStorage && window.localStorage.getItem(FEEDBACK_STORAGE_KEY);
      if (!raw) return null;
      window.localStorage.removeItem(FEEDBACK_STORAGE_KEY);
      const data = JSON.parse(raw);
      if (!data || !data.contract || !data.at || Date.now() - data.at > FEEDBACK_MAX_AGE_MS) {
        return null;
      }
      return data;
    } catch {
      return null;
    }
  }

  async function loadNext() {
    showPhase('loading');
    resetReproduceUI();
    const feedback = takeFeedbackView();
    if (feedback) {
      state.submissionId = feedback.submission_id;
      state.ageTier = feedback.age_tier;
      state.selfRating = null;
      state.naturalnessShown = false;
      state.lastContract = feedback.contract;
      state.reproduction = feedback.reproduction || '';
      el.reference.textContent = feedback.l1_text || '';
      return renderResult(feedback.contract);
    }
    const produce = takeProduceSession();
    if (produce) {
      state.primedToken = produce.primed_token || null;
      return startPassage(produce);
    }
    state.primedToken = null;
    let resp;
    try {
      resp = await window.authFetch(nextUrl());
    } catch (e) {
      return showError(tr('dual_translation.error_load'));
    }
    if (resp.status === 404) {
      // ALL_DONE: every passage with a reviewed reference in this language is
      // graded -> offer to translate an earlier one again (unless that is what
      // was just asked for and nothing could be re-served).
      // NO_PASSAGES (or an older backend): nothing with a reference yet.
      const body = await resp.json().catch(() => ({}));
      if (body && body.error_code === 'ALL_DONE') {
        const scoped = !!pageTestId();
        return showEmpty(
          scoped
            ? label(
                'dual_translation.test_all_done',
                "You've translated every passage from this test."
              )
            : label(
                'dual_translation.all_done_any',
                "You've translated every passage that has a reviewed translation in this language. You can translate an earlier one again, or come back when new passages are added."
              ),
          !state.reserve
        );
      }
      return showEmpty(
        label(
          'dual_translation.none_available',
          'No passage in this language has a reviewed translation into your language yet. Take a test in the meantime, and check back later.'
        ),
        false
      );
    }
    if (!resp.ok) {
      return showError(tr('dual_translation.error_load') + ' (' + resp.status + ')');
    }
    const data = await resp.json();

    // TASK-731: GET /next interleaves due error-remediation cards into the
    // passage stream (~1 call in DT_ERROR_CARD_INTERLEAVE_EVERY). Render it with
    // the shared window.DTErrorCard; it grades itself to
    // POST /cards/<id>/review, then we pull the next item.
    if (data.type === 'error_card') {
      return showErrorCard(data);
    }
    startPassage(data);
    if (!state.resumeTried) {
      state.resumeTried = true;
      // /next always creates a NEW submission, so the open session (if any) is found by the id
      // remembered when its sheet opened, not by data.submission_id.
      const open = takeOpenRepair();
      if (open) resumeRepair(open);
    }
  }

  // GET /next for the selected study language (localStorage selectedLanguageId,
  // the same value the rest of the app reads). Without one the server falls back
  // to the language of the learner's most recent test.
  function nextUrl() {
    let id = NaN;
    try {
      id = parseInt(window.localStorage.getItem('selectedLanguageId'), 10);
    } catch {
      /* storage blocked: let the server choose */
    }
    const params = [];
    if (id > 0) params.push('language_id=' + encodeURIComponent(id));
    if (state.reserve) params.push('reserve=1');
    const testId = pageTestId();
    if (testId) params.push('test_id=' + encodeURIComponent(testId));
    return '/api/dual-translation/next' + (params.length ? '?' + params.join('&') : '');
  }

  // /dual-translation?test_id=<uuid>: the test preview page's "Translate a
  // passage from this test" - every passage then comes from that test.
  function pageTestId() {
    try {
      const v = new URLSearchParams(window.location.search).get('test_id') || '';
      return /^[0-9a-fA-F-]{36}$/.test(v) ? v : '';
    } catch {
      return '';
    }
  }

  function showEmpty(message, offerReserve) {
    if (!el.empty) return showError(message);
    el.emptyMsg.textContent = message;
    showPhase('empty');
    if (el.reserve) el.reserve.hidden = !offerReserve;
    if (el.dock) el.dock.hidden = false;
  }

  // From a test not taken yet (it shows part of that test) / a passage
  // translated before (re-served on request; not counted in the error profile).
  function passageNote(data) {
    const r = data && data.repeat_of;
    if (r) {
      const when = r.graded_at ? new Date(r.graded_at) : null;
      if (when && !isNaN(when.getTime()) && r.band != null) {
        const date = when.toLocaleDateString();
        const fallback =
          'You translated this passage on ' +
          date +
          ' (band ' +
          r.band +
          "). This try doesn't count towards your error profile.";
        const v = tr('dual_translation.repeat_note', { date: date, band: r.band });
        return v && v !== 'dual_translation.repeat_note' ? v : fallback;
      }
      return label(
        'dual_translation.repeat_note_nodate',
        "You've translated this passage before. This try doesn't count towards your error profile."
      );
    }
    if (data && data.from_untaken_test) {
      return label(
        'dual_translation.untaken_note',
        "This passage is from a test you haven't taken yet, so you'll see part of that test's text."
      );
    }
    return '';
  }

  function startPassage(data) {
    // TASK-617: the server assigns the correction-style A/B arm per user and
    // returns it here; it overrides the static `.dt-wrap` dataset default (which
    // stays as a safe fallback when the field is absent, e.g. an older backend).
    if (data.correction_style) {
      CORRECTION_STYLE = data.correction_style;
    }

    state.submissionId = data.submission_id;
    state.ageTier = data.age_tier;
    state.selfRating = null;
    state.naturalnessShown = false;
    state.activeMs = null;
    state.eventId = null;
    if (window.ActiveTimer) {
      if (!state.timer) state.timer = window.ActiveTimer.create();
      state.timer.start();
    }

    el.reference.textContent = data.l1_text || '';
    if (el.passageNote) {
      const note = passageNote(data);
      el.passageNote.textContent = note;
      el.passageNote.hidden = !note;
    }
    renderRubric(data.rubric_descriptors || {});
    showPhase('reproduce');
    el.reproduction.focus();
  }

  // Mount one due error card into the dedicated phase container. If the shared
  // renderer global is missing (script tag dropped), fall back to the generic
  // load error rather than a blank page.
  function showErrorCard(card) {
    if (!window.DTErrorCard) {
      console.error('dual_translation: DTErrorCard global not loaded');
      return showError(tr('dual_translation.error_load'));
    }
    if (state.errorCard) state.errorCard.destroy();
    showPhase('errorCard');
    state.errorCard = window.DTErrorCard.mount(el.errorCard, card, {
      dock: el.errorCardDock || undefined,
      onDone: function () {
        loadNext();
      },
    });
    syncFrame('errorCard');
  }

  function resetReproduceUI() {
    showUnavailable(false);
    if (el.reproduction) el.reproduction.value = '';
    if (el.submit) {
      el.submit.disabled = false;
      el.submit.textContent = tr('dual_translation.submit');
    }
    if (el.selfRate) {
      el.selfRate.querySelectorAll('button').forEach((b) => {
        b.classList.remove('selected');
        b.setAttribute('aria-pressed', 'false');
      });
    }
  }

  // rubric_descriptors: { dim: { "1": "...", ..., "4": "..." } } — server has
  // already stripped naturalness at tiers 1-2. Show each dim with its top-band
  // ("4") descriptor as the thing to aim for; degrade quietly if absent.
  function renderRubric(descriptors) {
    const dims = DIMENSIONS.filter((d) => descriptors[d]);
    if (!dims.length) {
      el.rubricList.innerHTML =
        '<div class="dt-rubric-row">' +
        escapeHtml(tr('dual_translation.rubric_generic')) +
        '</div>';
      return;
    }
    el.rubricList.innerHTML = dims
      .map(function (dim) {
        const bands = descriptors[dim] || {};
        const target = bands['4'] || bands['3'] || Object.values(bands)[0] || '';
        return (
          '<div class="dt-rubric-row"><strong>' +
          escapeHtml(tr('dual_translation.dim.' + dim)) +
          '</strong>: ' +
          escapeHtml(target) +
          '</div>'
        );
      })
      .join('');
  }

  function bindSelfRate() {
    el.selfRate.addEventListener('click', function (e) {
      const btn = e.target.closest('button[data-rating]');
      if (!btn) return;
      state.selfRating = parseInt(btn.dataset.rating, 10);
      el.selfRate.querySelectorAll('button').forEach((b) => {
        b.classList.remove('selected');
        b.setAttribute('aria-pressed', 'false');
      });
      btn.classList.add('selected');
      btn.setAttribute('aria-pressed', 'true');
      // Client-only this pass (no schema change); keyed by submission so a
      // reload before submit keeps the prediction.
      try {
        if (state.submissionId != null) {
          localStorage.setItem('dt_selfrating_' + state.submissionId, String(state.selfRating));
        }
      } catch (_) {
        /* private mode / quota — non-fatal */
      }
    });
  }

  // ------------------------------------------------------------ POST /submit
  // "Skip this passage": GET /next resumes the passage the learner was last
  // shown until it is translated or skipped, so moving on is an explicit act.
  // The skipped passage comes back after everything not seen yet.
  async function onSkip() {
    if (!state.submissionId || state.skipping) return;
    state.skipping = true;
    el.skip.disabled = true;
    try {
      const resp = await window.authFetch(
        '/api/dual-translation/' + encodeURIComponent(state.submissionId) + '/skip',
        { method: 'POST' }
      );
      // 409: already translated elsewhere - moving on is still right.
      if (!resp.ok && resp.status !== 409) throw new Error('skip ' + resp.status);
    } catch {
      state.skipping = false;
      el.skip.disabled = false;
      if (typeof window.showToast === 'function') {
        window.showToast(
          label('dual_translation.skip_failed', "Couldn't skip this passage. Try again."),
          'error'
        );
      }
      return;
    }
    state.skipping = false;
    el.skip.disabled = false;
    if (state.timer && state.timer.stop) state.timer.stop();
    loadNext();
  }

  async function onSubmit() {
    if (state.submitting) return; // double-submit latch
    const reproduction = (el.reproduction.value || '').trim();
    if (!reproduction) {
      window.showToast(tr('dual_translation.empty_reproduction'), 'info');
      el.reproduction.focus();
      return;
    }

    state.submitting = true;
    el.submit.disabled = true;
    el.submit.textContent = tr('dual_translation.submitting');

    if (state.timer && state.activeMs === null) {
      state.activeMs = state.timer.stop();
      state.eventId = window.ActiveTimer.newEventId();
    }

    let resp;
    try {
      resp = await window.authFetch('/api/dual-translation/' + state.submissionId + '/submit', {
        method: 'POST',
        body: JSON.stringify({
          reproduction: reproduction,
          primed_token: state.primedToken || undefined,
          active_ms: state.activeMs === null ? undefined : state.activeMs,
          client_event_id: state.eventId || undefined,
          idempotency_key:
            window.crypto && crypto.randomUUID ? crypto.randomUUID() : String(Date.now()),
        }),
      });
    } catch (e) {
      return failSubmit();
    }
    if (!resp || !resp.ok) {
      const body = resp ? await resp.json().catch(() => ({})) : {};
      if (body && body.error_code === 'GRADING_UNAVAILABLE') return gradingUnavailable();
      return failSubmit(resp && resp.status);
    }
    showUnavailable(false);
    const contract = await resp.json();
    state.reproduction = reproduction;
    state.submitting = false;
    handleGrade(contract);
  }

  // ---------------------------------------------------- guided self-repair
  // wiki/features/dt-guided-self-repair.tech.md §8.7. The page reacts to the response, not to a
  // flag: no `repair` key (flag off, ineligible grade, hook error) or a bypassed pass renders
  // today's result view; a clean or open session opens the pop-up first. A redacted contract
  // (an open session) is never rendered or kept.
  function handleGrade(contract) {
    const repair = contract && contract.repair;
    if (!repair || repair.status === 'bypassed') return showFull(contract);
    if (repair.clean) {
      return openRepair(repair, function () {
        showFull(contract);
      });
    }
    if (repair.status === 'open' || contract.redacted) {
      rememberOpenRepair(repair);
      return openRepair(repair, function () {
        showServerResult(repair);
      });
    }
    return showFull(contract);
  }

  // An open repair pass survives a reload: only the ids and the learner's own text are kept
  // (never anything from the grade), and only until the pass is finished or 24 h old.
  const OPEN_REPAIR_KEY = 'dt_repair_open';
  const OPEN_REPAIR_MAX_AGE_MS = 24 * 60 * 60 * 1000;

  function rememberOpenRepair(repair) {
    try {
      window.localStorage.setItem(
        OPEN_REPAIR_KEY,
        JSON.stringify({
          submission_id: repair.submission_id,
          reproduction: state.reproduction || '',
          age_tier: state.ageTier,
          at: Date.now(),
        })
      );
    } catch {
      /* storage blocked: no resume after a reload */
    }
  }

  function forgetOpenRepair() {
    try {
      window.localStorage.removeItem(OPEN_REPAIR_KEY);
    } catch {
      /* ignore */
    }
  }

  function takeOpenRepair() {
    try {
      const raw = window.localStorage && window.localStorage.getItem(OPEN_REPAIR_KEY);
      if (!raw) return null;
      const data = JSON.parse(raw);
      if (!data || data.submission_id == null || !(Date.now() - data.at < OPEN_REPAIR_MAX_AGE_MS)) {
        forgetOpenRepair();
        return null;
      }
      return data;
    } catch {
      forgetOpenRepair();
      return null;
    }
  }

  function showFull(contract) {
    state.lastContract = contract;
    renderResult(contract);
  }

  function openRepair(repair, after, resume) {
    if (!window.DTRepairSheet) {
      console.error('dual_translation: DTRepairSheet global not loaded');
      return after();
    }
    state.sheet = window.DTRepairSheet.open({
      mode: 'pass',
      session: repair,
      resume: !!resume,
      fetch: window.authFetch,
      returnFocus: el.submit,
      onDone: function () {
        state.sheet = null;
        forgetOpenRepair();
        after();
      },
    });
    return undefined;
  }

  function sleep(ms) {
    return new Promise(function (resolve) {
      setTimeout(resolve, ms);
    });
  }

  // The full contract is only served once the session is finished: one retry after 1 s, and a 409
  // (the finish call did not land) triggers one more finish.
  async function fetchFullResult(repair) {
    const base = '/api/dual-translation/repair/';
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const res = await window.authFetch(
          base + 'submissions/' + encodeURIComponent(repair.submission_id) + '/result'
        );
        const data = await res.json().catch(function () {
          return {};
        });
        const contract = data.data && !('status' in data) ? data.data : data;
        if (res.ok && contract && !contract.redacted) return contract;
        if (res.status === 409 && repair.session_id != null) {
          await window
            .authFetch(base + 'sessions/' + encodeURIComponent(repair.session_id) + '/finish', {
              method: 'POST',
              body: JSON.stringify({ closed_early: true }),
            })
            .catch(function () {
              return null;
            });
        }
      } catch (e) {
        console.warn('dual_translation: result fetch failed', e);
      }
      if (attempt === 0) await sleep(1000);
    }
    return null;
  }

  async function showServerResult(repair) {
    showPhase('loading');
    const full = await fetchFullResult(repair);
    if (full) return showFull(full);
    el.error.innerHTML =
      '<p>' +
      escapeHtml(label('dt_repair.result_load_failed', 'Couldn’t load your full feedback.')) +
      '</p><div class="dt-error-actions"><button class="ld-btn dt-secondary" type="button" data-dt-result-retry>' +
      escapeHtml(label('dt_repair.retry', 'Try again')) +
      '</button> <button class="ld-btn ld-btn--ghost dt-secondary" type="button" data-dt-result-other>' +
      escapeHtml(label('dual_translation.try_another', 'Try another')) +
      '</button></div>';
    el.error.querySelector('[data-dt-result-retry]').onclick = function () {
      showServerResult(repair);
    };
    el.error.querySelector('[data-dt-result-other]').onclick = loadNext;
    showPhase('error');
    return undefined;
  }

  // After a reload with an open session the pop-up reopens at the first open step. Best effort:
  // no session (404) or any failure leaves the fresh passage as it is.
  async function resumeRepair(open) {
    try {
      const res = await window.authFetch(
        '/api/dual-translation/repair/submissions/' +
          encodeURIComponent(open.submission_id) +
          '/session'
      );
      if (!res.ok) {
        if (res.status === 404 || res.status === 403) forgetOpenRepair();
        return;
      }
      const data = await res.json();
      const session = (data.data && !('status' in data) ? data.data : data).session;
      if (!session || session.status !== 'open') {
        forgetOpenRepair();
        return;
      }
      if (!window.DTRepairSheet || state.sheet || state.submitting) return;
      // The result view that follows the sheet belongs to that submission, not to the fresh one.
      state.submissionId = session.submission_id;
      state.reproduction = open.reproduction || '';
      if (open.age_tier != null) state.ageTier = open.age_tier;
      if (session.prompt_l1_passage) el.reference.textContent = session.prompt_l1_passage;
      openRepair(
        session,
        function () {
          showServerResult(session);
        },
        true
      );
    } catch {
      /* resume is optional */
    }
  }

  // The grading provider refused the call (quota / key limit): nothing was graded
  // or saved and an immediate retry would fail the same way. Say so plainly and
  // keep the learner's text; the submit button stays usable for later.
  function gradingUnavailable() {
    state.submitting = false;
    el.submit.disabled = false;
    el.submit.textContent = tr('dual_translation.submit');
    showUnavailable(true);
  }

  function showUnavailable(on) {
    if (!el.unavailableNotice) return;
    if (on) {
      el.unavailableNotice.textContent = label(
        'dual_translation.grading_unavailable',
        'Grading is temporarily unavailable. Your translation was not graded — please try again later.'
      );
    }
    el.unavailableNotice.hidden = !on;
    // On a phone the notice sits below the textarea, out of view: bring it in.
    if (on && typeof el.unavailableNotice.scrollIntoView === 'function') {
      el.unavailableNotice.scrollIntoView({ block: 'nearest' });
    }
  }

  function failSubmit(status) {
    state.submitting = false;
    el.submit.disabled = false;
    el.submit.textContent = tr('dual_translation.submit');
    window.showToast(
      tr('dual_translation.error_submit') + (status ? ' (' + status + ')' : ''),
      'error'
    );
  }

  // ----------------------------------------------------------- render result
  function renderResult(contract) {
    // TASK-628: a provisional grade means a grading pass failed (v2). Show the
    // "grading incomplete — retry" notice; when both passes failed the contract
    // also has no scores/overall_band, so the '–' fallback below still holds.
    if (el.provisionalNotice) {
      el.provisionalNotice.style.display = contract.provisional ? 'block' : 'none';
    }

    el.overallBand.textContent = contract.overall_band != null ? contract.overall_band : '–';

    if (state.selfRating != null) {
      el.selfRateRecall.textContent = tr('dual_translation.self_rating_recall', {
        rating: state.selfRating,
      });
      el.selfRateRecall.style.display = 'block';
    } else {
      el.selfRateRecall.style.display = 'none';
    }

    renderDiff(contract.diff || []);
    renderHighlights(contract.highlights || [], state.reproduction || '');
    renderTargetWords(contract.target_words || []);
    renderDims(contract.scores || {});
    renderNextFocus(contract.errors || []);
    renderErrors(contract.errors || []);

    selectTab('scores', false);
    showPhase('result');
  }

  // The diff is the visual focus: one flex "cell" per opcode, reference (gold
  // L2) on top and the learner's deviation below so the tracks stay aligned
  // token-for-token even in CJK where there are no word spaces.
  function renderDiff(diff) {
    const html = diff
      .map(function (d) {
        const op = d.op;
        const ref = escapeHtml(d.correct);
        const usr = escapeHtml(d.user);
        if (op === 'equal') {
          return '<span class="dt-cell eq"><span class="dt-top">' + ref + '</span></span>';
        }
        if (op === 'replace') {
          return (
            '<span class="dt-cell rep"><span class="dt-top">' +
            ref +
            '</span><span class="dt-bot">' +
            usr +
            '</span></span>'
          );
        }
        if (op === 'delete') {
          // gold token the learner omitted
          return (
            '<span class="dt-cell del"><span class="dt-top">' +
            ref +
            '</span><span class="dt-bot">&#8709;</span></span>'
          );
        }
        if (op === 'insert') {
          // extra token the learner added
          return (
            '<span class="dt-cell ins"><span class="dt-top">&middot;</span>' +
            '<span class="dt-bot">' +
            usr +
            '</span></span>'
          );
        }
        return '';
      })
      .join('');
    el.diff.innerHTML =
      html ||
      '<span class="text-slate-500">' + escapeHtml(tr('dual_translation.diff_empty')) + '</span>';
  }

  // TASK-631: positive-evidence highlights from the v2 detector, shown under the
  // diff. Each is {span_reproduction:[a,b], reason} where the span indexes the
  // learner's reproduction (the same string submitted, kept in state.reproduction).
  // Absent/empty -> hide the strip entirely (graceful on v1/cached grades).
  function renderHighlights(highlights, reproduction) {
    if (!el.highlights) return;
    const cards = (highlights || [])
      .map(function (h) {
        if (!h || !Array.isArray(h.span_reproduction)) return '';
        const text = String(reproduction).slice(h.span_reproduction[0], h.span_reproduction[1]);
        if (!text) return '';
        const reasonLabel = label(
          'dual_translation.highlight_reason.' + h.reason,
          humanize(h.reason)
        );
        return (
          '<div class="dt-highlight">' +
          '<span class="dt-hl-text">' +
          escapeHtml(text) +
          '</span>' +
          '<span class="dt-hl-reason">' +
          escapeHtml(reasonLabel) +
          '</span>' +
          '</div>'
        );
      })
      .filter(Boolean)
      .join('');
    if (!cards) {
      el.highlights.innerHTML = '';
      el.highlights.style.display = 'none';
      return;
    }
    el.highlights.innerHTML =
      '<div class="dt-highlights-label">' +
      escapeHtml(tr('dual_translation.highlights_heading')) +
      '</div>' +
      cards;
    el.highlights.style.display = 'flex';
  }

  // TASK-910: per primed word — the surface in the gold, what the learner
  // wrote (surface / lemma / the typed learner form), and produced / variant /
  // omitted. Hidden when the contract has no target words (ordinary DT).
  function renderTargetWords(rows) {
    if (!el.targetWords) return;
    if (!rows || !rows.length) {
      el.targetWords.style.display = 'none';
      el.targetWords.innerHTML = '';
      return;
    }
    const head =
      '<tr><th>' +
      escapeHtml(label('dual_translation.target_word', 'Word')) +
      '</th><th>' +
      escapeHtml(label('dual_translation.target_in_gold', 'In the passage')) +
      '</th><th>' +
      escapeHtml(label('dual_translation.target_in_yours', 'In yours')) +
      '</th><th>' +
      escapeHtml(label('dual_translation.target_status', 'Status')) +
      '</th></tr>';
    const body = rows
      .map(function (r) {
        const status = r.status === 'produced' || r.status === 'variant' ? r.status : 'omitted';
        const sub = r.error_subtype
          ? '<span class="dt-target-sub">' + escapeHtml(humanize(r.error_subtype)) + '</span>'
          : '';
        return (
          '<tr><td>' +
          escapeHtml(r.lemma || r.in_gold || '') +
          '</td><td>' +
          escapeHtml(r.in_gold || '—') +
          '</td><td>' +
          escapeHtml(r.in_yours || '—') +
          '</td><td><span class="dt-target-status ' +
          status +
          '">' +
          escapeHtml(label('dual_translation.target_' + status, humanize(status))) +
          '</span>' +
          sub +
          '</td></tr>'
        );
      })
      .join('');
    el.targetWords.innerHTML =
      '<div class="dt-target-words-label">' +
      escapeHtml(label('dual_translation.target_words_heading', 'Your primed words')) +
      '</div><table class="dt-target-table"><thead>' +
      head +
      '</thead><tbody>' +
      body +
      '</tbody></table>';
    el.targetWords.style.display = 'block';
  }

  // TASK-631: feed-forward "next focus" — the most frequent subtype among this
  // submission's real (non-is_mistake) errors. It will link into remediation once
  // Feature 2 (drill cards) is user-facing; for now it names the focus and notes
  // that targeted practice is coming. Hidden when there are no errors to focus on.
  function renderNextFocus(errors) {
    if (!el.nextFocus) return;
    const counts = {};
    (errors || []).forEach(function (e) {
      if (!e || e.is_mistake || !e.subtype) return;
      counts[e.subtype] = (counts[e.subtype] || 0) + 1;
    });
    let top = null;
    let topN = 0;
    Object.keys(counts).forEach(function (s) {
      if (counts[s] > topN) {
        topN = counts[s];
        top = s;
      }
    });
    if (!top) {
      el.nextFocus.innerHTML = '';
      el.nextFocus.style.display = 'none';
      return;
    }
    el.nextFocus.innerHTML =
      '<div class="dt-nf-title">' +
      escapeHtml(tr('dual_translation.next_focus', { subtype: humanize(top) })) +
      '</div>' +
      '<div class="dt-nf-hint">' +
      escapeHtml(tr('dual_translation.next_focus_hint')) +
      '</div>';
    el.nextFocus.style.display = 'block';
  }

  // TASK-631: a per-dimension "because" line derived entirely client-side from the
  // errors + bands already in the contract (no new API surface). Judged dims get a
  // fixed "judged from your whole translation" phrase; error-driven dims get a terse
  // tally of the worst-severity errors attributed to them, or a clean phrase when none.
  function becauseLineFor(dim, errors) {
    if (JUDGED_DIMS.indexOf(dim) !== -1) {
      return tr('dual_translation.because_judged');
    }
    const relevant = errorsForDimension(dim, errors);
    if (!relevant.length) {
      return tr('dual_translation.because_clean');
    }
    let worstRank = 0;
    relevant.forEach(function (e) {
      const r = SEVERITY_ORDER.indexOf(canonicalSeverity(e.severity));
      if (r > worstRank) worstRank = r;
    });
    const worst = SEVERITY_ORDER[worstRank];
    const count = relevant.filter(function (e) {
      return canonicalSeverity(e.severity) === worst;
    }).length;
    return tr(BECAUSE_KEY[worst], { count: count });
  }

  // Errors a dimension's because-line should tally. is_mistake errors are acceptable
  // variations that never drove a band down, so they're excluded. understandability
  // draws on every real error (severity axis); accuracy/fidelity on the
  // CATEGORY_DIMENSION-attributed subset.
  function errorsForDimension(dim, errors) {
    return (errors || []).filter(function (e) {
      if (!e || e.is_mistake) return false;
      if (dim === 'understandability') return true;
      return CATEGORY_DIMENSION[e.category] === dim;
    });
  }

  function renderDims(scores) {
    const hideNaturalness = NATURALNESS_HIDDEN_TIERS.indexOf(state.ageTier) !== -1;
    const errors = (state.lastContract && state.lastContract.errors) || [];
    el.dims.innerHTML = '';

    DIMENSIONS.forEach(function (dim) {
      if (dim === 'naturalness') {
        // Tiers 1-2: hidden outright. Tiers 3+: low-stakes/optional,
        // revealed only on the learner-override toggle.
        if (hideNaturalness) return;
        if (!state.naturalnessShown) return;
      }
      if (!(dim in scores)) return;
      const band = scores[dim];
      const card = document.createElement('div');
      card.className = 'dt-dim ld-trow b' + band + (dim === 'naturalness' ? ' optional' : '');
      // Band square first, then name + reason (the mockup's score rows).
      let html =
        '<span class="dt-dim-band">' +
        escapeHtml(band) +
        '</span><span class="ld-trow__mid"><b class="dt-dim-name">' +
        escapeHtml(tr('dual_translation.dim.' + dim)) +
        '</b>';
      if (dim === 'naturalness') {
        html +=
          '<small class="dt-dim-tag">' +
          escapeHtml(tr('dual_translation.naturalness_optional')) +
          '</small>';
      }
      // TASK-631: computed "because" line — why this dim landed on this band.
      const because = becauseLineFor(dim, errors);
      if (because) {
        html += '<small class="dt-dim-because">' + escapeHtml(because) + '</small>';
      }
      html += '</span>';
      card.innerHTML = html;
      el.dims.appendChild(card);
    });

    // Toggle affordance only for tiers 3+ that haven't revealed it yet.
    const showToggle = !hideNaturalness && !state.naturalnessShown && 'naturalness' in scores;
    el.naturalnessToggleWrap.style.display = showToggle ? 'block' : 'none';
  }

  function renderErrors(errors) {
    if (!errors.length) {
      el.errors.innerHTML =
        '<p class="ld-note ld-note--ok dt-no-errors">' +
        escapeHtml(tr('dual_translation.no_errors')) +
        '</p>';
      return;
    }
    el.errors.innerHTML = '';
    errors.forEach(function (err, idx) {
      el.errors.appendChild(buildErrorCard(err, idx));
    });
  }

  function buildErrorCard(err, idx) {
    const card = document.createElement('div');
    const sev = severityMeta(err.severity);
    card.className = 'dt-error' + (sev.cardClass ? ' ' + sev.cardClass : '');

    const chips =
      '<div class="dt-chips">' +
      chip(label('dual_translation.category.' + err.category, humanize(err.category))) +
      chip(humanize(err.subtype)) +
      chip(label(sev.i18nKey, humanize(err.severity)), sev.chipClass) +
      (err.source
        ? chip(label('dual_translation.source.' + err.source, humanize(err.source)))
        : '') +
      '</div>';

    const forms =
      '<div class="dt-error-forms"' +
      (el.errors && el.errors.dataset.l2
        ? ' lang="' + escapeHtml(el.errors.dataset.l2) + '"'
        : '') +
      '>' +
      '<span class="dt-learner">' +
      escapeHtml(err.learner_form) +
      '</span>' +
      '<span class="dt-arrow">' +
      escapeHtml(tr('dual_translation.corrected_to')) +
      '</span>' +
      '<span class="dt-corrected">' +
      escapeHtml(err.corrected_form) +
      '</span>' +
      '</div>';
    const expl = buildExplanation(err);

    const drill =
      '<button type="button" class="dt-drill-btn ld-btn ld-btn--sm ld-btn--ghost" disabled title="' +
      escapeHtml(tr('dual_translation.drill_soon')) +
      '" ' +
      'data-subtype="' +
      escapeHtml(err.subtype) +
      '">' +
      escapeHtml(tr('dual_translation.drill_this')) +
      '</button>';

    if (CORRECTION_STYLE === 'flag_only') {
      // Flag-only: name the slip + location, reveal the correction on demand.
      card.innerHTML =
        chips +
        '<button type="button" class="dt-reveal-btn ld-link" data-reveal="' +
        idx +
        '">' +
        escapeHtml(tr('dual_translation.reveal_correction')) +
        '</button>' +
        '<div data-revealable="' +
        idx +
        '" style="display:none; margin-top:10px;">' +
        forms +
        expl +
        drill +
        '</div>';
      const btn = card.querySelector('[data-reveal]');
      btn.addEventListener('click', function () {
        card.querySelector('[data-revealable]').style.display = 'block';
        btn.style.display = 'none';
      });
    } else {
      // Direct + metalinguistic (default): everything eager.
      card.innerHTML = chips + forms + expl + drill;
    }
    return card;
  }

  function chip(text, extraClass) {
    return (
      '<span class="dt-chip' +
      (extraClass ? ' ' + extraClass : '') +
      '">' +
      escapeHtml(text) +
      '</span>'
    );
  }

  // TASK-631: render the explanation as distinct Rule (general) and Application
  // (this-sentence) layers when the v2 contract carries explanation_parts (TASK-630),
  // falling back to the flat explanation string for v1/cached grades that lack the
  // breakdown. All model-derived text is HTML-escaped (AC).
  function buildExplanation(err) {
    const parts = err.explanation_parts;
    if (parts && typeof parts === 'object') {
      let inner = '';
      if (parts.rule) {
        inner += '<div class="dt-expl-rule">' + escapeHtml(parts.rule) + '</div>';
      }
      if (parts.application) {
        inner += '<div class="dt-expl-application">' + escapeHtml(parts.application) + '</div>';
      }
      if (inner) return '<div class="dt-error-expl">' + inner + '</div>';
    }
    return '<div class="dt-error-expl">' + escapeHtml(err.explanation || '') + '</div>';
  }

  function showError(message) {
    el.error.textContent = message;
    showPhase('error');
  }

  document.addEventListener('DOMContentLoaded', init);
})();
