// static/js/session/shadow-endpointer.js
// Shadowing (ADR-080): decides, from microphone loudness alone, when the
// learner has started and finished saying a line back. Pure logic: the caller
// feeds one loudness reading (dBFS) per frame; nothing here touches the mic.
//
// Rules (wiki/features/shadowing.tech.md, "End of turn"):
//   - Speech starts once the level has stayed above the onset threshold
//     (noise floor + onsetDb) for minSpeechMs. Short bumps (a cough, a click)
//     leak away.
//   - The learner is done when they have spoken for at least minSpokenMs
//     (about 40% of the line's length) and then stayed quiet for silenceMs.
//     A pause before that is a breath in the middle of the line: keep waiting.
//   - maxMs caps the turn (line length x 3 + 2 s): done, or no speech.
//   - Nothing heard for noSpeechMs: no speech.
// The noise floor follows the room while the learner is quiet, so a fan or a
// café does not count as speech.

export const DEFAULTS = Object.freeze({
  frameMs: 20,
  floorDb: -60, // starting noise floor (the mic check measures the real one)
  minFloorDb: -80,
  absMinDb: -52, // never treat anything quieter than this as speech
  onsetDb: 12, // speech must rise this far above the floor ...
  holdDb: 7, // ... and counts as still speaking while above floor + holdDb
  minSpeechMs: 250,
  silenceMs: 700,
  minSpokenMs: 400,
  maxMs: 15000,
  noSpeechMs: 8000,
});

/** dBFS of a block of samples (Float32 in -1..1). Silence gives -100. */
export function rmsDb(samples) {
  if (!samples || !samples.length) return -100;
  let sum = 0;
  for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
  const rms = Math.sqrt(sum / samples.length);
  return rms > 1e-5 ? 20 * Math.log10(rms) : -100;
}

/** Median of a list of numbers (the mic check's noise floor). */
export function median(values) {
  const v = (values || []).filter((x) => Number.isFinite(x)).sort((a, b) => a - b);
  if (!v.length) return NaN;
  const mid = v.length >> 1;
  return v.length % 2 ? v[mid] : (v[mid - 1] + v[mid]) / 2;
}

/**
 * Rough spoken length of a line when no clip gives it (device voice, text
 * only): characters x a per-language rate. Chinese ~4 syllables/s, Japanese
 * ~7 morae/s, Latin scripts ~14 characters/s.
 */
export function estimateDurationMs(text, lang) {
  const n = Array.from(String(text || '').replace(/\s+/g, '')).length;
  const perChar = lang === 'zh' ? 250 : lang === 'ja' ? 150 : 70;
  return Math.max(800, n * perChar);
}

/**
 * Turn limits for one line from its spoken length (ms) and the silence
 * setting: minSpokenMs = 40% of the line, maxMs = line x 3 + 2 s.
 */
export function turnLimits(durationMs, silenceMs) {
  const d = Math.max(500, Number(durationMs) || 0);
  return {
    minSpokenMs: Math.round(Math.min(Math.max(d * 0.4, 300), 8000)),
    maxMs: Math.round(d * 3 + 2000),
    silenceMs: silenceMs || DEFAULTS.silenceMs,
  };
}

/**
 * One listening turn. push(db) once per frame; it returns null or an event:
 *   { type: 'start' }                         speech began
 *   { type: 'done', reason, spokenMs }        reason 'silence' | 'cap'
 *   { type: 'no-speech' }                     nothing heard in time
 * After 'done' or 'no-speech' the turn is over and push() returns null.
 * `floor` is the current noise-floor estimate (carry it to the next turn).
 */
export function createEndpointer(options) {
  const o = Object.assign({}, DEFAULTS, options || {});
  let floor = Math.max(o.minFloorDb, Number.isFinite(o.floorDb) ? o.floorDb : DEFAULTS.floorDb);
  let state = 'waiting'; // waiting | speaking | over
  let elapsed = 0;
  let above = 0; // leaky time above onset while waiting
  let spoken = 0;
  let silent = 0;

  const onset = () => Math.max(floor + o.onsetDb, o.absMinDb);
  const hold = () => Math.max(floor + o.holdDb, o.absMinDb - 6);

  function trackFloor(db) {
    // Follow the room while nobody is speaking: quickly down, slowly up.
    if (db < floor) floor = floor + (db - floor) * 0.2;
    else if (db < onset()) floor = floor + (db - floor) * 0.02;
    floor = Math.max(o.minFloorDb, floor);
  }

  function end(event) {
    state = 'over';
    return event;
  }

  function push(db) {
    if (state === 'over') return null;
    const level = Number.isFinite(db) ? db : -100;
    elapsed += o.frameMs;

    if (state === 'waiting') {
      if (level >= onset()) {
        above += o.frameMs;
      } else {
        above = Math.max(0, above - o.frameMs);
        trackFloor(level);
      }
      if (above >= o.minSpeechMs) {
        state = 'speaking';
        spoken = above;
        silent = 0;
        return { type: 'start' };
      }
      if (elapsed >= Math.min(o.noSpeechMs, o.maxMs)) return end({ type: 'no-speech' });
      return null;
    }

    // speaking
    if (level >= hold()) {
      spoken += o.frameMs;
      silent = 0;
    } else {
      silent += o.frameMs;
      if (silent >= o.silenceMs && spoken >= o.minSpokenMs) {
        return end({ type: 'done', reason: 'silence', spokenMs: spoken });
      }
    }
    if (elapsed >= o.maxMs) return end({ type: 'done', reason: 'cap', spokenMs: spoken });
    return null;
  }

  return {
    push,
    get state() {
      return state;
    },
    get floor() {
      return floor;
    },
    get spokenMs() {
      return spoken;
    },
    get elapsedMs() {
      return elapsed;
    },
    /** End the turn now (the learner pressed "I'm done"). */
    finish() {
      if (state === 'over') return null;
      return end({ type: 'done', reason: 'manual', spokenMs: spoken });
    },
  };
}
