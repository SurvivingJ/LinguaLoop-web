// static/js/session/shadow-mic.js
// Shadowing (ADR-080): the microphone, opened once per drill.
//
// open() asks for the mic (it must run inside a tap, for iOS), and reads the
// loudness every 20 ms through a Web Audio analyser. Nothing is recorded,
// stored or sent anywhere: only the loudness number leaves this module, to
// the endpointer. The browser's echo cancellation and noise suppression stay
// on, so the sentence playing from the speaker is not taken for the learner.

import { rmsDb, median } from './shadow-endpointer.js';

export const FRAME_MS = 20;

/** True when this browser can give the drill a microphone at all. */
export function micSupported() {
  return !!(
    window.isSecureContext !== false &&
    navigator.mediaDevices &&
    typeof navigator.mediaDevices.getUserMedia === 'function' &&
    (window.AudioContext || window.webkitAudioContext)
  );
}

/**
 * Open the mic. Resolves { ok: true, mic } or { ok: false, reason } with
 * reason 'unsupported' | 'denied' | 'no-device' | 'error'.
 * mic: { onFrame(fn) -> off, calibrate(ms) -> Promise<floorDb>, close() }.
 */
export async function openMic() {
  if (!micSupported()) return { ok: false, reason: 'unsupported' };
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (err) {
    const name = (err && err.name) || '';
    if (name === 'NotAllowedError' || name === 'SecurityError')
      return { ok: false, reason: 'denied' };
    if (name === 'NotFoundError' || name === 'OverconstrainedError')
      return { ok: false, reason: 'no-device' };
    return { ok: false, reason: 'error' };
  }

  const Ctx = window.AudioContext || window.webkitAudioContext;
  let ctx;
  try {
    ctx = new Ctx();
    if (ctx.state === 'suspended') await ctx.resume();
  } catch {
    stream.getTracks().forEach((t) => t.stop());
    return { ok: false, reason: 'error' };
  }
  const source = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  source.connect(analyser); // not connected to the speakers: no feedback
  const buf = new Float32Array(analyser.fftSize);

  const listeners = new Set();
  const timer = window.setInterval(() => {
    if (!listeners.size) return;
    analyser.getFloatTimeDomainData(buf);
    const db = rmsDb(buf);
    listeners.forEach((fn) => {
      try {
        fn(db);
      } catch (e) {
        console.error('shadow mic listener', e);
      }
    });
  }, FRAME_MS);

  let closed = false;
  const mic = {
    onFrame(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    /** Median loudness over `ms` of quiet: the room's noise floor. */
    calibrate(ms) {
      return new Promise((resolve) => {
        const values = [];
        const off = mic.onFrame((db) => values.push(db));
        window.setTimeout(() => {
          off();
          const m = median(values);
          resolve(Number.isFinite(m) ? m : -60);
        }, ms || 800);
      });
    },
    /** iOS and Chrome suspend the context in the background: wake it. */
    resume() {
      if (ctx.state === 'suspended') ctx.resume().catch(() => {});
    },
    get live() {
      return !closed && stream.getAudioTracks().some((t) => t.readyState === 'live');
    },
    close() {
      if (closed) return;
      closed = true;
      window.clearInterval(timer);
      listeners.clear();
      try {
        source.disconnect();
      } catch {
        /* already gone */
      }
      stream.getTracks().forEach((t) => t.stop());
      ctx.close().catch(() => {});
    },
  };
  return { ok: true, mic };
}
