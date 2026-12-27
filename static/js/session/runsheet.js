// static/js/session/runsheet.js
// The "run-sheet" on the Today card: one row per kind of work in today's
// session, each with how much is left, the time it should take and a progress
// bar. DOM-free apart from `renderRunSheet`, which only returns an HTML string,
// so it can be unit-tested.
//
// Inputs come from GET /api/study-session:
//   queue        the required, ordered items (is_completed and minutes_est on each)
//   word_stats   { reviews_due, review_minutes, new_words_target,
//                  new_words_started, new_words_left, new_words_minutes } | null
//   governor     { level, overdue_items, new_words_quota, new_words_effective } | null

const SECTION_ORDER = ['words', 'tests', 'writing'];

// One row definition per kind of work: which section it sits in, the icon, a
// tone (maps to a --*-wash token in session.css) and the i18n keys.
export const ROW_META = {
  review: { section: 'words', icon: 'fa-arrows-rotate', tone: 'info', unit: 'words' },
  learn: { section: 'words', icon: 'fa-seedling', tone: 'glow', unit: 'words' },
  flashcards: { section: 'words', icon: 'fa-layer-group', tone: 'good', unit: 'cards' },
  prestudy: { section: 'tests', icon: 'fa-book-open', tone: 'brand', unit: 'blocks' },
  tests: { section: 'tests', icon: 'fa-clipboard-check', tone: 'brand', unit: 'tests' },
  dt: { section: 'writing', icon: 'fa-right-left', tone: 'info', unit: 'passages' },
  dt_repair: { section: 'writing', icon: 'fa-pen-to-square', tone: 'bad', unit: 'items' },
};

const num = (v) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
};

const pct = (done, total) => (total > 0 ? Math.round((100 * done) / total) : null);

const isRequired = (q) => q && !q.is_tail && !q.is_extra;
const isPlannedPractice = (q, mode) =>
  isRequired(q) && q.kind === 'practice' && q.mode === mode && !q.is_bonus;

function sumMinutes(items) {
  return items.reduce((s, q) => s + num(q.minutes), 0);
}

// The server's estimate for the unfinished items; null when one has none, so a
// total never leaves work out.
function estMinutes(left) {
  if (left.some((q) => q.minutes_est == null)) return null;
  return left.reduce((s, q) => s + num(q.minutes_est), 0);
}

/**
 * Build the run-sheet model.
 *   opts.queue          the session queue the runner is walking
 *   opts.newWordItems   practice mode only: today's new-word chunks, which the
 *                       runner holds out of `queue`
 *   opts.wordStats      `word_stats` from the API (null without a study plan)
 *   opts.governor       `governor` from the API: why today has fewer new words
 *   opts.practiceOnly   Practice tab: only the word rows are shown
 *
 * Returns { sections: [{ id, rows: [row] }], done, total, minutesLeft }.
 * `minutesLeft` is null unless every unfinished row has a time estimate, so the
 * header never claims a total that leaves out some of the work.
 */
export function buildRunSheet({
  queue = [],
  newWordItems = [],
  wordStats = null,
  governor = null,
  practiceOnly = false,
} = {}) {
  const rows = [];

  // ---- Review: due words + the planned maintenance chunks ------------------
  const maint = queue.filter((q) => isPlannedPractice(q, 'maintenance'));
  const maintLeft = maint.filter((q) => !q.is_completed);
  if (wordStats ? wordStats.reviews_due > 0 || maint.length : maint.length) {
    // The planned blocks can finish with words still due. The row then keeps
    // its count as optional work instead of claiming the reviews are done.
    const finished = maint.length > 0 && maintLeft.length === 0;
    const stillDue = wordStats ? num(wordStats.reviews_due) > 0 : false;
    rows.push({
      id: 'review',
      count: wordStats ? num(wordStats.reviews_due) : null,
      minutes: maint.length ? sumMinutes(maintLeft) : null,
      progress: pct(maint.length - maintLeft.length, maint.length),
      done: finished && !stillDue,
      // Words are due but today's plan has no review block (left): they are only
      // offered after the session ("Keep going"), so they must not count toward it.
      optional: maint.length === 0 || (finished && stillDue),
    });
  }

  // ---- Learn new: today's quota of first-time words -------------------------
  const acq = practiceOnly
    ? newWordItems
    : queue.filter((q) => isPlannedPractice(q, 'acquisition'));
  const acqLeft = acq.filter((q) => !q.is_completed);
  const target = wordStats ? num(wordStats.new_words_target) : 0;
  // Fewer new words than the learner asked for, because reviews piled up. A paused
  // day still shows its row: without it the new words would just be missing.
  const quota = governor ? num(governor.new_words_quota) : 0;
  const held =
    wordStats && quota > target ? { quota, target, reviews: num(governor.overdue_items) } : null;
  if (wordStats ? target > 0 || held || wordStats.new_words_left > 0 || acq.length : acq.length) {
    const started = wordStats ? num(wordStats.new_words_started) : 0;
    const left = wordStats ? num(wordStats.new_words_left) : null;
    rows.push({
      id: 'learn',
      count: left,
      started,
      target,
      minutes: acq.length ? sumMinutes(acqLeft) : null,
      progress:
        target > 0
          ? Math.min(100, pct(started, target))
          : pct(acq.length - acqLeft.length, acq.length),
      done:
        !(held && target === 0) &&
        (acq.length ? acqLeft.length === 0 && (left == null || left === 0) : left === 0),
      optional: acq.length === 0,
      held,
    });
  }

  if (!practiceOnly) {
    // ---- Flashcards ---------------------------------------------------------
    const cards = queue.filter((q) => isRequired(q) && q.kind === 'flashcards');
    if (cards.length) {
      const left = cards.filter((q) => !q.is_completed);
      rows.push({
        id: 'flashcards',
        count: left.reduce((s, q) => s + num(q.cards), 0),
        minutes: estMinutes(left),
        progress: pct(cards.length - left.length, cards.length),
        done: left.length === 0,
      });
    }

    // ---- Pre-study blocks (before the tests that need them) -----------------
    const pre = queue.filter((q) => isRequired(q) && q.kind === 'prestudy');
    if (pre.length) {
      const left = pre.filter((q) => !q.is_completed);
      rows.push({
        id: 'prestudy',
        count: left.length,
        minutes: estMinutes(left),
        progress: pct(pre.length - left.length, pre.length),
        done: left.length === 0,
      });
    }

    // ---- Comprehension tests (optional/deferred ones are not "required") ----
    const allTests = queue.filter((q) => isRequired(q) && q.kind === 'test');
    const tests = allTests.filter((q) => !q.is_bonus);
    if (tests.length) {
      const left = tests.filter((q) => !q.is_completed);
      const byType = {};
      left.forEach((q) => {
        const t = q.test_type || 'listening';
        byType[t] = (byType[t] || 0) + 1;
      });
      rows.push({
        id: 'tests',
        count: left.length,
        byType: Object.keys(byType).map((type) => ({ type, n: byType[type] })),
        // Tests the server deferred because the day was full: still on offer
        // after the session, so say they exist rather than hide them.
        optionalTests: allTests.filter((q) => q.is_bonus && !q.is_completed).length,
        minutes: estMinutes(left),
        progress: pct(tests.length - left.length, tests.length),
        done: left.length === 0,
      });
    }

    // ---- Dual translation passages + guided repair --------------------------
    const dt = queue.filter((q) => isRequired(q) && q.kind === 'dual_translation');
    if (dt.length) {
      const left = dt.filter((q) => !q.is_completed);
      rows.push({
        id: 'dt',
        count: left.length,
        minutes: estMinutes(left),
        progress: pct(dt.length - left.length, dt.length),
        done: left.length === 0,
      });
    }
    const repair = queue.filter((q) => isRequired(q) && q.kind === 'dt_repair');
    if (repair.length) {
      const left = repair.filter((q) => !q.is_completed);
      rows.push({
        id: 'dt_repair',
        count: left.reduce((s, q) => s + num(q.items), 0),
        minutes: estMinutes(left),
        progress: pct(repair.length - left.length, repair.length),
        done: left.length === 0,
      });
    }
  }

  const sections = SECTION_ORDER.map((id) => ({
    id,
    rows: rows.filter((r) => ROW_META[r.id].section === id),
  })).filter((s) => s.rows.length);

  const planned = rows.filter((r) => !r.optional);
  const pending = planned.filter((r) => !r.done);
  // The header counts session items (what the in-run progress strip counts), not
  // rows: a row with three tests is not "done" until the third.
  const items = queue
    .concat(practiceOnly ? newWordItems : [])
    .filter((q) => isRequired(q) && !q.is_bonus);
  const known = pending.length > 0 && pending.every((r) => r.minutes != null);
  return {
    sections,
    rows,
    done: items.filter((q) => q.is_completed).length,
    total: items.length,
    minutesLeft: known ? Math.round(pending.reduce((s, r) => s + r.minutes, 0)) : null,
  };
}

const unitKey = (unit, n) => `session.sheet.unit_${unit}${n === 1 ? '_one' : ''}`;
const UNIT_FALLBACK = {
  words: ['words', 'word'],
  cards: ['cards', 'card'],
  blocks: ['blocks', 'block'],
  tests: ['tests', 'test'],
  passages: ['passages', 'passage'],
  items: ['items', 'item'],
};

/**
 * HTML for the run-sheet. `t(key, params, fallback)` is the runner's translator
 * and `esc` its HTML escaper; both are passed in so this file stays DOM-free.
 */
export function renderRunSheet(sheet, { t, esc }) {
  if (!sheet || !sheet.rows.length) return '';

  const label = (id) => t(`session.sheet.${id}`, null, LABEL_FALLBACK[id]);
  const heldText = ({ quota, target, reviews }) =>
    target > 0
      ? t(
          'session.sheet.learn_reduced',
          { target, quota, reviews },
          `${target} new words today instead of ${quota}: you have ${reviews} overdue reviews to catch up on first.`
        )
      : t(
          'session.sheet.learn_paused',
          { quota, reviews },
          `No new words today: you have ${reviews} overdue reviews to catch up on first.`
        );
  const sub = (row) => {
    if (row.held && !row.done) return heldText(row.held);
    if (row.done) return t('session.sheet.row_done', null, 'Done');
    if (row.optional) return t('session.sheet.optional_sub', null, 'Optional · after your session');
    switch (row.id) {
      case 'review':
        return row.minutes
          ? t(
              'session.sheet.review_sub_min',
              { minutes: row.minutes },
              `Due now · ${row.minutes} min planned`
            )
          : t('session.sheet.review_sub', null, 'Due now');
      case 'learn':
        return row.target > 0
          ? t(
              'session.sheet.learn_sub',
              { started: row.started, target: row.target },
              `${row.started} of ${row.target} started today`
            )
          : t('session.sheet.learn_sub_plain', null, "Today's new words");
      case 'tests':
        return row.byType
          .map((b) => `${t('test_list.' + b.type, null, b.type)} ${b.n}`)
          .concat(
            row.optionalTests
              ? [
                  t(
                    'session.sheet.tests_optional',
                    { n: row.optionalTests },
                    `+${row.optionalTests} optional`
                  ),
                ]
              : []
          )
          .join(' · ');
      default:
        return t(`session.sheet.${row.id}_sub`, null, SUB_FALLBACK[row.id] || '');
    }
  };

  const valueHtml = (row) => {
    if (row.done) return '<span aria-hidden="true">✓</span>';
    if (row.count == null) {
      // No word count (no study plan): the planned minutes stand in for it.
      return row.minutes && !row.optional
        ? `<span>${esc(String(row.minutes))}</span><small>${esc(t('session.sheet.min', null, 'min'))}</small>`
        : '';
    }
    const meta = ROW_META[row.id];
    const [many, one] = UNIT_FALLBACK[meta.unit];
    const unit = t(unitKey(meta.unit, row.count), null, row.count === 1 ? one : many);
    const mins =
      row.minutes != null &&
      row.minutes > 0 &&
      !row.optional &&
      row.id !== 'review' &&
      row.id !== 'learn'
        ? ` · ${t(
            'session.sheet.minutes',
            { minutes: Math.max(1, Math.round(row.minutes)) },
            `~${Math.max(1, Math.round(row.minutes))} min`
          )}`
        : '';
    return `<span>${esc(String(row.count))}</span><small>${esc(unit + mins)}</small>`;
  };

  const rowHtml = (row) => {
    const meta = ROW_META[row.id];
    const bar =
      row.progress == null
        ? ''
        : `<div class="session-sheet__bar" aria-hidden="true"><i style="width:${row.progress}%"></i></div>`;
    return (
      `<li class="session-sheet__row${row.done ? ' is-done' : ''}" data-row="${row.id}">` +
      `<span class="session-sheet__ic session-sheet__ic--${meta.tone}" aria-hidden="true"><i class="fas ${meta.icon}"></i></span>` +
      `<span class="session-sheet__mid"><b>${esc(label(row.id))}</b><small>${esc(sub(row))}</small>${bar}</span>` +
      `<span class="session-sheet__val ld-num">${valueHtml(row)}</span>` +
      `</li>`
    );
  };

  const head = `<div class="session-sheet__head"><span>${esc(
    sheet.minutesLeft != null
      ? t(
          'session.sheet.minutes_left',
          { minutes: sheet.minutesLeft },
          `~${sheet.minutesLeft} min left`
        )
      : t('session.sheet.heading', null, "Today's plan")
  )}</span><span class="ld-num">${esc(
    t(
      'session.sheet.progress',
      { done: sheet.done, total: sheet.total },
      `${sheet.done} / ${sheet.total} done`
    )
  )}</span></div>`;

  const sections = sheet.sections
    .map(
      (s) =>
        `<section class="session-sheet__sec" aria-label="${esc(t(`session.sheet.sec_${s.id}`, null, SECTION_FALLBACK[s.id]))}">` +
        `<h3 class="session-sheet__label">${esc(t(`session.sheet.sec_${s.id}`, null, SECTION_FALLBACK[s.id]))}</h3>` +
        `<ul class="session-sheet__list">${s.rows.map(rowHtml).join('')}</ul></section>`
    )
    .join('');

  return head + sections;
}

const LABEL_FALLBACK = {
  review: 'Review',
  learn: 'Learn new',
  flashcards: 'Flashcards',
  prestudy: 'Pre-study',
  tests: 'Comprehension tests',
  dt: 'Dual Translation',
  dt_repair: 'Translation repair',
};

const SUB_FALLBACK = {
  flashcards: 'Cards due today',
  prestudy: 'Before your tests',
  dt: 'Passages to translate',
  dt_repair: 'From your past mistakes',
};

const SECTION_FALLBACK = { words: 'Words', tests: 'Tests', writing: 'Writing' };
