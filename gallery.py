"""Catálogo local y selección compartida del póster de la sala."""

import json
import os
import re
import unicodedata
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Lock
from urllib.parse import unquote
from uuid import uuid4

from PIL import Image, ImageOps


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
DEFAULT_STATE_FILE = Path(__file__).with_name(".poster-selection.json")
UPLOAD_ID = re.compile(r"upload-[a-f0-9]{32}")
IMAGE_FORMATS = ("JPEG", "PNG", "WEBP", "GIF")
MAX_IMAGE_PIXELS = 24_000_000
MAX_IMAGE_SIZE = (1280, 1280)
state_lock = Lock()
image_lock = Lock()


class PosterImageError(Exception):
    """El contenido de la subida no se puede convertir en un póster."""


def state_path() -> Path:
    configured = os.environ.get("XR_POSTER_STATE_FILE")
    return Path(configured) if configured else DEFAULT_STATE_FILE


def uploads_path() -> Path:
    return state_path().parent / ".poster-uploads"


def uploaded_image_path(poster_id: str) -> Path | None:
    if not UPLOAD_ID.fullmatch(poster_id):
        return None
    path = uploads_path() / poster_id / "poster.webp"
    return path if path.is_file() else None


def gallery_posters() -> list[dict]:
    posters = list(POSTERS)
    try:
        entries = sorted(uploads_path().iterdir())
    except OSError:
        return posters
    for entry in entries:
        poster_id = entry.name
        if uploaded_image_path(poster_id) is None:
            continue
        try:
            info = json.loads((entry / "poster.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        title = info.get("title") if isinstance(info, dict) else None
        if isinstance(title, str) and title:
            posters.append({
                "id": poster_id,
                "title": title,
                "url": f"/api/galeria/imagenes/{poster_id}.webp",
                "alt": f"Póster subido: {title}",
            })
    return posters


def read_selection() -> str | None:
    try:
        with state_lock:
            state = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    selected = state.get("poster_id") if isinstance(state, dict) else None
    return selected if isinstance(selected, str) else None


def gallery_state() -> dict:
    selected = read_selection()
    posters = gallery_posters()
    return {
        "posters": posters,
        "selected_id": selected if any(poster["id"] == selected for poster in posters) else None,
    }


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


def select_poster(poster_id: str | None) -> dict:
    posters = gallery_posters()
    if poster_id is not None and not any(poster["id"] == poster_id for poster in posters):
        raise ValueError("El póster elegido no está en la galería")
    save_selection(poster_id)
    return {"posters": posters, "selected_id": poster_id}


def poster_title(encoded_name: str) -> str:
    try:
        name = unicodedata.normalize("NFKC", unquote(encoded_name, errors="strict"))
    except UnicodeDecodeError:
        name = ""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    title = "".join(char if char.isalnum() or char in " ._-()¡!¿?" else " " for char in Path(name).stem)
    return " ".join(title.split())[:80].strip(" ._-") or "Imagen subida"


def normalize_image(body: bytearray) -> bytes:
    try:
        with image_lock, Image.open(BytesIO(body), formats=IMAGE_FORMATS) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise PosterImageError("La imagen supera los 24 megapíxeles")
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
        raise PosterImageError("La imagen supera los 24 megapíxeles") from error
    except (OSError, ValueError, SyntaxError, EOFError, OverflowError) as error:
        raise PosterImageError("El archivo debe ser una imagen JPEG, PNG, WebP o GIF válida") from error


def save_upload(body: bytearray, encoded_name: str) -> dict:
    image = normalize_image(body)
    title = poster_title(encoded_name)
    poster_id = f"upload-{uuid4().hex}"
    path = uploads_path()
    path.mkdir(parents=True, exist_ok=True)
    # Publica la imagen y su título juntos, una vez escritos ambos archivos.
    with TemporaryDirectory(dir=path) as temp:
        staged = Path(temp) / poster_id
        staged.mkdir()
        (staged / "poster.webp").write_bytes(image)
        (staged / "poster.json").write_text(
            json.dumps({"title": title}, ensure_ascii=False), encoding="utf-8",
        )
        staged.rename(path / poster_id)
    return {**gallery_state(), "uploaded_id": poster_id}
