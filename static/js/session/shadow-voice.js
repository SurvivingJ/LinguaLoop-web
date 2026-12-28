// static/js/session/shadow-voice.js
// Shadowing (ADR-080): says one line out loud.
//
// Order of preference for each line:
//   1. its own recorded clip (test_sentence_audio, Azure voice), at natural
//      speed or the slow clip when the learner chose "Slower" and one exists
//      (otherwise the natural clip at 0.8x);
//   2. the device's own text-to-speech voice for the language (speechSynthesis);
//   3. nothing: the learner reads the line off the screen and says it.
// play() resolves when the line has finished: { mode, durationMs } or
// { mode, stopped: true } after stop().

const TTS_LANG = { zh: 'zh-CN', ja: 'ja-JP', en: 'en-US', es: 'es-ES', de: 'de-DE', it: 'it-IT' };
export const SLOW_RATE = 0.8;

export function ttsSupported() {
  return (
    typeof window.speechSynthesis !== 'undefined' &&
    typeof window.SpeechSynthesisUtterance === 'function'
  );
}

/** The device voice for `lang`, waiting briefly for the list to load. */
export function findTtsVoice(lang, waitMs) {
  if (!ttsSupported()) return Promise.resolve(null);
  const want = (TTS_LANG[lang] || lang || '').toLowerCase();
  const prefix = want.split('-')[0];
  const pick = () => {
    const voices = window.speechSynthesis.getVoices() || [];
    const norm = (v) =>
      String(v.lang || '')
        .replace('_', '-')
        .toLowerCase();
    return (
      voices.find((v) => norm(v) === want) ||
      voices.find((v) => norm(v).split('-')[0] === prefix) ||
      null
    );
  };
  const now = pick();
  if (now || !waitMs) return Promise.resolve(now);
  return new Promise((resolve) => {
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      window.speechSynthesis.removeEventListener('voiceschanged', finish);
      resolve(pick());
    };
    window.speechSynthesis.addEventListener('voiceschanged', finish);
    window.setTimeout(finish, waitMs);
  });
}

/** Which clip to play for a line, or null: { url, rate, durationMs }. */
export function chooseClip(line, slow) {
  const clips = (line && line.clips) || {};
  if (slow && clips['0.75'] && clips['0.75'].url) {
    return { url: clips['0.75'].url, rate: 1, durationMs: clips['0.75'].duration_ms || 0 };
  }
  if (clips['1'] && clips['1'].url) {
    const d = clips['1'].duration_ms || 0;
    return slow
      ? { url: clips['1'].url, rate: SLOW_RATE, durationMs: Math.round(d / SLOW_RATE) }
      : { url: clips['1'].url, rate: 1, durationMs: d };
  }
  return null;
}

export function createVoice(lang, ttsVoice) {
  const audio = new window.Audio();
  audio.preload = 'auto';
  const warm = new window.Audio(); // the next line's clip, downloading ahead
  warm.preload = 'auto';
  let pending = null; // resolve of the play() in progress

  function settle(result) {
    const r = pending;
    pending = null;
    if (r) r(result);
  }

  function playClip(clip) {
    return new Promise((resolve) => {
      pending = resolve;
      const started = performance.now();
      const cleanup = () => {
        audio.onended = null;
        audio.onerror = null;
      };
      audio.onended = () => {
        cleanup();
        settle({
          mode: 'clip',
          durationMs: clip.durationMs || Math.round(performance.now() - started),
        });
      };
      audio.onerror = () => {
        cleanup();
        settle({ mode: 'clip', failed: true });
      };
      if (audio.getAttribute('src') !== clip.url) audio.src = clip.url;
      else audio.currentTime = 0;
      audio.playbackRate = clip.rate;
      if ('preservesPitch' in audio) audio.preservesPitch = true;
      const p = audio.play();
      if (p && typeof p.catch === 'function') {
        p.catch(() => {
          cleanup();
          settle({ mode: 'clip', failed: true });
        });
      }
    });
  }

  function playTts(text, slow) {
    return new Promise((resolve) => {
      pending = resolve;
      const synth = window.speechSynthesis;
      synth.cancel();
      const u = new window.SpeechSynthesisUtterance(text);
      u.lang = TTS_LANG[lang] || lang;
      if (ttsVoice) u.voice = ttsVoice;
      u.rate = slow ? SLOW_RATE : 0.95;
      let started = 0;
      u.onstart = () => {
        started = performance.now();
      };
      u.onend = () =>
        settle({ mode: 'tts', durationMs: started ? Math.round(performance.now() - started) : 0 });
      u.onerror = (e) => {
        // 'interrupted' / 'canceled' come from our own stop().
        if (e && (e.error === 'interrupted' || e.error === 'canceled')) return;
        settle({ mode: 'tts', failed: true });
      };
      synth.speak(u);
    });
  }

  return {
    get hasTts() {
      return !!ttsVoice;
    },
    /** Say `line`. Falls back from a failed clip to the device voice. */
    async play(line, opts) {
      const slow = !!(opts && opts.slow);
      this.stop();
      const clip = chooseClip(line, slow);
      if (clip) {
        const r = await playClip(clip);
        if (!r || r.stopped || !r.failed) return r;
      }
      if (ttsVoice) {
        const r = await playTts(line.text, slow);
        if (r && !r.failed) return r;
      }
      return { mode: 'none' };
    },
    /** Start downloading a line's clip so it plays without a wait. */
    preload(line, opts) {
      const clip = chooseClip(line, !!(opts && opts.slow));
      if (clip && warm.getAttribute('src') !== clip.url) warm.src = clip.url;
    },
    stop() {
      try {
        audio.pause();
      } catch {
        /* nothing playing */
      }
      if (ttsSupported()) window.speechSynthesis.cancel();
      settle({ stopped: true });
    },
    destroy() {
      this.stop();
      audio.removeAttribute('src');
      warm.removeAttribute('src');
    },
  };
}
