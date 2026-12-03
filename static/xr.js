// XR DATA LAB v5 — cliente de la gafa (y simulador de escritorio).
// Sala + estelas + tinta en el aire + pizarra de referencia + botonera 0-9 para clasificar
// + radio lo-fi + panel de telemetría. Todo el render ocurre en la Quest: el servidor solo
// recibe paquetes (20/s en reposo, 60/s mientras se dibuja) con EVENTOS intercalados.
import * as THREE from 'three';
import { buildRoom, makeBoard, makeKeypad, makeRadio, DEFAULT_POSES, RADIO_HALF_H, canvasTexture, LABEL_KEYS, OPERATORS, glyph } from './room.js';
import { AudioKit } from './audio.js';

const $ = (id) => document.getElementById(id);
const SEND_IDLE_MS = 50;       // 20 paquetes/s en reposo
const SEND_DRAW_MS = 1000 / 60; // 60 paquetes/s mientras algún gatillo dibuja
const TRAIL_LIFE = 1.4;        // segundos que tarda en desvanecerse la estela
const TRAIL_MAX = 260;         // puntos máximos de la estela por mando
const INK_MAX = 6000;          // puntos máximos de tinta por mando (luego se borra lo más antiguo)
const RAY_MAX = 4;             // alcance del rayo para pulsar botones / coger objetos (m)
const EVENTS_PER_PACKET = 50;  // límite que admite /ws
const ID_RE = /^[A-Za-z0-9_-]{1,20}$/;
const HAND_COLORS = { right: new THREE.Color('#0a84ff'), left: new THREE.Color('#ff2d78') };
const r5 = (v) => Math.round(v * 1e5) / 1e5;

// ───────────────────────────── Red (WebSocket) ─────────────────────────────
function newSessionId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
}

const net = {
  socket: null, id: '', want: false, acks: 0, rtt: null, sentTimes: [], retry: null,
  seq: 0, sessionId: newSessionId(),
  scareSeen: null, // último jumpscare "para todas" visto en los ACK (null = aún sin referencia)
};

function setStatus(text, cls) { const el = $('wsStatus'); el.textContent = text; el.className = cls; }

function openSocket() {
  if (net.socket) { net.socket.onclose = null; try { net.socket.close(); } catch (_) {} }
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/ws?device_id=${encodeURIComponent(net.id)}`);
  net.socket = ws;
  net.scareSeen = null; // al (re)conectar no se repite un susto antiguo
  setStatus('CONECTANDO…', 'warn');
  ws.onopen = () => setStatus('CONECTADA', 'ok');
  ws.onmessage = (e) => {
    let d; try { d = JSON.parse(e.data); } catch (_) { return; }
    if (d.ack === undefined) return;
    net.acks = d.ack;
    const scareId = typeof d.scare === 'number' ? d.scare : 0; // sin campo = aún no ha habido ninguno
    if (net.scareSeen !== null && scareId !== net.scareSeen) scare.queueRemote();
    net.scareSeen = scareId;
    if (d.pred && typeof d.pred === 'object') predictor.onAck(d.pred);
    if (typeof d.recorded === 'boolean') {
      const archive = $('archiveStatus');
      archive.textContent = d.recorded ? 'Guardado' : 'Error de guardado';
      archive.className = d.recorded ? 'ok' : 'bad';
    }
    if (typeof d.t === 'number') {
      const rtt = performance.now() - d.t;
      net.rtt = net.rtt == null ? rtt : net.rtt * 0.85 + rtt * 0.15;
    }
  };
  ws.onclose = () => {
    setStatus(net.want ? 'RECONECTANDO…' : 'DESCONECTADA', net.want ? 'warn' : 'bad');
    if (net.want) { clearTimeout(net.retry); net.retry = setTimeout(openSocket, 2000); }
  };
  ws.onerror = () => setStatus('ERROR', 'bad');
}

function connectDevice() {
  const id = $('deviceId').value.trim().toUpperCase();
  if (!ID_RE.test(id)) { alert('Identificador no válido. Usa algo como Q01 (letras, números, guion).'); return; }
  $('deviceId').value = id;
  try { localStorage.setItem('quest_device_id', id); } catch (_) {}
  if (net.id && net.id !== id) resetCapture();
  net.id = id; net.want = true; net.acks = 0; net.rtt = null;
  clearTimeout(net.retry);
  $('activeDevice').textContent = id;
  $('archiveStatus').textContent = '—';
  $('archiveStatus').className = '';
  openSocket();
}

function sendPacket(packet) {
  const ws = net.socket;
  if (!ws || ws.readyState !== WebSocket.OPEN || ws.bufferedAmount > 65536) return false;
  try { ws.send(JSON.stringify(packet)); } catch (_) { return false; }
  const now = performance.now();
  net.sentTimes.push(now);
  while (net.sentTimes.length && now - net.sentTimes[0] > 1000) net.sentTimes.shift();
  return true;
}
const sendHz = () => net.sentTimes.length;

// ───────────────────────────── Eventos ─────────────────────────────
// Se acumulan en una cola y viajan dentro del siguiente paquete (que se envía al momento).
const evq = [];
let evSeq = 0;
function emit(type, extra = {}) {
  const ev = { type, n: ++evSeq, t: Math.round(performance.now() * 10) / 10, ...extra };
  evq.push(ev);
  if (evq.length > 500) evq.shift();
  return ev;
}

// ───────────────────────────── Escena ─────────────────────────────
const canvas = $('preview');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.xr.enabled = true;
renderer.xr.setReferenceSpaceType('local-floor');
if (renderer.xr.setFoveation) renderer.xr.setFoveation(0.5);

const scene = new THREE.Scene();
const room = buildRoom(scene);
const camera = new THREE.PerspectiveCamera(60, 1, 0.03, 100);
camera.position.set(0, 1.55, 0.9);
camera.lookAt(0, 1.3, -0.7);

const audio = new AudioKit();

// Objetos con los que se interactúa
const board = makeBoard();
const keypad = makeKeypad();
const radio = makeRadio();
const objects = { board, keypad: keypad.group, radio: radio.group };
for (const [k, o] of Object.entries(objects)) {
  const p = DEFAULT_POSES[k]; o.position.set(...p.p); o.rotation.y = p.yaw; scene.add(o);
}
audio.onchange = (on, name) => radio.setState(on, name);
const radioPhys = { vy: 0 };
const labelCounts = Object.fromEntries(LABEL_KEYS.map((k) => [k, 0]));
let labelTotal = 0;
let lastLabel = null;

// ───────────────────────────── Cintas de luz ─────────────────────────────
// Una "cinta" es una tira de triángulos que siempre mira hacia los ojos.
const _t = new THREE.Vector3(), _e = new THREE.Vector3(), _s = new THREE.Vector3();
class Ribbon {
  constructor(max, color, opacity = 1) {
    this.max = max; this.color = color; this.opacity = opacity;
    this.pos = new Float32Array(max * 6);
    this.col = new Float32Array(max * 8);
    this.idx = new Uint16Array((max - 1) * 6);
    const g = new THREE.BufferGeometry();
    this.aPos = new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage);
    this.aCol = new THREE.BufferAttribute(this.col, 4).setUsage(THREE.DynamicDrawUsage);
    this.aIdx = new THREE.BufferAttribute(this.idx, 1).setUsage(THREE.DynamicDrawUsage);
    g.setAttribute('position', this.aPos); g.setAttribute('color', this.aCol); g.setIndex(this.aIdx);
    this.mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({
      vertexColors: true, transparent: true, depthWrite: false, side: THREE.DoubleSide, fog: false }));
    this.mesh.frustumCulled = false;
    scene.add(this.mesh);
  }
  // pts: [{p:Vector3, brk:bool}], alphaFn/widthFn(pt) → número
  build(pts, eye, alphaFn, widthFn) {
    const n = Math.min(pts.length, this.max), P = this.pos, C = this.col, I = this.idx;
    const { r, g, b } = this.color;
    let k = 0;
    for (let i = 0; i < n; i++) {
      const p = pts[i].p;
      const prev = i > 0 && !pts[i].brk ? pts[i - 1].p : p;
      const next = i < n - 1 && !pts[i + 1].brk ? pts[i + 1].p : p;
      _t.subVectors(next, prev); _e.subVectors(eye, p);
      _s.crossVectors(_t, _e);
      const len = _s.length();
      if (len > 1e-9) _s.multiplyScalar(widthFn(pts[i]) / len); else _s.set(0, 0, 0);
      const o = i * 6;
      P[o] = p.x + _s.x; P[o + 1] = p.y + _s.y; P[o + 2] = p.z + _s.z;
      P[o + 3] = p.x - _s.x; P[o + 4] = p.y - _s.y; P[o + 5] = p.z - _s.z;
      const a = alphaFn(pts[i]) * this.opacity, c = i * 8;
      C[c] = C[c + 4] = r; C[c + 1] = C[c + 5] = g; C[c + 2] = C[c + 6] = b; C[c + 3] = C[c + 7] = a;
      if (i > 0 && !pts[i].brk) {
        const v = i * 2;
        I[k++] = v - 2; I[k++] = v - 1; I[k++] = v; I[k++] = v - 1; I[k++] = v + 1; I[k++] = v;
      }
    }
    this.mesh.geometry.setDrawRange(0, k);
    for (const [attr, count] of [[this.aPos, n * 6], [this.aCol, n * 8], [this.aIdx, k]]) {
      attr.clearUpdateRanges(); attr.addUpdateRange(0, Math.max(count, 1)); attr.needsUpdate = true;
    }
  }
}

// ───────────────────────────── Mandos ─────────────────────────────
function makeHand(name) {
  const color = HAND_COLORS[name];
  const body = new THREE.Group(); body.matrixAutoUpdate = false;
  const shell = new THREE.Mesh(new THREE.CapsuleGeometry(0.017, 0.07, 4, 12),
    new THREE.MeshStandardMaterial({ color: 0x2b3447, roughness: 0.45 }));
  shell.rotation.x = Math.PI / 2; shell.position.z = 0.02; body.add(shell);
  const band = new THREE.Mesh(new THREE.TorusGeometry(0.03, 0.005, 8, 32), new THREE.MeshBasicMaterial({ color }));
  band.position.z = -0.03; body.add(band);
  scene.add(body);

  const tip = new THREE.Mesh(new THREE.SphereGeometry(0.011, 16, 12), new THREE.MeshBasicMaterial({ color }));
  const glow = new THREE.Mesh(new THREE.SphereGeometry(0.028, 16, 12),
    new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.22, depthWrite: false }));
  tip.add(glow); scene.add(tip);
  const shadow = new THREE.Mesh(new THREE.CircleGeometry(0.035, 24),
    new THREE.MeshBasicMaterial({ color: 0x1b2740, transparent: true, opacity: 0.12, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; scene.add(shadow);
  // Rayo láser (solo se ve al apuntar a algo con lo que se puede interactuar)
  const laser = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3(0, 0, -1)]),
    new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.85 }));
  laser.visible = false; scene.add(laser);
  const dot = new THREE.Mesh(new THREE.SphereGeometry(0.008, 10, 8), new THREE.MeshBasicMaterial({ color }));
  dot.visible = false; scene.add(dot);

  return {
    name, color, body, tip, glow, shadow, laser, dot,
    halo: new Ribbon(TRAIL_MAX, color, 0.16),
    trailRib: new Ribbon(TRAIL_MAX, color, 0.9),
    inkRib: new Ribbon(INK_MAX, color.clone().multiplyScalar(0.8), 1),
    trail: [], ink: [], inkDirty: true, inking: false, hasCompletedStroke: false,
    active: false, data: null, tipPos: new THREE.Vector3(), lastTip: null, speed: 0,
    trigger: 0, squeeze: 0, prev3: false, prev4: false, prev5: false, trigDown: false, sqDown: false, busy: false,
    clears: 0, source: null,
    rayO: new THREE.Vector3(), rayD: new THREE.Vector3(0, 0, -1), rayOk: false, hover: null,
    gripM: new THREE.Matrix4(), grab: null,
  };
}
const hands = { left: makeHand('left'), right: makeHand('right') };

function resetCapture() {
  net.sessionId = newSessionId();
  net.seq = 0;
  evSeq = 0;
  evq.length = 0;
  labelTotal = 0;
  lastLabel = null;
  for (const digit of Object.keys(labelCounts)) labelCounts[digit] = 0;
  for (const h of Object.values(hands)) {
    h.inking = false;
    clearInk(h);
  }
  keypad.setHeader(labelTotal);
  predictor.reset();
}

const tipCoords = (p) => ({ x: r5(p.x), y: r5(p.y), z: r5(p.z) });

function finishStroke(h, tip = h.tipPos) {
  if (!h.inking) return;
  h.inking = false;
  if (tip) {
    h.hasCompletedStroke = true;
    emit('stroke_end', { hand: h.name, tip: tipCoords(tip) });
  } else {
    const start = h.ink.findLastIndex((point) => point.brk);
    h.ink.length = Math.max(0, start);
    h.inkDirty = true;
    emit('stroke_end', { hand: h.name, lost: true });
  }
}

function clearInk(h) {
  finishStroke(h, h.ink[h.ink.length - 1]?.p ?? h.tipPos);
  h.hasCompletedStroke = false;
  h.ink.length = 0; h.inkDirty = true; h.clears++;
}
function clearAll(reason, hand) {
  for (const h of Object.values(hands)) clearInk(h);
  lastLabel = null;
  emit('clear', { hand, reason });
}
function pulse(h, intensity, ms) {
  try { const a = h.source && h.source.gamepad && h.source.gamepad.hapticActuators; if (a && a[0]) a[0].pulse(intensity, ms); } catch (_) {}
}

// ───────────────────────────── Botonera y radio ─────────────────────────────
function pressKey(b, hand) {
  const now = performance.now() / 1000;
  keypad.press(b, now);
  if (b.key === 'BORRAR') { clearAll('keypad', hand); return; }
  if (b.key === 'PREDECIR') { predictor.request(hand); return; }
  if (b.key === 'C') { predictor.resetCalc(); return; }
  const hasInk = Object.values(hands).some((h) => h.inking || h.hasCompletedStroke);
  for (const h of Object.values(hands)) clearInk(h);
  if (hasInk) {
    lastLabel = b.key;
    labelCounts[b.key]++;
    labelTotal++;
  } else if (lastLabel !== null && lastLabel !== b.key) {
    labelCounts[lastLabel]--;
    lastLabel = b.key;
    labelCounts[b.key]++;
  }
  emit('label', { label: b.key, hand });
  emit('clear', { hand, reason: 'label' });
  keypad.setHeader(labelTotal);
}
// ───────────────────────────── Predicción y calculadora ─────────────────────────────
// PREDECIR manda un evento predict con el dibujo actual. El servidor ejecuta la ETL y el modelo
// que el grupo subió en /entregas para estas gafas y devuelve la etiqueta en el ACK ("pred").
// Las etiquetas que llegan se van juntando en una cuenta: 1, 2, + y 5 dan 12 + 5 = 17.
const PRED_TIMEOUT_MS = 45000;
const predictor = (() => {
  let pending = null;       // { n, at } de la petición en marcha
  let tokens = [];          // cuenta: ['12', '+', '5']
  let lastResult = null;    // resultado de la última cuenta terminada
  let hideAt = 0;
  const isOp = (t) => OPERATORS.includes(t);
  const text = () => tokens.map((t) => glyph(t)).join(' ');

  function evaluate() {
    if (tokens.length < 3 || isOp(tokens[tokens.length - 1])) return null;
    const vals = [Number(tokens[0])], ops = [];
    for (let k = 1; k < tokens.length; k += 2) {
      const op = tokens[k], v = Number(tokens[k + 1]);
      if (op === '*' || op === '/') {
        if (op === '/' && v === 0) return { error: 'no se puede dividir entre 0' };
        vals[vals.length - 1] = op === '*' ? vals[vals.length - 1] * v : vals[vals.length - 1] / v;
      } else { ops.push(op); vals.push(v); }
    }
    let r = vals[0];
    ops.forEach((op, k) => { r = op === '+' ? r + vals[k + 1] : r - vals[k + 1]; });
    return { value: Math.round(r * 1e6) / 1e6 };
  }
  function show(title, kind = 'ok', note = '') {
    const res = evaluate();
    let big = text();
    if (res && res.value !== undefined) big += ` = ${res.value}`;
    if (res && res.error) note = note || res.error;
    keypad.showPopup({ title, big, note, kind });
    hideAt = performance.now() + 20000;
  }
  function add(label) {
    if (isOp(label)) {
      if (!tokens.length) {
        if (lastResult === null) { show(`El modelo dice: ${glyph(label)}`, 'ok', 'Empieza la cuenta con un número'); return; }
        tokens = [String(lastResult)];
      }
      if (isOp(tokens[tokens.length - 1])) tokens[tokens.length - 1] = label; else tokens.push(label);
    } else if (tokens.length && !isOp(tokens[tokens.length - 1])) {
      tokens[tokens.length - 1] = tokens[tokens.length - 1] === '0' ? label : tokens[tokens.length - 1] + label;
    } else tokens.push(label);
    const res = evaluate();
    if (res && res.value !== undefined) lastResult = res.value;
    show(`El modelo dice: ${glyph(label)}`);
  }
  function request(hand) {
    if (pending) { show('Pensando…', 'wait', 'Todavía estoy con el dibujo anterior'); return; }
    const hasInk = Object.values(hands).some((h) => h.inking || h.hasCompletedStroke);
    if (!hasInk) { show('Antes de predecir', 'error', 'Dibuja algo y después pulsa PREDECIR'); return; }
    if (!net.socket || net.socket.readyState !== WebSocket.OPEN) { show('Sin conexión', 'error', 'Conecta las gafas al servidor para predecir'); return; }
    for (const h of Object.values(hands)) clearInk(h);
    lastLabel = null;
    const ev = emit('predict', { hand });
    emit('clear', { hand, reason: 'predict' });
    pending = { n: ev.n, at: performance.now() };
    show('Pensando…', 'wait');
  }
  function onAck(pred) {
    if (!pending || pred.n !== pending.n || pred.s !== net.sessionId || pred.pensando) return;
    pending = null;
    if (typeof pred.etiqueta === 'string' && LABEL_KEYS.includes(pred.etiqueta)) add(pred.etiqueta);
    else show('No he podido predecir', 'error', pred.error || 'Respuesta desconocida del servidor');
  }
  function resetCalc() { tokens = []; lastResult = null; keypad.showPopup(null); }
  function update() {
    const now = performance.now();
    if (pending && now - pending.at > PRED_TIMEOUT_MS) { pending = null; show('Sin respuesta', 'error', 'El servidor no ha contestado. Prueba otra vez'); }
    if (!pending && hideAt && now > hideAt) { hideAt = 0; keypad.showPopup(null); }
  }
  function reset() { pending = null; resetCalc(); }
  return { request, onAck, resetCalc, update, reset, get tokens() { return tokens.slice(); } };
})();

function radioClick(hand) {
  audio.init(); audio.nextStation();
  emit('music', { hand, station: audio.stationName });
}

// Objetivos del rayo: para el gatillo (botones, radio, chincheta del panel) y para el grip
// (pizarra, botonera, radio y panel). Se rellenan cuando existe el panel (más abajo).
const trigTargets = [...keypad.buttons.flatMap((b) => [b.mesh, b.pad]), ...radio.group.userData.hit];
const KEY_GRACE_MS = 250; // al apretar, el mando da un tirón: vale la tecla apuntada justo antes
const gripTargets = [...board.userData.hit, ...keypad.group.userData.hit, ...radio.group.userData.hit];
const raycaster = new THREE.Raycaster(); raycaster.far = RAY_MAX;
function ownerOf(mesh) {
  let o = mesh; while (o && !o.userData.kind) o = o.parent;
  return o;
}
function isShown(o) { for (; o; o = o.parent) if (!o.visible) return false; return true; }
function castRay(h, targets) {
  raycaster.set(h.rayO, h.rayD);
  const hit = raycaster.intersectObjects(targets, false).find((x) => isShown(x.object)); // el panel puede estar oculto
  return hit ? { mesh: hit.object, point: hit.point, dist: hit.distance, obj: ownerOf(hit.object) } : null;
}
const _box = new THREE.Box3(), _m = new THREE.Matrix4(), _q2 = new THREE.Quaternion(), _v2 = new THREE.Vector3(), _sc = new THREE.Vector3();

// Nada se puede meter bajo el suelo: si la caja del objeto baja de y = 0, se sube lo que falte.
function keepAboveFloor(o) {
  _box.setFromObject(o, true);
  if (_box.min.y >= 0) return false;
  o.position.y -= _box.min.y;
  return true;
}

function tryGrab(h) {
  // 1) cerca de la punta del mando  2) si no, lo que señale el rayo
  let obj = null;
  const near = [...Object.values(objects), ...(isShown(panel.group) ? [panel.group] : [])];
  for (const o of near) { _box.setFromObject(o).expandByScalar(0.05); if (_box.containsPoint(h.tipPos)) { obj = o; break; } }
  if (!obj && h.rayOk) { const hit = castRay(h, gripTargets); if (hit) obj = hit.obj; }
  if (!obj) return;
  for (const o of Object.values(hands)) if (o !== h && o.grab && o.grab.obj === obj) o.grab = null;
  obj.updateMatrixWorld();
  h.grab = { obj, offset: new THREE.Matrix4().copy(h.gripM).invert().multiply(obj.matrixWorld) };
  if (obj === radio.group) radioPhys.vy = 0;
  if (obj === panel.group) panel.setAnchored(true); // al moverlo con el grip se queda fijo donde lo sueltes
  emit('grab', { hand: h.name, obj: obj.userData.kind });
  pulse(h, 0.4, 40);
}
function releaseGrab(h) {
  if (!h.grab) return;
  emit('release', { hand: h.name, obj: h.grab.obj.userData.kind });
  h.grab = null;
}
function followGrab(h) {
  const g = h.grab; if (!g) return;
  _m.multiplyMatrices(h.gripM, g.offset).decompose(_v2, _q2, _sc);
  g.obj.position.copy(_v2);
  if (g.obj === radio.group) g.obj.quaternion.copy(_q2);
  else { // pizarra, botonera y panel: siempre verticales y mirando hacia ti
    g.obj.rotation.set(0, Math.atan2(head.pos.x - _v2.x, head.pos.z - _v2.z), 0);
  }
  keepAboveFloor(g.obj);
}

// ───────────────────────────── Jumpscare ─────────────────────────────
// Imagen y sonido salen de la galería (/shitpost). Sin nada elegido: cara dibujada + grito sintetizado.
const scare = (() => {
  let custom = null, customUrl = null, soundUrl = null;
  const loader = new THREE.TextureLoader();
  function setMedia(imageUrl, sound) {
    soundUrl = sound || null;
    if (imageUrl === customUrl) return;
    customUrl = imageUrl || null;
    if (!customUrl) { custom = null; return; }
    loader.load(customUrl, (t) => {
      if (customUrl !== imageUrl) return; // ya se eligió otra mientras cargaba
      t.colorSpace = THREE.SRGBColorSpace; custom = t;
    }, undefined, () => {});
  }
  const fallback = [0, 1, 2].map((v) => canvasTexture(512, 512, (ctx) => drawFace(ctx, v)));
  const bg = new THREE.Mesh(new THREE.PlaneGeometry(4, 4), new THREE.MeshBasicMaterial({ color: 0x220000, depthTest: false, transparent: true, opacity: 0.92, fog: false }));
  const face = new THREE.Mesh(new THREE.PlaneGeometry(0.62, 0.62), new THREE.MeshBasicMaterial({ depthTest: false, transparent: true, fog: false }));
  bg.renderOrder = 998; face.renderOrder = 999; bg.visible = face.visible = false;
  scene.add(bg, face);
  let t0 = -10, last = -10, remotePending = false;
  // Susto lanzado desde /shitpost: salta en el siguiente fotograma. Es solo visual y sonoro:
  // el envío de telemetría y la tinta siguen igual mientras dura.
  function queueRemote() { remotePending = true; }
  function trigger(now, source) {
    if (now - last < 2) return; last = t0 = now;
    const tex = custom || fallback[Math.floor(Math.random() * fallback.length)];
    face.material.map = tex; face.material.needsUpdate = true;
    const img = tex.image; const ar = img && img.width ? img.width / img.height : 1;
    face.scale.set(ar >= 1 ? 1 : ar, ar >= 1 ? 1 / ar : 1, 1);
    audio.init(); audio.scream(soundUrl);
    for (const h of Object.values(hands)) pulse(h, 1.0, 600);
    emit('jumpscare', source ? { source } : {});
  }
  function update(now) {
    if (remotePending) { remotePending = false; last = -10; trigger(now, 'remote'); }
    const a = now - t0, on = a >= 0 && a < 1.35;
    bg.visible = face.visible = on;
    if (!on) return;
    _fwd.set(0, 0, -1).applyQuaternion(head.quat);
    const z = 0.55 - Math.min(1, a / 0.09) * 0.2;
    face.position.copy(head.pos).addScaledVector(_fwd, z);
    bg.position.copy(head.pos).addScaledVector(_fwd, z + 0.05);
    face.quaternion.copy(head.quat); bg.quaternion.copy(head.quat);
    const shake = a < 0.9 ? 0.012 : 0.004;
    face.position.x += (Math.random() - 0.5) * shake; face.position.y += (Math.random() - 0.5) * shake;
    face.material.opacity = bg.material.opacity = a > 1.1 ? (1.35 - a) / 0.25 : 1;
  }
  return { trigger, update, setMedia, queueRemote };
})();

// Consulta periódica de la galería: jumpscare elegido y canciones de la radio
async function syncGallery() {
  try {
    const r = await fetch('/api/galeria', { cache: 'no-store' });
    if (!r.ok) return;
    const g = await r.json();
    const byId = (list, id) => (Array.isArray(list) ? list.find((x) => x.id === id) : null);
    scare.setMedia(byId(g.scare_images, g.scare_image_id)?.url, byId(g.scare_sounds, g.scare_sound_id)?.url);
    audio.setTracks(g.music);
  } catch (_) { /* sin galería se queda lo que hubiera */ }
}
syncGallery();
setInterval(syncGallery, 5000);
function drawFace(ctx, v) {
  ctx.fillStyle = '#000'; ctx.fillRect(0, 0, 512, 512);
  const g = ctx.createRadialGradient(256, 230, 40, 256, 250, 260); g.addColorStop(0, ['#e9e3d0', '#d6d9c4', '#e2cfc9'][v]); g.addColorStop(1, '#2a1a12');
  ctx.fillStyle = g; ctx.beginPath(); ctx.ellipse(256, 260, 175 + v * 10, 235, 0, 0, 7); ctx.fill();
  ctx.fillStyle = '#000';
  for (const s of [-1, 1]) { ctx.beginPath(); ctx.ellipse(256 + s * 72, 200, 48, 62 + v * 8, s * 0.3, 0, 7); ctx.fill(); }
  ctx.fillStyle = '#ff1a1a'; for (const s of [-1, 1]) { ctx.beginPath(); ctx.arc(256 + s * 72, 206, 9, 0, 7); ctx.fill(); }
  ctx.fillStyle = '#100'; ctx.beginPath(); ctx.ellipse(256, 375, 85 - v * 10, 95, 0, 0, 7); ctx.fill();
  ctx.fillStyle = '#fff'; for (let i = -3; i <= 3; i++) { ctx.beginPath(); ctx.moveTo(256 + i * 22 - 9, 290); ctx.lineTo(256 + i * 22 + 9, 290); ctx.lineTo(256 + i * 22, 330); ctx.fill(); }
  ctx.strokeStyle = 'rgba(120,0,0,.8)'; ctx.lineWidth = 6;
  for (let i = 0; i < 6; i++) { ctx.beginPath(); ctx.moveTo(220 + i * 15, 465); ctx.lineTo(215 + i * 15 + Math.random() * 10, 512); ctx.stroke(); }
}

// ───────────────────────────── Entrada de cada mando ─────────────────────────────
function updateHandInput(h, trigger, squeeze, b3, b4, b5) {
  h.trigger = trigger; h.squeeze = squeeze;
  // Qué hay delante del rayo (para resaltar botones y saber qué hará el gatillo)
  h.hover = h.rayOk && !h.grab ? castRay(h, trigTargets) : null;
  const gripHover = h.rayOk && !h.hover && !h.grab ? castRay(h, gripTargets) : null;
  const nowMs = performance.now();
  const hoverKey = h.hover && h.hover.mesh.userData.button;
  if (hoverKey) { h.lastKey = hoverKey; h.lastKeyT = nowMs; }

  // Gatillo con histéresis: pulsar botón / radio, o empezar/terminar un trazo de tinta
  if (!h.trigDown && trigger > 0.55) {
    h.trigDown = true;
    const key = hoverKey || (!h.hover && !h.grab && h.lastKey && nowMs - h.lastKeyT < KEY_GRACE_MS ? h.lastKey : null);
    if (key) { pressKey(key, h.name); h.busy = true; pulse(h, 0.5, 40); }
    else if (gripHover && gripHover.obj === keypad.group) { h.busy = true; pulse(h, 0.15, 20); } // marco de la botonera: no dibuja
    else if (h.hover && h.hover.obj === radio.group) { radioClick(h.name); h.busy = true; pulse(h, 0.3, 30); }
    else if (h.hover && h.hover.mesh === panel.pin) { panel.setAnchored(!panel.anchored); h.busy = true; pulse(h, 0.3, 30); }
    else {
      lastLabel = null;
      h.inking = true;
      h.ink.push({ p: h.tipPos.clone(), brk: true });
      h.inkDirty = true;
      emit('stroke_start', { hand: h.name, tip: tipCoords(h.tipPos) });
      pulse(h, 0.25, 25);
    }
  } else if (h.trigDown && trigger < 0.35) {
    h.trigDown = false; h.busy = false;
    finishStroke(h);
  }
  if (h.inking) {
    const last = h.ink[h.ink.length - 1];
    if (!last || last.p.distanceTo(h.tipPos) > 0.003) { h.ink.push({ p: h.tipPos.clone(), brk: false }); h.inkDirty = true; }
    if (h.ink.length > INK_MAX) { // borra el trazo más antiguo
      let cut = 1; while (cut < h.ink.length && !h.ink[cut].brk) cut++;
      h.ink.splice(0, cut);
    }
  }
  // Grip: coger y mover pizarra / botonera / radio
  if (!h.sqDown && squeeze > 0.6) { h.sqDown = true; tryGrab(h); }
  else if (h.sqDown && squeeze < 0.4) { h.sqDown = false; releaseGrab(h); }
  followGrab(h);

  if (b4 && !h.prev4) {
    clearInk(h);
    lastLabel = null;
    emit('clear', { hand: h.name, reason: 'button' });
    pulse(h, 0.6, 60);
  }
  if (b5 && !h.prev5) {
    panel.group.visible = !panel.group.visible;
    if (!panel.group.visible) for (const o of Object.values(hands)) if (o.grab && o.grab.obj === panel.group) o.grab = null;
  }
  if (b3 && !h.prev3) scare.trigger(performance.now() / 1000);
  h.prev3 = b3; h.prev4 = b4; h.prev5 = b5;

  // Láser visible si apunta a algo útil o si está agarrando
  const tgt = h.hover || gripHover;
  h.laser.visible = h.rayOk && !!tgt;
  h.dot.visible = h.laser.visible;
  if (h.laser.visible) {
    h.laser.position.copy(h.rayO);
    h.laser.quaternion.setFromUnitVectors(_zNeg, h.rayD);
    h.laser.scale.set(1, 1, tgt.dist);
    h.dot.position.copy(tgt.point);
  }
}
const _zNeg = new THREE.Vector3(0, 0, -1);

function updateHandVisuals(h, now, dt) {
  const vis = h.active;
  h.tip.visible = h.shadow.visible = vis;
  if (vis) {
    h.tip.position.copy(h.tipPos);
    h.shadow.position.set(h.tipPos.x, 0.005, h.tipPos.z);
    const s = 1 + h.trigger * 0.8; h.glow.scale.setScalar(s);
    if (h.lastTip && dt > 0) h.speed = h.speed * 0.8 + 0.2 * (h.tipPos.distanceTo(h.lastTip) / dt);
    h.lastTip = (h.lastTip || new THREE.Vector3()).copy(h.tipPos);
    const last = h.trail[h.trail.length - 1];
    if (!last || last.p.distanceTo(h.tipPos) > 0.0015) h.trail.push({ p: h.tipPos.clone(), t: now, brk: false });
  } else {
    h.lastTip = null;
    finishStroke(h, null);
    h.trigDown = false; h.laser.visible = h.dot.visible = false;
    if (h.grab) releaseGrab(h);
  }
  while (h.trail.length && (now - h.trail[0].t > TRAIL_LIFE || h.trail.length > TRAIL_MAX)) h.trail.shift();
}

// ───────────────────────────── Panel de telemetría (HUD en el mundo) ─────────────────────────────
// Por defecto sigue la vista (abajo a la izquierda). Con el grip se coge y se queda fijo donde lo
// sueltes, como la pizarra o la botonera. La chincheta (gatillo) alterna entre fijo y seguir la vista.
const PANEL_W = 0.56, PANEL_H = PANEL_W * 700 / 1024;
const panel = (() => {
  const c = document.createElement('canvas'); c.width = 1024; c.height = 700;
  const ctx = c.getContext('2d');
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
  const group = new THREE.Group();
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(PANEL_W, PANEL_H),
    new THREE.MeshBasicMaterial({ map: tex, transparent: true, fog: false }));
  group.add(mesh);
  const handle = new THREE.Mesh(new THREE.CapsuleGeometry(0.014, 0.16, 4, 10), new THREE.MeshLambertMaterial({ color: 0x5d6b80 }));
  handle.rotation.z = Math.PI / 2; handle.position.y = PANEL_H / 2 + 0.035; group.add(handle);
  const pinTex = canvasTexture(256, 96, () => {});
  const pin = new THREE.Mesh(new THREE.PlaneGeometry(0.12, 0.045), new THREE.MeshBasicMaterial({ map: pinTex, transparent: true, fog: false }));
  pin.position.set(PANEL_W / 2 - 0.07, PANEL_H / 2 + 0.035, 0.002); group.add(pin);
  group.userData = { kind: 'panel', hit: [mesh, handle, pin] };
  scene.add(group);
  let anchored = false, pinHover = null;
  function drawPin(hover) {
    if (pinHover === hover) return; pinHover = hover;
    const p = pinTex.userData.canvas.getContext('2d');
    p.clearRect(0, 0, 256, 96);
    p.beginPath(); p.roundRect(4, 4, 248, 88, 30);
    p.fillStyle = hover ? '#74c0fc' : anchored ? '#ffa94d' : '#e6ebf3'; p.fill();
    p.fillStyle = '#16213a'; p.textAlign = 'center'; p.textBaseline = 'middle'; p.font = 'bold 34px system-ui';
    p.fillText(anchored ? 'SEGUIR VISTA' : 'FIJAR AQUÍ', 128, 50);
    pinTex.needsUpdate = true;
  }
  function setAnchored(on) {
    if (anchored === on) return;
    anchored = on; pinHover = null; drawPin(false);
    emit('panel', { anchored });
  }
  drawPin(false);
  const fmt = (v) => (v == null ? '  —  ' : (v >= 0 ? ' ' : '') + v.toFixed(2));
  function round(x, y, w, h, r) { ctx.beginPath(); ctx.roundRect(x, y, w, h, r); }
  function bar(x, y, w, v, color) {
    round(x, y, w, 14, 7); ctx.fillStyle = '#e6ebf3'; ctx.fill();
    if (v > 0.01) { round(x, y, Math.max(14, w * v), 14, 7); ctx.fillStyle = color; ctx.fill(); }
  }
  function draw(head) {
    ctx.clearRect(0, 0, 1024, 700);
    round(8, 8, 1008, 684, 36); ctx.fillStyle = 'rgba(255,255,255,0.93)'; ctx.fill();
    ctx.lineWidth = 4; ctx.strokeStyle = '#d3dbe7'; ctx.stroke();
    const open = net.socket && net.socket.readyState === WebSocket.OPEN;
    ctx.fillStyle = '#16213a'; ctx.font = 'bold 50px system-ui,sans-serif'; ctx.textAlign = 'left';
    ctx.fillText(net.id || 'SIN ID', 48, 80);
    ctx.beginPath(); ctx.arc(980 - 24, 64, 14, 0, 7); ctx.fillStyle = open ? '#12a150' : '#d93636'; ctx.fill();
    ctx.font = '30px system-ui'; ctx.fillStyle = '#5d6b80'; ctx.textAlign = 'right';
    ctx.fillText(open ? 'en la nube' : (net.want ? 'reconectando…' : 'sin conexión'), 925, 76);
    ctx.textAlign = 'left';
    // métricas de red
    const m = [['LATENCIA', net.rtt == null ? '—' : `${Math.round(net.rtt)} ms`],
      ['ENVÍO', `${sendHz()} /s`], ['PAQUETES', `${net.acks}`], ['FPS', `${fps}`]];
    m.forEach(([k, v], i) => {
      const x = 48 + i * 240;
      ctx.font = 'bold 22px system-ui'; ctx.fillStyle = '#8391a7'; ctx.fillText(k, x, 140);
      ctx.font = 'bold 40px system-ui'; ctx.fillStyle = '#16213a'; ctx.fillText(v, x, 186);
    });
    // posiciones
    ctx.font = 'bold 22px system-ui'; ctx.fillStyle = '#8391a7';
    ['', 'X', 'Y', 'Z', 'GATILLO', 'VEL.'].forEach((k, i) => ctx.fillText(k, [48, 200, 330, 460, 610, 860][i], 250));
    const rows = [['VISOR', head, '#16213a', null], ['IZQ.', hands.left.active ? hands.left.tipPos : null, '#ff2d78', hands.left],
      ['DER.', hands.right.active ? hands.right.tipPos : null, '#0a84ff', hands.right]];
    rows.forEach(([label, p, color, h], i) => {
      const y = 310 + i * 62;
      ctx.font = 'bold 30px system-ui'; ctx.fillStyle = color; ctx.fillText(label, 48, y);
      ctx.font = '32px ui-monospace,Consolas,monospace'; ctx.fillStyle = p ? '#16213a' : '#a3adbd';
      if (p) [p.x, p.y, p.z].forEach((v, j) => ctx.fillText(fmt(v), 185 + j * 130, y));
      else ctx.fillText('sin tracking', 185, y);
      if (h && h.active) {
        bar(610, y - 20, 210, h.trigger, color);
        ctx.font = '30px ui-monospace,Consolas,monospace'; ctx.fillStyle = '#16213a';
        ctx.fillText(`${h.speed.toFixed(1)}`, 860, y);
      }
    });
    // números y operaciones clasificados
    ctx.font = 'bold 22px system-ui'; ctx.fillStyle = '#8391a7'; ctx.fillText(`CLASIFICADOS: ${labelTotal}`, 48, 505);
    ctx.font = '27px ui-monospace,Consolas,monospace'; ctx.fillStyle = '#16213a';
    ctx.fillText([...'0123456789'].map((k) => `${k}:${labelCounts[k]}`).join('  '), 48, 543);
    ctx.fillText(OPERATORS.map((k) => `${glyph(k)}:${labelCounts[k]}`).join('   '), 48, 578);
    ctx.font = '23px system-ui'; ctx.fillStyle = '#6a7890';
    ctx.fillText('Gatillo: dibujar · apunta a la botonera + gatillo: clasificar · Grip: mover cosas', 48, 622);
    ctx.fillText('A / X: borrar  ·  B / Y: ocultar panel  ·  Grip en el panel: dejarlo fijo', 48, 655);
    ctx.font = '17px system-ui'; ctx.fillStyle = '#b3bccb'; ctx.textAlign = 'right';
    ctx.fillText('no pulses el joystick', 990, 682);
    tex.needsUpdate = true;
  }
  return { group, mesh, handle, pin, draw, drawPin, setAnchored, get anchored() { return anchored; } };
})();
trigTargets.push(panel.pin);
gripTargets.push(panel.mesh, panel.handle);

// ───────────────────────────── Bucle principal ─────────────────────────────
const head = { pos: new THREE.Vector3(0, 1.55, 0.9), quat: new THREE.Quaternion() };
// tapped: la pulsación se guarda hasta el siguiente fotograma (un clic muy rápido no se pierde)
const desk = { tip: new THREE.Vector3(), active: false, down: false, tapped: false, lastMove: -1e9, ray: new THREE.Ray() };
const _fwd = new THREE.Vector3(), _q = new THREE.Quaternion();
let lastTime = 0, lastSend = 0, lastPanel = 0, frames = 0, fps = 0, fpsT = 0, lastEye = new THREE.Vector3(1e9, 0, 0);

function xrUpdate(frame, now) {
  const ref = renderer.xr.getReferenceSpace();
  const session = renderer.xr.getSession();
  const pose = frame.getViewerPose(ref);
  if (pose) {
    const p = pose.transform.position, o = pose.transform.orientation;
    head.pos.set(p.x, p.y, p.z); head.quat.set(o.x, o.y, o.z, o.w);
  }
  for (const h of Object.values(hands)) h.active = false;
  for (const src of session.inputSources) {
    const h = hands[src.handedness];
    if (!h || !src.gripSpace) continue;
    const grip = frame.getPose(src.gripSpace, ref);
    const ray = frame.getPose(src.targetRaySpace, ref);
    if (!grip) continue;
    h.active = true; h.source = src;
    h.body.matrix.fromArray(grip.transform.matrix); h.body.matrixWorldNeedsUpdate = true;
    h.gripM.fromArray(grip.transform.matrix);
    const gp = grip.transform.position, go = grip.transform.orientation;
    // Punta del "pincel": un poco por delante del origen del rayo del mando
    if (ray) {
      const rp = ray.transform.position, ro = ray.transform.orientation;
      _fwd.set(0, 0, -1).applyQuaternion(_q.set(ro.x, ro.y, ro.z, ro.w));
      h.tipPos.set(rp.x, rp.y, rp.z).addScaledVector(_fwd, 0.03);
      h.rayO.set(rp.x, rp.y, rp.z); h.rayD.copy(_fwd); h.rayOk = true;
    } else { h.tipPos.set(gp.x, gp.y, gp.z); h.rayOk = false; }
    h.data = { x: gp.x, y: gp.y, z: gp.z, qx: go.x, qy: go.y, qz: go.z, qw: go.w };
  }
  for (const h of Object.values(hands)) {
    h.body.visible = h.active;
    if (!h.active) {
      h.data = null;
      finishStroke(h, null);
    }
  }
  for (const h of Object.values(hands)) {
    if (!h.active) continue;
    const buttons = h.source.gamepad?.buttons ?? [];
    updateHandInput(h, buttons[0]?.value ?? 0, buttons[1]?.value ?? 0,
      !!buttons[3]?.pressed, !!buttons[4]?.pressed, !!buttons[5]?.pressed);
  }
}

function deskUpdate(now) {
  head.pos.copy(camera.position); head.quat.copy(camera.quaternion);
  const h = hands.right;
  h.active = desk.active && now - desk.lastMove < 4;
  if (h.active) {
    h.tipPos.copy(desk.tip);
    h.rayO.copy(desk.ray.origin); h.rayD.copy(desk.ray.direction); h.rayOk = true;
    h.data = { x: desk.tip.x, y: desk.tip.y - 0.04, z: desk.tip.z + 0.06, qx: 0, qy: 0, qz: 0, qw: 1 };
    updateHandInput(h, desk.down || desk.tapped ? 1 : 0, 0, false, false, false);
    h.laser.visible = false; // en el escritorio el "rayo" es el propio ratón
  } else h.data = null;
  desk.tapped = false;
  hands.left.active = false; hands.left.data = null;
  for (const hh of Object.values(hands)) hh.body.visible = false;
}

function placePanel(dt, inXR) {
  if (panel.anchored) return; // fijado: se queda donde lo dejaste (o lo mueve el grip)
  const p = panel.group;
  if (!inXR) { p.position.set(-0.62, 1.12, -0.55); p.lookAt(camera.position); return; }
  _fwd.set(0, 0, -1).applyQuaternion(head.quat); _fwd.y = 0;
  if (_fwd.lengthSq() < 1e-6) _fwd.set(0, 0, -1);
  _fwd.normalize();
  const target = _e.copy(head.pos).addScaledVector(_fwd, 0.95);
  target.x += _fwd.z * 0.32; target.z -= _fwd.x * 0.32; // un poco a la izquierda
  target.y = head.pos.y - 0.38;
  p.position.lerp(target, 1 - Math.exp(-dt * 2.5));
  p.lookAt(head.pos);
}

function updateRadio(dt) {
  const r = radio.group;
  const held = Object.values(hands).some((h) => h.grab && h.grab.obj === r);
  if (!held && r.position.y > RADIO_HALF_H + 1e-4) { // cae al suelo al soltarla
    radioPhys.vy -= 9.8 * dt; r.position.y = Math.max(RADIO_HALF_H, r.position.y + radioPhys.vy * dt);
    if (r.position.y === RADIO_HALF_H) radioPhys.vy = 0;
  }
  if (!held && r.position.y <= RADIO_HALF_H + 0.02) { // al apoyarse se endereza
    _e.set(0, 0, 1).applyQuaternion(r.quaternion);
    _q.setFromEuler(new THREE.Euler(0, Math.atan2(_e.x, _e.z), 0));
    r.quaternion.slerp(_q, Math.min(1, dt * 10));
  }
  if (!held && keepAboveFloor(r)) radioPhys.vy = 0; // inclinada, una esquina no debe atravesar el suelo
  audio.setRadioPos(r.position);
}

const pose7 = (o) => ({ x: r5(o.position.x), y: r5(o.position.y), z: r5(o.position.z),
  qx: r5(o.quaternion.x), qy: r5(o.quaternion.y), qz: r5(o.quaternion.z), qw: r5(o.quaternion.w) });

renderer.setAnimationLoop((time, frame) => {
  const now = time / 1000, dt = Math.min(0.1, now - lastTime); lastTime = now;
  const inXR = renderer.xr.isPresenting && !!frame;
  if (inXR) xrUpdate(frame, now); else deskUpdate(now);

  for (const h of Object.values(hands)) {
    updateHandVisuals(h, now, dt);
    const fade = (pt) => Math.pow(Math.max(0, 1 - (now - pt.t) / TRAIL_LIFE), 1.4);
    h.trailRib.build(h.trail, head.pos, fade, (pt) => 0.004 + 0.009 * fade(pt));
    h.halo.build(h.trail, head.pos, fade, (pt) => 0.006 + 0.03 * fade(pt));
  }
  // La tinta solo se recalcula si cambia o si te has movido (ahorra trabajo en la Quest)
  const moved = lastEye.distanceToSquared(head.pos) > 0.0004;
  for (const h of Object.values(hands)) {
    if (h.inkDirty || moved) { h.inkRib.build(h.ink, head.pos, () => 1, () => 0.0055); h.inkDirty = false; }
  }
  if (moved) lastEye.copy(head.pos);

  // Botones resaltados por cualquiera de los dos rayos
  const hovered = new Set(Object.values(hands).map((h) => h.active && h.hover && h.hover.mesh.userData.button).filter(Boolean));
  if (!inXR && desk.hoverBtn) hovered.add(desk.hoverBtn);
  for (const b of keypad.buttons) keypad.setHover(b, hovered.has(b));
  panel.drawPin(Object.values(hands).some((h) => h.active && h.hover && h.hover.mesh === panel.pin) || (!inXR && !!desk.hoverPin));
  keypad.update(now);
  updateRadio(dt);
  audio.setListener(head.pos, head.quat);
  room.update(now, head.pos);
  placePanel(dt, inXR);
  scare.update(now);
  predictor.update();

  frames++; if (now - fpsT >= 1) { fps = frames; frames = 0; fpsT = now; }
  if (now - lastPanel > 0.12 && panel.group.visible) { lastPanel = now; panel.draw(head.pos); }

  const drawing = hands.left.inking || hands.right.inking;
  const interval = drawing ? SEND_DRAW_MS : SEND_IDLE_MS;
  if (time - lastSend >= interval || evq.length) {
    const simActive = !inXR && hands.right.active;
    if (inXR || simActive || evq.length) {
      const controllers = {};
      for (const h of Object.values(hands)) if (h.data) {
        const d = h.data;
        controllers[h.name] = { x: r5(d.x), y: r5(d.y), z: r5(d.z), qx: r5(d.qx), qy: r5(d.qy), qz: r5(d.qz), qw: r5(d.qw),
          tx: r5(h.tipPos.x), ty: r5(h.tipPos.y), tz: r5(h.tipPos.z),
          trigger: r5(h.trigger), squeeze: r5(h.squeeze), ink: h.inking, speed: r5(h.speed) };
      }
      const events = evq.slice(0, EVENTS_PER_PACKET);
      const ok = sendPacket({
        t: Math.round(performance.now() * 10) / 10,
        seq: net.seq + 1,
        session_id: net.sessionId,
        head: { x: r5(head.pos.x), y: r5(head.pos.y), z: r5(head.pos.z), qx: r5(head.quat.x), qy: r5(head.quat.y), qz: r5(head.quat.z), qw: r5(head.quat.w) },
        controllers,
        events,
        objs: { board: pose7(board), keypad: pose7(keypad.group), radio: pose7(radio.group) },
        stats: { mode: inXR ? 'xr' : 'sim', fps, hz: sendHz(), rtt: net.rtt == null ? null : Math.round(net.rtt),
          clears: { left: hands.left.clears, right: hands.right.clears },
          labels: labelTotal, label_counts: labelCounts, radio: audio.stationName },
      });
      if (ok) { net.seq++; evq.splice(0, events.length); }
    }
    // reloj de envío estable (≈60/s reales aunque la gafa pinte a 72/90 fps)
    lastSend = Math.max(lastSend + interval, time - interval);
  }
  renderer.render(scene, camera);
});

// ───────────────────────────── Escritorio: ratón / dedo ─────────────────────────────
const deskRay = new THREE.Raycaster(), ndc = new THREE.Vector2();
const drawPlane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0.7); // plano z = -0.7
function pointer(e) {
  const r = canvas.getBoundingClientRect();
  ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  deskRay.setFromCamera(ndc, camera);
  desk.ray.copy(deskRay.ray);
  const hit = deskRay.intersectObjects(trigTargets, false).find((x) => isShown(x.object));
  desk.hoverBtn = hit && hit.object.userData.button;
  desk.hoverRadio = hit && ownerOf(hit.object) === radio.group;
  desk.hoverPin = hit && hit.object === panel.pin;
  canvas.style.cursor = desk.hoverBtn || desk.hoverRadio || desk.hoverPin ? 'pointer' : 'crosshair';
  if (deskRay.ray.intersectPlane(drawPlane, desk.tip)) { desk.active = true; desk.lastMove = performance.now() / 1000; }
}
canvas.addEventListener('pointermove', pointer);
canvas.addEventListener('pointerdown', (e) => {
  audio.init();
  try { canvas.setPointerCapture(e.pointerId); } catch (_) {}
  pointer(e); desk.down = desk.tapped = true;
});
canvas.addEventListener('pointerup', () => { desk.down = false; });
canvas.addEventListener('pointerleave', () => { desk.down = false; desk.hoverBtn = null; });
window.addEventListener('keydown', (e) => {
  if (e.repeat || e.target.tagName === 'INPUT') return;
  if (e.key === 'c' || e.key === 'C') { clearAll('keyboard', 'right'); }
  if (e.key === 'Enter' || e.key === '?' || e.key === 'p' || e.key === 'P') { e.preventDefault(); audio.init(); pressKey(keypad.buttons.find((x) => x.key === 'PREDECIR'), 'right'); }
  if (e.key === 'n' || e.key === 'N') pressKey(keypad.buttons.find((x) => x.key === 'C'), 'right');
  // 0-9 y + - * / (también x para multiplicar) clasifican como la botonera
  const key = e.key === 'x' || e.key === 'X' ? '*' : e.key;
  const b = LABEL_KEYS.includes(key) && keypad.buttons.find((x) => x.key === key);
  if (b) { e.preventDefault(); audio.init(); pressKey(b, 'right'); }
  if (e.key === 'r' || e.key === 'R') radioClick('right');
  if (e.key === 'j' || e.key === 'J') scare.trigger(performance.now() / 1000);
});

function resize() {
  if (renderer.xr.isPresenting) return;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w || !h) return;
  renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(canvas); resize();

// ───────────────────────────── Botones de la página ─────────────────────────────
async function enterVR() {
  audio.init(); // el audio solo puede arrancar tras un gesto del usuario
  try {
    const session = await navigator.xr.requestSession('immersive-vr', { optionalFeatures: ['local-floor', 'bounded-floor'] });
    session.addEventListener('end', () => { $('vrButton').disabled = false; $('vrButton').textContent = 'ENTRAR EN VR'; resize(); });
    await renderer.xr.setSession(session);
    $('vrButton').textContent = 'EN VR…'; $('vrButton').disabled = true;
  } catch (e) { alert('No se pudo entrar en VR: ' + e.message); console.error(e); }
}

async function checkXR() {
  const el = $('xrStatus');
  if (!navigator.xr) { el.textContent = 'no disponible (modo simulador)'; el.className = 'warn'; return; }
  try {
    const ok = await navigator.xr.isSessionSupported('immersive-vr');
    el.textContent = ok ? 'LISTO' : 'no soportado (modo simulador)'; el.className = ok ? 'ok' : 'warn';
    $('vrButton').disabled = !ok;
  } catch (_) { el.textContent = 'error comprobando WebXR'; el.className = 'bad'; }
}

try { const saved = localStorage.getItem('quest_device_id'); if (saved) $('deviceId').value = saved; } catch (_) {}
$('connectButton').addEventListener('click', connectDevice);
$('vrButton').addEventListener('click', enterVR);
setInterval(() => {
  $('acks').textContent = net.acks;
  $('rtt').textContent = net.rtt == null ? '—' : `${Math.round(net.rtt)} ms`;
  $('hz').textContent = `${sendHz()} paquetes/s`;
}, 250);
checkXR();
window.__xrReady = true;
window.xrLab = { hands, net, desk, head, evq, keypad, audio, radio, panel, labelCounts, predictor }; // para curiosear desde la consola del navegador
