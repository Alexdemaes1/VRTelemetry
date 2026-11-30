"""Catálogo local y selección compartida del póster de la sala."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock


POSTERS = [
    {
        "id": poster_id,
        "title": title,
        "url": f"/static/img/shitpost/{poster_id}.webp",
        "alt": alt,
    }
    for poster_id, title, alt in (
        ("capibara-qa", "Capibara de QA", "Una capibara con visor VR y teclado. Funciona en local."),
        ("paloma-datos", "¿Y los datos?", "Una paloma sobre un teclado frente a gráficos de datos."),
        ("gato-render", "El render va fino", "Un gato naranja tumbado entre cables y servidores."),
        ("patito-produccion", "Patito en producción", "Un patito de goma sobre un portátil. Yo lo subo."),
    )
]
POSTER_IDS = frozenset(poster["id"] for poster in POSTERS)
DEFAULT_STATE_FILE = Path(__file__).with_name(".poster-selection.json")
state_lock = Lock()


def state_path() -> Path:
    configured = os.environ.get("XR_POSTER_STATE_FILE")
    return Path(configured) if configured else DEFAULT_STATE_FILE


def read_selection() -> str | None:
    try:
        with state_lock:
            state = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    selected = state.get("poster_id") if isinstance(state, dict) else None
    return selected if isinstance(selected, str) and selected in POSTER_IDS else None


def save_selection(poster_id: str | None) -> None:
    path = state_path()
    temp_path = None
    with state_lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, delete=False,
                prefix=f"{path.name}.", suffix=".tmp",
            ) as temp:
                temp_path = Path(temp.name)
                json.dump({"poster_id": poster_id}, temp)
            temp_path.replace(path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
