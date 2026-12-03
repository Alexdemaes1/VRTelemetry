"""Ejecutor de /entregas: corre el etl.py y el modelo.py de un grupo en un proceso aislado.

Uso interno del servidor (no se reparte a los alumnos). servicio.py lo lanza así:
    python -I -B ejecutor.py comprobar --carpeta C --csv muestra.csv --referencia R --salida informe.json
    python -I -B ejecutor.py predecir  --carpeta C --csv dibujo.csv [--referencia R] --salida resultado.json

comprobar: ejecuta la ETL con muestra.csv, compara sus datasets con los de referencia
           (datasets.py) y prueba el modelo con las etiquetas ocultas ("?").
predecir:  recibe las filas del último dibujo de unas gafas, terminado en un evento label "?",
           y devuelve la etiqueta que predice el modelo para ese dibujo.

Antes de importar el código del grupo se instala un hook de auditoría que bloquea red,
procesos y archivos fuera de la entrega. Además servicio.py limita tiempo, memoria y CPU.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
import csv
import importlib.util
import io
import json
import math
import os
import random
import sys
import sysconfig
import tempfile
import time
import traceback
import warnings
from pathlib import Path

# ───────────────────────────── Contrato de datos ─────────────────────────────
MANOS = ("left", "right")
CABEZA = [f"head_{k}" for k in ("x", "y", "z", "qx", "qy", "qz", "qw")]
_MANDO = ["x", "y", "z", "qx", "qy", "qz", "qw", "tip_x", "tip_y", "tip_z", "trigger", "grip", "ink"]
COLUMNAS_CRUDO = ["iso_time", "server_time", "device_id", "session_id", "seq", "t_device", *CABEZA,
                  *[f"{mano}_{k}" for mano in MANOS for k in _MANDO], "events"]
COLUMNAS_OBLIGATORIAS = ("device_id", "seq", "t_device", "events")
COLUMNAS_TEXTO = ("iso_time", "device_id", "session_id", "events")
ETIQUETAS = list("0123456789+-*/")
ETIQUETA_OCULTA = "?"
COLUMNAS_DIBUJO = ["drawing_id", "device_id", "session_id", "label", "stroke", "hand", "sample", "t_ms"]
DATASETS = {
    "posiciones": [*COLUMNAS_DIBUJO, "x", "y", "z"],
    "desplazamientos": [*COLUMNAS_DIBUJO, "dx", "dy", "dz"],
}
EXT_MODELO = (".joblib", ".pkl", ".pickle", ".onnx")
TOLERANCIA_M = 1e-5        # metros (0,01 mm)
TOLERANCIA_MS = 0.01       # milisegundos
MAX_SALIDA = 4000

IMPORTS_PERMITIDOS = {
    "numpy", "pandas", "scipy", "sklearn", "joblib", "pickle", "onnxruntime",
    "math", "statistics", "json", "csv", "io", "pathlib", "os", "re", "collections", "itertools",
    "functools", "operator", "dataclasses", "typing", "warnings", "copy", "datetime", "time",
    "random", "enum", "abc", "numbers", "bisect", "heapq", "string", "__future__",
}
MENSAJES_IMPORT = {
    "tensorflow": "el servidor no tiene TensorFlow: exporta la red a ONNX (tf2onnx) y cárgala con onnxruntime",
    "keras": "el servidor no tiene Keras: exporta la red a ONNX (tf2onnx) y cárgala con onnxruntime",
    "torch": "el servidor no tiene PyTorch: exporta la red con torch.onnx.export y cárgala con onnxruntime",
    "xgboost": "el servidor no tiene XGBoost: usa un modelo de sklearn o expórtalo a ONNX",
    "lightgbm": "el servidor no tiene LightGBM: usa un modelo de sklearn o expórtalo a ONNX",
    "matplotlib": "no se puede dibujar durante la inferencia: deja las gráficas en el notebook",
    "seaborn": "no se puede dibujar durante la inferencia: deja las gráficas en el notebook",
}
NOMBRES_PROHIBIDOS = {"eval", "exec", "compile", "__import__", "breakpoint", "input", "exit", "quit", "globals"}
ATRIBUTOS_PROHIBIDOS = {"__subclasses__", "__globals__", "__builtins__", "__code__", "__closure__",
                        "__getattribute__", "__loader__", "__spec__", "f_globals", "f_locals", "f_back",
                        "gi_frame", "cr_frame", "tb_frame"}


# ───────────────────────────── Datos ─────────────────────────────
def leer_csv_crudo(rutas):
    """Partes CSV del dashboard, ordenadas por nombre y apiladas. Igual que el bloque de prueba de la plantilla etl.py."""
    import pandas as pd

    rutas = sorted((Path(r) for r in ([rutas] if isinstance(rutas, (str, os.PathLike)) else rutas)), key=lambda p: p.name)
    trozos = []
    for ruta in rutas:
        try:
            df = pd.read_csv(ruta, dtype={c: str for c in COLUMNAS_TEXTO}, encoding="utf-8-sig")
        except Exception as error:  # noqa: BLE001
            raise ValueError(f"{ruta.name}: no se puede leer como CSV ({error})") from None
        faltan = [c for c in COLUMNAS_OBLIGATORIAS if c not in df.columns]
        if faltan:
            raise ValueError(f"{ruta.name}: faltan columnas del CSV de telemetría: {', '.join(faltan)}")
        trozos.append(df)
    crudo = pd.concat(trozos, ignore_index=True)
    crudo["events"] = crudo["events"].fillna("")
    return crudo


def ocultar_etiquetas_texto(texto: str) -> str:
    """CSV con la cifra de cada evento label cambiada por "?" (el evento se mantiene)."""
    lector = csv.reader(io.StringIO(texto.lstrip("﻿"), newline=""), strict=True)
    salida = io.StringIO(newline="")
    escritor = csv.writer(salida, lineterminator="\n")
    try:
        cabecera = next(lector, None)
        if cabecera is None:
            return ""
        columna = [c.strip() for c in cabecera].index("events")
        escritor.writerow(cabecera)
        for fila in lector:
            if columna < len(fila) and fila[columna].strip():
                eventos = json.loads(fila[columna])
                if not isinstance(eventos, list):
                    raise ValueError(f"fila {lector.line_num}: events debe ser una lista JSON")
                for evento in eventos:
                    if isinstance(evento, dict) and "label" in evento:
                        valida = evento.get("type") == "label" and str(evento["label"]) in [*ETIQUETAS, ETIQUETA_OCULTA]
                        evento["label"] = ETIQUETA_OCULTA if valida else ""
                fila[columna] = json.dumps(eventos, ensure_ascii=False, separators=(",", ":"))
            escritor.writerow(fila)
    except (csv.Error, json.JSONDecodeError) as error:
        raise ValueError(f"fila {lector.line_num}: CSV no válido ({error})") from None
    except ValueError as error:
        raise ValueError(str(error) if "fila" in str(error) else "falta la columna events") from None
    return salida.getvalue()


def leer_dataset(ruta):
    """posiciones.csv o desplazamientos.csv con sus tipos (label siempre como texto)."""
    import pandas as pd

    df = pd.read_csv(ruta, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    nombre = "posiciones" if "x" in df.columns else "desplazamientos"
    df = df[DATASETS[nombre]].copy()
    for columna in df.columns:
        if columna in ("stroke", "sample"):
            df[columna] = pd.to_numeric(df[columna], errors="coerce").astype("Int64")
        elif columna in ("t_ms", "x", "y", "z", "dx", "dy", "dz"):
            df[columna] = pd.to_numeric(df[columna], errors="coerce").astype("float64")
    return df


def _etiquetas_por_dibujo(df) -> dict:
    if df is None or not len(df):
        return {}
    return {str(k): str(v) for k, v in df.groupby("drawing_id", sort=False)["label"].first().items()}


def _ocultar_label(df):
    df = df.copy()
    df["label"] = ETIQUETA_OCULTA
    return df


def _ids(df) -> list[str]:
    return [str(i) for i in dict.fromkeys(df["drawing_id"])]


def _ejemplos(valores, n: int = 4) -> str:
    valores = [str(v) for v in valores]
    return ", ".join(valores[:n]) + (f" y {len(valores) - n} más" if len(valores) > n else "")


# ───────────────────────────── Informe ─────────────────────────────
class Informe:
    def __init__(self, modo: str):
        self.datos = {"modo": modo, "ok": False, "comprobaciones": [], "etl": {}, "modelo": {}, "tiempos": {},
                      "salida_alumno": ""}

    def add(self, nivel, paso, mensaje):
        self.datos["comprobaciones"].append({"nivel": nivel, "paso": paso, "mensaje": mensaje})

    def ok(self, paso, mensaje): self.add("ok", paso, mensaje)
    def info(self, paso, mensaje): self.add("info", paso, mensaje)
    def aviso(self, paso, mensaje): self.add("aviso", paso, mensaje)
    def error(self, paso, mensaje): self.add("error", paso, mensaje)

    @property
    def errores(self) -> int:
        return sum(c["nivel"] == "error" for c in self.datos["comprobaciones"])


def _explicar(exc: BaseException, carpeta: Path) -> str:
    """Mensaje de la excepción con las líneas del traceback que son del código del grupo."""
    lineas = []
    for marco in traceback.extract_tb(exc.__traceback__):
        with contextlib.suppress(OSError, ValueError):
            if Path(marco.filename).resolve().is_relative_to(carpeta):
                lineas.append(f"{Path(marco.filename).name}:{marco.lineno} en {marco.name}(): {marco.line or ''}".strip())
    texto = "el código llamó a exit()" if isinstance(exc, SystemExit) else f"{type(exc).__name__}: {exc}"
    return texto + ("\n  " + "\n  ".join(lineas[-4:]) if lineas else "")


# ───────────────────────────── Comprobación estática ─────────────────────────────
def comprobar_codigo(ruta: Path, locales: set[str], inf: Informe, paso: str) -> None:
    try:
        arbol = ast.parse(ruta.read_text(encoding="utf-8"), filename=ruta.name)
    except UnicodeDecodeError:
        inf.error(paso, "el archivo no está guardado en UTF-8")
        return
    except SyntaxError as error:
        inf.error(paso, f"error de sintaxis en la línea {error.lineno}: {error.msg}")
        return
    for nodo in ast.walk(arbol):
        modulos = []
        if isinstance(nodo, ast.Import):
            modulos = [a.name for a in nodo.names]
        elif isinstance(nodo, ast.ImportFrom):
            if nodo.level:
                inf.error(paso, f"línea {nodo.lineno}: no uses importaciones relativas (from . import ...)")
                continue
            modulos = [nodo.module or ""]
        for modulo in modulos:
            raiz = modulo.split(".")[0]
            if raiz not in IMPORTS_PERMITIDOS and raiz not in locales:
                motivo = MENSAJES_IMPORT.get(raiz, "no está en la lista de importaciones permitidas")
                inf.error(paso, f"línea {nodo.lineno}: import {modulo}: {motivo}")
        if isinstance(nodo, ast.Name) and nodo.id in NOMBRES_PROHIBIDOS | ATRIBUTOS_PROHIBIDOS:
            inf.error(paso, f"línea {nodo.lineno}: no se permite usar {nodo.id}")
        if isinstance(nodo, ast.Attribute) and nodo.attr in ATRIBUTOS_PROHIBIDOS:
            inf.error(paso, f"línea {nodo.lineno}: no se permite acceder a .{nodo.attr}")
        if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str) and nodo.value in ATRIBUTOS_PROHIBIDOS:
            inf.error(paso, f"línea {nodo.lineno}: no se permite usar \"{nodo.value}\"")


# ───────────────────────────── Guardián ─────────────────────────────
_PROHIBIDOS = (
    "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty",
    "os.startfile", "os.kill", "os.killpg", "pty.spawn", "os.symlink", "os.link", "os.chdir", "os.chroot",
    "socket.__new__", "socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg", "socket.getaddrinfo",
    "socket.gethostbyname", "socket.gethostbyaddr", "urllib.Request", "http.client.connect", "ftplib.connect",
    "smtplib.connect", "webbrowser.open", "sqlite3.connect", "winreg.", "_winapi.CreateProcess", "builtins.input",
)
_ESCRITURA = {
    "os.remove", "os.rmdir", "os.rename", "os.replace", "os.mkdir", "os.chmod", "os.chown", "os.utime",
    "os.truncate", "shutil.copyfile", "shutil.copytree", "shutil.move", "shutil.rmtree",
}
_LECTURA = {"os.listdir", "os.scandir", "glob.glob", "glob.glob/2"}
_DESCRIPCION = {"subprocess.Popen": "lanzar procesos", "os.system": "lanzar procesos", "socket.connect": "usar la red",
                "socket.getaddrinfo": "usar la red", "socket.__new__": "usar la red"}


class _Guardian:
    """Hook de auditoría: bloquea procesos, red y archivos fuera de la entrega. No se puede quitar."""

    def __init__(self, lectura, escritura):
        self.lectura = tuple({self._norma(r) for r in lectura if r})
        self.escritura = tuple({self._norma(r) for r in escritura if r})
        self.bloqueos: dict[str, int] = {}

    @staticmethod
    def _norma(ruta) -> str:
        if isinstance(ruta, bytes):
            ruta = ruta.decode("utf-8", "replace")
        return os.path.normcase(os.path.abspath(os.fspath(ruta)))

    @staticmethod
    def _dentro(ruta: str, raices) -> bool:
        return any(ruta == r or ruta.startswith(r.rstrip(os.sep) + os.sep) for r in raices)

    def _bloquear(self, motivo: str):
        self.bloqueos[motivo] = self.bloqueos.get(motivo, 0) + 1
        raise PermissionError(f"no se permite {motivo}")

    def __call__(self, evento: str, args) -> None:
        if evento == "open":
            ruta = args[0] if args else None
            if ruta is None or isinstance(ruta, int):
                return
            modo = args[1] if len(args) > 1 and isinstance(args[1], str) else ""
            flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
            escribe = any(c in modo for c in "wax+") or bool(
                flags & (os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC))
            ruta = self._norma(ruta)
            if escribe and not self._dentro(ruta, self.escritura):
                self._bloquear(f"escribir archivos fuera de la carpeta temporal ({os.path.basename(ruta)})")
            if not self._dentro(ruta, self.lectura):
                self._bloquear(f"leer archivos fuera de la entrega ({os.path.basename(ruta)})")
        elif evento.startswith(_PROHIBIDOS):
            self._bloquear(_DESCRIPCION.get(evento, evento))
        elif evento in _ESCRITURA:
            for arg in args:
                if isinstance(arg, (str, bytes, os.PathLike)) and not self._dentro(self._norma(arg), self.escritura):
                    self._bloquear(f"modificar archivos fuera de la carpeta temporal ({evento})")
        elif evento in _LECTURA and args and isinstance(args[0], (str, bytes, os.PathLike)):
            ruta = self._norma(args[0])
            if not self._dentro(os.path.dirname(ruta) if evento.startswith("glob") else ruta, self.lectura):
                self._bloquear(f"listar carpetas fuera de la entrega ({evento})")


def _instalar_guardian(carpeta: Path) -> _Guardian:
    temporal = Path(tempfile.gettempdir())
    lectura = {carpeta, temporal, sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix,
               os.path.dirname(sys.executable)}
    lectura |= {p for p in sys.path if p and os.path.isdir(p)}
    lectura |= {v for k, v in sysconfig.get_paths().items() if k in ("stdlib", "platstdlib", "purelib", "platlib")}
    if os.name == "posix":
        lectura |= {"/proc", "/sys", "/dev", "/etc", "/usr"}
    guardian = _Guardian(lectura, {temporal})
    sys.addaudithook(guardian)
    return guardian


class _Captura:
    """Recoge lo que imprime el código del grupo y los warnings."""

    def __init__(self):
        self.buf = io.StringIO()
        self.avisos: list[str] = []

    @contextlib.contextmanager
    def __call__(self):
        with warnings.catch_warnings(record=True) as lista, \
                contextlib.redirect_stdout(self.buf), contextlib.redirect_stderr(self.buf):
            warnings.simplefilter("always")
            yield
        for aviso in lista:
            texto = f"{aviso.category.__name__}: {aviso.message}"
            if texto not in self.avisos:
                self.avisos.append(texto)


def _importar(nombre: str, ruta: Path):
    spec = importlib.util.spec_from_file_location(nombre, ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nombre] = modulo
    spec.loader.exec_module(modulo)
    return modulo


# ───────────────────────────── Datasets de la ETL ─────────────────────────────
def comprobar_dataset(nombre: str, df, inf: Informe, paso: str = "etl.py"):
    """Comprueba un dataset de la ETL. Devuelve una copia normalizada o None si no cumple."""
    import numpy as np
    import pandas as pd

    esperadas = DATASETS[nombre]
    if not isinstance(df, pd.DataFrame):
        inf.error(paso, f"'{nombre}' es {type(df).__name__}; debe ser un DataFrame de pandas")
        return None
    columnas = [str(c) for c in df.columns]
    faltan = [c for c in esperadas if c not in columnas]
    sobran = [c for c in columnas if c not in esperadas]
    if faltan or sobran or len(set(columnas)) != len(columnas):
        detalle = "; ".join(t for t in (f"faltan {faltan}" if faltan else "", f"sobran {sobran}" if sobran else "") if t)
        inf.error(paso, f"'{nombre}': {detalle or 'hay columnas repetidas'}. Deben ser: {', '.join(esperadas)}")
        return None
    df = df.copy()
    df.columns = columnas
    df = df[esperadas].reset_index(drop=True)
    numericas = ["t_ms", *esperadas[-3:]]
    if not len(df):
        df = df.astype({c: "float64" for c in numericas} | {"stroke": "int64", "sample": "int64"})
    errores = []
    no_numericas = [c for c in [*numericas, "stroke", "sample"]
                    if not pd.api.types.is_numeric_dtype(df[c]) or pd.api.types.is_bool_dtype(df[c])]
    if no_numericas:
        errores.append(f"las columnas {no_numericas} deben ser numéricas")
    else:
        valores = df[numericas].to_numpy(dtype="float64", na_value=np.nan)
        malos = ~np.isfinite(valores)
        if malos.any():
            errores.append(f"hay {int(malos.sum())} valores NaN o infinitos en "
                           f"{[c for c, m in zip(numericas, malos.any(axis=0)) if m]}")
        enteros = df[["stroke", "sample"]].to_numpy(dtype="float64", na_value=np.nan)
        if not np.isfinite(enteros).all() or (enteros % 1 != 0).any() or (enteros < 0).any():
            errores.append("stroke y sample deben ser enteros mayores o iguales que 0")
    for columna in ("drawing_id", "device_id", "session_id", "label", "hand"):
        if df[columna].isna().any():
            errores.append(f"la columna {columna} tiene valores vacíos")
    manos = set(df["hand"].dropna().astype(str)) - set(MANOS)
    if manos:
        errores.append(f"hand solo puede ser left o right (hay {_ejemplos(sorted(manos))})")
    if not errores:
        for columna in ("drawing_id", "device_id", "session_id", "label", "hand"):
            df[columna] = df[columna].astype(str)
        df = df.astype({c: "float64" for c in numericas} | {"stroke": "int64", "sample": "int64"})
        repetidas = int(df.duplicated(["drawing_id", "stroke", "sample"]).sum())
        if repetidas:
            errores.append(f"hay {repetidas} filas con el mismo drawing_id, stroke y sample: una fila por muestra")
        if len(df):
            varios = df.groupby("drawing_id", sort=False)[["device_id", "session_id", "label"]].nunique()
            varios = varios[(varios > 1).any(axis=1)]
            if len(varios):
                errores.append(f"{len(varios)} drawing_id tienen varias etiquetas, gafas o sesiones: "
                               "usa un drawing_id distinto por dibujo")
    for e in errores:
        inf.error(paso, f"'{nombre}': {e}")
    return None if errores else df


def _ejecutar_etl(etl, crudo, inf: Informe, cap: _Captura, carpeta: Path, paso: str = "etl.py"):
    try:
        with cap():
            salida = etl.transformar(crudo.copy())
    except BaseException as error:  # noqa: BLE001
        inf.error(paso, "transformar() lanzó una excepción: " + _explicar(error, carpeta))
        return None
    if not isinstance(salida, dict) or any(n not in salida for n in DATASETS):
        inf.error(paso, "transformar() debe devolver un dict {\"posiciones\": DataFrame, \"desplazamientos\": DataFrame}")
        return None
    datasets = {n: comprobar_dataset(n, salida[n], inf, paso) for n in DATASETS}
    return datasets if all(df is not None for df in datasets.values()) else None


# ───────────────────────────── Comparación con la referencia ─────────────────────────────
def _emparejar(alumno, referencia) -> dict:
    """Primero por drawing_id idéntico; los que queden, en orden dentro de cada gafa y sesión."""
    def ordenados(df):
        primeras = df.drop_duplicates("drawing_id")
        claves = zip(primeras["device_id"].astype(str).str.strip().str.upper(), primeras["session_id"].astype(str).str.strip())
        return list(zip(primeras["drawing_id"].astype(str), claves))

    lista_al, lista_ref = ordenados(alumno), ordenados(referencia)
    ids_ref = {i for i, _ in lista_ref}
    mapa = {i: i for i, _ in lista_al if i in ids_ref}
    usados = set(mapa.values())
    pendientes: dict = {}
    for i, clave in lista_ref:
        if i not in usados:
            pendientes.setdefault(clave, []).append(i)
    for i, clave in lista_al:
        if i not in mapa and pendientes.get(clave):
            mapa[i] = pendientes[clave].pop(0)
    return mapa


def _comparar_dataset(alumno, referencia, mapa, coordenadas, con_etiquetas, diferencias) -> dict:
    import numpy as np

    filas_al = alumno.groupby("drawing_id", sort=False).size()
    filas_ref = referencia.groupby("drawing_id", sort=False).size()
    pares = [(a, r) for a, r in mapa.items() if a in filas_al.index and r in filas_ref.index]
    n_al, n_ref = len(filas_al), len(filas_ref)
    res = {"dibujos_alumno": n_al, "dibujos_referencia": n_ref, "etiquetas": None}
    if not n_al and not n_ref:
        res.update(dibujos=100.0, filas=100.0, valores=100.0, etiquetas=100.0 if con_etiquetas else None)
    else:
        res["dibujos"] = 100 * len(pares) / max(n_al, n_ref)
        iguales = [(a, r) for a, r in pares if filas_al[a] == filas_ref[r]]
        res["filas"] = 100 * len(iguales) / len(pares) if pares else 0.0
        for a, r in pares:
            if filas_al[a] != filas_ref[r] and len(diferencias) < 10:
                diferencias.append(f"{r}: {filas_al[a]} filas y la referencia tiene {filas_ref[r]}")
        if con_etiquetas:
            et_al = alumno.groupby("drawing_id", sort=False)["label"].first()
            et_ref = referencia.groupby("drawing_id", sort=False)["label"].first()
            res["etiquetas"] = 100 * sum(str(et_al[a]) == str(et_ref[r]) for a, r in pares) / len(pares) if pares else 0.0
        total = int(sum(filas_ref[r] for _, r in pares))
        coinciden = 0
        if iguales:
            mapa_iguales = dict(iguales)
            sub_al = alumno[alumno["drawing_id"].isin(mapa_iguales)].copy()
            sub_al["ref_id"] = sub_al["drawing_id"].map(mapa_iguales)
            sub_al = sub_al.sort_values(["ref_id", "stroke", "sample"], kind="stable")
            sub_al["pos"] = sub_al.groupby("ref_id", sort=False).cumcount()
            sub_ref = referencia[referencia["drawing_id"].isin(set(mapa_iguales.values()))].rename(
                columns={"drawing_id": "ref_id"}).sort_values(["ref_id", "stroke", "sample"], kind="stable")
            sub_ref["pos"] = sub_ref.groupby("ref_id", sort=False).cumcount()
            u = sub_al.merge(sub_ref, on=["ref_id", "pos"], suffixes=("_a", "_r"))
            bien = ((u["stroke_a"].astype("int64") == u["stroke_r"].astype("int64"))
                    & (u["sample_a"].astype("int64") == u["sample_r"].astype("int64"))
                    & (u["hand_a"] == u["hand_r"]) & np.isclose(u["t_ms_a"], u["t_ms_r"], rtol=0, atol=TOLERANCIA_MS))
            for c in coordenadas:
                bien &= np.isclose(u[f"{c}_a"], u[f"{c}_r"], rtol=0, atol=TOLERANCIA_M)
            coinciden = int(bien.sum())
            if not bien.all() and len(diferencias) < 10:
                fila = u[~bien].iloc[0]
                diferencias.append(f"{fila['ref_id']}: stroke {fila['stroke_r']}, sample {fila['sample_r']} "
                                   "no coincide en valores")
        res["valores"] = 100 * coinciden / total if total else 0.0
    partes = [res[k] for k in ("dibujos", "etiquetas", "filas", "valores") if res.get(k) is not None]
    res["coincidencia"] = sum(partes) / len(partes)
    return {k: (round(float(v), 1) if k in ("dibujos", "etiquetas", "filas", "valores", "coincidencia") and v is not None
                else v) for k, v in res.items()}


def comparar_con_referencia(alumno: dict, referencia: dict, con_etiquetas: bool = True) -> dict:
    """% de coincidencia de una ETL con la de referencia: media de dibujos emparejados, etiquetas
    iguales, mismo número de filas por dibujo y filas con los mismos valores, en los dos datasets."""
    mapa = _emparejar(alumno["posiciones"], referencia["posiciones"])
    diferencias: list[str] = []
    faltan = [r for r in _ids(referencia["posiciones"]) if r not in set(mapa.values())]
    sobran = [a for a in _ids(alumno["posiciones"]) if a not in mapa]
    if faltan:
        diferencias.append(f"faltan {len(faltan)} dibujos de la referencia: {_ejemplos(faltan, 3)}")
    if sobran:
        diferencias.append(f"sobran {len(sobran)} dibujos que la referencia no tiene: {_ejemplos(sobran, 3)}")
    datasets = {n: _comparar_dataset(alumno[n], referencia[n], mapa, c[-3:], con_etiquetas, diferencias)
                for n, c in DATASETS.items()}
    return {"global": round(sum(d["coincidencia"] for d in datasets.values()) / len(datasets), 1),
            "datasets": datasets, "etiquetas_comparadas": con_etiquetas, "diferencias": diferencias[:10], "mapa": mapa}


# ───────────────────────────── Modelo ─────────────────────────────
def normalizar_predicciones(pred, ids: list[str]) -> dict:
    """Salida de predecir() -> {drawing_id: etiqueta}. ValueError con la explicación si no cumple."""
    import numpy as np
    import pandas as pd

    if isinstance(pred, pd.Series):
        pares = list(zip(pred.index.tolist(), pred.tolist()))
    elif isinstance(pred, dict):
        pares = list(pred.items())
    elif isinstance(pred, (list, tuple, np.ndarray)):
        raise ValueError(f"predecir() devolvió una {type(pred).__name__} sin drawing_id; devuelve un dict "
                         "{drawing_id: etiqueta} o una Series indexada por drawing_id")
    else:
        raise ValueError(f"predecir() devolvió {type(pred).__name__}; debe devolver un dict {{drawing_id: etiqueta}} "
                         "o una Series indexada por drawing_id")
    claves = [str(k) for k, _ in pares]
    if len(set(claves)) != len(claves) or set(claves) != set(ids):
        faltan = [i for i in ids if i not in set(claves)]
        texto = f"predecir() devolvió {len(claves)} predicciones y el dataset tiene {len(ids)} dibujos"
        raise ValueError(texto + (f" (faltan {_ejemplos(faltan, 3)})" if faltan else "") +
                         ": devuelve exactamente una etiqueta por cada drawing_id")
    salida, vacias, numeros, fuera = {}, 0, [], []
    for clave, (_, valor) in zip(claves, pares):
        if isinstance(valor, np.generic):
            valor = valor.item()
        if valor is None or (isinstance(valor, float) and math.isnan(valor)):
            vacias += 1
        elif isinstance(valor, (bool, int, float)):
            numeros.append(valor)
        elif not isinstance(valor, str) or valor not in ETIQUETAS:
            fuera.append(valor)
        else:
            salida[clave] = valor
    if vacias:
        raise ValueError(f"{vacias} predicciones están vacías (NaN o None): cada dibujo necesita una etiqueta")
    if numeros:
        raise ValueError(f"las predicciones son números ({_ejemplos(sorted(set(numeros)), 5)}), no etiquetas: devuelve "
                         "el texto de ETIQUETAS (\"3\", \"+\"), por ejemplo ETIQUETAS[indice], no el índice de la clase")
    if fuera:
        raise ValueError(f"hay predicciones que no están en ETIQUETAS: {_ejemplos(sorted({repr(v) for v in fuera}), 5)}")
    return salida


def evaluar(predicciones: dict, verdad: dict) -> dict:
    """Exactitud y matriz de confusión (filas = etiqueta real, columnas = predicha)."""
    pos = {e: k for k, e in enumerate(ETIQUETAS)}
    matriz = [[0] * len(ETIQUETAS) for _ in ETIQUETAS]
    comunes = [i for i, e in verdad.items() if e in pos and predicciones.get(i) in pos]
    for i in comunes:
        matriz[pos[verdad[i]]][pos[predicciones[i]]] += 1
    aciertos = sum(matriz[k][k] for k in range(len(ETIQUETAS)))
    return {"n": len(comunes), "aciertos": aciertos, "exactitud": round(100 * aciertos / len(comunes), 1) if comunes else None,
            "etiquetas": ETIQUETAS, "matriz": matriz}


def archivo_modelo(carpeta: Path) -> Path | None:
    """El único archivo de modelo de la entrega (servicio.py lo guarda como modelo.<ext>)."""
    archivos = sorted(p for p in carpeta.iterdir() if p.is_file() and p.suffix.lower() in EXT_MODELO)
    return archivos[0] if len(archivos) == 1 else None


def _cargar_modelo(mod, carpeta: Path, inf: Informe, cap: _Captura):
    """Comprueba DATASET, cargar() y predecir() de modelo.py y carga el modelo. Devuelve (modelo, dataset) o None."""
    paso = "modelo.py"
    dataset = getattr(mod, "DATASET", None)
    if dataset not in DATASETS:
        inf.error(paso, f"DATASET debe ser \"posiciones\" o \"desplazamientos\" (es {dataset!r})")
    for funcion in ("cargar", "predecir"):
        if not callable(getattr(mod, funcion, None)):
            inf.error(paso, f"falta la función {funcion}()")
    ruta = archivo_modelo(carpeta)
    if ruta is None:
        inf.error(paso, f"falta el archivo del modelo ({', '.join(EXT_MODELO)})")
    if inf.errores:
        return None
    inf.datos["modelo"].update(dataset=dataset, archivo=ruta.name)
    t0 = time.perf_counter()
    try:
        with cap():
            modelo = mod.cargar(str(ruta))
    except BaseException as error:  # noqa: BLE001
        inf.error(paso, "cargar() lanzó una excepción: " + _explicar(error, carpeta))
        return None
    inf.datos["tiempos"]["cargar_s"] = round(time.perf_counter() - t0, 3)
    return modelo, dataset


def _predecir(mod, modelo, df, inf: Informe, cap: _Captura, carpeta: Path) -> dict | None:
    t0 = time.perf_counter()
    try:
        with cap():
            crudas = mod.predecir(modelo, df.copy())
        predicciones = normalizar_predicciones(crudas, _ids(df))
    except ValueError as error:
        propio = error.__traceback__ and any(Path(m.filename).resolve().is_relative_to(carpeta)
                                             for m in traceback.extract_tb(error.__traceback__))
        inf.error("modelo.py", ("predecir() falló: " + _explicar(error, carpeta)) if propio else str(error))
        return None
    except BaseException as error:  # noqa: BLE001
        inf.error("modelo.py", "predecir() falló: " + _explicar(error, carpeta))
        return None
    inf.datos["tiempos"]["predecir_s"] = round(time.perf_counter() - t0, 3)
    return predicciones


# ───────────────────────────── Ejecución ─────────────────────────────
def _preparar(carpeta: Path, inf: Informe) -> bool:
    if not (carpeta / "modelo.py").is_file() and not (carpeta / "etl.py").is_file():
        inf.error("archivos", "faltan etl.py y modelo.py")
        return False
    locales = {p.stem for p in carpeta.glob("*.py")}
    for py in sorted(carpeta.rglob("*.py"))[:40]:
        if "__pycache__" not in py.parts:
            comprobar_codigo(py, locales, inf, py.relative_to(carpeta).as_posix())
    return not inf.errores


def comprobar(carpeta, csvs, referencia: dict | None, guardian: bool = True) -> dict:
    """Prueba la entrega con muestra.csv: ETL contra la referencia y modelo con las etiquetas ocultas."""
    import numpy as np

    inf, cap, t0 = Informe("comprobar"), _Captura(), time.perf_counter()
    random.seed(0)
    np.random.seed(0)
    carpeta = Path(carpeta).resolve()
    if not _preparar(carpeta, inf):
        return _terminar(inf, cap, t0, None)
    try:
        crudo = leer_csv_crudo(csvs)
        tmp = Path(tempfile.mkdtemp(prefix="xr_ocultas_"))
        ocultos = []
        for ruta in csvs:
            ocultos.append(tmp / Path(ruta).name)
            ocultos[-1].write_text(ocultar_etiquetas_texto(Path(ruta).read_text(encoding="utf-8-sig")), encoding="utf-8")
        crudo_oculto = leer_csv_crudo(ocultos)
        ref = {n: leer_dataset(r) for n, r in referencia.items()} if referencia else None
    except (ValueError, OSError) as error:
        inf.error("csv", f"no se pudo leer el CSV de prueba: {error}")
        return _terminar(inf, cap, t0, None)
    verdad = {i: e for i, e in _etiquetas_por_dibujo(ref["posiciones"] if ref else None).items() if e in ETIQUETAS}

    guardia = _instalar_guardian(carpeta) if guardian else None
    sys.path.insert(0, str(carpeta))
    sys.dont_write_bytecode = True

    datasets_modelo, mapa = (None, None)
    if (carpeta / "etl.py").is_file():
        try:
            with cap():
                etl = _importar("etl", carpeta / "etl.py")
        except BaseException as error:  # noqa: BLE001
            inf.error("etl.py", "no se pudo importar: " + _explicar(error, carpeta))
            etl = None
        if etl is not None and not callable(getattr(etl, "transformar", None)):
            inf.error("etl.py", "falta la función transformar(crudo)")
        elif etl is not None:
            t1 = time.perf_counter()
            datasets = _ejecutar_etl(etl, crudo, inf, cap, carpeta)
            inf.datos["tiempos"]["transformar_s"] = round(time.perf_counter() - t1, 3)
            if datasets is not None:
                resumen = {n: {"filas": len(df), "dibujos": df["drawing_id"].nunique()} for n, df in datasets.items()}
                inf.datos["etl"] = {"ok": True, "datasets": resumen}
                inf.ok("etl.py", "transformar() cumple el contrato: " + ", ".join(
                    f"{n} {r['filas']} filas y {r['dibujos']} dibujos" for n, r in resumen.items()))
                if ref is not None:
                    comp = comparar_con_referencia(datasets, ref, con_etiquetas=True)
                    inf.datos["etl"]["comparacion"] = {k: v for k, v in comp.items() if k != "mapa"}
                    inf.info("comparación", f"coincidencia con la ETL de referencia: {comp['global']} %")
                # Al predecir, la etiqueta llega como "?": la ETL tiene que seguir encontrando los mismos dibujos.
                ocultos_ds = _ejecutar_etl(etl, crudo_oculto, inf, cap, carpeta, "etl.py (etiquetas ocultas)")
                if ocultos_ds is not None:
                    n_con, n_sin = resumen["posiciones"]["dibujos"], ocultos_ds["posiciones"]["drawing_id"].nunique()
                    if n_sin != n_con:
                        inf.error("etl.py", f"con las etiquetas como \"?\" encuentra {n_sin} dibujos y con ellas {n_con}: "
                                            "el evento label con \"?\" también cierra el dibujo")
                    else:
                        datasets_modelo = ocultos_ds
                        mapa = comparar_con_referencia(ocultos_ds, ref, False)["mapa"] if ref is not None else None
    else:
        inf.aviso("etl.py", "no hay etl.py: el modelo recibe los datasets de la ETL de referencia")
    if datasets_modelo is None and ref is not None and not (carpeta / "etl.py").is_file():
        datasets_modelo = ref

    if not (carpeta / "modelo.py").is_file():
        inf.aviso("modelo.py", "no hay modelo.py: sin modelo no hay nada que mostrar en las gafas")
        return _terminar(inf, cap, t0, guardia)
    if datasets_modelo is None:
        inf.aviso("modelo.py", "el modelo no se ha probado porque la ETL no funciona")
        return _terminar(inf, cap, t0, guardia)
    try:
        with cap():
            mod = _importar("modelo", carpeta / "modelo.py")
    except BaseException as error:  # noqa: BLE001
        inf.error("modelo.py", "no se pudo importar: " + _explicar(error, carpeta))
        return _terminar(inf, cap, t0, guardia)
    cargado = _cargar_modelo(mod, carpeta, inf, cap)
    if cargado is None:
        return _terminar(inf, cap, t0, guardia)
    modelo, dataset = cargado
    df = _ocultar_label(datasets_modelo[dataset])
    predicciones = _predecir(mod, modelo, df, inf, cap, carpeta)
    if predicciones is None:
        return _terminar(inf, cap, t0, guardia)
    inf.datos["modelo"].update(ok=True, n=len(predicciones), predicciones=predicciones)
    if verdad:
        en_ref = {(mapa or {}).get(i, i): e for i, e in predicciones.items()}
        inf.datos["modelo"]["metricas"] = evaluar(en_ref, verdad)
    exactitud = (inf.datos["modelo"].get("metricas") or {}).get("exactitud")
    inf.ok("modelo.py", f"{len(predicciones)} predicciones, una por dibujo" +
           (f": exactitud en la muestra {exactitud} %" if exactitud is not None else ""))
    return _terminar(inf, cap, t0, guardia)


def predecir_ultimo(carpeta, csvs, referencia: dict | None, guardian: bool = True) -> dict:
    """Etiqueta que predice el modelo para el último dibujo del CSV (el que cierra el label "?")."""
    inf, cap, t0 = Informe("predecir"), _Captura(), time.perf_counter()
    carpeta = Path(carpeta).resolve()
    if not _preparar(carpeta, inf):
        return _terminar(inf, cap, t0, None)
    try:
        crudo = leer_csv_crudo(csvs)
        ref = {n: leer_dataset(r) for n, r in referencia.items()} if referencia else None
    except (ValueError, OSError) as error:
        inf.error("csv", f"no se pudieron leer los datos del dibujo: {error}")
        return _terminar(inf, cap, t0, None)
    guardia = _instalar_guardian(carpeta) if guardian else None
    sys.path.insert(0, str(carpeta))
    sys.dont_write_bytecode = True
    try:
        with cap():
            mod = _importar("modelo", carpeta / "modelo.py")
            etl = _importar("etl", carpeta / "etl.py") if (carpeta / "etl.py").is_file() else None
    except BaseException as error:  # noqa: BLE001
        inf.error("importar", _explicar(error, carpeta))
        return _terminar(inf, cap, t0, guardia)
    datasets = _ejecutar_etl(etl, crudo, inf, cap, carpeta) if etl is not None else ref
    if datasets is None:
        return _terminar(inf, cap, t0, guardia)
    cargado = _cargar_modelo(mod, carpeta, inf, cap)
    if cargado is None:
        return _terminar(inf, cap, t0, guardia)
    modelo, dataset = cargado
    df = _ocultar_label(datasets[dataset])
    if not len(df):
        inf.error("etl.py" if etl is not None else "dibujo", "no hay ningún dibujo que predecir: dibuja algo y pulsa PREDECIR")
        return _terminar(inf, cap, t0, guardia)
    ultimo = _ids(df)[-1]
    predicciones = _predecir(mod, modelo, df[df["drawing_id"].astype(str) == ultimo], inf, cap, carpeta)
    if predicciones is not None:
        inf.datos["modelo"].update(ok=True, drawing_id=ultimo, etiqueta=predicciones[ultimo])
    return _terminar(inf, cap, t0, guardia)


def _terminar(inf: Informe, cap: _Captura, t0: float, guardia: _Guardian | None) -> dict:
    if guardia:
        for motivo, veces in list(guardia.bloqueos.items())[:6]:
            inf.aviso("seguridad", f"bloqueado {veces} vez/veces: {motivo}")
    for aviso in cap.avisos[:8]:
        inf.aviso("warnings", aviso[:300])
    salida = cap.buf.getvalue()
    inf.datos["salida_alumno"] = salida if len(salida) <= MAX_SALIDA else "...\n" + salida[-MAX_SALIDA:]
    inf.datos["tiempos"]["total_s"] = round(time.perf_counter() - t0, 3)
    inf.datos["ok"] = inf.errores == 0
    return inf.datos


# ───────────────────────────── Proceso precargado (solo Linux) ─────────────────────────────
# Arrancar Python y cargar pandas, sklearn y onnxruntime cuesta varios segundos en Render gratis.
# servicio.py lanza una vez "ejecutor.py precargado", que importa esas librerías (sin código de
# alumnos) y, por cada petición, se clona con fork(). El clon aplica los límites, instala el
# guardián, ejecuta igual que main() y muere. El proceso precargado nunca ejecuta código de alumnos.
PRECARGA = ("numpy", "pandas", "scipy", "scipy.ndimage", "scipy.signal", "scipy.interpolate", "scipy.spatial",
            "sklearn", "sklearn.ensemble", "sklearn.neighbors", "sklearn.svm", "sklearn.linear_model",
            "sklearn.neural_network", "sklearn.tree", "sklearn.pipeline", "sklearn.preprocessing",
            "sklearn.decomposition", "joblib", "onnxruntime")


def _hijo(pedido: dict) -> None:
    """En el clon: sin acceso a la tubería del servidor, con límites y en su carpeta temporal."""
    import resource
    import signal

    nulo = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(nulo, fd)
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    os.setsid()
    memoria = int(pedido["mem_mb"]) * 1024 * 1024
    segundos = int(pedido["segundos"])
    resource.setrlimit(resource.RLIMIT_AS, (memoria, memoria))
    resource.setrlimit(resource.RLIMIT_CPU, (segundos + 5, segundos + 10))
    resource.setrlimit(resource.RLIMIT_FSIZE, (50 * 1024 * 1024, 50 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    tmp = pedido["tmp"]
    os.environ.update(HOME=tmp, TMPDIR=tmp, TEMP=tmp, TMP=tmp)
    tempfile.tempdir = tmp
    os.chdir(pedido["cwd"])
    main(pedido["args"])


def precargado() -> int:
    """Bucle del proceso precargado: una petición JSON por línea en stdin, una respuesta por línea en stdout."""
    import importlib
    import signal

    for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "LOKY_MAX_CPU_COUNT"):
        os.environ.setdefault(variable, "1")
    for modulo in PRECARGA:
        with contextlib.suppress(Exception):
            importlib.import_module(modulo)
    salida = sys.stdout
    salida.write("listo\n")
    salida.flush()
    for linea in sys.stdin:
        try:
            pedido = json.loads(linea)
        except ValueError:
            continue
        salida.flush()
        pid = os.fork()
        if pid == 0:
            codigo = 1
            try:
                _hijo(pedido)
                codigo = 0
            finally:
                os._exit(codigo)
        fin = time.monotonic() + int(pedido["segundos"])
        agotado, estado = False, 0
        while True:
            hecho, estado = os.waitpid(pid, os.WNOHANG)
            if hecho:
                break
            if time.monotonic() > fin:
                agotado = True
                for matar in (lambda: os.killpg(pid, signal.SIGKILL), lambda: os.kill(pid, signal.SIGKILL)):
                    with contextlib.suppress(OSError):
                        matar()
                _, estado = os.waitpid(pid, 0)
                break
            time.sleep(0.01)
        salida.write(json.dumps({"agotado": agotado, "codigo": os.waitstatus_to_exitcode(estado)}) + "\n")
        salida.flush()
    return 0


def main(argv=None) -> int:
    for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "LOKY_MAX_CPU_COUNT"):
        os.environ.setdefault(variable, "1")
    parser = argparse.ArgumentParser(description="Ejecutor de /entregas (uso interno del servidor)")
    parser.add_argument("orden", choices=("comprobar", "predecir"))
    parser.add_argument("--carpeta", type=Path, required=True)
    parser.add_argument("--csv", type=Path, nargs="+", required=True)
    parser.add_argument("--referencia", type=Path)
    parser.add_argument("--salida", type=Path, required=True)
    a = parser.parse_args(argv)
    referencia = {n: a.referencia / f"{n}.csv" for n in DATASETS} if a.referencia else None
    # Se abre antes de ejecutar: después, el guardián no deja escribir fuera de la carpeta temporal.
    with open(a.salida, "w", encoding="utf-8") as destino:
        try:
            funcion = comprobar if a.orden == "comprobar" else predecir_ultimo
            informe = funcion(a.carpeta, a.csv, referencia)
        except MemoryError:
            informe = {"modo": a.orden, "ok": False, "comprobaciones": [
                {"nivel": "error", "paso": "memoria", "mensaje": "el código se ha quedado sin memoria"}]}
        json.dump(informe, destino, ensure_ascii=False, default=str)
    return 0


if __name__ == "__main__":
    raise SystemExit(precargado() if sys.argv[1:] == ["precargado"] else main())
