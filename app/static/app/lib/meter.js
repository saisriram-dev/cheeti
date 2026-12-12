// F13: a mic level meter for the Talk-mode orb (WebAudio AnalyserNode, RMS of the waveform).
// Live (Sarvam) turns already report the real level from voice.js. The browser-voice path
// (SpeechRecognition) gives no level, so on desktop the orb opens its own read-only stream.
// Nothing is recorded or kept: the stream only feeds the analyser and stops with the turn.

/** Start metering; `onLevel(0..1)` about 60 times a second. Returns stop(). Never throws. */
export function startMeter(onLevel) {
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return () => {};
  let stopped = false;
  let stream = null;
  let ctx = null;
  let raf = 0;
  const stop = () => {
    stopped = true;
    cancelAnimationFrame(raf);
    if (ctx) { try { ctx.close(); } catch (_) { /* closed */ } }
    if (stream) stream.getTracks().forEach((t) => t.stop());
    onLevel(0);
  };
  navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }).then((s) => {
    stream = s;
    if (stopped) { stop(); return; }
    ctx = new Ctx();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    let smooth = 0;
    const tick = () => {
      if (stopped) return;
      analyser.getFloatTimeDomainData(data);
      let sum = 0;
      for (let i = 0; i < data.length; i += 1) sum += data[i] * data[i];
      const level = Math.min(1, Math.sqrt(sum / data.length) * 9);
      smooth = smooth * 0.6 + level * 0.4;
      onLevel(smooth);
      raf = requestAnimationFrame(tick);
    };
    tick();
  }).catch(() => { /* no permission: the orb just breathes */ });
  return stop;
}

/** Desktop only: phones may not share the mic between SpeechRecognition and a second stream. */
export const canMeterAlongside = () => window.matchMedia("(pointer: fine)").matches;
