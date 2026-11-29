"""XR DATA LAB v4 — servidor ligero (FastAPI + WebSockets).

Hace de "repetidor": recibe la telemetría de cada Meta Quest por /ws,
guarda SOLO el último estado de cada gafa en memoria y lo reenvía a los
dashboards conectados por /dashboard-ws. No hay base de datos ni cálculo
pesado: está pensado para caber en la capa gratuita de Render.
"""

import asyncio
import json
import re
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title="XR DATA LAB v4")
HERE = Path(__file__).parent
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
MAX_MSG_BYTES = 16_000      # un paquete normal ocupa ~1 KB
LOG_EVERY = 100             # imprime en el log 1 de cada N paquetes

devices: dict[str, dict] = {}
dashboard_clients: set[WebSocket] = set()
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
        "head": d.get("head"),
        "controllers": d.get("controllers", {}),
        "stats": d.get("stats", {}),
        "client": d.get("client", "xr"),
    }


async def _safe_send(ws: WebSocket, text: str) -> bool:
    try:
        await asyncio.wait_for(ws.send_text(text), timeout=1.0)
        return True
    except Exception:
        return False


async def broadcast(message: dict) -> None:
    if not dashboard_clients:
        return
    text = json.dumps(message, separators=(",", ":"))
    clients = list(dashboard_clients)
    results = await asyncio.gather(*(_safe_send(ws, text) for ws in clients))
    for ws, ok in zip(clients, results):
        if not ok:
            dashboard_clients.discard(ws)


@app.get("/")
async def home():
    return FileResponse(HERE / "index.html")


@app.get("/dashboard")
async def dashboard():
    return FileResponse(HERE / "dashboard.html")


@app.get("/health")
async def health():
    return {"ok": True, "devices": len(devices), "dashboards": len(dashboard_clients)}


@app.get("/devices")
async def get_devices():
    return JSONResponse({k: public_state(k) for k in sorted(devices)})


@app.websocket("/ws")
async def xr_ws(websocket: WebSocket):
    global _conn_seq
    device_id = websocket.query_params.get("device_id", "").strip()
    client_kind = "sim" if websocket.query_params.get("client") == "sim" else "xr"
    if not ID_RE.match(device_id):
        await websocket.close(code=1008)
        return

    await websocket.accept()
    _conn_seq += 1
    conn_id = _conn_seq

    d = devices.setdefault(device_id, {"message_number": 0, "connections": 0})
    d.update(connected=True, last_seen=time.time(), conn_id=conn_id, client=client_kind,
             message_number=0, server_hz=0.0, head=None, controllers={}, stats={})
    d["connections"] = d.get("connections", 0) + 1

    counter = 0
    last_t = time.time()
    try:
        if d["connections"] > 1:
            log(f"[AVISO] {device_id}: hay {d['connections']} conexiones con el mismo ID")
        log(f"[+] {device_id}: conectado ({client_kind})")
        await broadcast({"type": "device_update", "device": public_state(device_id)})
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

            d.update(connected=True, last_seen=now, message_number=counter, conn_id=conn_id,
                     head=data.get("head"), controllers=data.get("controllers") or {},
                     stats=data.get("stats") or {})

            if counter == 1 or counter % LOG_EVERY == 0:
                h = d["head"] or {}
                try:
                    log(f"{device_id} #{counter}  {d['server_hz']:.1f} Hz  "
                        f"head=({float(h.get('x', 0)):.2f},{float(h.get('y', 0)):.2f},{float(h.get('z', 0)):.2f})")
                except (TypeError, ValueError, AttributeError):
                    pass

            # ACK: devolvemos el reloj del cliente para que la gafa mida la latencia (RTT)
            await websocket.send_text(json.dumps(
                {"ack": counter, "t": data.get("t"), "server_time": now}, separators=(",", ":")))
            await broadcast({"type": "device_update", "device": public_state(device_id)})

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
        await broadcast({"type": "device_update", "device": public_state(device_id)})


@app.websocket("/dashboard-ws")
async def dashboard_ws(websocket: WebSocket):
    await websocket.accept()
    dashboard_clients.add(websocket)
    await _safe_send(websocket, json.dumps({
        "type": "snapshot",
        "devices": {k: public_state(k) for k in sorted(devices)},
    }))
    try:
        while True:
            await websocket.receive_text()
    except Exception:
        pass
    finally:
        dashboard_clients.discard(websocket)
