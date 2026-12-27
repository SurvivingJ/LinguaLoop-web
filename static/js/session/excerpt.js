// static/js/session/excerpt.js
// The part of a passage one tone / pitch-accent attempt covers, and where the
// learner is in it (kept in this browser, so leaving and returning resumes).

// The minutes the plan gives these tests (Config.TEST_TYPE_MINUTES; pinned by
// tests/test_syllable_excerpt.py). An excerpt is sized to fit them for a
// learner who has to think: about 2 seconds a character, 5 a word. The longest
// excerpt is a quarter more, unless one sentence alone is longer than that.
export const EXCERPT_MINUTES = 4;
const OVERRUN = 1.25;

const SENTENCE_END = /[。！？!?\n]/;
const CLOSERS = /^[”’」』）》】)\]"'\s]+$/;

/** The passage's sentences as token ranges [{from, to, n}]; closing quotes stay with them. */
function sentences(tokens, textOf, isPlayable) {
  const spans = [];
  let start = 0;
  let n = 0;
  let ended = false;
  for (let i = 0; i < tokens.length; i++) {
    const text = textOf(tokens[i]);
    if (isPlayable(tokens[i])) n++;
    ended = SENTENCE_END.test(text) || (ended && CLOSERS.test(text));
    const more = i + 1 < tokens.length && CLOSERS.test(textOf(tokens[i + 1]));
    if ((ended && !more) || i === tokens.length - 1) {
      ended = false;
      if (n > 0 || !spans.length) spans.push({ from: start, to: i + 1, n });
      else spans[spans.length - 1].to = i + 1;
      start = i + 1;
      n = 0;
    }
  }
  return spans;
}

/**
 * Whole sentences from token `start` on, never part of one: { from, to, next },
 * `next` being where the following attempt starts (0 once the end is reached).
 * A passage that fits is taken whole.
 */
export function pickExcerpt(tokens, { textOf, isPlayable, perMinute, start = 0 }) {
  const target = EXCERPT_MINUTES * perMinute;
  const max = Math.round(target * OVERRUN);
  const spans = sentences(tokens, textOf, isPlayable);
  const total = spans.reduce((sum, s) => sum + s.n, 0);
  if (total <= max) return { from: 0, to: tokens.length, next: 0 };
  let first = Math.max(
    0,
    spans.findIndex((s) => s.from >= start)
  );
  let last = first;
  let n = spans[first].n;
  // A long next sentence is taken too when the excerpt would otherwise be very short.
  const fits = (s) => n + s.n <= max || n < target / 2;
  while (n < target && last + 1 < spans.length && fits(spans[last + 1])) {
    n += spans[++last].n;
  }
  // At the end of the passage, take in the sentences before instead of a short rest.
  while (last === spans.length - 1 && n < target && first > 0 && fits(spans[first - 1])) {
    n += spans[--first].n;
  }
  return {
    from: spans[first].from,
    to: spans[last].to,
    next: last + 1 < spans.length ? spans[last + 1].from : 0,
  };
}

// ---- the learner's place -----------------------------------------------------
// One entry per learner, test type and test: { start, run }. `start` is where the
// next attempt begins; `run` is an unfinished attempt.

export function placeKey(kind, slug) {
  let user = '';
  try {
    user = JSON.parse(localStorage.getItem('user_data') || '{}').id || '';
  } catch {
    /* no stored user */
  }
  return `trainerPlace:${user}:${kind}:${slug}`;
}

export function readPlace(key) {
  try {
    return JSON.parse(localStorage.getItem(key) || '{}') || {};
  } catch {
    return {};
  }
}

export function writePlace(key, place) {
  try {
    localStorage.setItem(key, JSON.stringify(place));
  } catch {
    /* storage blocked: the attempt still works, it just cannot be resumed */
  }
}
