"""/entregas: la ETL y el modelo de un grupo, vinculados a sus gafas.

La entrega oficial se hace en Canvas. Esto sirve para verlos funcionar en las gafas:
  1. Desde el portátil, el grupo escribe el ID de sus gafas y sube etl.py, modelo.py y un
     archivo de modelo. Se comprueban con muestra.csv y, si funcionan, quedan activos.
  2. En las gafas, el alumno dibuja y pulsa PREDECIR. Las gafas mandan un evento predict; el
     servidor recorta las filas de ese dibujo, ejecuta la ETL y el modelo del grupo y devuelve
     la etiqueta en el ACK. Las gafas la enseñan en un popup.

El código de los alumnos nunca se importa en este proceso: se ejecuta con ejecutor.py en un
subproceso `python -I -B` con entorno vacío, límite de tiempo y, en Linux, límites de memoria,
CPU y escritura. Solo hay una ejecución a la vez; el resto espera.

Variables de entorno opcionales:
  ENTREGAS_DIR        carpeta donde se guardan (por defecto ./.entregas). En Render gratis se borra al reiniciar.
  CODIGO_CLASE        si se define, hace falta para subir o borrar
  ENTREGAS_TIMEOUT    segundos de la comprobación al subir (120)
  PREDICCION_TIMEOUT  segundos de una predicción (30)
  ENTREGAS_MEM_MB     límite de memoria del subproceso en Linux (2048)
  ENTREGAS_PRECARGA   0 para no usar el proceso precargado en Linux (por defecto se usa)
"""
from __future__ import annotations

import asyncio
import contextlib
import csv
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from datasets import build_datasets, dataset_csv, read_recordings

router = APIRouter()

BASE = Path(__file__).resolve().parent
RAIZ = BASE.parent
EJECUTOR = BASE / "ejecutor.py"
MUESTRA = BASE / "ejemplos" / "muestra.csv"
DATA_DIR = Path(os.environ.get("ENTREGAS_DIR", RAIZ / ".entregas")).resolve()
GAFAS = DATA_DIR / "gafas"
CODIGO_CLASE = os.environ.get("CODIGO_CLASE", "").strip()
TIMEOUT_S = int(os.environ.get("ENTREGAS_TIMEOUT", "120"))
TIMEOUT_PRED_S = int(os.environ.get("PREDICCION_TIMEOUT", "30"))
MEM_MB = int(os.environ.get("ENTREGAS_MEM_MB", "2048"))
USAR_PRECARGA = os.name == "posix" and hasattr(os, "fork") and os.environ.get("ENTREGAS_PRECARGA", "1") != "0"

MAX_PY = 1024 * 1024
MAX_MODELO = 60 * 1024 * 1024
EXT_MODELO = (".joblib", ".pkl", ".pickle", ".onnx")
EXT_REDES = (".h5", ".keras", ".pt", ".pth", ".pb", ".ckpt", ".safetensors")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
FILAS_POR_GAFA = 6000          # ~2 minutos de paquetes: de sobra para un dibujo
PRED_ACK_S = 60                # segundos que la predicción viaja en los ACK
PREDICCIONES_GUARDADAS = 10

CABECERA = ["iso_time", "server_time", "device_id", "session_id", "seq", "t_device",
            *[f"head_{k}" for k in ("x", "y", "z", "qx", "qy", "qz", "qw")],
            *[f"{m}_{k}" for m in ("left", "right") for k in
              ("x", "y", "z", "qx", "qy", "qz", "qw", "tip_x", "tip_y", "tip_z", "trigger", "grip", "ink")],
            "events"]
CORTAN_DIBUJO = {"label", "clear", "predict"}

_cola = asyncio.Semaphore(1)
_tareas: set[asyncio.Task] = set()
_filas: dict[str, deque] = {}               # filas CSV recientes de cada gafa
_pred: dict[str, dict] = {}                 # última predicción de cada gafa (viaja en el ACK)
_historial: dict[str, deque] = {}           # últimas predicciones, para la página
_referencia_muestra: dict[str, str] | None = None


# ───────────────────────────── utilidades ─────────────────────────────
def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _leer_json(ruta: Path, defecto=None):
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defecto


def _escribir_json(ruta: Path, datos) -> None:
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(ruta)


def _gafa(device_id: str) -> str:
    device_id = (device_id or "").strip()
    if not ID_RE.fullmatch(device_id):
        raise HTTPException(400, "El ID de las gafas solo puede tener letras, números, - y _ (máximo 20)")
    return device_id.upper()


def _comprobar_codigo(codigo: str) -> None:
    if CODIGO_CLASE and not secrets.compare_digest(codigo.strip().encode(), CODIGO_CLASE.encode()):
        raise HTTPException(403, "Código de clase incorrecto")


def _texto_csv(filas) -> str:
    salida = io.StringIO(newline="")
    escritor = csv.writer(salida, lineterminator="\n")
    escritor.writerow(CABECERA)
    escritor.writerows(filas)
    return salida.getvalue()


def _referencia(texto: str, nombre: str) -> dict[str, str]:
    """Datasets de datasets.py (la ETL de referencia) para un CSV, como texto."""
    resultado = build_datasets(read_recordings([{"name": nombre, "text": texto}]))
    return {"posiciones": dataset_csv(resultado, "positions"),
            "desplazamientos": dataset_csv(resultado, "displacements")}


def _referencia_de_muestra() -> dict[str, str]:
    global _referencia_muestra
    if _referencia_muestra is None:
        _referencia_muestra = _referencia(MUESTRA.read_text(encoding="utf-8"), MUESTRA.name)
    return _referencia_muestra


# ───────────────────────────── ejecución aislada ─────────────────────────────
def _limites(segundos: int):
    def aplicar():  # se ejecuta en el hijo antes de exec (solo POSIX)
        import resource
        memoria = MEM_MB * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memoria, memoria))
        resource.setrlimit(resource.RLIMIT_CPU, (segundos + 5, segundos + 10))
        resource.setrlimit(resource.RLIMIT_FSIZE, (50 * 1024 * 1024, 50 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.setsid()
    return aplicar


def _fallo(orden: str, mensaje: str, detalle: str = "") -> dict:
    return {"modo": orden, "ok": False, "comprobaciones": [{"nivel": "error", "paso": "servidor", "mensaje": mensaje}],
            "etl": {}, "modelo": {}, "tiempos": {}, "salida_alumno": detalle}


class _Precargado:
    """Proceso "ejecutor.py precargado" con las librerías ya importadas (solo Linux).

    Cada ejecución es un clon suyo (fork) con los mismos límites y guardián que el subproceso
    normal, pero sin pagar otra vez el arranque de Python y de pandas, sklearn y onnxruntime.
    Si algo falla, ejecutar() devuelve None y se usa el subproceso normal."""

    MAX_FALLOS = 3

    def __init__(self):
        self.proceso: subprocess.Popen | None = None
        self.cerrojo = threading.Lock()
        self.fallos = 0

    @staticmethod
    def _linea(proceso: subprocess.Popen, limite: float) -> str:
        import select
        fd, datos, fin = proceso.stdout.fileno(), b"", time.monotonic() + limite
        while not datos.endswith(b"\n"):
            quedan = fin - time.monotonic()
            if quedan <= 0 or not select.select([fd], [], [], quedan)[0]:
                raise TimeoutError("el proceso precargado no contesta")
            trozo = os.read(fd, 4096)
            if not trozo:
                raise EOFError("el proceso precargado ha terminado")
            datos += trozo
        return datos.decode("utf-8", "replace").strip()

    def _arrancar(self) -> None:
        tmp = tempfile.mkdtemp(prefix="xr_precarga_")
        env = {"PATH": os.environ.get("PATH", ""), "HOME": tmp, "TMPDIR": tmp, "TEMP": tmp, "TMP": tmp,
               "PYTHONHASHSEED": "0", "PYTHONIOENCODING": "utf-8", "OMP_NUM_THREADS": "1",
               "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "LOKY_MAX_CPU_COUNT": "1"}
        proceso = subprocess.Popen([sys.executable, "-I", "-B", str(EJECUTOR), "precargado"], cwd=tmp, env=env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   start_new_session=True)
        try:
            if self._linea(proceso, 300) != "listo":
                raise RuntimeError("respuesta inesperada al arrancar")
        except Exception:
            proceso.kill()
            raise
        self.proceso = proceso

    def _parar(self) -> None:
        if self.proceso is not None:
            with contextlib.suppress(Exception):
                self.proceso.kill()
                self.proceso.wait(5)
        self.proceso = None

    def calentar(self) -> None:
        with self.cerrojo:
            try:
                if self.proceso is None:
                    self._arrancar()
            except Exception as error:  # noqa: BLE001
                self.fallos += 1
                print(f"[entregas] no se pudo arrancar el proceso precargado: {error}", flush=True)

    def ejecutar(self, args: list[str], cwd: Path, tmp: Path, segundos: int) -> dict | None:
        if self.fallos >= self.MAX_FALLOS:
            return None
        with self.cerrojo:
            try:
                if self.proceso is None or self.proceso.poll() is not None:
                    self._arrancar()
                pedido = {"args": args, "cwd": str(cwd), "tmp": str(tmp), "segundos": segundos, "mem_mb": MEM_MB}
                self.proceso.stdin.write((json.dumps(pedido) + "\n").encode("utf-8"))
                self.proceso.stdin.flush()
                respuesta = json.loads(self._linea(self.proceso, segundos + 30))
                self.fallos = 0
                return respuesta
            except Exception as error:  # noqa: BLE001
                self.fallos += 1
                print(f"[entregas] proceso precargado: {type(error).__name__}: {error}; uso el subproceso normal",
                      flush=True)
                self._parar()
                return None


_precargado = _Precargado()
if USAR_PRECARGA:
    threading.Thread(target=_precargado.calentar, daemon=True).start()


def _sin_informe(orden: str, codigo: int, error: str = "") -> dict:
    motivo = "se quedó sin memoria o fue detenido" if codigo < 0 or "MemoryError" in error \
        else f"terminó con código {codigo}"
    return _fallo(orden, f"El proceso {motivo} sin dejar informe.", error)


def _agotado(orden: str, segundos: int) -> dict:
    return _fallo(orden, f"Tardó más de {segundos} s y se ha detenido. "
                         "Revisa si hay bucles que no terminan o cálculos demasiado lentos.")


def ejecutar(orden: str, carpeta: Path, csv_texto: str, referencia: dict[str, str] | None, segundos: int) -> dict:
    """Lanza ejecutor.py en un subproceso aislado y devuelve su informe."""
    with tempfile.TemporaryDirectory(prefix="xr_run_") as tmp:
        tmp = Path(tmp)
        trabajo = tmp / "entrega"
        shutil.copytree(carpeta, trabajo, ignore=shutil.ignore_patterns("__pycache__", "*.json"))
        entrada = tmp / "entrada.csv"
        entrada.write_text(csv_texto, encoding="utf-8", newline="")
        cmd = [sys.executable, "-I", "-B", str(EJECUTOR), orden, "--carpeta", str(trabajo), "--csv", str(entrada),
               "--salida", str(tmp / "informe.json")]
        if referencia:
            (tmp / "referencia").mkdir()
            for nombre, texto in referencia.items():
                (tmp / "referencia" / f"{nombre}.csv").write_text(texto, encoding="utf-8", newline="")
            cmd += ["--referencia", str(tmp / "referencia")]
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp), "TMPDIR": str(tmp), "TEMP": str(tmp),
               "TMP": str(tmp), "PYTHONHASHSEED": "0", "PYTHONIOENCODING": "utf-8", "OMP_NUM_THREADS": "1",
               "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "LOKY_MAX_CPU_COUNT": "1"}
        if os.name == "nt":  # Windows necesita esta variable para arrancar Python
            env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "")
        t0 = time.time()
        clon = _precargado.ejecutar(cmd[4:], trabajo, tmp, segundos) if USAR_PRECARGA else None
        if clon is not None:
            if clon.get("agotado"):
                return _agotado(orden, segundos)
            informe = _leer_json(tmp / "informe.json")
            if informe is None:
                return _sin_informe(orden, int(clon.get("codigo", 1)))
        else:
            try:
                proceso = subprocess.run(cmd, cwd=trabajo, env=env, capture_output=True, timeout=segundos,
                                         preexec_fn=_limites(segundos) if os.name == "posix" else None)
            except subprocess.TimeoutExpired:
                return _agotado(orden, segundos)
            informe = _leer_json(tmp / "informe.json")
            if informe is None:
                return _sin_informe(orden, proceso.returncode,
                                    (proceso.stderr or b"").decode("utf-8", "replace")[-1500:])
    informe.setdefault("tiempos", {})["proceso_s"] = round(time.time() - t0, 2)
    informe["tiempos"]["precargado"] = clon is not None
    return informe


async def _en_cola(orden: str, carpeta: Path, csv_texto: str, referencia, segundos: int) -> dict:
    async with _cola:
        try:
            return await asyncio.to_thread(ejecutar, orden, carpeta, csv_texto, referencia, segundos)
        except Exception as error:  # noqa: BLE001
            return _fallo(orden, f"Error interno del servidor: {type(error).__name__}: {error}")


# ───────────────────────────── gafas: filas y predicción ─────────────────────────────
def _num(valor):
    return valor if isinstance(valor, (int, float)) and not isinstance(valor, bool) else ""


def fila_csv(device_id: str, session_id: str, paquete: dict, eventos: list, ahora: float) -> list:
    """Fila del CSV del dashboard para un paquete (mismo formato que dashboard.html)."""
    fila = [datetime.fromtimestamp(ahora, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            f"{ahora:.3f}", device_id, session_id, _num(paquete.get("seq")), _num(paquete.get("t"))]
    cabeza = paquete.get("head") if isinstance(paquete.get("head"), dict) else None
    fila += [_num(cabeza.get(k)) for k in ("x", "y", "z", "qx", "qy", "qz", "qw")] if cabeza else [""] * 7
    mandos = paquete.get("controllers") if isinstance(paquete.get("controllers"), dict) else {}
    for mano in ("left", "right"):
        m = mandos.get(mano)
        if isinstance(m, dict):
            fila += [_num(m.get(k)) for k in ("x", "y", "z", "qx", "qy", "qz", "qw", "tx", "ty", "tz", "trigger", "squeeze")]
            fila.append(1 if m.get("ink") else 0)
        else:
            fila += [""] * 13
    fila.append(json.dumps(eventos, ensure_ascii=False, separators=(",", ":")) if eventos else "")
    return fila


def ventana_dibujo(filas: list[list], session_id: str) -> tuple[list[list], bool]:
    """Filas del dibujo que se quiere predecir: desde el último label, borrado o predicción
    hasta la fila del evento predict (la última). El predict se convierte en un label "?",
    así la ETL ve un dibujo normal sin etiqueta. Devuelve (filas, hay_tinta)."""
    columna = CABECERA.index("events")
    tintas = (CABECERA.index("left_ink"), CABECERA.index("right_ink"))
    inicio = 0
    for k in range(len(filas) - 2, -1, -1):
        fila = filas[k]
        if fila[3] != session_id:
            inicio = k + 1
            break
        eventos = json.loads(fila[columna]) if fila[columna] else []
        if any(e.get("type") in CORTAN_DIBUJO for e in eventos):
            inicio = k + 1
            break
    ventana = [list(f) for f in filas[inicio:]]
    ultima = ventana[-1]
    eventos = []
    for e in json.loads(ultima[columna]) if ultima[columna] else []:
        if e.get("type") == "predict":
            eventos.append({k: v for k, v in e.items() if k in ("n", "t", "hand")} | {"type": "label", "label": "?"})
            eventos.append({"type": "clear", "reason": "label", "hand": e.get("hand")})
        elif e.get("type") != "clear":
            eventos.append(e)
    ultima[columna] = json.dumps(eventos, ensure_ascii=False, separators=(",", ":"))
    hay_tinta = any(f[t] == 1 for f in ventana for t in tintas)
    return ventana, hay_tinta


def _carpeta_activa(device_id: str) -> Path:
    return GAFAS / device_id / "activa"


def _poner_pred(device_id: str, n, session_id: str, **datos) -> dict:
    pred = {"n": n, "s": session_id, "at": time.time(), **datos}
    _pred[device_id] = pred
    if "etiqueta" in datos or "error" in datos:
        _historial.setdefault(device_id, deque(maxlen=PREDICCIONES_GUARDADAS)).appendleft(
            {"fecha": _ahora(), **{k: v for k, v in datos.items() if k in ("etiqueta", "error", "segundos")}})
    return pred


async def _predecir(device_id: str, session_id: str, n, ventana: list[list], activa: Path) -> None:
    t0 = time.time()
    try:
        texto = _texto_csv(ventana)
        referencia = None
        if not (activa / "etl.py").is_file():
            referencia = await asyncio.to_thread(_referencia, texto, "gafas.csv")
    except Exception as error:  # noqa: BLE001
        _poner_pred(device_id, n, session_id, error=f"No se pudo leer el dibujo: {error}")
        return
    informe = await _en_cola("predecir", activa, texto, referencia, TIMEOUT_PRED_S)
    modelo = informe.get("modelo") or {}
    if informe.get("ok") and modelo.get("etiqueta"):
        _poner_pred(device_id, n, session_id, etiqueta=modelo["etiqueta"], segundos=round(time.time() - t0, 1))
    else:
        errores = [c["mensaje"] for c in informe.get("comprobaciones", []) if c.get("nivel") == "error"]
        _poner_pred(device_id, n, session_id, error=(errores[0] if errores else "La predicción falló")[:300])


def paquete_gafas(device_id: str, session_id: str, paquete: dict, eventos: list, ahora: float) -> dict | None:
    """Lo llama /ws por cada paquete. Guarda la fila, lanza la predicción si hay un evento
    predict y devuelve lo que debe viajar en el ACK como "pred" (o None)."""
    filas = _filas.setdefault(device_id, deque(maxlen=FILAS_POR_GAFA))
    filas.append(fila_csv(device_id, session_id, paquete, eventos, ahora))
    pedido = next((e for e in eventos if e.get("type") == "predict"), None)
    if pedido is not None:
        n = pedido.get("n")
        actual = _pred.get(device_id)
        activa = _carpeta_activa(device_id)
        if actual and actual.get("pensando"):
            pass                                   # ya hay una en marcha: esta se ignora
        elif not (activa / "modelo.py").is_file():
            _poner_pred(device_id, n, session_id,
                        error="Estas gafas no tienen modelo. Subidlo desde el portátil en /entregas.")
        else:
            ventana, hay_tinta = ventana_dibujo(list(filas), session_id)
            if not hay_tinta:
                _poner_pred(device_id, n, session_id, error="Dibuja algo antes de pulsar PREDECIR.")
            else:
                _poner_pred(device_id, n, session_id, pensando=True)
                tarea = asyncio.create_task(_predecir(device_id, session_id, n, ventana, activa))
                _tareas.add(tarea)
                tarea.add_done_callback(_tareas.discard)
    pred = _pred.get(device_id)
    if pred and (pred.get("pensando") or ahora - pred["at"] < PRED_ACK_S):
        return {k: v for k, v in pred.items() if k != "at"}
    return None


# ───────────────────────────── página y API ─────────────────────────────
@router.get("/entregas")
async def pagina_entregas():
    return FileResponse(BASE / "entregas.html", media_type="text/html")


DESCARGAS = {
    "etl.py": BASE / "plantillas" / "etl.py",
    "modelo.py": BASE / "plantillas" / "modelo.py",
    "muestra.csv": MUESTRA,
    "requirements-alumnos.txt": BASE / "requirements-alumnos.txt",
    "CONTRATO_DE_DATOS.md": RAIZ / "docs" / "CONTRATO_DE_DATOS.md",
}


@router.get("/entregas/descargas/{nombre}")
async def descargar(nombre: str):
    ruta = DESCARGAS.get(nombre)
    if not ruta or not ruta.is_file():
        raise HTTPException(404, "Archivo no disponible")
    return FileResponse(ruta, filename=nombre)


@router.get("/api/entregas/config")
async def config():
    return {"requiere_codigo": bool(CODIGO_CLASE), "timeout_s": TIMEOUT_S, "max_modelo_mb": MAX_MODELO // (1024 * 1024)}


def _estado(device_id: str) -> dict:
    carpeta = GAFAS / device_id
    estado = _leer_json(carpeta / "estado.json", {}) or {}
    activa = _carpeta_activa(device_id)
    estado.update(
        device_id=device_id,
        activa=(activa / "modelo.py").is_file(),
        archivos_activos=sorted(p.name for p in activa.iterdir() if p.is_file()) if activa.is_dir() else [],
        archivos_subidos=sorted(p.name for p in (carpeta / "borrador").iterdir() if p.is_file())
        if (carpeta / "borrador").is_dir() else [],
        predicciones=list(_historial.get(device_id, [])),
    )
    return estado


@router.get("/api/gafas")
async def listar_gafas():
    ids = sorted(p.name for p in GAFAS.iterdir() if p.is_dir()) if GAFAS.is_dir() else []
    return JSONResponse([{k: v for k, v in _estado(i).items() if k in ("device_id", "activa", "fecha", "ok")}
                         for i in ids])


@router.get("/api/gafas/{device_id}")
async def estado_gafas(device_id: str):
    return JSONResponse(_estado(_gafa(device_id)))


async def _leer_subida(subido: UploadFile, limite: int, nombre: str) -> bytes:
    datos = await subido.read(limite + 1)
    if len(datos) > limite:
        raise HTTPException(413, f"{nombre} supera {limite // (1024 * 1024)} MB")
    return datos


@router.post("/api/gafas/{device_id}")
async def subir(device_id: str, codigo: str = Form(""), etl: UploadFile | None = File(None),
                modelo: UploadFile | None = File(None), archivo_modelo: list[UploadFile] | None = File(None),
                quitar_etl: bool = Form(False)):
    """Sube etl.py, modelo.py y el archivo del modelo (cualquiera de ellos). Lo que no se sube
    se mantiene de la subida anterior. Solo un archivo de modelo: el nuevo sustituye al viejo.
    quitar_etl borra el etl.py subido antes, para volver a la ETL de referencia."""
    device_id = _gafa(device_id)
    _comprobar_codigo(codigo)
    nuevos: dict[str, bytes] = {}
    for campo, nombre in ((etl, "etl.py"), (modelo, "modelo.py")):
        if campo is not None and campo.filename:
            if not campo.filename.lower().endswith(".py"):
                raise HTTPException(400, f"{nombre} tiene que ser un archivo .py")
            nuevos[nombre] = await _leer_subida(campo, MAX_PY, nombre)
    archivos_modelo = [a for a in (archivo_modelo or []) if a.filename]
    if len(archivos_modelo) > 1:
        raise HTTPException(400, "Solo se puede subir un modelo. Para cambiarlo, sube otro archivo y sustituirá al anterior.")
    if archivos_modelo:
        extension = Path(archivos_modelo[0].filename.replace("\\", "/")).suffix.lower()
        if extension in EXT_REDES:
            raise HTTPException(400, "El servidor no tiene TensorFlow ni PyTorch: exporta la red a ONNX")
        if extension not in EXT_MODELO:
            raise HTTPException(400, f"El archivo del modelo tiene que ser {', '.join(EXT_MODELO)}")
        nuevos["modelo" + extension] = await _leer_subida(archivos_modelo[0], MAX_MODELO, "El modelo")
    if quitar_etl and "etl.py" in nuevos:
        raise HTTPException(400, "Has subido un etl.py y a la vez has pedido quitarlo: elige una de las dos cosas")
    if not nuevos and not quitar_etl:
        raise HTTPException(400, "No has subido ningún archivo")

    carpeta = GAFAS / device_id
    borrador = carpeta / "borrador"
    borrador.mkdir(parents=True, exist_ok=True)
    if quitar_etl:
        (borrador / "etl.py").unlink(missing_ok=True)
    if any(n.startswith("modelo.") and n != "modelo.py" for n in nuevos):
        for viejo in borrador.iterdir():
            if viejo.suffix.lower() in EXT_MODELO:
                viejo.unlink()
    for nombre, datos in nuevos.items():
        (borrador / nombre).write_bytes(datos)

    informe = await _en_cola("comprobar", borrador, MUESTRA.read_text(encoding="utf-8"),
                             _referencia_de_muestra(), TIMEOUT_S)
    activar = bool(informe.get("ok")) and bool((informe.get("modelo") or {}).get("ok"))
    if activar:
        activa = _carpeta_activa(device_id)
        nueva = carpeta / f"activa_{secrets.token_hex(3)}"
        shutil.copytree(borrador, nueva)
        shutil.rmtree(activa, ignore_errors=True)
        nueva.rename(activa)
    estado = {"fecha": _ahora(), "ok": bool(informe.get("ok")), "activada": activar,
              "subidos": sorted(nuevos) + (["etl.py quitado"] if quitar_etl else []), "informe": informe}
    _escribir_json(carpeta / "estado.json", estado)
    return JSONResponse(_estado(device_id))


@router.delete("/api/gafas/{device_id}")
async def borrar(device_id: str, codigo: str = Form("")):
    device_id = _gafa(device_id)
    _comprobar_codigo(codigo)
    shutil.rmtree(GAFAS / device_id, ignore_errors=True)
    _pred.pop(device_id, None)
    _historial.pop(device_id, None)
    return {"ok": True}
