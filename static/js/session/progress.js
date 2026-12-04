// static/js/session/progress.js
// "How much is left" for the exercise players and the session strip.
//
// The unit is EXERCISES LEFT: what the learner still has to answer in the
// round on screen, with queued retries counted (a miss keeps the number where
// it is instead of letting it creep up). Words left is the distinct words
// among those. Pure helpers plus the wording; the players compute a snapshot
// and hand it to the controller through `frame.setProgress`.
//
// Snapshot: { left, words, total, atLeast }
//   left    exercises still to answer
//   words   distinct words among them (0 = do not show)
//   total   `left` when the round started, for the strip's bar
//   atLeast `left` is a lower bound (the new-word drill: a word needs N right
//           answers, a miss only adds more)

import { T } from './dom.js';

// A ladder checkpoint / final-test marker stands for a battery whose size is
// unknown until it loads; it is not counted (the battery has its own badge).
const isMarker = (ex) => !!(ex && (ex.is_gate_marker || ex.is_stress_test_marker));

/**
 * Snapshot of the exercises still to answer. `extra` adds work held outside
 * the list (the new-word drill): { exercises, senseIds }.
 */
export function pendingProgress(pending, { atLeast = false, extra = null } = {}) {
  const real = (pending || []).filter((ex) => !isMarker(ex));
  const ids = new Set(extra ? extra.senseIds : []);
  for (const ex of real) if (Number.isInteger(ex.sense_id)) ids.add(ex.sense_id);
  return {
    left: real.length + (extra ? extra.exercises : 0),
    words: ids.size,
    total: 0,
    atLeast,
  };
}

/** Strip text: "7 exercises left" ("At least …" for a lower bound), "All done" at 0. */
export function leftText(p) {
  const n = p.left;
  if (n <= 0) return T('session.progress_done', null, 'All done');
  if (p.atLeast) {
    return n === 1
      ? T('session.progress_left_min_one', null, 'At least 1 exercise left')
      : T('session.progress_left_min', { n }, `At least ${n} exercises left`);
  }
  return n === 1
    ? T('session.progress_left_one', null, '1 exercise left')
    : T('session.progress_left', { n }, `${n} exercises left`);
}

/** "4 words left". */
export function wordsLeftText(n) {
  return n === 1
    ? T('session.words_left_one', null, '1 word left')
    : T('session.words_left', { n }, `${n} words left`);
}

/** "Round 1 of 3". */
export function roundText(i, n) {
  return T('session.round_of', { i, n }, `Round ${i} of ${n}`);
}

/** "7 left", the short form for the header. */
export function shortLeftText(n) {
  return T('session.progress_short', { n }, `${n} left`);
}

/** Fraction of the round done, for the strip's bar (never goes backwards past 0..1). */
export function doneFraction(p) {
  const total = Math.max(p.total || 0, p.left, 1);
  return Math.min(1, Math.max(0, 1 - p.left / total));
}
