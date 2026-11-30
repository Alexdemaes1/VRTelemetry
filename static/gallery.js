const endpoint = '/api/galeria';
const cards = document.getElementById('gallery-cards');
const empty = document.getElementById('gallery-empty');
const original = document.getElementById('original-poster');
const selected = document.getElementById('selected-poster');
const caption = document.getElementById('poster-caption');
const restore = document.getElementById('restore-poster');
const status = document.getElementById('gallery-status');
const retry = document.getElementById('gallery-retry');
const upload = document.getElementById('gallery-upload');
const fileInput = document.getElementById('gallery-file');
const progress = document.getElementById('gallery-progress');
const maxImageBytes = 10 * 1024 * 1024;
const imageTypes = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif']);

let current = null;
let catalogSignature = '';
let catalogButtons = [];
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

function makePosterCard(poster, index) {
  const item = document.createElement('li');
  item.className = 'poster-card';

  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'poster-choice';
  button.addEventListener('click', () => savePoster(poster.id));

  const thumbnail = document.createElement('span');
  thumbnail.className = 'poster-thumb';
  const image = document.createElement('img');
  image.id = `poster-art-${index}`;
  if (index >= 4) image.loading = 'lazy';
  image.src = poster.url;
  image.alt = poster.alt;
  thumbnail.append(image);

  const footer = document.createElement('span');
  footer.className = 'poster-card-footer';
  const name = document.createElement('span');
  name.id = `poster-name-${index}`;
  name.className = 'poster-name';
  name.textContent = poster.title;
  const action = document.createElement('span');
  action.id = `poster-action-${index}`;
  action.className = 'poster-action';
  button.setAttribute('aria-labelledby', `${name.id} ${action.id}`);
  button.setAttribute('aria-describedby', image.id);
  footer.append(name, action);
  button.append(thumbnail, footer);
  item.append(button);
  return { id: poster.id, item, button, action };
}

function updateControls() {
  const busy = Boolean(mutation);
  for (const { id, button, action } of catalogButtons) {
    const active = id === current.selected_id;
    button.setAttribute('aria-pressed', String(active));
    button.setAttribute('aria-disabled', String(busy));
    const text = active ? 'En uso' : 'Seleccionar';
    if (action.textContent !== text) action.textContent = text;
  }
  restore.disabled = !current || current.selected_id === null;
  restore.setAttribute('aria-disabled', String(busy));
  upload.setAttribute('aria-disabled', String(busy));
  progress.hidden = mutation !== 'upload';
}

function renderGallery(state) {
  current = state;
  const signature = JSON.stringify(state.posters);
  if (signature !== catalogSignature) {
    const focusedId = catalogButtons.find(({ button }) => button === document.activeElement)?.id;
    catalogButtons = state.posters.map(makePosterCard);
    cards.replaceChildren(...catalogButtons.map(({ item }) => item));
    catalogSignature = signature;
    if (focusedId) catalogButtons.find(({ id }) => id === focusedId)?.button.focus({ preventScroll: true });
  }
  empty.hidden = state.posters.length !== 0;

  const poster = state.posters.find(({ id }) => id === state.selected_id);
  if (poster) {
    if (selected.getAttribute('src') !== poster.url) selected.src = poster.url;
    selected.alt = poster.alt;
  } else {
    selected.removeAttribute('src');
    selected.alt = '';
  }
  original.hidden = Boolean(poster);
  selected.hidden = !poster;
  caption.textContent = poster?.title ?? 'Póster original';
  updateControls();
}

async function syncGallery() {
  if (document.hidden || mutation || syncRequest) return;
  const request = new AbortController();
  syncRequest = request;
  try {
    const state = await requestGallery({ controller: request });
    if (syncRequest !== request) return;
    const previous = current;
    renderGallery(state);
    if (previous && previous.selected_id !== state.selected_id) {
      showStatus('El póster del taller se ha actualizado.', 'success');
    } else if (!previous || retry.hidden === false) {
      showStatus('');
    }
  } catch {
    if (syncRequest === request) {
      showStatus('No se pudo consultar el póster del taller.', 'error', true);
    }
  } finally {
    if (syncRequest === request) syncRequest = null;
  }
}

function beginMutation(kind) {
  mutation = kind;
  syncRequest?.abort();
  syncRequest = null;
  updateControls();
}

function finishMutation() {
  mutation = null;
  updateControls();
}

async function savePoster(posterId) {
  if (mutation || !current || current.selected_id === posterId) return;
  beginMutation('selection');
  showStatus('Actualizando póster…');
  try {
    const state = await requestGallery({
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ poster_id: posterId }),
    });
    renderGallery(state);
    showStatus(posterId === null ? 'Se ha restaurado el póster original.' : 'El póster del taller se ha actualizado.', 'success');
  } catch {
    showStatus('No se pudo cambiar el póster. Vuelve a intentarlo.', 'error');
  } finally {
    finishMutation();
  }
}

async function uploadImage(file) {
  if (!file || mutation) return;
  if (file.size > maxImageBytes) {
    showStatus('La imagen supera los 10 MB.', 'error');
    return;
  }
  if (!imageTypes.has(file.type) && !/\.(png|jpe?g|webp|gif)$/i.test(file.name)) {
    showStatus('Selecciona una imagen PNG, JPEG, WebP o GIF.', 'error');
    return;
  }
  if (file.size === 0) {
    showStatus('La imagen está vacía. Selecciona otro archivo.', 'error');
    return;
  }

  beginMutation('upload');
  showStatus('Subiendo imagen…');
  let uploadedButton;
  try {
    const state = await requestGallery({
      url: `${endpoint}/imagenes`,
      method: 'POST',
      headers: {
        'Content-Type': file.type || 'application/octet-stream',
        'X-Poster-Name': encodeURIComponent(file.name),
      },
      body: file,
      timeoutMs: 90000,
    });
    renderGallery(state);
    const uploadedPoster = state.posters.find(({ id }) => id === state.uploaded_id);
    showStatus(uploadedPoster ? `«${uploadedPoster.title}» ya está en la galería.` : 'Imagen añadida a la galería.', 'success');
    if (document.hasFocus() && document.activeElement === upload) {
      uploadedButton = catalogButtons.find(({ id }) => id === state.uploaded_id)?.button;
    }
  } catch (error) {
    showStatus(error.detail || 'No se pudo subir la imagen. Vuelve a intentarlo.', 'error');
  } finally {
    finishMutation();
  }
  uploadedButton?.focus();
}

upload.addEventListener('click', () => { if (!mutation) fileInput.click(); });
fileInput.addEventListener('change', () => {
  const file = fileInput.files[0];
  fileInput.value = '';
  uploadImage(file);
});
restore.addEventListener('click', () => savePoster(null));
retry.addEventListener('click', syncGallery);
document.addEventListener('visibilitychange', syncGallery);
setInterval(syncGallery, 3000);
syncGallery();
