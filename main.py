"""XR DATA LAB v5 — servidor ligero (FastAPI + WebSockets).

Hace de "repetidor": recibe la telemetría de cada Meta Quest por /ws y la reenvía
a los dashboards conectados por /dashboard-ws. Un dashboard puede suscribirse a
todas las gafas (modo profesor) o solo a una (/dashboard-ws?device=Q03, modo grupo).

Guarda el último estado de cada gafa en memoria. Archiva las muestras de dibujo
y los eventos para reconstruir los CSV de entrenamiento después de la sesión.
"""

import asyncio
import hashlib
import json
import re
import time
from collections import deque
from pathlib import Path
from string import Template
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from datasets import build_datasets, dataset_csv, read_recordings
from demo_data import demo_packets
from entregas.servicio import paquete_gafas
from entregas.servicio import router as entregas_router
from gallery import KINDS as GALLERY_KINDS
from gallery import UploadError, delete_upload, gallery_state, save_upload, uploaded_file
from gallery import select as gallery_select
from recordings import append_packet, capture_packet, recorded_packets

app = FastAPI(title="XR DATA LAB v5")
HERE = Path(__file__).parent
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
app.include_router(entregas_router)   # /entregas: ETL y modelo de cada grupo, y predicción en sus gafas


@app.middleware("http")
async def revalidate_code(request: Request, call_next):
    """Páginas y /static sin Cache-Control propio: el navegador (también el de la Quest)
    pregunta siempre si hay versión nueva (respuesta 304 si no). Sin esto, tras un
    despliegue las gafas podían seguir horas con el JS antiguo aunque recargaran."""
    response = await call_next(request)
    if "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-cache"
    return response

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_MSG_BYTES = 32_000      # un paquete normal ocupa ~1,5 KB
MAX_IMPORT_BYTES = 64 * 1024 * 1024
MAX_SELECTION_BYTES = 1024
LOG_EVERY = 300             # imprime en el log 1 de cada N paquetes
EVENTS_KEEP = 20_000        # eventos guardados por gafa (copia de seguridad)
CSV_NAMES = {"positions": "posiciones.csv", "displacements": "desplazamientos.csv"}
NO_CACHE = {"Cache-Control": "no-store"}

SCARE_COOLDOWN_S = 3.0      # tiempo mínimo entre dos jumpscares lanzados a todas las gafas

devices: dict[str, dict] = {}
# Jumpscare para todas: el número viaja en cada ACK y cada gafa lo dispara cuando cambia.
# Así no hace falta escribir en el socket de la gafa desde otra tarea ni tocar los paquetes.
scare = {"id": 0, "at": 0.0}
event_log: dict[str, deque] = {}
# dashboard -> gafa a la que está suscrito (None = todas)
dashboard_clients: dict[WebSocket, str | None] = {}
_conn_seq = 0


def log(msg: str) -> None:
    print(msg, flush=True)


def public_state(device_id: str) -> dict:
    d = devices.get(device_id, {})
    return {
        "device_id": device_id,
        "connected": d.get("connected", False),
        "last_seen": d.get("last_seen"),
        "message_number": d.get("message_number", 0),
        "server_hz": round(d.get("server_hz", 0.0), 1),
        "duplicate": d.get("connections", 0) > 1,
        "session_id": d.get("session_id"),
        "seq": d.get("seq"),
        "t": d.get("t"),
        "head": d.get("head"),
        "controllers": d.get("controllers", {}),
        "objs": d.get("objs", {}),
        "stats": d.get("stats", {}),
        "client": d.get("client", "xr"),
    }


async def _safe_send(ws: WebSocket, text: str) -> bool:
    try:
        await asyncio.wait_for(ws.send_text(text), timeout=1.0)
        return True
    except Exception:
        return False


async def broadcast(device_id: str, message: dict) -> None:
    clients = [ws for ws, want in dashboard_clients.items() if want is None or want == device_id]
    if not clients:
        return
    text = json.dumps(message, separators=(",", ":"))
    results = await asyncio.gather(*(_safe_send(ws, text) for ws in clients))
    for ws, ok in zip(clients, results):
        if not ok:
            dashboard_clients.pop(ws, None)


def _code_version() -> str:
    """Huella del JS/CSS de /static: cambia con cada despliegue que toque el código."""
    digest = hashlib.sha256()
    for path in sorted((HERE / "static").rglob("*")):
        if path.is_file() and path.suffix in (".js", ".css"):
            digest.update(path.relative_to(HERE).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


CODE_VERSION = _code_version()
_ASSET_RE = re.compile(r"(/static/[\w./-]+\.(?:js|css))(?![?\w])")


def versioned(html: str) -> str:
    """Pone ?v=<versión> a los JS/CSS de la página y, en el import map, a los módulos que
    se importan entre sí (xr.js → room.js, audio.js). Al cambiar la URL, un navegador que
    tenga en caché el código de antes (la Quest, por ejemplo) ya no puede reutilizarlo."""
    html = _ASSET_RE.sub(rf"\1?v={CODE_VERSION}", html)
    modules = {f"/static/{p.name}": f"/static/{p.name}?v={CODE_VERSION}" for p in sorted((HERE / "static").glob("*.js"))}
    return html.replace('"imports": {', '"imports": { ' + json.dumps(modules)[1:-1] + ",", 1)


def page(name: str) -> HTMLResponse:
    return HTMLResponse(versioned((HERE / name).read_text(encoding="utf-8")))


@app.get("/")
async def home():
    return page("index.html")


@app.get("/dashboard")
async def dashboard():
    return page("dashboard.html")


@app.get("/shitpost")
def gallery_page():
    return page("gallery.html")


@app.get("/api/galeria")
def get_gallery():
    return JSONResponse(gallery_state(), headers=NO_CACHE)


async def read_gallery_body(request: Request, limit: int, detail: str) -> bytearray:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(413, detail, headers=NO_CACHE)
        body.extend(chunk)
    return body


def gallery_kind(kind: str):
    spec = GALLERY_KINDS.get(kind)
    if spec is None:
        raise HTTPException(404, "Tipo de archivo no válido", headers=NO_CACHE)
    return spec


@app.post("/api/galeria")
async def select_gallery_items(request: Request):
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type != "application/json":
        raise HTTPException(415, "La selección debe enviarse en JSON", headers=NO_CACHE)
    body = await read_gallery_body(request, MAX_SELECTION_BYTES, "La selección es demasiado larga")
    try:
        data = json.loads(body)
    except ValueError as error:
        raise HTTPException(400, "La selección debe ser un objeto JSON", headers=NO_CACHE) from error
    if not isinstance(data, dict):
        raise HTTPException(422, "La selección debe ser un objeto JSON", headers=NO_CACHE)
    if "poster_id" in data:  # nombre antiguo del campo del póster
        data.setdefault("selected_id", data.pop("poster_id"))
    if any(value is not None and not isinstance(value, str) for value in data.values()):
        raise HTTPException(422, "Ese archivo no está en la galería", headers=NO_CACHE)
    try:
        state = await run_in_threadpool(gallery_select, data)
    except ValueError as error:
        raise HTTPException(422, str(error), headers=NO_CACHE) from error
    except OSError as error:
        log(f"[AVISO] no se pudo guardar la selección de la galería: {error}")
        raise HTTPException(503, "No se pudo guardar la selección", headers=NO_CACHE) from error
    return JSONResponse(state, headers=NO_CACHE)


@app.post("/api/galeria/archivos/{kind}", status_code=201)
async def upload_gallery_file(request: Request, kind: str):
    spec = gallery_kind(kind)
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    allowed = ("image/",) if spec.media == "image" else ("audio/", "video/")
    if media_type != "application/octet-stream" and not media_type.startswith(allowed):
        detail = "Elige una imagen JPEG, PNG, WebP o GIF" if spec.media == "image" else "Elige un archivo de audio"
        raise HTTPException(415, detail, headers=NO_CACHE)
    limit_mb = spec.max_bytes // (1024 * 1024)
    body = await read_gallery_body(request, spec.max_bytes, f"El archivo supera los {limit_mb} MB")
    name = request.headers.get("x-file-name") or request.headers.get("x-poster-name", "")
    try:
        state = await run_in_threadpool(save_upload, body, name, kind)
    except UploadError as error:
        raise HTTPException(422, str(error), headers=NO_CACHE) from error
    except OSError as error:
        log(f"[AVISO] no se pudo guardar el archivo subido: {error}")
        raise HTTPException(503, "No se pudo guardar el archivo", headers=NO_CACHE) from error
    return JSONResponse(state, status_code=201, headers=NO_CACHE)


@app.delete("/api/galeria/archivos/{kind}/{item_id}")
def delete_gallery_file(kind: str, item_id: str):
    gallery_kind(kind)
    try:
        state = delete_upload(kind, item_id)
    except LookupError as error:
        raise HTTPException(404, str(error), headers=NO_CACHE) from error
    except OSError as error:
        log(f"[AVISO] no se pudo borrar el archivo subido: {error}")
        raise HTTPException(503, "No se pudo borrar el archivo", headers=NO_CACHE) from error
    return JSONResponse(state, headers=NO_CACHE)


@app.get("/api/galeria/archivos/{kind}/{filename}")
def gallery_file(kind: str, filename: str):
    gallery_kind(kind)
    item_id, _, ext = filename.partition(".")
    found = uploaded_file(kind, item_id, ext)
    if found is None:
        raise HTTPException(404, "No se encontró el archivo")
    path, media_type = found
    return FileResponse(path, media_type=media_type, headers={
        "Cache-Control": "public, max-age=31536000, immutable",
        "X-Content-Type-Options": "nosniff",
    })


def dataset_page(page: str, title: str) -> HTMLResponse:
    template = Template((HERE / "demo.html").read_text(encoding="utf-8"))
    return HTMLResponse(versioned(template.substitute(page=page, title=title)))


@app.get("/demo", response_class=HTMLResponse)
def demo():
    return dataset_page("explorer", "Explorador de trazos")


@app.get("/procesar-csv", response_class=HTMLResponse)
def process_csv():
    return dataset_page("import", "Procesar CSV")


def load_dataset(source: str) -> dict:
    if source == "demo":
        return build_datasets(demo_packets())
    if source == "recorded":
        try:
            return build_datasets(recorded_packets())
        except OSError as error:
            log(f"[AVISO] no se pudo leer el registro: {error}")
            raise HTTPException(503, "No se pudo leer el registro de capturas") from error
    raise HTTPException(404, "Origen de datos no válido")


def read_imported_dataset(body: bytearray) -> dict:
    try:
        data = json.loads(body)
    except ValueError as error:
        raise HTTPException(400, "La solicitud debe contener los archivos en JSON") from error
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise HTTPException(400, "Indica los CSV de telemetría que quieres importar")
    try:
        return build_datasets(read_recordings(data["files"]))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


async def import_dataset(request: Request) -> dict:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_IMPORT_BYTES:
            raise HTTPException(413, "La importación supera el límite de 64 MiB por solicitud")
        body.extend(chunk)
    return await run_in_threadpool(read_imported_dataset, body)


def check_csv_kind(kind: str) -> None:
    if kind not in CSV_NAMES:
        raise HTTPException(404, "Tipo de CSV no válido")


def csv_response(result: dict, kind: str) -> Response:
    return Response(dataset_csv(result, kind), media_type="text/csv", headers={
        **NO_CACHE,
        "Content-Disposition": f'attachment; filename="{CSV_NAMES[kind]}"',
    })


@app.get("/api/datasets/{source}")
def get_dataset(source: str):
    return JSONResponse(load_dataset(source), headers=NO_CACHE)


@app.get("/api/datasets/{source}/{kind}.csv")
def get_dataset_csv(source: str, kind: str):
    check_csv_kind(kind)
    return csv_response(load_dataset(source), kind)


@app.post("/api/datasets/import")
async def post_import_dataset(request: Request):
    return JSONResponse(await import_dataset(request), headers=NO_CACHE)


@app.post("/api/datasets/import/{kind}.csv")
async def post_import_dataset_csv(request: Request, kind: str):
    check_csv_kind(kind)
    result = await import_dataset(request)
    return await run_in_threadpool(csv_response, result, kind)


@app.get("/health")
async def health():
    return {"ok": True, "devices": len(devices), "dashboards": len(dashboard_clients)}


@app.get("/devices")
async def get_devices():
    return JSONResponse({k: public_state(k) for k in sorted(devices)})


@app.post("/api/jumpscare")
async def trigger_jumpscare():
    """Lanza un jumpscare en todas las gafas conectadas (les llega con el siguiente ACK)."""
    now = time.time()
    if now - scare["at"] < SCARE_COOLDOWN_S:
        raise HTTPException(429, "Espera unos segundos entre sustos", headers=NO_CACHE)
    scare.update(id=scare["id"] + 1, at=now)
    online = sum(1 for d in devices.values() if d.get("connected"))
    log(f"[!] jumpscare #{scare['id']} para {online} gafas")
    return JSONResponse({"scare": scare["id"], "devices": online}, headers=NO_CACHE)


@app.get("/events/{device_id}")
async def get_events(device_id: str):
    """Copia de seguridad: últimos eventos de una gafa (con la hora del servidor)."""
    if not ID_RE.match(device_id):
        return JSONResponse({"error": "id no válido"}, status_code=400)
    return JSONResponse(list(event_log.get(device_id.upper(), [])))


@app.websocket("/ws")
async def xr_ws(websocket: WebSocket):
    global _conn_seq
    device_id = websocket.query_params.get("device_id", "").strip()
    client_kind = "sim" if websocket.query_params.get("client") == "sim" else "xr"
    if not ID_RE.fullmatch(device_id):
        await websocket.close(code=1008)
        return

    device_id = device_id.upper()
    await websocket.accept()
    _conn_seq += 1
    conn_id = _conn_seq
    legacy_session = f"legacy-{uuid4().hex}"

    d = devices.setdefault(device_id, {"message_number": 0, "connections": 0})
    d.update(connected=True, last_seen=time.time(), conn_id=conn_id, client=client_kind,
             message_number=0, server_hz=0.0, head=None, controllers={}, stats={}, session_id=None)
    d["connections"] = d.get("connections", 0) + 1
    evlog = event_log.setdefault(device_id, deque(maxlen=EVENTS_KEEP))

    counter = 0
    last_t = time.time()
    recording_failed = False
    try:
        if d["connections"] > 1:
            log(f"[AVISO] {device_id}: hay {d['connections']} conexiones con el mismo ID")
        log(f"[+] {device_id}: conectado ({client_kind})")
        await broadcast(device_id, {"type": "device_update", "device": public_state(device_id)})
        while True:
            raw = await websocket.receive_text()
            if len(raw) > MAX_MSG_BYTES:
                continue
            try:
                data = json.loads(raw)
                if not isinstance(data, dict):
                    continue
            except ValueError:
                continue

            counter += 1
            now = time.time()
            dt = now - last_t
            last_t = now
            if dt > 0:
                inst = 1.0 / dt
                d["server_hz"] = inst if counter < 3 else 0.9 * d.get("server_hz", inst) + 0.1 * inst

            session_id = data.get("session_id")
            if not isinstance(session_id, str) or not SESSION_RE.fullmatch(session_id):
                session_id = legacy_session
            d.update(connected=True, last_seen=now, message_number=counter, conn_id=conn_id,
                     seq=data.get("seq"), t=data.get("t"), session_id=session_id,
                     head=data.get("head"), controllers=data.get("controllers") or {},
                     objs=data.get("objs") or d.get("objs") or {},
                     stats=data.get("stats") or {})

            events = data.get("events")
            if not isinstance(events, list):
                events = []
            events = [e for e in events if isinstance(e, dict)][:50]
            for e in events:
                evlog.append({**e, "server_time": now})

            ack = {"ack": counter, "t": data.get("t"), "server_time": now}
            if scare["id"]:
                ack["scare"] = scare["id"]
            # /entregas: guarda la fila y, si la gafa pidió una predicción, la lanza; el resultado vuelve en el ACK
            pred = paquete_gafas(device_id, session_id, data, events, now)
            if pred is not None:
                ack["pred"] = pred
            recorded = capture_packet(device_id, session_id, data, events, now)
            if recorded is not None:
                try:
                    append_packet(recorded)
                    ack["recorded"] = True
                    recording_failed = False
                except OSError as error:
                    ack["recorded"] = False
                    if not recording_failed:
                        log(f"[AVISO] {device_id}: no se pudo archivar la captura: {error}")
                    recording_failed = True

            if counter == 1 or counter % LOG_EVERY == 0:
                h = d["head"] or {}
                try:
                    log(f"{device_id} #{counter}  {d['server_hz']:.1f} Hz  "
                        f"head=({float(h.get('x', 0)):.2f},{float(h.get('y', 0)):.2f},{float(h.get('z', 0)):.2f})")
                except (TypeError, ValueError, AttributeError):
                    pass
            for e in events:
                if e.get("type") == "label":
                    log(f"{device_id} etiqueta {e.get('label')}")

            # ACK: devolvemos el reloj del cliente para que la gafa mida la latencia (RTT)
            await websocket.send_text(json.dumps(ack, separators=(",", ":")))
            # "packet": true marca un paquete real (el dashboard solo graba estos, sin duplicados)
            await broadcast(device_id, {"type": "device_update", "packet": True, "server_time": now,
                                        "events": events, "device": public_state(device_id)})

    except WebSocketDisconnect:
        pass
    except Exception as e:  # cualquier fallo de red no debe dejar la gafa "colgada"
        log(f"[AVISO] {device_id}: {type(e).__name__}: {e}")
    finally:
        d["connections"] = max(0, d.get("connections", 1) - 1)
        # Solo la marcamos desconectada si no hay otra conexión viva con el mismo ID
        if d["connections"] == 0:
            d["connected"] = False
            d["last_seen"] = time.time()
        log(f"[-] {device_id}: desconectado")
        await broadcast(device_id, {"type": "device_update", "device": public_state(device_id)})


@app.websocket("/dashboard-ws")
async def dashboard_ws(websocket: WebSocket):
    want = websocket.query_params.get("device", "").strip().upper() or None
    if want is not None and not ID_RE.match(want):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    dashboard_clients[websocket] = want
    ids = sorted(devices) if want is None else [want] if want in devices else []
    await _safe_send(websocket, json.dumps({
        "type": "snapshot",
        "devices": {k: public_state(k) for k in ids},
    }))
    try:
        while True:
            await websocket.receive_text()
    except Exception:
        pass
    finally:
        dashboard_clients.pop(websocket, None)
