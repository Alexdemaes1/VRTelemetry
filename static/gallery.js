const endpoint = '/api/galeria';
const cards = document.getElementById('gallery-cards');
const empty = document.getElementById('gallery-empty');
const original = document.getElementById('original-poster');
const selected = document.getElementById('selected-poster');
const caption = document.getElementById('poster-caption');
const restore = document.getElementById('restore-poster');
const status = document.getElementById('gallery-status');
const retry = document.getElementById('gallery-retry');

let current = null;
let catalogSignature = '';
let catalogButtons = [];
let syncRequest = null;
let saving = false;

async function requestGallery(options = {}, controller = new AbortController()) {
  const timeout = setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch(endpoint, { cache: 'no-store', ...options, signal: controller.signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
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
  for (const { id, button, action } of catalogButtons) {
    const active = id === current.selected_id;
    button.setAttribute('aria-pressed', String(active));
    button.setAttribute('aria-disabled', String(saving));
    const text = active ? 'En uso' : 'Seleccionar';
    if (action.textContent !== text) action.textContent = text;
  }
  restore.disabled = saving || !current || current.selected_id === null;
}

function renderGallery(state) {
  current = state;
  const signature = JSON.stringify(state.posters);
  if (signature !== catalogSignature) {
    catalogButtons = state.posters.map(makePosterCard);
    cards.replaceChildren(...catalogButtons.map(({ item }) => item));
    catalogSignature = signature;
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
  if (document.hidden || saving || syncRequest) return;
  const request = new AbortController();
  syncRequest = request;
  try {
    const state = await requestGallery({}, request);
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

async function savePoster(posterId) {
  if (saving || !current || current.selected_id === posterId) return;
  saving = true;
  syncRequest?.abort();
  syncRequest = null;
  updateControls();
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
    saving = false;
    updateControls();
  }
}

restore.addEventListener('click', () => savePoster(null));
retry.addEventListener('click', syncGallery);
document.addEventListener('visibilitychange', syncGallery);
setInterval(syncGallery, 3000);
syncGallery();
