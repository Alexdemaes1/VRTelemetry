// XR DATA LAB v5 — audio: radio lo-fi espacial generada en el navegador + grito del jumpscare.
// Todo con Web Audio (sin ficheros). Si existen static/music/*.mp3 (listados en manifest.json)
// se añaden como emisoras extra.

const mtof = (m) => 440 * Math.pow(2, (m - 69) / 12);
const STATIONS = [
  { name: 'Lo-fi 1 · Dm', bpm: 72, chords: [[50, 62, 65, 69, 72, 76], [43, 59, 62, 65, 69, 74], [48, 60, 64, 67, 71, 74], [45, 60, 64, 67, 71, 72]] },
  { name: 'Lo-fi 2 · F', bpm: 80, chords: [[41, 64, 67, 69, 72], [40, 62, 64, 67, 71], [38, 60, 62, 65, 69], [36, 59, 62, 64, 67]] },
  { name: 'Lo-fi 3 · Eb', bpm: 68, chords: [[39, 62, 67, 70, 74], [36, 63, 67, 70, 74], [44, 60, 63, 67, 72], [46, 62, 65, 68, 72]] },
];
const PENTA = [0, 2, 4, 7, 9];

export class AudioKit {
  constructor() {
    this.ctx = null; this.station = 0; this.mp3 = []; this.audioEls = []; this.step = 0; this.nextT = 0;
    this.onchange = null;
  }
  get stations() { return ['OFF', ...STATIONS.map((s) => s.name), ...this.mp3.map((f) => f.replace(/\.[^.]+$/, ''))]; }
  get stationName() { return this.stations[this.station]; }
  get on() { return this.station !== 0; }

  // Debe llamarse desde un gesto del usuario (clic / ENTRAR EN VR)
  init() {
    if (this.ctx) { if (this.ctx.state !== 'running') this.ctx.resume(); return; }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    const ctx = this.ctx = new AC();
    // Bus de la radio: wow de cinta → filtro → ganancia → panner 3D → salida
    this.panner = new PannerNode(ctx, { panningModel: 'HRTF', distanceModel: 'inverse', refDistance: 0.7, rolloffFactor: 1.3, maxDistance: 40 });
    this.radioGain = new GainNode(ctx, { gain: 0.55 });
    this.tape = new BiquadFilterNode(ctx, { type: 'lowpass', frequency: 3200, Q: 0.4 });
    this.wow = new DelayNode(ctx, { delayTime: 0.012, maxDelayTime: 0.05 });
    const lfo = new OscillatorNode(ctx, { frequency: 0.45 }), lfoG = new GainNode(ctx, { gain: 0.0018 });
    lfo.connect(lfoG).connect(this.wow.delayTime); lfo.start();
    this.bus = new GainNode(ctx, { gain: 1 });
    this.bus.connect(this.wow).connect(this.tape).connect(this.radioGain).connect(this.panner).connect(ctx.destination);
    this.noise = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
    const d = this.noise.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    // Crujido de vinilo (bucle)
    const vb = ctx.createBuffer(1, ctx.sampleRate * 4, ctx.sampleRate), v = vb.getChannelData(0);
    for (let i = 0; i < v.length; i++) v[i] = (Math.random() * 2 - 1) * 0.012 + (Math.random() < 0.0004 ? (Math.random() - 0.5) * 0.9 : 0);
    this.vinyl = new AudioBufferSourceNode(ctx, { buffer: vb, loop: true });
    this.vinylGain = new GainNode(ctx, { gain: 0 });
    this.vinyl.connect(new BiquadFilterNode(ctx, { type: 'highpass', frequency: 900 })).connect(this.vinylGain).connect(this.bus);
    this.vinyl.start();
    // Salida directa y muy fuerte para el susto
    this.scare = new DynamicsCompressorNode(ctx, { threshold: -10, ratio: 6 });
    this.scareGain = new GainNode(ctx, { gain: 1.6 });
    this.scare.connect(this.scareGain).connect(ctx.destination);
    setInterval(() => this._schedule(), 60);
    fetch('/static/music/manifest.json').then((r) => (r.ok ? r.json() : null)).then((m) => {
      if (m && Array.isArray(m.tracks)) this.mp3 = m.tracks.filter((t) => typeof t === 'string');
    }).catch(() => {});
  }

  setListener(pos, quat) {
    if (!this.ctx) return;
    const L = this.ctx.listener, t = this.ctx.currentTime;
    const fx = -2 * (quat.x * quat.z + quat.w * quat.y), fy = -2 * (quat.y * quat.z - quat.w * quat.x), fz = -(1 - 2 * (quat.x * quat.x + quat.y * quat.y));
    const ux = 2 * (quat.x * quat.y - quat.w * quat.z), uy = 1 - 2 * (quat.x * quat.x + quat.z * quat.z), uz = 2 * (quat.y * quat.z + quat.w * quat.x);
    if (L.positionX) {
      L.positionX.setTargetAtTime(pos.x, t, 0.02); L.positionY.setTargetAtTime(pos.y, t, 0.02); L.positionZ.setTargetAtTime(pos.z, t, 0.02);
      L.forwardX.setTargetAtTime(fx, t, 0.02); L.forwardY.setTargetAtTime(fy, t, 0.02); L.forwardZ.setTargetAtTime(fz, t, 0.02);
      L.upX.setTargetAtTime(ux, t, 0.02); L.upY.setTargetAtTime(uy, t, 0.02); L.upZ.setTargetAtTime(uz, t, 0.02);
    } else { L.setPosition(pos.x, pos.y, pos.z); L.setOrientation(fx, fy, fz, ux, uy, uz); }
  }
  setRadioPos(p) {
    if (!this.ctx) return;
    const t = this.ctx.currentTime, P = this.panner;
    if (P.positionX) { P.positionX.setTargetAtTime(p.x, t, 0.02); P.positionY.setTargetAtTime(p.y, t, 0.02); P.positionZ.setTargetAtTime(p.z, t, 0.02); }
    else P.setPosition(p.x, p.y, p.z);
  }

  nextStation() {
    if (!this.ctx) return;
    this.audioEls.forEach((a) => a.pause());
    this.station = (this.station + 1) % this.stations.length;
    this.step = 0; this.nextT = this.ctx.currentTime + 0.08;
    this.vinylGain.gain.setTargetAtTime(this.on ? 1 : 0, this.ctx.currentTime, 0.05);
    const k = this.station - 1 - STATIONS.length;
    if (k >= 0) this._playMp3(k);
    if (this.onchange) this.onchange(this.on, this.stationName);
  }
  _playMp3(k) {
    let a = this.audioEls[k];
    if (!a) {
      a = new Audio('/static/music/' + encodeURIComponent(this.mp3[k])); a.loop = true; a.crossOrigin = 'anonymous';
      this.ctx.createMediaElementSource(a).connect(this.bus); this.audioEls[k] = a;
    }
    a.currentTime = 0; a.play().catch(() => {});
  }

  _schedule() {
    const ctx = this.ctx; if (!ctx) return;
    const st = STATIONS[this.station - 1];
    if (!st) return;
    const s16 = 60 / st.bpm / 4;
    if (this.nextT < ctx.currentTime) this.nextT = ctx.currentTime + 0.05;
    while (this.nextT < ctx.currentTime + 0.35) {
      const step = this.step % 16, bar = Math.floor(this.step / 16) % st.chords.length, chord = st.chords[bar];
      const swing = step % 2 === 1 ? s16 * 0.18 : 0, t = this.nextT + swing;
      if (step === 0) { chord.slice(1).forEach((m, i) => this._keys(m, t + i * 0.012, s16 * 15.5, 0.045)); this._bass(chord[0], t, s16 * 6); }
      if (step === 10) this._bass(chord[0] + (Math.random() < 0.5 ? 7 : 0), t, s16 * 5);
      if (step === 0 || step === 10 || (step === 7 && Math.random() < 0.4)) this._kick(t);
      if (step === 4 || step === 12) this._snare(t);
      if (step % 2 === 0) this._hat(t, step % 4 === 0 ? 0.07 : 0.045);
      if (step % 2 === 0 && step > 0 && Math.random() < 0.2) {
        const root = chord[0] % 12 + 72, m = root + PENTA[Math.floor(Math.random() * PENTA.length)] + (Math.random() < 0.3 ? 12 : 0);
        this._keys(m, t, s16 * (2 + Math.floor(Math.random() * 4)), 0.05);
      }
      this.nextT += s16; this.step++;
    }
  }
  _env(g, t, a, peak, dur, rel = 0.3) {
    g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(peak, t + a);
    g.gain.exponentialRampToValueAtTime(Math.max(peak * 0.35, 1e-4), t + a + dur * 0.6);
    g.gain.exponentialRampToValueAtTime(1e-4, t + dur + rel);
  }
  _keys(m, t, dur, vol) {
    const ctx = this.ctx, f = mtof(m);
    const g = new GainNode(ctx), lp = new BiquadFilterNode(ctx, { type: 'lowpass', frequency: 1700 });
    const o1 = new OscillatorNode(ctx, { type: 'sine', frequency: f }), o2 = new OscillatorNode(ctx, { type: 'triangle', frequency: f, detune: 6 });
    const o3 = new OscillatorNode(ctx, { type: 'sine', frequency: f * 2 }), g3 = new GainNode(ctx, { gain: 0.25 });
    o1.connect(g); o2.connect(g); o3.connect(g3).connect(g); g.connect(lp).connect(this.bus);
    this._env(g, t, 0.03, vol, dur, 0.5);
    for (const o of [o1, o2, o3]) { o.start(t); o.stop(t + dur + 0.9); }
  }
  _bass(m, t, dur) {
    const ctx = this.ctx, o = new OscillatorNode(ctx, { type: 'sine', frequency: mtof(m) }), g = new GainNode(ctx);
    o.connect(g).connect(this.bus); this._env(g, t, 0.02, 0.28, dur, 0.15); o.start(t); o.stop(t + dur + 0.3);
  }
  _kick(t) {
    const ctx = this.ctx, o = new OscillatorNode(ctx, { type: 'sine', frequency: 120 }), g = new GainNode(ctx);
    o.frequency.setValueAtTime(120, t); o.frequency.exponentialRampToValueAtTime(42, t + 0.14);
    g.gain.setValueAtTime(0.85, t); g.gain.exponentialRampToValueAtTime(1e-4, t + 0.38);
    o.connect(g).connect(this.bus); o.start(t); o.stop(t + 0.4);
  }
  _noiseHit(t, type, freq, vol, dec) {
    const ctx = this.ctx, n = new AudioBufferSourceNode(ctx, { buffer: this.noise }), f = new BiquadFilterNode(ctx, { type, frequency: freq }), g = new GainNode(ctx);
    g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(1e-4, t + dec);
    n.connect(f).connect(g).connect(this.bus); n.start(t, Math.random()); n.stop(t + dec + 0.02);
  }
  _snare(t) { this._noiseHit(t, 'bandpass', 1900, 0.32, 0.2); }
  _hat(t, v) { this._noiseHit(t, 'highpass', 7500, v, 0.05); }

  // ¡AAAH! (grito sintetizado + golpe grave). url opcional: sonido propio de la galería.
  scream(url) {
    const ctx = this.ctx; if (!ctx) return;
    if (url) { const a = new Audio(url); a.volume = 1; a.play().catch(() => {}); return; }
    const t = ctx.currentTime + 0.01, out = this.scare;
    const shaper = new WaveShaperNode(ctx, { curve: (() => { const c = new Float32Array(1024); for (let i = 0; i < 1024; i++) { const x = i / 512 - 1; c[i] = Math.tanh(x * 6); } return c; })() });
    const g = new GainNode(ctx); shaper.connect(g).connect(out);
    g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.9, t + 0.012); g.gain.setValueAtTime(0.9, t + 0.75); g.gain.exponentialRampToValueAtTime(1e-4, t + 1.3);
    const vib = new OscillatorNode(ctx, { frequency: 28 }), vibG = new GainNode(ctx, { gain: 70 }); vib.connect(vibG); vib.start(t); vib.stop(t + 1.4);
    for (const base of [880, 1310, 1760, 2350]) {
      const o = new OscillatorNode(ctx, { type: 'sawtooth', frequency: base });
      o.frequency.setValueAtTime(base * 0.7, t); o.frequency.exponentialRampToValueAtTime(base * 1.15, t + 0.25); o.frequency.exponentialRampToValueAtTime(base * 0.6, t + 1.3);
      vibG.connect(o.frequency); o.connect(shaper); o.start(t); o.stop(t + 1.4);
    }
    const n = new AudioBufferSourceNode(ctx, { buffer: this.noise }), nf = new BiquadFilterNode(ctx, { type: 'bandpass', frequency: 2600, Q: 0.8 }), ng = new GainNode(ctx);
    ng.gain.setValueAtTime(0.9, t); ng.gain.exponentialRampToValueAtTime(1e-4, t + 0.9);
    n.connect(nf).connect(ng).connect(out); n.start(t); n.stop(t + 1);
    const k = new OscillatorNode(ctx, { type: 'sine', frequency: 70 }), kg = new GainNode(ctx);
    k.frequency.exponentialRampToValueAtTime(30, t + 0.5); kg.gain.setValueAtTime(1, t); kg.gain.exponentialRampToValueAtTime(1e-4, t + 0.7);
    k.connect(kg).connect(out); k.start(t); k.stop(t + 0.8);
  }
}
