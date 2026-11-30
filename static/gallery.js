// Galería shitpost: subir, elegir y borrar lo que personaliza la sala (póster, jumpscare y música).
const endpoint = '/api/galeria';
const status = document.getElementById('gallery-status');
const retry = document.getElementById('gallery-retry');
const MiB = 1024 * 1024;
const IMAGE = { accept: '.png,.jpg,.jpeg,.webp,.gif,image/png,image/jpeg,image/webp,image/gif', ext: /\.(png|jpe?g|webp|gif)$/i, type: /^image\// };
const AUDIO = { accept: '.mp3,.ogg,.oga,.opus,.wav,.m4a,.aac,.mp4,.webm,.flac,audio/*', ext: /\.(mp3|ogg|oga|opus|wav|m4a|aac|mp4|webm|flac)$/i, type: /^(audio|video)\// };

const SECTIONS = {
  poster: { media: IMAGE, maxBytes: 10 * MiB, listKey: 'posters', stateKey: 'selected_id', defaultTitle: 'Póster original', defaultThumb: originalPoster },
  scare_image: { media: IMAGE, maxBytes: 10 * MiB, listKey: 'scare_images', stateKey: 'scare_image_id', defaultTitle: 'Cara dibujada (por defecto)', defaultThumb: drawnFace },
  scare_sound: { media: AUDIO, maxBytes: 8 * MiB, listKey: 'scare_sounds', stateKey: 'scare_sound_id', defaultTitle: 'Grito sintetizado (por defecto)' },
  music: { media: AUDIO, maxBytes: 30 * MiB, listKey: 'music', stateKey: null, multiple: true },
};

let current = null;
let syncRequest = null;
let mutation = null;

async function requestGallery({ url = endpoint, controller = new AbortController(), timeoutMs = 8000, ...options } = {}) {
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, { cache: 'no-store', ...options, signal: controller.signal });
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      const error = new Error(`HTTP ${response.status}`);
      error.detail = typeof data?.detail === 'string' ? data.detail : '';
      throw error;
    }
    const state = await response.json();
    if (!Array.isArray(state?.posters)) throw new Error('Catálogo no válido');
    return state;
  } finally {
    clearTimeout(timeout);
  }
}

function showStatus(message, tone = '', allowRetry = false) {
  if (status.textContent !== message) status.textContent = message;
  if (status.dataset.tone !== tone) status.dataset.tone = tone;
  retry.hidden = !allowRetry;
}

// ───────────── miniaturas de las opciones por defecto ─────────────
function originalPoster() {
  const box = document.createElement('div');
  box.className = 'original-poster';
  box.setAttribute('role', 'img');
  box.setAttribute('aria-label', 'XR Data Lab, Grado en Ciencia de Datos, 3.º curso');
  box.innerHTML = '<strong aria-hidden="true">XR DATA<br>LAB</strong><span aria-hidden="true">Grado en Ciencia de Datos<br>3.º curso</span>';
  return box;
}
function drawnFace() {
  const box = document.createElement('div');
  box.className = 'drawn-face';
  box.setAttribute('role', 'img');
  box.setAttribute('aria-label', 'Cara de susto dibujada por código');
  box.textContent = '😱';
  return box;
}

// ───────────── tarjetas ─────────────
function selectButton(kind, id, content) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'poster-choice';
  button.dataset.id = id ?? '';
  button.addEventListener('click', () => choose(kind, id));
  button.append(...content);
  return button;
}

function footer(title, withAction) {
  const foot = document.createElement('span');
  foot.className = 'poster-card-footer';
  const name = document.createElement('span');
  name.className = 'poster-name';
  name.textContent = title;
  foot.append(name);
  if (withAction) {
    const action = document.createElement('span');
    action.className = 'poster-action';
    foot.append(action);
  }
  return foot;
}

function deleteButton(kind, item) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'card-delete';
  button.textContent = 'Borrar';
  button.setAttribute('aria-label', `Borrar «${item.title}»`);
  button.addEventListener('click', () => removeItem(kind, item));
  return button;
}

function imageCard(kind, item) {
  const li = document.createElement('li');
  li.className = 'poster-card';
  const thumb = document.createElement('span');
  thumb.className = 'poster-thumb';
  if (item) {
    const img = document.createElement('img');
    img.loading = 'lazy';
    img.src = item.url;
    img.alt = item.alt || item.title;
    thumb.append(img);
  } else {
    thumb.append(SECTIONS[kind].defaultThumb());
  }
  li.append(selectButton(kind, item?.id ?? null, [thumb, footer(item?.title ?? SECTIONS[kind].defaultTitle, true)]));
  if (item) li.append(deleteButton(kind, item));
  return li;
}

function trackRow(kind, item) {
  const spec = SECTIONS[kind];
  const li = document.createElement('li');
  li.className = 'track-row';
  if (spec.stateKey) {
    li.append(selectButton(kind, item?.id ?? null, [footer(item?.title ?? spec.defaultTitle, true)]));
  } else {
    const name = document.createElement('span');
    name.className = 'poster-name track-name';
    name.textContent = item.title;
    li.append(name);
  }
  if (item) {
    const player = document.createElement('audio');
    player.controls = true;
    player.preload = 'none';
    player.src = item.url;
    player.setAttribute('aria-label', `Escuchar «${item.title}»`);
    li.append(player, deleteButton(kind, item));
  }
  return li;
}

// ───────────── render ─────────────
const signatures = {};

function renderSection(kind) {
  const spec = SECTIONS[kind];
  const section = document.querySelector(`.gallery-section[data-kind="${kind}"]`);
  const list = section.querySelector('.gallery-cards, .track-list');
  const items = current[spec.listKey] || [];
  const signature = JSON.stringify(items);
  // Solo se rehace la lista si cambia: así no se cortan los audios que se estén escuchando.
  if (signatures[kind] !== signature) {
    signatures[kind] = signature;
    const make = spec.media === IMAGE ? imageCard : trackRow;
    const rows = [];
    if (spec.stateKey) rows.push(make(kind, null));
    rows.push(...items.map((item) => make(kind, item)));
    if (!spec.stateKey && !items.length) {
      const empty = document.createElement('li');
      empty.className = 'empty-message';
      empty.textContent = 'Aún no hay canciones: la radio solo tiene las emisoras lo-fi generadas.';
      rows.push(empty);
    }
    list.replaceChildren(...rows);
  }
  const busy = Boolean(mutation);
  if (spec.stateKey) {
    const selected = current[spec.stateKey] ?? '';
    for (const button of list.querySelectorAll('.poster-choice')) {
      const active = button.dataset.id === selected;
      button.setAttribute('aria-pressed', String(active));
      button.setAttribute('aria-disabled', String(busy));
      const action = button.querySelector('.poster-action');
      const text = active ? 'En uso' : 'Usar';
      if (action.textContent !== text) action.textContent = text;
    }
  }
  for (const button of section.querySelectorAll('.card-delete, .gallery-upload')) button.setAttribute('aria-disabled', String(busy));
  section.querySelector('.gallery-progress').hidden = mutation !== `upload:${kind}`;
}

function renderGallery(state) {
  current = state;
  for (const kind of Object.keys(SECTIONS)) renderSection(kind);
}

async function syncGallery() {
  if (document.hidden || mutation || syncRequest) return;
  const request = new AbortController();
  syncRequest = request;
  try {
    const state = await requestGallery({ controller: request });
    if (syncRequest !== request) return;
    const first = !current;
    renderGallery(state);
    if (first || !retry.hidden) showStatus('');
  } catch {
    if (syncRequest === request) showStatus('No se pudo consultar la galería.', 'error', true);
  } finally {
    if (syncRequest === request) syncRequest = null;
  }
}

function beginMutation(kind) {
  mutation = kind;
  syncRequest?.abort();
  syncRequest = null;
  if (current) renderGallery(current);
}

function finishMutation() {
  mutation = null;
  if (current) renderGallery(current);
}

// ───────────── acciones ─────────────
async function choose(kind, id) {
  const key = SECTIONS[kind].stateKey;
  if (mutation || !current || (current[key] ?? null) === id) return;
  beginMutation('selection');
  showStatus('Guardando…');
  try {
    renderGallery(await requestGallery({
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ [key]: id }),
    }));
    showStatus('Listo: la sala se actualizará en unos segundos.', 'success');
  } catch (error) {
    showStatus(error.detail || 'No se pudo guardar el cambio. Vuelve a intentarlo.', 'error');
  } finally {
    finishMutation();
  }
}

async function removeItem(kind, item) {
  if (mutation) return;
  if (!window.confirm(`¿Borrar «${item.title}» de la galería?`)) return;
  beginMutation('delete');
  showStatus('Borrando…');
  try {
    renderGallery(await requestGallery({ url: `${endpoint}/archivos/${kind}/${item.id}`, method: 'DELETE' }));
    showStatus(`«${item.title}» se ha borrado.`, 'success');
  } catch (error) {
    showStatus(error.detail || 'No se pudo borrar. Vuelve a intentarlo.', 'error');
  } finally {
    finishMutation();
  }
}

function checkFile(spec, file) {
  const limit = spec.maxBytes / MiB;
  if (file.size === 0) return `«${file.name}» está vacío.`;
  if (file.size > spec.maxBytes) return `«${file.name}» supera los ${limit} MB.`;
  if (!spec.media.type.test(file.type) && !spec.media.ext.test(file.name)) {
    return spec.media === IMAGE ? 'Selecciona una imagen PNG, JPEG, WebP o GIF.' : `«${file.name}» no parece un archivo de audio.`;
  }
  return '';
}

async function uploadFiles(kind, files) {
  const spec = SECTIONS[kind];
  if (!files.length || mutation) return;
  beginMutation(`upload:${kind}`);
  const done = [], failed = [];
  try {
    for (const [index, file] of files.entries()) {
      const problem = checkFile(spec, file);
      if (problem) { failed.push(problem); continue; }
      showStatus(files.length > 1 ? `Subiendo ${index + 1} de ${files.length}: «${file.name}»…` : 'Subiendo…');
      try {
        const state = await requestGallery({
          url: `${endpoint}/archivos/${kind}`,
          method: 'POST',
          headers: { 'Content-Type': file.type || 'application/octet-stream', 'X-File-Name': encodeURIComponent(file.name) },
          body: file,
          timeoutMs: 180000,
        });
        renderGallery(state);
        done.push(state[spec.listKey].find(({ id }) => id === state.uploaded_id));
      } catch (error) {
        failed.push(error.detail ? `«${file.name}»: ${error.detail}` : `No se pudo subir «${file.name}».`);
      }
    }
  } finally {
    finishMutation();
  }
  // Si solo hay una opción elegible recién subida, se pone en uso directamente.
  const last = done.at(-1);
  if (spec.stateKey && last && !failed.length) {
    await choose(kind, last.id);
    showStatus(`«${last.title}» subido y en uso.`, 'success');
    return;
  }
  if (failed.length) showStatus(failed.join(' '), 'error');
  else showStatus(done.length === 1 ? `«${done[0]?.title ?? 'Archivo'}» ya está en la galería.` : `${done.length} archivos subidos.`, 'success');
}

for (const section of document.querySelectorAll('.gallery-section')) {
  const kind = section.dataset.kind, spec = SECTIONS[kind];
  const input = document.createElement('input');
  input.type = 'file';
  input.hidden = true;
  input.accept = spec.media.accept;
  input.multiple = Boolean(spec.multiple);
  section.append(input);
  section.querySelector('.gallery-upload').addEventListener('click', () => { if (!mutation) input.click(); });
  input.addEventListener('change', () => {
    const files = [...input.files];
    input.value = '';
    uploadFiles(kind, files);
  });
}

// ───────────── jumpscare a todas las gafas ─────────────
const scareButton = document.getElementById('scare-now');
const scareStatus = document.getElementById('scare-now-status');
scareButton.addEventListener('click', async () => {
  scareButton.disabled = true;
  try {
    const response = await fetch('/api/jumpscare', { method: 'POST', cache: 'no-store' });
    const data = await response.json().catch(() => ({}));
    scareStatus.textContent = response.ok
      ? `Enviado a ${data.devices} gafa${data.devices === 1 ? '' : 's'} conectada${data.devices === 1 ? '' : 's'}.`
      : (typeof data.detail === 'string' ? data.detail : 'No se pudo lanzar.');
  } catch {
    scareStatus.textContent = 'Sin conexión con el servidor.';
  }
  setTimeout(() => { scareButton.disabled = false; }, 3000); // el servidor exige 3 s entre sustos
});

retry.addEventListener('click', syncGallery);
document.addEventListener('visibilitychange', syncGallery);
setInterval(syncGallery, 3000);
syncGallery();
