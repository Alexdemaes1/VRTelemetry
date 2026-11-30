"""Archivos subidos para personalizar la sala y qué se usa de cada tipo.

Solo hay contenido subido por el profesorado (nada predefinido):

- ``poster``: imagen del cartel del taller (se elige una o el cartel original).
- ``scare_image``: imagen del jumpscare (se elige una o la cara dibujada por código).
- ``scare_sound``: sonido del jumpscare (se elige uno o el grito sintetizado).
- ``music``: canciones de la radio; todas aparecen como emisoras.
"""

import json
import os
import re
import shutil
import time
import unicodedata
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Lock
from urllib.parse import unquote
from uuid import uuid4

from PIL import Image, ImageOps


@dataclass(frozen=True)
class Kind:
    media: str               # "image" | "audio"
    state_key: str | None    # campo de la selección (None = no se elige, se usan todos)
    list_key: str            # campo del catálogo en /api/galeria
    max_bytes: int
    label: str               # para el texto alternativo de las imágenes


MiB = 1024 * 1024
KINDS = {
    "poster": Kind("image", "selected_id", "posters", 10 * MiB, "Póster subido"),
    "scare_image": Kind("image", "scare_image_id", "scare_images", 10 * MiB, "Imagen del jumpscare"),
    "scare_sound": Kind("audio", "scare_sound_id", "scare_sounds", 8 * MiB, "Sonido del jumpscare"),
    "music": Kind("audio", None, "music", 30 * MiB, "Canción"),
}
STATE_KEYS = {kind.state_key: name for name, kind in KINDS.items() if kind.state_key}
DEFAULT_STATE_FILE = Path(__file__).with_name(".poster-selection.json")
UPLOAD_ID = re.compile(r"upload-[a-f0-9]{32}")
IMAGE_FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
MAX_IMAGE_PIXELS = 24_000_000
MAX_IMAGE_SIZE = (1280, 1280)
AUDIO_TYPES = {
    "mp3": "audio/mpeg", "ogg": "audio/ogg", "wav": "audio/wav",
    "m4a": "audio/mp4", "webm": "audio/webm", "flac": "audio/flac",
}
state_lock = Lock()
image_lock = Lock()
upload_lock = Lock()
_last_created = 0.0


class UploadError(Exception):
    """El contenido subido no se puede usar."""


# Nombre antiguo, por si algún código externo lo importaba.
PosterImageError = UploadError


def state_path() -> Path:
    configured = os.environ.get("XR_POSTER_STATE_FILE")
    return Path(configured) if configured else DEFAULT_STATE_FILE


def uploads_path(kind: str = "poster") -> Path:
    return state_path().parent / ".gallery-uploads" / kind


def _item_dir(kind: str, item_id: str) -> Path | None:
    if kind not in KINDS or not UPLOAD_ID.fullmatch(item_id):
        return None
    path = uploads_path(kind) / item_id
    return path if path.is_dir() else None


def _read_meta(path: Path) -> dict | None:
    try:
        meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(meta, dict) or not isinstance(meta.get("title"), str):
        return None
    if meta.get("ext") not in {"webp", *AUDIO_TYPES}:
        return None
    return meta if (path / f"file.{meta['ext']}").is_file() else None


def uploaded_file(kind: str, item_id: str, ext: str) -> tuple[Path, str] | None:
    """Ruta y tipo MIME de un archivo subido, o None si no existe."""
    path = _item_dir(kind, item_id)
    meta = _read_meta(path) if path else None
    if meta is None or meta["ext"] != ext:
        return None
    media_type = "image/webp" if ext == "webp" else AUDIO_TYPES[ext]
    return path / f"file.{ext}", media_type


def uploaded_image_path(item_id: str) -> Path | None:
    found = uploaded_file("poster", item_id, "webp")
    return found[0] if found else None


def list_items(kind: str) -> list[dict]:
    spec = KINDS[kind]
    try:
        entries = list(uploads_path(kind).iterdir())
    except OSError:
        return []
    items = []
    for entry in entries:
        if not UPLOAD_ID.fullmatch(entry.name):
            continue
        meta = _read_meta(entry)
        if meta is None:
            continue
        item = {
            "id": entry.name,
            "title": meta["title"],
            "url": f"/api/galeria/archivos/{kind}/{entry.name}.{meta['ext']}",
        }
        if spec.media == "image":
            item["alt"] = f"{spec.label}: {meta['title']}"
        created = meta.get("created")
        items.append((created if isinstance(created, (int, float)) else 0, entry.name, item))
    return [item for *_, item in sorted(items, key=lambda entry: entry[:2])]


def read_selection() -> dict:
    try:
        with state_lock:
            state = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(state, dict):
        return {}
    # Formato antiguo: {"poster_id": ...}
    if "poster_id" in state and "selected_id" not in state:
        state["selected_id"] = state["poster_id"]
    return {key: state[key] for key in STATE_KEYS if isinstance(state.get(key), str)}


def gallery_state() -> dict:
    selection = read_selection()
    state = {}
    for name, spec in KINDS.items():
        items = list_items(name)
        state[spec.list_key] = items
        if spec.state_key:
            chosen = selection.get(spec.state_key)
            state[spec.state_key] = chosen if any(item["id"] == chosen for item in items) else None
    return state


def save_selection(selection: dict) -> None:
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
                json.dump(selection, temp)
            temp_path.replace(path)
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)


def select(changes: dict) -> dict:
    """Aplica una selección parcial, p. ej. {"scare_image_id": "upload-…"} o {"selected_id": None}."""
    if not changes or not set(changes) <= set(STATE_KEYS):
        raise ValueError("Indica qué quieres usar en la sala")
    state = gallery_state()
    for key, value in changes.items():
        items = state[KINDS[STATE_KEYS[key]].list_key]
        if value is not None and not any(item["id"] == value for item in items):
            raise ValueError("Ese archivo no está en la galería")
    selection = {key: state[key] for key in STATE_KEYS}
    selection.update(changes)
    save_selection(selection)
    return gallery_state()


def select_poster(poster_id: str | None) -> dict:
    return select({"selected_id": poster_id})


def file_title(encoded_name: str, fallback: str) -> str:
    try:
        name = unicodedata.normalize("NFKC", unquote(encoded_name, errors="strict"))
    except UnicodeDecodeError:
        name = ""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    title = "".join(char if char.isalnum() or char in " ._-()¡!¿?" else " " for char in Path(name).stem)
    return " ".join(title.split())[:80].strip(" ._-") or fallback


def poster_title(encoded_name: str) -> str:
    return file_title(encoded_name, "Imagen subida")


def normalize_image(body: bytearray) -> bytes:
    try:
        with image_lock, Image.open(BytesIO(body), formats=IMAGE_FORMATS) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise UploadError("La imagen supera los 24 megapíxeles")
            image = ImageOps.exif_transpose(source)
            mode = "RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB"
            if image.mode != mode:
                image = image.convert(mode)
            image.thumbnail(MAX_IMAGE_SIZE, Image.Resampling.LANCZOS)
            image.info.clear()
            output = BytesIO()
            image.save(output, format="WEBP", quality=85)
            return output.getvalue()
    except Image.DecompressionBombError as error:
        raise UploadError("La imagen supera los 24 megapíxeles") from error
    except (OSError, ValueError, SyntaxError, EOFError, OverflowError) as error:
        raise UploadError("El archivo debe ser una imagen JPEG, PNG, WebP o GIF válida") from error


def audio_format(body: bytes) -> str:
    """Reconoce el formato por su cabecera (no se recodifica nada)."""
    head = bytes(body[:12])
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[4:8] == b"ftyp":
        return "m4a"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "webm"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "mp3"
    raise UploadError("El archivo debe ser un audio MP3, OGG, WAV, M4A, WebM o FLAC")


def _created_stamp() -> float:
    """Marca de subida estrictamente creciente (el reloj puede repetir valores)."""
    global _last_created
    with upload_lock:
        _last_created = max(time.time(), _last_created + 1e-6)
        return _last_created


def save_upload(body: bytearray, encoded_name: str, kind: str = "poster") -> dict:
    spec = KINDS[kind]
    if not body:
        raise UploadError("El archivo está vacío")
    if spec.media == "image":
        data, ext, fallback = normalize_image(body), "webp", "Imagen subida"
    else:
        data, ext, fallback = bytes(body), audio_format(body), "Audio subido"
    meta = {"title": file_title(encoded_name, fallback), "ext": ext, "created": _created_stamp()}
    item_id = f"upload-{uuid4().hex}"
    path = uploads_path(kind)
    path.mkdir(parents=True, exist_ok=True)
    # Publica el archivo y sus datos juntos, una vez escritos ambos.
    with TemporaryDirectory(dir=path, prefix=".tmp-") as temp:
        staged = Path(temp) / item_id
        staged.mkdir()
        (staged / f"file.{ext}").write_bytes(data)
        (staged / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        staged.rename(path / item_id)
    return {**gallery_state(), "uploaded_id": item_id}


def delete_upload(kind: str, item_id: str) -> dict:
    path = _item_dir(kind, item_id)
    if path is None:
        raise LookupError("No se encontró el archivo")
    with upload_lock:
        shutil.rmtree(path)
    return gallery_state()
