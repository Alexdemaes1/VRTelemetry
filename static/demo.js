const $ = (id) => document.getElementById(id);
const format = new Intl.NumberFormat('es-ES');
const meters = new Intl.NumberFormat('es-ES', { maximumFractionDigits: 3 });
const sampleValue = new Intl.NumberFormat('es-ES', { maximumFractionDigits: 5 });
const colors = ['#85f3ce', '#b9a7ff', '#7fbcff', '#ffc78c'];
const axes = ['x', 'y', 'z'];
const plural = (count, one, many) => `${format.format(count)} ${count === 1 ? one : many}`;
const processing = document.documentElement.dataset.page === 'import';

const state = {
  source: processing ? 'import' : 'demo',
  selection: null,
  data: null,
  imported: null,
  plane: 'xy',
  kind: 'positions',
  clock: 0,
  frame: null,
  request: 0,
};

function pressed(attribute, value) {
  document.querySelectorAll(`[data-${attribute}]`).forEach((button) => {
    button.setAttribute('aria-pressed', String(button.dataset[attribute] === value));
  });
}

function status(message, error = false) {
  $('status').textContent = message;
  $('status').dataset.error = String(error);
}

function requestOptions(body) {
  return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body };
}

async function checkedFetch(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    const details = await response.json().catch(() => ({}));
    throw new Error(typeof details.detail === 'string' ? details.detail : 'No se pudieron cargar los datos.');
  }
  return response;
}

async function load(source, files = []) {
  const request = ++state.request;
  const changed = source !== state.source;
  state.source = source;
  pressed('source', source);
  $('refresh').hidden = source !== 'recorded';
  if (changed || files.length) {
    state.data = null;
    state.selection = null;
    state.imported = null;
    render();
  }
  $('refresh').disabled = true;
  status(processing ? 'Procesando los CSV…' : 'Cargando datos…');
  try {
    const url = `/api/datasets/${source}`;
    let options = { cache: 'no-store' };
    if (processing) {
      const payload = await Promise.all(files.map(async (file) => ({ name: file.name, text: await file.text() })));
      if (request !== state.request) return;
      options = requestOptions(JSON.stringify({ files: payload }));
    }
    const response = await checkedFetch(url, options);
    const data = await response.json();
    if (request !== state.request) return;
    if (processing) state.imported = options.body;
    state.data = data;
    if (!data.drawings.some((drawing) => drawing.id === state.selection)) {
      const initial = source === 'demo'
        ? data.drawings.find((drawing) => drawing.labels.length > 1 && drawing.strokes.length > 1)
        : null;
      state.selection = (initial ?? data.drawings[0])?.id ?? null;
    }
    const unlabelled = data.stats.unlabelled
      ? ` · ${plural(data.stats.unlabelled, 'dibujo sin etiqueta', 'dibujos sin etiqueta')}`
      : '';
    const labels = {
      demo: 'Datos simulados',
      recorded: data.drawings.length ? 'Grabaciones del servidor' : 'Aún no hay capturas etiquetadas',
      import: plural(files.length, 'archivo procesado', 'archivos procesados'),
    };
    status(labels[source] + unlabelled);
    render();
  } catch (error) {
    if (request === state.request) status(error.message, true);
  } finally {
    if (request === state.request) $('refresh').disabled = false;
  }
}

if (processing) {
  $('choose-files').addEventListener('click', () => $('files').click());
  $('files').addEventListener('change', (event) => {
    const files = Array.from(event.target.files);
    event.target.value = '';
    if (files.length) load('import', files);
  });
} else {
  document.querySelectorAll('[data-source]').forEach((button) => {
    button.addEventListener('click', () => {
      if (button.dataset.source !== state.source) load(button.dataset.source);
    });
  });
  $('refresh').addEventListener('click', () => load('recorded'));
}

function selectedDrawing() {
  return state.data?.drawings.find((drawing) => drawing.id === state.selection);
}

function render() {
  const drawings = state.data?.drawings ?? [];
  const count = drawings.reduce((total, drawing) => (
    total + drawing.strokes.reduce((subtotal, stroke) => subtotal + stroke.points.length, 0)
  ), 0);
  const summary = {
    'drawing-count': drawings.length,
    'point-count': count,
    'duplicate-count': state.data?.stats.duplicates,
    'correction-count': state.data?.stats.corrections,
  };
  for (const [id, value] of Object.entries(summary)) {
    $(id).textContent = state.data ? format.format(value) : '—';
  }
  const devices = new Set(drawings.map((drawing) => drawing.device_id));
  $('device-count').textContent = devices.size ? plural(devices.size, 'dispositivo', 'dispositivos') : '';
  $('catalog-empty').hidden = drawings.length > 0;
  const list = $('drawing-list');
  const items = drawings.map((drawing, index) => {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'drawing-button';
    button.setAttribute('aria-pressed', String(drawing.id === state.selection));
    const digit = document.createElement('span');
    digit.className = 'digit';
    digit.textContent = drawing.label;
    const description = document.createElement('span');
    const name = document.createElement('span');
    name.className = 'drawing-name';
    name.textContent = drawing.device_id;
    const detail = document.createElement('span');
    detail.className = 'drawing-detail';
    detail.textContent = `Dibujo ${index + 1} · ${plural(drawing.strokes.length, 'trazo', 'trazos')}`;
    description.append(name, detail);
    button.append(digit, description);
    button.addEventListener('click', () => {
      if (state.selection === drawing.id) return;
      state.selection = drawing.id;
      for (const other of list.querySelectorAll('button')) {
        other.setAttribute('aria-pressed', String(other === button));
      }
      showDrawing();
    });
    item.append(button);
    return item;
  });
  list.replaceChildren(...items);
  const current = list.querySelector('button[aria-pressed="true"]');
  if (current) {
    const item = current.parentElement;
    list.scrollTop = Math.max(0, item.offsetTop - list.offsetTop - 90);
  }
  for (const button of document.querySelectorAll('[data-download]')) button.disabled = !drawings.length;
  showDrawing();
}

function drawingTimes(drawing) {
  let start = Infinity;
  let end = -Infinity;
  for (const stroke of drawing.strokes) {
    for (const point of stroke.points) {
      start = Math.min(start, point.t);
      end = Math.max(end, point.t);
    }
  }
  return { start, duration: Math.round((end - start) * 10) / 10 };
}

function showDrawing() {
  stopPlayback();
  const drawing = selectedDrawing();
  $('plots').hidden = !drawing;
  $('playback').hidden = !drawing;
  $('trajectory-empty').hidden = Boolean(drawing);
  $('label-history').hidden = !drawing || drawing.labels.length < 2;
  if (drawing) {
    const { duration } = drawingTimes(drawing);
    const hands = new Set(drawing.strokes.map((stroke) => stroke.hand));
    const side = hands.size > 1 ? 'ambas manos' : hands.has('right') ? 'mano derecha' : 'mano izquierda';
    $('drawing-meta').textContent = `Etiqueta ${drawing.label} · ${drawing.device_id} · ${plural(drawing.strokes.length, 'trazo', 'trazos')} · ${side}`;
    $('label-history').textContent = `Etiquetas en orden: ${drawing.labels.join(' → ')}. Se exporta el ${drawing.label}.`;
    $('cursor').max = duration;
    $('play').disabled = duration <= 0;
    $('cursor').disabled = duration <= 0;
    setClock(duration);
  } else {
    $('drawing-meta').textContent = '';
  }
  drawTable();
}

function canvasContext(canvas) {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (!width || !height) return null;
  const ratio = Math.min(devicePixelRatio || 1, 2);
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.font = '11px "Cascadia Mono", ui-monospace, monospace';
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  return { ctx, width, height };
}

function bounds(drawing, dimensions) {
  let low = Infinity;
  let high = -Infinity;
  for (const stroke of drawing.strokes) {
    for (const point of stroke.points) {
      for (const axis of dimensions) {
        low = Math.min(low, point[axis]);
        high = Math.max(high, point[axis]);
      }
    }
  }
  return { center: (low + high) / 2, size: Math.max(high - low, .015) };
}

function line(ctx, x1, y1, x2, y2) {
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
}

function grid(ctx, left, right, top, bottom, horizontal, vertical, ticks) {
  ctx.lineWidth = 1;
  ctx.strokeStyle = '#283447';
  ctx.fillStyle = '#a6b3c8';
  for (let i = 0; i <= ticks; i++) {
    const fraction = i / ticks;
    const x = left + (right - left) * fraction;
    const y = bottom - (bottom - top) * fraction;
    line(ctx, x, top, x, bottom);
    line(ctx, left, y, right, y);
    ctx.textAlign = 'center';
    ctx.fillText(horizontal(fraction), x, bottom + 16);
    ctx.textAlign = 'right';
    ctx.fillText(vertical(fraction), left - 7, y + 4);
  }
}

function polyline(ctx, points, x, y, color, size) {
  if (points.length < 2) return;
  ctx.strokeStyle = color;
  ctx.lineWidth = size;
  ctx.beginPath();
  ctx.moveTo(x(points[0]), y(points[0]));
  for (const point of points.slice(1)) ctx.lineTo(x(point), y(point));
  ctx.stroke();
}

function dot(ctx, x, y, radius, color) {
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, Math.PI * 2);
  ctx.fill();
}

function drawPath(drawing, start) {
  const surface = canvasContext($('path'));
  if (!surface) return;
  const { ctx, width, height } = surface;
  const [axisX, axisY] = state.plane;
  const bx = bounds(drawing, [axisX]);
  const by = bounds(drawing, [axisY]);
  const left = 50;
  const right = width - 23;
  const top = 23;
  const bottom = height - 39;
  const scale = .78 * Math.min((right - left) / bx.size, (bottom - top) / by.size);
  const cx = (left + right) / 2;
  const cy = (top + bottom) / 2;
  const x = (point) => cx + (point[axisX] - bx.center) * scale;
  const y = (point) => cy - (point[axisY] - by.center) * scale;
  grid(ctx, left, right, top, bottom,
    (f) => meters.format(bx.center + (f - .5) * (right - left) / scale),
    (f) => meters.format(by.center + (f - .5) * (bottom - top) / scale), 4);
  ctx.textAlign = 'right';
  ctx.fillText(axisX.toUpperCase(), right, height - 6);
  ctx.textAlign = 'left';
  ctx.fillText(axisY.toUpperCase(), 9, 12);
  drawing.strokes.forEach(({ points }, index) => {
    const color = colors[index % colors.length];
    polyline(ctx, points, x, y, '#3b465b', 2);
    const visible = points.filter((point) => point.t - start <= state.clock + .051);
    const endpoint = visible.at(-1);
    if (!endpoint) return;
    polyline(ctx, visible, x, y, color, 3);
    dot(ctx, x(visible[0]), y(visible[0]), 2.4, color);
    dot(ctx, x(endpoint), y(endpoint), 4, color);
  });
}

function drawTimeline(drawing, start, duration) {
  const surface = canvasContext($('timeline'));
  if (!surface) return;
  const { ctx, width, height } = surface;
  const range = bounds(drawing, axes);
  const left = 45;
  const right = width - 23;
  const top = 23;
  const bottom = height - 39;
  const span = range.size * 1.15;
  const x = (point) => left + (right - left) * (point.t - start) / (duration || 1);
  grid(ctx, left, right, top, bottom,
    (f) => format.format(Math.round(f * duration)),
    (f) => meters.format(range.center + (f - .5) * span), width < 260 ? 3 : 4);
  ctx.textAlign = 'right';
  ctx.fillText('ms', right, height - 6);
  ctx.textAlign = 'left';
  ctx.fillText('m', 9, 12);
  for (const [index, axis] of axes.entries()) {
    const y = (point) => (top + bottom) / 2 - (point[axis] - range.center) / span * (bottom - top);
    for (const { points } of drawing.strokes) {
      polyline(ctx, points, x, y, colors[index], 2);
      if (points.length === 1) dot(ctx, x(points[0]), y(points[0]), 2, colors[index]);
    }
  }
  const marker = left + (right - left) * state.clock / (duration || 1);
  ctx.setLineDash([4, 4]);
  ctx.strokeStyle = '#ebf3fc';
  line(ctx, marker, top, marker, bottom);
}

function drawPlots() {
  const drawing = selectedDrawing();
  if (!drawing) return;
  const { start, duration } = drawingTimes(drawing);
  drawPath(drawing, start);
  drawTimeline(drawing, start, duration);
}

function setClock(time) {
  state.clock = time;
  $('cursor').value = time;
  $('clock').textContent = `${format.format(Math.round(time))} / ${format.format(Math.round(Number($('cursor').max)))} ms`;
  drawPlots();
}

function stopPlayback() {
  if (state.frame !== null) cancelAnimationFrame(state.frame);
  state.frame = null;
  $('play').textContent = 'Reproducir';
}

$('cursor').step = 'any';
$('cursor').addEventListener('input', () => {
  stopPlayback();
  setClock($('cursor').valueAsNumber);
});
$('play').addEventListener('click', () => {
  if (state.frame !== null) {
    stopPlayback();
    return;
  }
  const duration = Number($('cursor').max);
  const from = state.clock >= duration ? 0 : state.clock;
  const started = performance.now();
  $('play').textContent = 'Pausar';
  const tick = (now) => {
    const time = Math.min(duration, from + now - started);
    setClock(time);
    if (time < duration) state.frame = requestAnimationFrame(tick);
    else stopPlayback();
  };
  state.frame = requestAnimationFrame(tick);
});

for (const button of document.querySelectorAll('[data-plane]')) {
  button.addEventListener('click', () => {
    state.plane = button.dataset.plane;
    pressed('plane', state.plane);
    drawPlots();
  });
}
const resizePlots = new ResizeObserver(drawPlots);
resizePlots.observe($('plots'));

function tableRow(cells, header = false) {
  const row = document.createElement('tr');
  for (const value of cells) {
    const cell = document.createElement(header ? 'th' : 'td');
    if (header) cell.scope = 'col';
    cell.textContent = value;
    row.append(cell);
  }
  return row;
}

function drawTable() {
  const drawing = selectedDrawing();
  const isPosition = state.kind === 'positions';
  const columns = ['Etiqueta', 'Trazo', 'Mano', 'Muestra', 't (ms)'];
  const values = isPosition ? ['X (m)', 'Y (m)', 'Z (m)'] : ['ΔX (m)', 'ΔY (m)', 'ΔZ (m)'];
  const description = isPosition
    ? 'Una fila por muestra. El tiempo se mide desde el inicio del dibujo.'
    : 'Una fila por desplazamiento entre dos muestras consecutivas del mismo trazo.';
  $('dataset-description').textContent = description;
  const table = $('preview-table');
  table.tHead.replaceChildren(tableRow([...columns, ...values], true));
  const rows = [];
  let total = 0;
  if (drawing) {
    const { start } = drawingTimes(drawing);
    drawing.strokes.forEach(({ points, hand }, index) => {
      const first = isPosition ? 0 : 1;
      total += Math.max(0, points.length - first);
      for (let sample = first; sample < points.length && rows.length < 8; sample++) {
        const point = points[sample];
        const previous = points[sample - 1];
        rows.push(tableRow([drawing.label, index, hand, sample, meters.format(point.t - start),
          ...axes.map((axis) => sampleValue.format(isPosition ? point[axis] : point[axis] - previous[axis]))]));
      }
    });
  }
  $('table-note').textContent = total ? `${rows.length} de ${plural(total, 'fila del dibujo', 'filas del dibujo')}` : '';
  if (!rows.length) {
    const message = tableRow([drawing ? 'Este dibujo no tiene desplazamientos medidos.' : 'Selecciona un dibujo para ver sus datos.']);
    message.firstElementChild.colSpan = columns.length + values.length;
    rows.push(message);
  }
  table.tBodies[0].replaceChildren(...rows);
}

for (const button of document.querySelectorAll('[data-kind]')) {
  button.addEventListener('click', () => {
    state.kind = button.dataset.kind;
    pressed('kind', state.kind);
    drawTable();
  });
}

for (const button of document.querySelectorAll('[data-download]')) {
  button.addEventListener('click', async () => {
    const kind = button.dataset.download;
    const source = state.source;
    button.disabled = true;
    try {
      const options = processing ? requestOptions(state.imported) : { cache: 'no-store' };
      const response = await checkedFetch(`/api/datasets/${source}/${kind}.csv`, options);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = kind === 'positions' ? 'posiciones.csv' : 'desplazamientos.csv';
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (error) {
      if (source === state.source) status(error.message, true);
    } finally {
      button.disabled = !state.data?.drawings.length;
    }
  });
}

if (processing) {
  status('Ningún archivo seleccionado.');
  render();
} else {
  load('demo');
}
