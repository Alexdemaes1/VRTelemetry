// XR DATA LAB v3 — cliente de la gafa (y simulador de escritorio).
// Sala blanca "infinita" + estelas de luz + tinta en el aire + panel de telemetría.
// Todo el render ocurre en la propia Quest: el servidor solo recibe ~20 paquetes/s.
import * as THREE from 'three';

const $ = (id) => document.getElementById(id);
const SEND_MS = 50;            // 20 paquetes por segundo hacia la nube
const TRAIL_LIFE = 1.4;        // segundos que tarda en desvanecerse la estela
const TRAIL_MAX = 260;         // puntos máximos de la estela por mando
const INK_MAX = 6000;          // puntos máximos de tinta por mando (luego se borra lo más antiguo)
const ID_RE = /^[A-Za-z0-9_-]{1,20}$/;
const HAND_COLORS = { right: new THREE.Color('#0a84ff'), left: new THREE.Color('#ff2d78') };
const BG = 0xf3f5f9;

// ───────────────────────────── Red (WebSocket) ─────────────────────────────
const net = { socket: null, id: '', want: false, acks: 0, rtt: null, sentTimes: [], retry: null };

function setStatus(text, cls) { const el = $('wsStatus'); el.textContent = text; el.className = cls; }

function openSocket() {
  if (net.socket) { net.socket.onclose = null; try { net.socket.close(); } catch (_) {} }
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/ws?device_id=${encodeURIComponent(net.id)}`);
  net.socket = ws;
  setStatus('CONECTANDO…', 'warn');
  ws.onopen = () => setStatus('CONECTADA', 'ok');
  ws.onmessage = (e) => {
    let d; try { d = JSON.parse(e.data); } catch (_) { return; }
    if (d.ack === undefined) return;
    net.acks = d.ack;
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
  net.id = id; net.want = true; net.acks = 0; net.rtt = null;
  $('activeDevice').textContent = id;
  openSocket();
}

function sendPacket(packet) {
  const ws = net.socket;
  if (!ws || ws.readyState !== WebSocket.OPEN || ws.bufferedAmount > 65536) return;
  ws.send(JSON.stringify(packet));
  const now = performance.now();
  net.sentTimes.push(now);
  while (net.sentTimes.length && now - net.sentTimes[0] > 1000) net.sentTimes.shift();
}
const sendHz = () => net.sentTimes.length;

// ───────────────────────────── Escena ─────────────────────────────
const canvas = $('preview');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.xr.enabled = true;
renderer.xr.setReferenceSpaceType('local-floor');
if (renderer.xr.setFoveation) renderer.xr.setFoveation(0.5);

const scene = new THREE.Scene();
scene.background = new THREE.Color(BG);
scene.fog = new THREE.Fog(BG, 5, 30);

const camera = new THREE.PerspectiveCamera(60, 1, 0.03, 100);
camera.position.set(0, 1.55, 0.9);
camera.lookAt(0, 1.3, -0.7);

scene.add(new THREE.HemisphereLight(0xffffff, 0xdfe5ee, 1.1));
const sun = new THREE.DirectionalLight(0xffffff, 0.7); sun.position.set(2, 5, 3); scene.add(sun);

// Suelo blanco que se funde con el horizonte (niebla) → sensación de sala infinita
const floor = new THREE.Mesh(new THREE.PlaneGeometry(200, 200), new THREE.MeshBasicMaterial({ color: 0xfbfcfe }));
floor.rotation.x = -Math.PI / 2; scene.add(floor);
const grid = new THREE.GridHelper(80, 80, 0xc3cddb, 0xdbe2ec); grid.position.y = 0.002; scene.add(grid);
const fineGrid = new THREE.GridHelper(4, 16, 0xd3dbe6, 0xe4e9f0); fineGrid.position.y = 0.003; scene.add(fineGrid);
const ring = new THREE.Mesh(new THREE.RingGeometry(0.97, 1.0, 96), new THREE.MeshBasicMaterial({ color: 0x9fc7ff }));
ring.rotation.x = -Math.PI / 2; ring.position.y = 0.004; scene.add(ring);

function textTexture(lines, w = 1024, h = 256) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const ctx = c.getContext('2d');
  for (const [txt, font, color, y] of lines) { ctx.font = font; ctx.fillStyle = color; ctx.textAlign = 'center'; ctx.fillText(txt, w / 2, y); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
}
function textPlane(lines, width, w, h) {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(width, width * h / w),
    new THREE.MeshBasicMaterial({ map: textTexture(lines, w, h), transparent: true, fog: false, depthWrite: false }));
  return m;
}

// Título flotando a lo lejos
const title = textPlane([
  ['XR DATA LAB', 'bold 170px system-ui,sans-serif', '#1b2740', 180],
  ['telemetría en tiempo real · dibuja en el aire', '56px system-ui,sans-serif', '#6a7890', 270],
], 6, 1600, 320);
title.position.set(0, 2.7, -7); scene.add(title);

// Ejes del sistema de coordenadas en el origen (lo que miden los datos)
function axis(dir, color, label) {
  const len = 0.35;
  const m = new THREE.Mesh(new THREE.BoxGeometry(...dir.map((v) => (v ? len : 0.008))), new THREE.MeshBasicMaterial({ color }));
  m.position.set(...dir.map((v) => v * len / 2)); m.position.y += 0.006; scene.add(m);
  const t = textPlane([[label, 'bold 200px system-ui', '#' + new THREE.Color(color).getHexString(), 200]], 0.12, 256, 256);
  t.position.set(...dir.map((v) => v * (len + 0.07))); t.position.y += 0.06; scene.add(t);
  return t;
}
const axisLabels = [axis([1, 0, 0], 0xe5484d, 'X'), axis([0, 1, 0], 0x30a46c, 'Y'), axis([0, 0, 1], 0x3e63dd, 'Z')];

// Partículas suaves flotando: dan profundidad a la sala vacía (coste casi nulo)
{
  const n = 260, p = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const r = 1.5 + Math.random() * 9, a = Math.random() * Math.PI * 2;
    p[i * 3] = Math.cos(a) * r; p[i * 3 + 1] = 0.3 + Math.random() * 3.5; p[i * 3 + 2] = Math.sin(a) * r;
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(p, 3));
  var motes = new THREE.Points(g, new THREE.PointsMaterial({ color: 0x8fb4ff, size: 0.03, transparent: true, opacity: 0.55 }));
  scene.add(motes);
}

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

  return {
    name, color, body, tip, glow, shadow,
    halo: new Ribbon(TRAIL_MAX, color, 0.16),
    trailRib: new Ribbon(TRAIL_MAX, color, 0.9),
    inkRib: new Ribbon(INK_MAX, color.clone().multiplyScalar(0.8), 1),
    trail: [], ink: [], inkDirty: true, inking: false,
    active: false, data: null, tipPos: new THREE.Vector3(), lastTip: null, speed: 0,
    trigger: 0, squeeze: 0, prev4: false, prev5: false, clears: 0, source: null,
  };
}
const hands = { left: makeHand('left'), right: makeHand('right') };

function clearInk(h) { h.ink.length = 0; h.inkDirty = true; h.clears++; }
function pulse(h, intensity, ms) {
  try { const a = h.source && h.source.gamepad && h.source.gamepad.hapticActuators; if (a && a[0]) a[0].pulse(intensity, ms); } catch (_) {}
}

function updateHandInput(h, now, trigger, squeeze, b4, b5) {
  h.trigger = trigger; h.squeeze = squeeze;
  // Gatillo con histéresis para empezar/terminar un trazo de tinta
  if (!h.inking && trigger > 0.55) { h.inking = true; h.ink.push({ p: h.tipPos.clone(), brk: true }); h.inkDirty = true; pulse(h, 0.25, 25); }
  else if (h.inking && trigger < 0.35) h.inking = false;
  if (h.inking) {
    const last = h.ink[h.ink.length - 1];
    if (!last || last.p.distanceTo(h.tipPos) > 0.003) { h.ink.push({ p: h.tipPos.clone(), brk: false }); h.inkDirty = true; }
    if (h.ink.length > INK_MAX) { // borra el trazo más antiguo
      let cut = 1; while (cut < h.ink.length && !h.ink[cut].brk) cut++;
      h.ink.splice(0, cut);
    }
  }
  if (b4 && !h.prev4) { clearInk(h); pulse(h, 0.6, 60); }
  if (b5 && !h.prev5) panel.mesh.visible = !panel.mesh.visible;
  h.prev4 = b4; h.prev5 = b5;
}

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
    h.lastTip = null; h.inking = false;
  }
  while (h.trail.length && (now - h.trail[0].t > TRAIL_LIFE || h.trail.length > TRAIL_MAX)) h.trail.shift();
}

// ───────────────────────────── Panel de telemetría (HUD en el mundo) ─────────────────────────────
const panel = (() => {
  const c = document.createElement('canvas'); c.width = 1024; c.height = 640;
  const ctx = c.getContext('2d');
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(0.56, 0.35),
    new THREE.MeshBasicMaterial({ map: tex, transparent: true, fog: false }));
  scene.add(mesh);
  const fmt = (v) => (v == null ? '  —  ' : (v >= 0 ? ' ' : '') + v.toFixed(2));
  function round(x, y, w, h, r) { ctx.beginPath(); ctx.roundRect(x, y, w, h, r); }
  function bar(x, y, w, v, color) {
    round(x, y, w, 14, 7); ctx.fillStyle = '#e6ebf3'; ctx.fill();
    if (v > 0.01) { round(x, y, Math.max(14, w * v), 14, 7); ctx.fillStyle = color; ctx.fill(); }
  }
  function draw(head) {
    ctx.clearRect(0, 0, 1024, 640);
    round(8, 8, 1008, 624, 36); ctx.fillStyle = 'rgba(255,255,255,0.93)'; ctx.fill();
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
    ctx.font = '25px system-ui'; ctx.fillStyle = '#6a7890';
    ctx.fillText('Gatillo: dibujar   ·   A / X: borrar   ·   B / Y: ocultar panel', 48, 590);
    tex.needsUpdate = true;
  }
  return { mesh, draw };
})();

// ───────────────────────────── Bucle principal ─────────────────────────────
const head = { pos: new THREE.Vector3(0, 1.55, 0.9), quat: new THREE.Quaternion() };
const desk = { tip: new THREE.Vector3(), active: false, down: false, lastMove: -1e9 };
const _fwd = new THREE.Vector3(), _tmpM = new THREE.Matrix4(), _q = new THREE.Quaternion();
let lastTime = 0, lastSend = 0, lastPanel = 0, frames = 0, fps = 0, fpsT = 0, lastEye = new THREE.Vector3(1e9, 0, 0);

function xrUpdate(frame, now) {
  const ref = renderer.xr.getReferenceSpace();
  const session = renderer.xr.getSession();
  const pose = frame.getViewerPose(ref);
  if (pose) {
    const p = pose.transform.position, o = pose.transform.orientation;
    head.pos.set(p.x, p.y, p.z); head.quat.set(o.x, o.y, o.z, o.w);
  }
  const seen = { left: false, right: false };
  for (const src of session.inputSources) {
    const h = hands[src.handedness];
    if (!h || !src.gripSpace) continue;
    const grip = frame.getPose(src.gripSpace, ref);
    const ray = frame.getPose(src.targetRaySpace, ref);
    if (!grip) continue;
    seen[src.handedness] = true; h.active = true; h.source = src;
    h.body.matrix.fromArray(grip.transform.matrix); h.body.matrixWorldNeedsUpdate = true;
    const gp = grip.transform.position, go = grip.transform.orientation;
    let trigger = 0, squeeze = 0, b4 = false, b5 = false;
    const pad = src.gamepad;
    if (pad) {
      trigger = pad.buttons[0] ? pad.buttons[0].value : 0;
      squeeze = pad.buttons[1] ? pad.buttons[1].value : 0;
      b4 = !!(pad.buttons[4] && pad.buttons[4].pressed);
      b5 = !!(pad.buttons[5] && pad.buttons[5].pressed);
    }
    // Punta del "pincel": un poco por delante del origen del rayo del mando
    if (ray) {
      const rp = ray.transform.position, ro = ray.transform.orientation;
      _fwd.set(0, 0, -1).applyQuaternion(_q.set(ro.x, ro.y, ro.z, ro.w));
      h.tipPos.set(rp.x, rp.y, rp.z).addScaledVector(_fwd, 0.03);
    } else h.tipPos.set(gp.x, gp.y, gp.z);
    h.data = { x: gp.x, y: gp.y, z: gp.z, qx: go.x, qy: go.y, qz: go.z, qw: go.w };
    updateHandInput(h, now, trigger, squeeze, b4, b5);
  }
  for (const k of ['left', 'right']) if (!seen[k]) { hands[k].active = false; hands[k].data = null; }
  for (const h of Object.values(hands)) h.body.visible = h.active;
}

function deskUpdate(now) {
  head.pos.copy(camera.position); head.quat.copy(camera.quaternion);
  const h = hands.right;
  h.active = desk.active && now - desk.lastMove < 4;
  if (h.active) {
    h.tipPos.copy(desk.tip);
    h.data = { x: desk.tip.x, y: desk.tip.y - 0.04, z: desk.tip.z + 0.06, qx: 0, qy: 0, qz: 0, qw: 1 };
    updateHandInput(h, now, desk.down ? 1 : 0, 0, false, false);
  } else h.data = null;
  hands.left.active = false; hands.left.data = null;
  for (const hh of Object.values(hands)) hh.body.visible = false;
}

function placePanel(dt, inXR) {
  if (!inXR) { panel.mesh.position.set(-0.62, 1.12, -0.55); panel.mesh.lookAt(camera.position); return; }
  _fwd.set(0, 0, -1).applyQuaternion(head.quat); _fwd.y = 0;
  if (_fwd.lengthSq() < 1e-6) _fwd.set(0, 0, -1);
  _fwd.normalize();
  const target = _e.copy(head.pos).addScaledVector(_fwd, 0.95);
  target.x += _fwd.z * 0.32; target.z -= _fwd.x * 0.32; // un poco a la izquierda
  target.y = head.pos.y - 0.38;
  panel.mesh.position.lerp(target, 1 - Math.exp(-dt * 2.5));
  panel.mesh.lookAt(head.pos);
}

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

  motes.rotation.y = now * 0.012;
  axisLabels.forEach((l) => l.lookAt(head.pos));
  placePanel(dt, inXR);

  frames++; if (now - fpsT >= 1) { fps = frames; frames = 0; fpsT = now; }
  if (now - lastPanel > 0.12 && panel.mesh.visible) { lastPanel = now; panel.draw(head.pos); }

  if (time - lastSend >= SEND_MS) {
    lastSend = time;
    const simActive = !inXR && hands.right.active;
    if (inXR || simActive) {
      const controllers = {};
      for (const h of Object.values(hands)) if (h.data) {
        controllers[h.name] = { ...h.data, tx: h.tipPos.x, ty: h.tipPos.y, tz: h.tipPos.z,
          trigger: h.trigger, squeeze: h.squeeze, ink: h.inking, speed: h.speed };
      }
      sendPacket({
        t: performance.now(),
        head: { x: head.pos.x, y: head.pos.y, z: head.pos.z, qx: head.quat.x, qy: head.quat.y, qz: head.quat.z, qw: head.quat.w },
        controllers,
        stats: { mode: inXR ? 'xr' : 'sim', fps, hz: sendHz(), rtt: net.rtt == null ? null : Math.round(net.rtt),
          clears: { left: hands.left.clears, right: hands.right.clears } },
      });
    }
  }
  renderer.render(scene, camera);
});

// ───────────────────────────── Escritorio: ratón / dedo ─────────────────────────────
const raycaster = new THREE.Raycaster(), ndc = new THREE.Vector2();
const drawPlane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0.7); // plano z = -0.7
function pointer(e) {
  const r = canvas.getBoundingClientRect();
  ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  raycaster.setFromCamera(ndc, camera);
  if (raycaster.ray.intersectPlane(drawPlane, desk.tip)) { desk.active = true; desk.lastMove = performance.now() / 1000; }
}
canvas.addEventListener('pointermove', pointer);
canvas.addEventListener('pointerdown', (e) => {
  try { canvas.setPointerCapture(e.pointerId); } catch (_) {}
  pointer(e); desk.down = true;
});
canvas.addEventListener('pointerup', () => { desk.down = false; });
canvas.addEventListener('pointerleave', () => { desk.down = false; });
window.addEventListener('keydown', (e) => { if (e.key === 'c' || e.key === 'C') { clearInk(hands.right); clearInk(hands.left); } });

function resize() {
  if (renderer.xr.isPresenting) return;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w || !h) return;
  renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(canvas); resize();

// ───────────────────────────── Botones de la página ─────────────────────────────
async function enterVR() {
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
window.xrLab = { hands, net, desk, head }; // para curiosear desde la consola del navegador
