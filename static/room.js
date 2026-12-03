// XR DATA LAB v5 — piezas de la sala compartidas por la gafa (xr.js) y el dashboard.
// Sala cálida con paredes bajas, plantas, carteles, pizarra de referencia, botonera 0-9 / + − × ÷ y radio.
import * as THREE from 'three';

export const BG = 0xf4f1ec;

// ───────────────────────────── utilidades de texto ─────────────────────────────
export function canvasTexture(w, h, draw) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  t.userData.canvas = c;
  return t;
}
export function textTexture(lines, w = 1024, h = 256) {
  return canvasTexture(w, h, (ctx) => {
    for (const [txt, font, color, y] of lines) { ctx.font = font; ctx.fillStyle = color; ctx.textAlign = 'center'; ctx.fillText(txt, w / 2, y); }
  });
}
export function textPlane(lines, width, w, h) {
  return new THREE.Mesh(new THREE.PlaneGeometry(width, width * h / w),
    new THREE.MeshBasicMaterial({ map: textTexture(lines, w, h), transparent: true, fog: false, depthWrite: false }));
}
function rr(ctx, x, y, w, h, r) { ctx.beginPath(); ctx.roundRect(x, y, w, h, r); }

// ───────────────────────────── sala ─────────────────────────────
export function buildRoom(scene) {
  scene.background = new THREE.Color(BG);
  scene.fog = new THREE.Fog(BG, 6, 34);
  scene.add(new THREE.HemisphereLight(0xfffaf2, 0xe2dccf, 1.15));
  const sun = new THREE.DirectionalLight(0xfff1dc, 0.75); sun.position.set(3, 6, 2); scene.add(sun);

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(200, 200), new THREE.MeshBasicMaterial({ color: 0xfaf8f4 }));
  floor.rotation.x = -Math.PI / 2; scene.add(floor);
  const grid = new THREE.GridHelper(80, 80, 0xd6cfc2, 0xe6e0d6); grid.position.y = 0.002; scene.add(grid);
  const fine = new THREE.GridHelper(4, 16, 0xd9d2c6, 0xe9e4db); fine.position.y = 0.003; scene.add(fine);
  const rug = new THREE.Mesh(new THREE.CircleGeometry(1.6, 64), new THREE.MeshBasicMaterial({ color: 0xece5f7, transparent: true, opacity: 0.55, depthWrite: false }));
  rug.rotation.x = -Math.PI / 2; rug.position.y = 0.0025; scene.add(rug);
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.97, 1.0, 96), new THREE.MeshBasicMaterial({ color: 0x9fc7ff }));
  ring.rotation.x = -Math.PI / 2; ring.position.y = 0.004; scene.add(ring);

  // Título flotando a lo lejos
  const title = textPlane([
    ['XR DATA LAB', 'bold 170px system-ui,sans-serif', '#2a2238', 180],
    ['escribe un número en el aire · clasifícalo · repite', '52px system-ui,sans-serif', '#7a6f8a', 270],
  ], 6, 1600, 320);
  title.position.set(0, 2.9, -9.5); scene.add(title);

  // Ejes del sistema de coordenadas (lo que miden los datos)
  const axisLabels = [];
  for (const [dir, color, label] of [[[1, 0, 0], 0xe5484d, 'X'], [[0, 1, 0], 0x30a46c, 'Y'], [[0, 0, 1], 0x3e63dd, 'Z']]) {
    const len = 0.35;
    const m = new THREE.Mesh(new THREE.BoxGeometry(...dir.map((v) => (v ? len : 0.008))), new THREE.MeshBasicMaterial({ color }));
    m.position.set(...dir.map((v) => v * len / 2)); m.position.y += 0.006; scene.add(m);
    const t = textPlane([[label, 'bold 200px system-ui', '#' + new THREE.Color(color).getHexString(), 200]], 0.12, 256, 256);
    t.position.set(...dir.map((v) => v * (len + 0.07))); t.position.y += 0.06; scene.add(t);
    axisLabels.push(t);
  }

  // Paredes bajas en anillo (con un hueco detrás del usuario… por si alguien mira lejos)
  const wallMat = new THREE.MeshLambertMaterial({ color: 0xebe4d8 });
  const capMat = new THREE.MeshLambertMaterial({ color: 0xc9b9e8 });
  const R = 11, N = 18;
  const wallGeo = new THREE.BoxGeometry(3.3, 2.4, 0.18), capGeo = new THREE.BoxGeometry(3.3, 0.08, 0.24);
  const wallAt = [];
  for (let i = 0; i < N; i++) {
    const a = (i / N) * Math.PI * 2;                 // a = 0 → delante (-Z)
    if (Math.abs(Math.sin(a / 2)) > 0.985) continue; // hueco detrás (+Z)
    const x = Math.sin(a) * R, z = -Math.cos(a) * R;
    const w = new THREE.Mesh(wallGeo, wallMat); w.position.set(x, 1.2, z); w.lookAt(0, 1.2, 0); scene.add(w);
    const c = new THREE.Mesh(capGeo, capMat); c.position.set(x, 2.42, z); c.lookAt(0, 2.42, 0); scene.add(c);
    wallAt.push({ a, x, z });
  }
  // Carteles colgados en algunas paredes
  const labPoster = canvasTexture(PW, PH, drawPosterLab);
  const refreshLabPoster = makeLabPosterRefresh(labPoster);
  const posters = [posterDigits(), labPoster, posterLofi(), posterData(), posterKeep()];
  const slots = [-3, 3, -6, 6, 1];
  posters.forEach((tex, i) => {
    const a = (slots[i] / N) * Math.PI * 2;
    const p = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 2.1), new THREE.MeshBasicMaterial({ map: tex }));
    if (slots[i] === 3) p.name = 'workshopPoster';
    p.position.set(Math.sin(a) * (R - 0.11), 1.35, -Math.cos(a) * (R - 0.11)); p.lookAt(0, 1.35, 0); scene.add(p);
  });

  // Plantas low-poly
  const potMat = new THREE.MeshLambertMaterial({ color: 0xd88b62 }), leafMat = new THREE.MeshLambertMaterial({ color: 0x5fae7b, flatShading: true });
  for (const [x, z, s] of [[-3.2, -3.5, 1], [3.6, -3.1, 1.2], [-4.4, 1.8, 0.9], [4.2, 2.4, 1.1], [-1.9, 4.6, 0.8], [2.2, -6.5, 1.3]]) {
    const g = new THREE.Group();
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.2, 0.15, 0.36, 10), potMat); pot.position.y = 0.18; g.add(pot);
    const l1 = new THREE.Mesh(new THREE.IcosahedronGeometry(0.34, 0), leafMat); l1.position.y = 0.62; g.add(l1);
    const l2 = new THREE.Mesh(new THREE.IcosahedronGeometry(0.24, 0), leafMat); l2.position.set(0.12, 0.92, 0.05); g.add(l2);
    g.position.set(x, 0, z); g.scale.setScalar(s); g.rotation.y = x * 3; scene.add(g);
  }

  // Póster escondido muy lejos, detrás del usuario (fuera de la sala, por el hueco)
  const mj = new THREE.Group();
  const mjMat = new THREE.MeshBasicMaterial({ map: posterMoonBike(), fog: false });
  const mjPlane = new THREE.Mesh(new THREE.PlaneGeometry(3, 4.3), mjMat); mjPlane.position.y = 2.9; mj.add(mjPlane);
  const postMat = new THREE.MeshLambertMaterial({ color: 0x6d6277 });
  for (const x of [-1.2, 1.2]) { const p = new THREE.Mesh(new THREE.BoxGeometry(0.12, 1.2, 0.12), postMat); p.position.set(x, 0.6, 0.05); mj.add(p); }
  mj.position.set(1.5, 0, 26); mj.rotation.y = Math.PI; scene.add(mj);
  new THREE.TextureLoader().load('/static/img/poster_mj_et.jpg', (t) => {
    t.colorSpace = THREE.SRGBColorSpace; mjMat.map = t; mjMat.needsUpdate = true;
    const r = t.image.height / t.image.width; mjPlane.scale.set(1, (3 * r) / 4.3, 1);
  }, undefined, () => {});

  // Partículas suaves flotando
  const n = 260, pp = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const r = 1.5 + Math.random() * 9, a = Math.random() * Math.PI * 2;
    pp[i * 3] = Math.cos(a) * r; pp[i * 3 + 1] = 0.3 + Math.random() * 3.5; pp[i * 3 + 2] = Math.sin(a) * r;
  }
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(pp, 3));
  const motes = new THREE.Points(g, new THREE.PointsMaterial({ color: 0xb39ddb, size: 0.03, transparent: true, opacity: 0.55 }));
  scene.add(motes);

  return {
    update(now, eye) {
      motes.rotation.y = now * 0.012;
      axisLabels.forEach((l) => l.lookAt(eye));
      refreshLabPoster(now);
    },
  };
}

// ───────────────────────────── carteles (dibujados por código) ─────────────────────────────
const PW = 512, PH = 717;
function posterDigits() {
  return canvasTexture(PW, PH, (ctx) => {
    ctx.fillStyle = '#fdf6e9'; ctx.fillRect(0, 0, PW, PH);
    const cols = ['#ff5d73', '#ffa94d', '#ffd43b', '#69db7c', '#38d9a9', '#4dabf7', '#748ffc', '#b197fc', '#f783ac', '#20c997'];
    ctx.textAlign = 'center'; ctx.font = 'bold 150px system-ui';
    for (let i = 0; i < 10; i++) { ctx.fillStyle = cols[i]; ctx.fillText(String(i), 100 + (i % 3) * 156, 170 + Math.floor(i / 3) * 135 - (i === 9 ? 0 : 0)); }
    ctx.fillStyle = '#2a2238'; ctx.font = 'bold 40px system-ui'; ctx.fillText('ESCRIBE · CLASIFICA', PW / 2, 655);
    ctx.font = '28px system-ui'; ctx.fillStyle = '#7a6f8a'; ctx.fillText('y vuelta a empezar', PW / 2, 695);
  });
}
function drawPosterLab(ctx) {
  const g = ctx.createLinearGradient(0, 0, 0, PH); g.addColorStop(0, '#1e1b4b'); g.addColorStop(1, '#7c3aed');
  ctx.fillStyle = g; ctx.fillRect(0, 0, PW, PH);
  ctx.strokeStyle = 'rgba(255,255,255,.18)'; ctx.lineWidth = 2;
  for (let i = 0; i < 14; i++) { ctx.beginPath(); ctx.moveTo(0, 260 + i * 34); ctx.bezierCurveTo(170, 200 + i * 40, 340, 330 + i * 30, PW, 250 + i * 36); ctx.stroke(); }
  ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.font = 'bold 84px system-ui'; ctx.fillText('XR DATA', PW / 2, 140); ctx.fillText('LAB', PW / 2, 228);
  ctx.font = '30px system-ui'; ctx.fillStyle = '#ddd6fe'; ctx.fillText('Grado en Ciencia de Datos', PW / 2, 640); ctx.fillText('3.º curso', PW / 2, 680);
}

function makeLabPosterRefresh(texture) {
  const ctx = texture.userData.canvas.getContext('2d');
  let shownUrl = null;
  let refreshing = false;
  let nextRefresh = 0;

  async function refresh() {
    refreshing = true;
    try {
      const response = await fetch('/api/galeria', { cache: 'no-store' });
      if (!response.ok) return;
      const { posters, selected_id: selectedId } = await response.json();
      if (selectedId === null) {
        if (shownUrl !== null) {
          drawPosterLab(ctx);
          texture.needsUpdate = true;
          shownUrl = null;
        }
        return;
      }

      const poster = Array.isArray(posters) && posters.find((item) => item.id === selectedId);
      if (!poster?.url || poster.url === shownUrl) return;
      const image = new Image();
      image.src = poster.url;
      await image.decode();
      if (!image.naturalWidth || !image.naturalHeight) return;

      const scale = Math.min(PW / image.naturalWidth, PH / image.naturalHeight);
      const width = image.naturalWidth * scale, height = image.naturalHeight * scale;
      ctx.fillStyle = '#1e1b4b'; ctx.fillRect(0, 0, PW, PH);
      ctx.drawImage(image, (PW - width) / 2, (PH - height) / 2, width, height);
      texture.needsUpdate = true;
      shownUrl = poster.url;
    } catch (_) {
      // La textura actual sigue visible hasta que la galería vuelva a responder.
    } finally {
      refreshing = false;
    }
  }

  // Sigue el renderizado de la escena también durante una sesión WebXR.
  return (now) => {
    if (refreshing || now < nextRefresh) return;
    nextRefresh = now + 3;
    void refresh();
  };
}
function posterLofi() {
  return canvasTexture(PW, PH, (ctx) => {
    const g = ctx.createLinearGradient(0, 0, 0, PH); g.addColorStop(0, '#ffb4a2'); g.addColorStop(0.6, '#e5989b'); g.addColorStop(1, '#6d6875');
    ctx.fillStyle = g; ctx.fillRect(0, 0, PW, PH);
    ctx.fillStyle = '#ffe8a3'; ctx.beginPath(); ctx.arc(PW / 2, 330, 120, 0, 7); ctx.fill();
    ctx.fillStyle = '#4a4458'; for (let i = 0; i < 9; i++) ctx.fillRect(i * 60 - 10, 380 + (i % 3) * 25, 52, 400);
    ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.font = 'bold 46px system-ui';
    ctx.fillText('lo-fi beats', PW / 2, 100); ctx.font = '32px system-ui'; ctx.fillText('to label digits to', PW / 2, 145);
    ctx.font = '26px system-ui'; ctx.fillText('busca la radio ♪', PW / 2, 690);
  });
}
function posterData() {
  return canvasTexture(PW, PH, (ctx) => {
    ctx.fillStyle = '#e7f5ff'; ctx.fillRect(0, 0, PW, PH);
    ctx.strokeStyle = '#4dabf7'; ctx.lineWidth = 5; ctx.beginPath();
    for (let x = 30; x < PW - 30; x += 6) ctx.lineTo(x, 380 + Math.sin(x / 30) * 60 + Math.sin(x / 9) * 14);
    ctx.stroke();
    ctx.fillStyle = '#1c3d5a'; ctx.textAlign = 'center'; ctx.font = 'bold 52px system-ui';
    ctx.fillText('LOS DATOS', PW / 2, 120); ctx.fillText('NO SE', PW / 2, 180); ctx.fillText('ETIQUETAN SOLOS', PW / 2, 240);
    ctx.font = '28px system-ui'; ctx.fillStyle = '#4a6b85'; ctx.fillText('(pulsa el número correcto)', PW / 2, 660);
  });
}
function posterKeep() {
  return canvasTexture(PW, PH, (ctx) => {
    ctx.fillStyle = '#c92a2a'; ctx.fillRect(0, 0, PW, PH);
    ctx.fillStyle = '#fff'; ctx.textAlign = 'center';
    ctx.font = 'bold 60px system-ui'; ctx.fillText('KEEP', PW / 2, 250); ctx.fillText('CALM', PW / 2, 320);
    ctx.font = 'bold 40px system-ui'; ctx.fillText('AND', PW / 2, 390);
    ctx.font = 'bold 60px system-ui'; ctx.fillText('LABEL', PW / 2, 460); ctx.fillText('ON', PW / 2, 530);
    ctx.beginPath(); ctx.moveTo(PW / 2 - 50, 170); ctx.lineTo(PW / 2, 110); ctx.lineTo(PW / 2 + 50, 170); ctx.closePath(); ctx.fill();
  });
}
// Póster genérico mientras no exista static/img/poster_mj_et.jpg
function posterMoonBike() {
  return canvasTexture(PW, PH, (ctx) => {
    const g = ctx.createLinearGradient(0, 0, 0, PH); g.addColorStop(0, '#0b1d3a'); g.addColorStop(1, '#2b4a7a');
    ctx.fillStyle = g; ctx.fillRect(0, 0, PW, PH);
    ctx.fillStyle = '#fff'; for (let i = 0; i < 90; i++) ctx.fillRect(Math.random() * PW, Math.random() * PH * 0.8, 2, 2);
    ctx.fillStyle = '#f8f4e3'; ctx.beginPath(); ctx.arc(PW / 2, 300, 170, 0, 7); ctx.fill();
    ctx.fillStyle = '#0b1d3a'; ctx.strokeStyle = '#0b1d3a'; ctx.lineWidth = 6;
    ctx.beginPath(); ctx.arc(200, 340, 34, 0, 7); ctx.stroke(); ctx.beginPath(); ctx.arc(320, 330, 34, 0, 7); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(200, 340); ctx.lineTo(250, 300); ctx.lineTo(320, 330); ctx.moveTo(250, 300); ctx.lineTo(240, 270); ctx.lineTo(300, 285); ctx.stroke();
    ctx.beginPath(); ctx.ellipse(252, 245, 16, 30, 0.2, 0, 7); ctx.fill(); ctx.beginPath(); ctx.arc(258, 205, 14, 0, 7); ctx.fill();
    ctx.fillStyle = '#16233a'; ctx.beginPath(); ctx.moveTo(0, PH); ctx.lineTo(0, 600); for (let x = 0; x <= PW; x += 32) ctx.lineTo(x, 560 + Math.random() * 40); ctx.lineTo(PW, PH); ctx.fill();
  });
}

// ───────────────────────────── pizarra de referencia ─────────────────────────────
export const BOARD_W = 0.9, BOARD_H = 0.7;
export function makeBoard() {
  const g = new THREE.Group();
  const tex = canvasTexture(900, 700, (ctx, w, h) => {
    ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, w, h);
    for (let x = 0; x <= w; x += 25) { ctx.strokeStyle = x % 125 === 0 ? '#c9d3e2' : '#e6ebf2'; ctx.lineWidth = x % 125 === 0 ? 2 : 1; ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke(); }
    for (let y = 0; y <= h; y += 25) { ctx.strokeStyle = y % 125 === 0 ? '#c9d3e2' : '#e6ebf2'; ctx.lineWidth = y % 125 === 0 ? 2 : 1; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke(); }
    ctx.fillStyle = '#a7b2c4'; ctx.font = '20px system-ui'; ctx.fillText('pizarra de referencia · grip para moverla', 14, h - 14);
  });
  const face = new THREE.Mesh(new THREE.PlaneGeometry(BOARD_W, BOARD_H), new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0.92 }));
  g.add(face);
  const frameMat = new THREE.MeshLambertMaterial({ color: 0x8c7ae6 });
  for (const [w, h, x, y] of [[BOARD_W + 0.04, 0.02, 0, BOARD_H / 2 + 0.01], [BOARD_W + 0.04, 0.02, 0, -BOARD_H / 2 - 0.01], [0.02, BOARD_H, BOARD_W / 2 + 0.01, 0], [0.02, BOARD_H, -BOARD_W / 2 - 0.01, 0]]) {
    const b = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.02), frameMat); b.position.set(x, y, -0.005); g.add(b);
  }
  const back = new THREE.Mesh(new THREE.PlaneGeometry(BOARD_W, BOARD_H), new THREE.MeshLambertMaterial({ color: 0xd9d2f2 }));
  back.rotation.y = Math.PI; back.position.z = -0.012; g.add(back);
  const handle = new THREE.Mesh(new THREE.CapsuleGeometry(0.014, 0.16, 4, 10), new THREE.MeshLambertMaterial({ color: 0x5f4bd8 }));
  handle.rotation.z = Math.PI / 2; handle.position.y = BOARD_H / 2 + 0.05; g.add(handle);
  g.userData = { kind: 'board', hit: [face, handle, back] };
  return g;
}

// ───────────────────────────── botonera 0-9 + operaciones ─────────────────────────────
// Diseño 4×5: 1 2 3 + / 4 5 6 − / 7 8 9 × / [ 0 0 ] [BORRAR] ÷ / [PREDECIR] [C]
// La etiqueta que viaja en los datos es ASCII (+ - * /); en la botonera se ve + − × ÷.
// PREDECIR pide al servidor lo que dice el modelo del grupo (/entregas); C empieza otra cuenta.
export const OPERATORS = ['+', '-', '*', '/'];
export const LABEL_KEYS = [...'0123456789', ...OPERATORS];
export const KEY_GLYPHS = { '+': '+', '-': '−', '*': '×', '/': '÷' };
export const glyph = (key) => KEY_GLYPHS[key] ?? key;
const KEYS = [
  ['1', 0, 0, 1], ['2', 1, 0, 1], ['3', 2, 0, 1], ['+', 3, 0, 1],
  ['4', 0, 1, 1], ['5', 1, 1, 1], ['6', 2, 1, 1], ['-', 3, 1, 1],
  ['7', 0, 2, 1], ['8', 1, 2, 1], ['9', 2, 2, 1], ['*', 3, 2, 1],
  ['0', 0, 3, 2], ['BORRAR', 2, 3, 1], ['/', 3, 3, 1],
  ['PREDECIR', 0, 4, 3], ['C', 3, 4, 1],
];
const ROWS = 5;
const WIDE_TEXT = { BORRAR: 52, PREDECIR: 64, C: 120 };
const KB = 0.085, KG = 0.012; // tamaño de botón y hueco (m)
export function makeKeypad() {
  const g = new THREE.Group();
  const W = 4 * KB + 5 * KG, H = ROWS * KB + (ROWS + 1) * KG + 0.07;
  const plate = new THREE.Mesh(new THREE.BoxGeometry(W, H, 0.02), new THREE.MeshLambertMaterial({ color: 0x2a2238 }));
  plate.position.set(0, -0.035, -0.012); g.add(plate);
  const header = canvasTexture(640, 112, () => {});
  const headerMesh = new THREE.Mesh(new THREE.PlaneGeometry(W - 0.02, (W - 0.02) * 112 / 640), new THREE.MeshBasicMaterial({ map: header, transparent: true }));
  headerMesh.position.set(0, H / 2 - 0.035 - 0.032, 0.001); g.add(headerMesh);
  const buttons = [];
  const top = H / 2 - 0.035 - 0.07 - KG - KB / 2;
  for (const [key, col, row, span] of KEYS) {
    const w = span * KB + (span - 1) * KG;
    const tex = canvasTexture(256 * span, 256, (ctx, cw, ch) => drawKey(ctx, cw, ch, key, false));
    const mat = new THREE.MeshBasicMaterial({ map: tex });
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, KB, 0.018), [null, null, null, null, mat, null].map((x) => x || new THREE.MeshLambertMaterial({ color: 0x3b3250 })));
    m.position.set(-W / 2 + KG + col * (KB + KG) + w / 2, top - row * (KB + KG), 0.009);
    g.add(m);
    // Zona de toque invisible que cubre la tecla y la mitad del hueco de alrededor:
    // así un rayo que cae entre dos teclas pulsa la más cercana en vez de dibujar.
    const pad = new THREE.Mesh(new THREE.PlaneGeometry(w + KG, KB + KG), new THREE.MeshBasicMaterial({ visible: false }));
    pad.position.set(m.position.x, m.position.y, 0.02);
    g.add(pad);
    const b = { key, mesh: m, pad, tex, hover: false, pressT: -1, baseZ: 0.009 };
    m.userData.button = pad.userData.button = b;
    buttons.push(b);
  }
  const handle = new THREE.Mesh(new THREE.CapsuleGeometry(0.014, 0.14, 4, 10), new THREE.MeshLambertMaterial({ color: 0xffa94d }));
  handle.rotation.z = Math.PI / 2; handle.position.set(0, H / 2 - 0.035 + 0.045, 0); g.add(handle);
  // destello "3 ✓" sobre la botonera
  const flashTex = canvasTexture(512, 256, () => {});
  const flash = new THREE.Mesh(new THREE.PlaneGeometry(0.3, 0.15), new THREE.MeshBasicMaterial({ map: flashTex, transparent: true, depthWrite: false, opacity: 0 }));
  flash.position.set(0, H / 2 + 0.12, 0.02); g.add(flash);
  let flashT = -10, total = 0;
  function setHeader(n) {
    total = n;
    const c = header.userData.canvas, ctx = c.getContext('2d');
    ctx.clearRect(0, 0, c.width, c.height);
    ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.font = 'bold 40px system-ui';
    ctx.fillText('¿QUÉ HAS ESCRITO?', 320, 48);
    ctx.font = '28px system-ui'; ctx.fillStyle = '#c5b8ff'; ctx.fillText(`número u operación · clasificados: ${n}`, 320, 94);
    header.needsUpdate = true;
  }
  setHeader(0);
  function setHover(b, on) {
    if (b.hover === on) return; b.hover = on;
    drawKey(b.tex.userData.canvas.getContext('2d'), b.tex.userData.canvas.width, 256, b.key, on); b.tex.needsUpdate = true;
  }
  function press(b, now) {
    b.pressT = now;
    if (LABEL_KEYS.includes(b.key)) {
      const c = flashTex.userData.canvas, ctx = c.getContext('2d');
      ctx.clearRect(0, 0, 512, 256); ctx.textAlign = 'center';
      ctx.fillStyle = '#12b886'; ctx.font = 'bold 200px system-ui'; ctx.fillText(`${glyph(b.key)} ✓`, 256, 200);
      flashTex.needsUpdate = true; flashT = now;
    }
  }
  function update(now) {
    for (const b of buttons) {
      const k = b.pressT < 0 ? 1 : Math.min(1, (now - b.pressT) / 0.18);
      b.mesh.position.z = b.baseZ - 0.008 * (1 - k);
    }
    const a = now - flashT;
    flash.material.opacity = a < 0.9 ? 1 - Math.max(0, a - 0.4) / 0.5 : 0;
    flash.position.y = H / 2 + 0.12 + Math.min(a, 0.9) * 0.05;
  }
  // Popup de la predicción y de la cuenta, encima de la botonera
  const popTex = canvasTexture(1024, 360, () => {});
  const pop = new THREE.Mesh(new THREE.PlaneGeometry(0.46, 0.46 * 360 / 1024), new THREE.MeshBasicMaterial({ map: popTex, transparent: true, depthWrite: false }));
  pop.position.set(0, H / 2 + 0.33, 0.03); pop.visible = false; g.add(pop);
  // showPopup({ title, big, note, kind }) con kind = 'ok' | 'wait' | 'error'; showPopup(null) lo oculta
  function showPopup(info) {
    pop.visible = !!info;
    if (!info) return;
    const c = popTex.userData.canvas, ctx = c.getContext('2d');
    ctx.clearRect(0, 0, c.width, c.height);
    rr(ctx, 8, 8, c.width - 16, c.height - 16, 48);
    ctx.fillStyle = 'rgba(20,16,34,0.92)'; ctx.fill();
    ctx.lineWidth = 10; ctx.strokeStyle = info.kind === 'error' ? '#ff6b6b' : info.kind === 'wait' ? '#ffd43b' : '#9775fa'; ctx.stroke();
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillStyle = '#c5b8ff'; ctx.font = 'bold 44px system-ui';
    ctx.fillText(info.title || '', 512, 66);
    if (info.big) {
      let size = 150; ctx.font = `bold ${size}px system-ui`;
      while (size > 60 && ctx.measureText(info.big).width > 940) { size -= 10; ctx.font = `bold ${size}px system-ui`; }
      ctx.fillStyle = '#fff'; ctx.fillText(info.big, 512, 190);
    }
    if (info.note) {
      ctx.fillStyle = info.kind === 'error' ? '#ffa8a8' : '#e9ecef';
      const words = String(info.note).split(' '); const lines = []; let line = '';
      ctx.font = '36px system-ui';
      for (const w of words) { const t = line ? line + ' ' + w : w; if (ctx.measureText(t).width > 920 && line) { lines.push(line); line = w; } else line = t; }
      lines.push(line);
      const shown = lines.slice(0, info.big ? 1 : 4);
      const y0 = info.big ? 300 : 180 - (shown.length - 1) * 22;
      shown.forEach((l, k) => ctx.fillText(l, 512, y0 + k * 46));
    }
    popTex.needsUpdate = true;
  }
  g.userData = { kind: 'keypad', hit: [plate, handle, ...buttons.flatMap((b) => [b.mesh, b.pad])] };
  return { group: g, buttons, handle, plate, setHover, press, update, setHeader, showPopup, get total() { return total; } };
}
function drawKey(ctx, w, h, key, hover) {
  ctx.clearRect(0, 0, w, h);
  rr(ctx, 6, 6, w - 12, h - 12, 40);
  const g = ctx.createLinearGradient(0, 0, 0, h);
  if (key === 'BORRAR') { g.addColorStop(0, hover ? '#ff8787' : '#fa5252'); g.addColorStop(1, hover ? '#fa5252' : '#c92a2a'); }
  else if (key === 'PREDECIR') { g.addColorStop(0, hover ? '#b197fc' : '#9775fa'); g.addColorStop(1, hover ? '#9775fa' : '#6741d9'); }
  else if (key === 'C') { g.addColorStop(0, hover ? '#ced4da' : '#868e96'); g.addColorStop(1, hover ? '#868e96' : '#495057'); }
  else if (OPERATORS.includes(key)) { g.addColorStop(0, hover ? '#a5d8ff' : '#fff4e6'); g.addColorStop(1, hover ? '#74c0fc' : '#ffd8a8'); }
  else { g.addColorStop(0, hover ? '#a5d8ff' : '#f8f9fa'); g.addColorStop(1, hover ? '#74c0fc' : '#dee2e6'); }
  ctx.fillStyle = g; ctx.fill();
  if (hover) { ctx.lineWidth = 12; ctx.strokeStyle = '#1971c2'; ctx.stroke(); }
  ctx.fillStyle = WIDE_TEXT[key] ? '#fff' : OPERATORS.includes(key) ? '#d9480f' : '#2a2238';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.font = `bold ${WIDE_TEXT[key] || 170}px system-ui`;
  ctx.fillText(glyph(key), w / 2, h / 2 + 8);
}

// ───────────────────────────── radio retro ─────────────────────────────
export const RADIO_HALF_H = 0.085;
export function makeRadio() {
  const g = new THREE.Group();
  const bodyMat = new THREE.MeshLambertMaterial({ color: 0xe8590c });
  const body = new THREE.Mesh(new THREE.BoxGeometry(0.32, 0.17, 0.11), bodyMat); g.add(body);
  const front = canvasTexture(512, 272, () => {});
  const face = new THREE.Mesh(new THREE.PlaneGeometry(0.3, 0.155), new THREE.MeshBasicMaterial({ map: front }));
  face.position.z = 0.0555; g.add(face);
  const handle = new THREE.Mesh(new THREE.TorusGeometry(0.11, 0.009, 6, 24, Math.PI), new THREE.MeshLambertMaterial({ color: 0x343a40 }));
  handle.position.y = 0.085; g.add(handle);
  const ant = new THREE.Mesh(new THREE.CylinderGeometry(0.003, 0.003, 0.32, 6), new THREE.MeshLambertMaterial({ color: 0xadb5bd }));
  ant.position.set(0.12, 0.23, -0.03); ant.rotation.z = -0.35; g.add(ant);
  const led = new THREE.Mesh(new THREE.SphereGeometry(0.008, 10, 8), new THREE.MeshBasicMaterial({ color: 0x555555 }));
  led.position.set(0.13, 0.06, 0.058); g.add(led);
  function setState(on, station) {
    const c = front.userData.canvas, ctx = c.getContext('2d');
    ctx.fillStyle = '#fff4e6'; ctx.fillRect(0, 0, 512, 272);
    ctx.fillStyle = '#343a40'; for (let y = 30; y < 250; y += 18) for (let x = 24; x < 230; x += 18) { ctx.beginPath(); ctx.arc(x, y, 6, 0, 7); ctx.fill(); }
    rr(ctx, 262, 30, 226, 96, 16); ctx.fillStyle = on ? '#2b8a3e' : '#495057'; ctx.fill();
    ctx.fillStyle = on ? '#d3f9d8' : '#ced4da'; ctx.font = 'bold 34px ui-monospace,Consolas,monospace'; ctx.textAlign = 'center';
    ctx.fillText(on ? 'ON AIR' : 'OFF', 375, 74); ctx.font = '24px system-ui'; ctx.fillText(on ? String(station).slice(0, 16) : 'apunta + gatillo', 375, 110);
    ctx.fillStyle = '#495057'; ctx.font = 'bold 26px system-ui'; ctx.fillText('RADIO LO-FI', 375, 175);
    ctx.font = '20px system-ui'; ctx.fillText('grip: cogerla', 375, 215); ctx.fillText('gatillo: cambiar', 375, 245);
    front.needsUpdate = true;
    led.material.color.set(on ? 0x51cf66 : 0x555555);
  }
  setState(false, '');
  g.userData = { kind: 'radio', hit: [body, face, handle] };
  return { group: g, setState };
}

// Posiciones iniciales (el usuario empieza en el origen mirando hacia -Z)
export const DEFAULT_POSES = {
  board: { p: [0, 1.32, -0.8], yaw: 0 },
  keypad: { p: [0.66, 1.12, -0.5], yaw: -0.75 },
  radio: { p: [-0.75, RADIO_HALF_H, -0.55], yaw: 0.6 },
};
