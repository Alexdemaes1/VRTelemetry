"""Archivo de los paquetes necesarios para reconstruir los dibujos."""

import json
import os
from pathlib import Path

DEFAULT_DIR = Path(__file__).parent / ".recordings"


def journal_path() -> Path:
    return Path(os.environ.get("XR_RECORDINGS_DIR", DEFAULT_DIR)) / "packets.jsonl"


def capture_packet(device_id: str, session_id: str, packet: dict, events: list, now: float) -> dict | None:
    controllers = packet.get("controllers")
    controllers = controllers if isinstance(controllers, dict) else {}
    tips = {}
    for hand in ("left", "right"):
        controller = controllers.get(hand)
        if isinstance(controller, dict):
            tips[hand] = {key: controller.get(key) for key in ("tx", "ty", "tz", "ink")}
    if not events and not any(tip["ink"] is True for tip in tips.values()):
        return None
    return {
        "device_id": device_id,
        "session_id": session_id,
        "seq": packet.get("seq"),
        "t": packet.get("t"),
        "server_time": now,
        "controllers": tips,
        "events": events,
    }


def append_packet(packet: dict) -> None:
    path = journal_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(packet, separators=(",", ":")) + "\n").encode("utf-8")
    with path.open("ab", buffering=0) as journal:
        if journal.write(line) != len(line):
            raise OSError("Escritura incompleta en el archivo de telemetría")


def recorded_packets():
    try:
        journal = journal_path().open("rb")
    except FileNotFoundError:
        return
    with journal:
        remaining = os.fstat(journal.fileno()).st_size
        while remaining:
            line = journal.readline(remaining)
            if not line:
                break
            remaining -= len(line)
            if line.endswith(b"\n"):
                try:
                    packet = json.loads(line)
                except ValueError:
                    continue
                if isinstance(packet, dict) and "device_id" in packet:
                    yield packet
