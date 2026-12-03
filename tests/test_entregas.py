"""Pruebas de /entregas: ejecutor aislado, subida por gafas y predicción desde las gafas.

Los casos rotos a propósito se ejecutan como en el servidor (servicio.ejecutar: subproceso
python -I -B con ejecutor.py) a partir de una copia de la entrega de ejemplo.
"""
import csv
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

from datasets import build_datasets, dataset_csv, read_recordings
from entregas import ejecutor, servicio

RAIZ = Path(__file__).resolve().parents[1]
EJEMPLOS = RAIZ / "entregas" / "ejemplos"
MUESTRA = EJEMPLOS / "muestra.csv"
EJEMPLO = EJEMPLOS / "entrega_ejemplo"
CNN = EJEMPLOS / "cnn_imagenes"
TEXTO_MUESTRA = MUESTRA.read_text(encoding="utf-8")


def errores(informe, nivel="error"):
    return [f"{c['paso']}: {c['mensaje']}" for c in informe["comprobaciones"] if c["nivel"] == nivel]


def referencia(texto=TEXTO_MUESTRA):
    return servicio._referencia(texto, "m.csv")


def filas_muestra():
    """Filas de muestra.csv como listas, con la tinta como entero (igual que fila_csv)."""
    filas = list(csv.reader(io.StringIO(TEXTO_MUESTRA)))[1:]
    tintas = [servicio.CABECERA.index(c) for c in ("left_ink", "right_ink")]
    for fila in filas:
        for t in tintas:
            fila[t] = 1 if fila[t] in ("1", "1.0", "True", "true") else 0
    return filas


def pedir_prediccion_en(filas, k_label):
    """Corta las filas en el k-ésimo evento label y lo cambia por un predict (como las gafas)."""
    columna = servicio.CABECERA.index("events")
    vistos = 0
    for i, fila in enumerate(filas):
        eventos = json.loads(fila[columna]) if fila[columna] else []
        for e in eventos:
            if e.get("type") == "label":
                if vistos == k_label:
                    etiqueta = e["label"]
                    nuevos = [{"type": "predict", "n": e["n"], "t": e["t"], "hand": e.get("hand")},
                              {"type": "clear", "reason": "predict", "hand": e.get("hand")}]
                    corte = [list(f) for f in filas[:i + 1]]
                    corte[-1][columna] = json.dumps(nuevos)
                    return corte, fila[3], etiqueta
                vistos += 1
    raise AssertionError("no hay tantos label")


class Entrega:
    """Copia de la entrega de ejemplo (con datasets.py para su ETL) que cada prueba rompe a su manera."""

    def __init__(self, raiz: Path, nombre: str, con_etl=True, origen=EJEMPLO):
        self.carpeta = raiz / nombre
        shutil.copytree(origen, self.carpeta, ignore=shutil.ignore_patterns("__pycache__", "entrenar_*.py"))
        if con_etl:
            shutil.copyfile(EJEMPLOS / "etl_profesorado.py", self.carpeta / "etl.py")
            shutil.copyfile(RAIZ / "datasets.py", self.carpeta / "datasets.py")

    def sustituir(self, archivo, antes, despues):
        ruta = self.carpeta / archivo
        texto = ruta.read_text(encoding="utf-8")
        assert antes in texto, antes
        ruta.write_text(texto.replace(antes, despues), encoding="utf-8")
        return self

    def comprobar(self, segundos=120):
        return servicio.ejecutar("comprobar", self.carpeta, TEXTO_MUESTRA, referencia(), segundos)

    def predecir(self, ventana, segundos=60):
        texto = servicio._texto_csv(ventana)
        ref = None if (self.carpeta / "etl.py").is_file() else referencia(texto)
        return servicio.ejecutar("predecir", self.carpeta, texto, ref, segundos)


class SinProceso(unittest.TestCase):
    """Funciones que no ejecutan código de alumnos."""

    def test_leer_csv_crudo_como_la_plantilla_y_en_orden_de_partes(self):
        lineas = TEXTO_MUESTRA.splitlines(keepends=True)
        with tempfile.TemporaryDirectory() as tmp:
            mitad = len(lineas) // 2
            (Path(tmp) / "xr_DEMO1_parte002.csv").write_text(lineas[0] + "".join(lineas[mitad:]), encoding="utf-8")
            (Path(tmp) / "xr_DEMO1_parte001.csv").write_text("".join(lineas[:mitad]), encoding="utf-8")
            partes = ejecutor.leer_csv_crudo([Path(tmp) / "xr_DEMO1_parte002.csv", Path(tmp) / "xr_DEMO1_parte001.csv"])
            ajeno = Path(tmp) / "ajeno.csv"
            ajeno.write_text("a,b\n1,2\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "faltan columnas"):
                ejecutor.leer_csv_crudo(ajeno)
        texto = {c: str for c in ("iso_time", "device_id", "session_id", "events")}
        plantilla = pd.read_csv(MUESTRA, dtype=texto)
        plantilla["events"] = plantilla["events"].fillna("")
        pd.testing.assert_frame_equal(partes, plantilla)
        self.assertEqual(list(partes.columns), ejecutor.COLUMNAS_CRUDO)

    def test_ocultar_etiquetas_no_cambia_los_dibujos(self):
        oculto = ejecutor.ocultar_etiquetas_texto(TEXTO_MUESTRA)
        self.assertNotRegex(oculto, r'""label"":""[0-9+*/-]""')
        con = build_datasets(read_recordings([{"name": "m.csv", "text": TEXTO_MUESTRA}]))
        sin = build_datasets(read_recordings([{"name": "m.csv", "text": oculto}]))
        self.assertEqual([d["id"] for d in con["drawings"]], [d["id"] for d in sin["drawings"]])
        self.assertEqual({d["label"] for d in sin["drawings"]}, {"?"})

    def test_comparacion_con_la_referencia(self):
        ref = {n: ejecutor.leer_dataset(io.StringIO(t)) for n, t in referencia().items()}
        self.assertEqual(ejecutor.comparar_con_referencia({k: v.copy() for k, v in ref.items()}, ref)["global"], 100.0)
        alumno = {k: v.copy() for k, v in ref.items()}
        ids = list(dict.fromkeys(ref["posiciones"]["drawing_id"]))
        for nombre, df in alumno.items():
            df = df[df["drawing_id"] != ids[0]].copy()                 # falta un dibujo
            df.loc[df["drawing_id"] == ids[1], "label"] = "0" if df.loc[df["drawing_id"] == ids[1], "label"].iloc[0] != "0" else "1"
            alumno[nombre] = df
        alumno["posiciones"].loc[alumno["posiciones"]["drawing_id"] == ids[2], "x"] += 0.01
        # Otros drawing_id, mismos dibujos: se emparejan por orden dentro de cada gafa y sesión.
        renombrado = {k: v.assign(drawing_id=v["drawing_id"].str.replace(":", "/")) for k, v in ref.items()}
        self.assertEqual(ejecutor.comparar_con_referencia(renombrado, ref)["global"], 100.0)
        res = ejecutor.comparar_con_referencia(alumno, ref)
        pos = res["datasets"]["posiciones"]
        self.assertEqual(pos["dibujos"], round(100 * (len(ids) - 1) / len(ids), 1))
        self.assertEqual(pos["etiquetas"], round(100 * (len(ids) - 2) / (len(ids) - 1), 1))
        self.assertEqual(pos["filas"], 100.0)
        self.assertLess(pos["valores"], 100.0)
        self.assertEqual(res["datasets"]["desplazamientos"]["valores"], 100.0)
        self.assertTrue(any("faltan 1 dibujos" in d for d in res["diferencias"]))

    def test_normalizar_predicciones(self):
        ids = ["a", "b"]
        self.assertEqual(ejecutor.normalizar_predicciones({"a": "7", "b": "+"}, ids), {"a": "7", "b": "+"})
        self.assertEqual(ejecutor.normalizar_predicciones(pd.Series(["1", "/"], index=ids), ids), {"a": "1", "b": "/"})
        casos = {
            "sin drawing_id": ["1", "2"],
            "son números": {"a": 3, "b": 12},
            "vacías": {"a": "1", "b": float("nan")},
            "devolvió 1 predicciones": {"a": "1"},
            "no están en ETIQUETAS": {"a": "1", "b": "?"},
            "DataFrame": pd.DataFrame({"p": ["1", "2"]}, index=ids),
        }
        for mensaje, valor in casos.items():
            with self.subTest(mensaje), self.assertRaisesRegex(ValueError, mensaje):
                ejecutor.normalizar_predicciones(valor, ids)

    def test_evaluar(self):
        m = ejecutor.evaluar({"a": "1", "b": "2", "c": "+"}, {"a": "1", "b": "3", "c": "+", "d": "4"})
        self.assertEqual((m["n"], m["aciertos"], m["exactitud"]), (3, 2, 66.7))

    def test_fila_csv_con_el_formato_del_dashboard(self):
        paquete = {"seq": 7, "t": 1500.5, "head": {"x": 0.1, "y": 1.6, "z": 0, "qx": 0, "qy": 0, "qz": 0, "qw": 1},
                   "controllers": {"right": {"x": 0.2, "y": 1, "z": -0.3, "qx": 0, "qy": 0, "qz": 0, "qw": 1,
                                             "tx": 0.21, "ty": 1.01, "tz": -0.4, "trigger": 1, "squeeze": 0, "ink": True}}}
        fila = servicio.fila_csv("Q03", "s1", paquete, [{"type": "stroke_start", "n": 1}], 1796035050.25)
        self.assertEqual(len(fila), len(servicio.CABECERA))
        datos = dict(zip(servicio.CABECERA, fila))
        self.assertEqual((datos["right_tip_x"], datos["right_ink"], datos["right_grip"], datos["left_x"]), (0.21, 1, 0, ""))
        self.assertEqual(json.loads(datos["events"])[0]["type"], "stroke_start")
        self.assertEqual(servicio.CABECERA, ejecutor.COLUMNAS_CRUDO)

    def test_ventana_del_dibujo_y_label_oculto(self):
        filas, sesion, etiqueta = pedir_prediccion_en(filas_muestra(), 1)
        ventana, tinta = servicio.ventana_dibujo(filas, sesion)
        self.assertTrue(tinta)
        self.assertLess(len(ventana), len(filas))
        texto = servicio._texto_csv(ventana)
        self.assertNotRegex(texto, r'""label"":""[0-9+*/-]""')      # ninguna etiqueta real en la ventana
        dibujos = build_datasets(read_recordings([{"name": "v.csv", "text": texto}]))["drawings"]
        self.assertEqual([d["label"] for d in dibujos], ["?"])
        completo = build_datasets(read_recordings([{"name": "m.csv", "text": TEXTO_MUESTRA}]))["drawings"]
        self.assertEqual(dibujos[0]["strokes"], completo[1]["strokes"])
        self.assertEqual(completo[1]["label"], etiqueta)

        # Sin tinta desde la última etiqueta: no hay nada que predecir.
        columna = servicio.CABECERA.index("events")
        sin_tinta = [list(f) for f in filas_muestra()[:3]]
        sin_tinta[0][columna] = json.dumps([{"type": "label", "label": "3", "n": 1}])
        sin_tinta[-1][columna] = json.dumps([{"type": "predict", "n": 2}])
        self.assertFalse(servicio.ventana_dibujo(sin_tinta, sin_tinta[-1][3])[1])

    def test_grabaciones_con_predict_descartan_ese_dibujo(self):
        filas, _, _ = pedir_prediccion_en(filas_muestra(), 1)
        resto = filas_muestra()[len(filas):]
        texto = servicio._texto_csv(filas + resto)
        dibujos = build_datasets(read_recordings([{"name": "g.csv", "text": texto}]))["drawings"]
        completo = build_datasets(read_recordings([{"name": "m.csv", "text": TEXTO_MUESTRA}]))["drawings"]
        self.assertEqual(len(dibujos), len(completo) - 1)
        self.assertNotIn("?", {d["label"] for d in dibujos})


class EnProceso(unittest.TestCase):
    """Entregas ejecutadas como en el servidor (subproceso aislado)."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp = Path(cls._tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def entrega(self, nombre, con_etl=True):
        return Entrega(self.tmp, nombre, con_etl)

    def test_entrega_de_ejemplo_en_verde_y_prediccion(self):
        entrega = self.entrega("ejemplo")
        informe = entrega.comprobar()
        self.assertTrue(informe["ok"], errores(informe))
        self.assertEqual(informe["etl"]["comparacion"]["global"], 100.0)
        self.assertEqual(informe["etl"]["datasets"]["posiciones"]["dibujos"], 18)
        modelo = informe["modelo"]
        self.assertEqual((modelo["n"], modelo["dataset"], modelo["archivo"]), (18, "desplazamientos", "modelo.onnx"))
        self.assertGreater(modelo["metricas"]["exactitud"], 60)
        self.assertFalse(errores(informe, "aviso"), "la entrega de ejemplo no debería dar avisos")

        filas, sesion, _ = pedir_prediccion_en(filas_muestra(), 0)
        ventana, _ = servicio.ventana_dibujo(filas, sesion)
        pred = entrega.predecir(ventana)
        self.assertTrue(pred["ok"], errores(pred))
        id_dibujo = pred["modelo"]["drawing_id"]
        self.assertEqual(pred["modelo"]["etiqueta"], modelo["predicciones"][id_dibujo])

    def test_sin_etl_usa_la_referencia(self):
        entrega = self.entrega("solo_modelo", con_etl=False)
        informe = entrega.comprobar()
        self.assertTrue(informe["ok"], errores(informe))
        self.assertTrue(any("ETL de referencia" in a for a in errores(informe, "aviso")))
        filas, sesion, _ = pedir_prediccion_en(filas_muestra(), 2)
        pred = entrega.predecir(servicio.ventana_dibujo(filas, sesion)[0])
        self.assertIn(pred["modelo"].get("etiqueta"), ejecutor.ETIQUETAS, errores(pred))

    def test_ejemplo_cnn_de_imagenes(self):
        self.assertEqual(sorted(p.name for p in CNN.iterdir() if p.suffix in (".py", ".onnx")),
                         ["entrenar_cnn.py", "modelo.onnx", "modelo.py"])
        entrega = Entrega(self.tmp, "cnn", con_etl=False, origen=CNN)
        informe = entrega.comprobar()
        self.assertTrue(informe["ok"], errores(informe))
        self.assertEqual(informe["modelo"]["dataset"], "posiciones")
        self.assertGreater(informe["modelo"]["metricas"]["exactitud"], 60)
        filas, sesion, _ = pedir_prediccion_en(filas_muestra(), 0)
        pred = entrega.predecir(servicio.ventana_dibujo(filas, sesion)[0])
        self.assertEqual(pred["modelo"].get("etiqueta"), informe["modelo"]["predicciones"][pred["modelo"]["drawing_id"]],
                         errores(pred))

    @unittest.skipUnless(hasattr(os, "fork"), "el proceso precargado solo se usa en Linux")
    def test_proceso_precargado(self):
        entrega = self.entrega("precargado")
        with patch.object(servicio, "USAR_PRECARGA", True):
            informe = entrega.comprobar()
            self.assertTrue(informe["ok"], errores(informe))
            self.assertTrue(informe["tiempos"]["precargado"])
            lento = self.entrega("precargado_bucle").sustituir(
                "etl.py", "    resultado = build_datasets(", "    while True:\n        pass\n    resultado = build_datasets(")
            self.assertTrue(any("más de 5 s" in e for e in errores(lento.comprobar(segundos=5))))
            otra = entrega.comprobar()               # el proceso precargado sigue vivo tras el bucle
            self.assertTrue(otra["ok"] and otra["tiempos"]["precargado"], errores(otra))

    def test_import_de_tensorflow(self):
        informe = self.entrega("tensorflow").sustituir("modelo.py", "import numpy as np\n",
                                                       "import numpy as np\nimport tensorflow as tf\n").comprobar()
        self.assertFalse(informe["ok"])
        self.assertTrue(any("TensorFlow" in e and "ONNX" in e for e in errores(informe)), errores(informe))

    def test_eval_y_atributos_prohibidos(self):
        informe = self.entrega("eval").sustituir(
            "modelo.py", "def cargar(", "def truco():\n    return eval('1') or ().__class__.__subclasses__()\n\n\ndef cargar(").comprobar()
        self.assertTrue(any("eval" in e for e in errores(informe)), errores(informe))
        self.assertTrue(any("__subclasses__" in e for e in errores(informe)), errores(informe))

    def test_indices_en_vez_de_etiquetas(self):
        devuelve = "    return {i: CLASES_SKLEARN[int(k)] for i, k in zip(ids, np.argmax(probas, axis=1))}\n"
        informe = self.entrega("indices").sustituir("modelo.py", devuelve, "    return list(np.argmax(probas, axis=1))\n").comprobar()
        self.assertTrue(any("sin drawing_id" in e for e in errores(informe)), errores(informe))
        informe = self.entrega("indices_dict").sustituir(
            "modelo.py", devuelve, "    return {i: int(k) for i, k in zip(ids, np.argmax(probas, axis=1))}\n").comprobar()
        self.assertTrue(any("son números" in e and "ETIQUETAS" in e for e in errores(informe)), errores(informe))
        self.assertFalse(informe["ok"])

    def test_numero_de_predicciones_distinto(self):
        informe = self.entrega("cuantas").sustituir(
            "modelo.py", "zip(ids, np.argmax(probas, axis=1))}", "zip(ids[1:], np.argmax(probas, axis=1)[1:])}").comprobar()
        self.assertTrue(any("17 predicciones y el dataset tiene 18 dibujos" in e for e in errores(informe)), errores(informe))

    def test_nan_en_predicciones_y_en_la_etl(self):
        informe = self.entrega("nan_pred").sustituir(
            "modelo.py", "zip(ids, np.argmax(probas, axis=1))}", "zip(ids, np.argmax(probas, axis=1))} | {ids[0]: float('nan')}").comprobar()
        self.assertTrue(any("vacías (NaN o None)" in e for e in errores(informe)), errores(informe))

        informe = self.entrega("nan_etl").sustituir(
            "etl.py", '        "posiciones": _leer(dataset_csv(resultado, "positions")),',
            '        "posiciones": _leer(dataset_csv(resultado, "positions")).assign(x=float("nan")),').comprobar()
        self.assertTrue(any("NaN o infinitos" in e and "'x'" in e for e in errores(informe)), errores(informe))
        self.assertFalse(informe["ok"])

    def test_excepcion_en_transformar(self):
        informe = self.entrega("excepcion").sustituir(
            "etl.py", "    resultado = build_datasets(", "    1 / 0\n    resultado = build_datasets(").comprobar()
        self.assertTrue(any("ZeroDivisionError" in e and "etl.py:" in e for e in errores(informe)), errores(informe))
        self.assertTrue(any("el modelo no se ha probado" in a for a in errores(informe, "aviso")))

    def test_bucle_infinito_cortado_por_el_tiempo(self):
        entrega = self.entrega("bucle").sustituir("etl.py", "    resultado = build_datasets(", "    while True:\n        pass\n    resultado = build_datasets(")
        inicio = time.monotonic()
        informe = entrega.comprobar(segundos=6)
        self.assertLess(time.monotonic() - inicio, 30)
        self.assertFalse(informe["ok"])
        self.assertTrue(any("más de 6 s" in e for e in errores(informe)), errores(informe))

    def test_etl_que_pierde_los_dibujos_con_interrogante(self):
        informe = self.entrega("sin_interrogante").sustituir(
            "etl.py", "def transformar(crudo: pd.DataFrame) -> dict:\n",
            "def transformar(crudo: pd.DataFrame) -> dict:\n"
            "    crudo = crudo[~crudo['events'].str.contains('\"?\"', regex=False)]\n").comprobar()
        self.assertTrue(any("como \"?\"" in e for e in errores(informe)), errores(informe))

    def test_fuga_de_etiquetas(self):
        # Al predecir, la ETL solo ve "?": no hay ninguna etiqueta real en lo que llega de las gafas.
        mira = ('    import json\n'
                '    vistas = {e.get("label") for t in crudo["events"] if t for e in json.loads(t) if e.get("type") == "label"}\n'
                '    if vistas != {"?"}:\n'
                '        raise RuntimeError(f"etiquetas visibles: {sorted(vistas)}")\n'
                '    resultado = build_datasets(')
        entrega = self.entrega("fuga_etl").sustituir("etl.py", "    resultado = build_datasets(", mira)
        filas, sesion, _ = pedir_prediccion_en(filas_muestra(), 3)
        pred = entrega.predecir(servicio.ventana_dibujo(filas, sesion)[0])
        self.assertTrue(pred["ok"], errores(pred))

        # El modelo recibe label = "?": devolverla no sirve de nada.
        informe = self.entrega("fuga_label").sustituir(
            "modelo.py", "    ids, X = rasgos(df)\n",
            '    return df.groupby("drawing_id", sort=False)["label"].first()\n    ids, X = rasgos(df)\n').comprobar()
        self.assertTrue(any("no están en ETIQUETAS" in e and "'?'" in e for e in errores(informe)), errores(informe))

        # Leer archivos de fuera de la entrega (el CSV original, el código del servidor) está bloqueado.
        informe = self.entrega("fuga_archivo").sustituir(
            "modelo.py", "def cargar(ruta: str):\n", f"def cargar(ruta: str):\n    open({str(MUESTRA)!r}).read()\n").comprobar()
        self.assertTrue(any("leer archivos fuera de la entrega" in e for e in errores(informe)), errores(informe))
        self.assertTrue(any("seguridad" in a for a in errores(informe, "aviso")))

    def test_sin_procesos_ni_red(self):
        informe = self.entrega("procesos").sustituir(
            "modelo.py", "def cargar(ruta: str):\n", "def cargar(ruta: str):\n    import os\n    os.system('echo hola')\n").comprobar()
        self.assertTrue(any("lanzar procesos" in e for e in errores(informe)), errores(informe))

    def test_contrato_de_modelo_incorrecto(self):
        informe = self.entrega("dataset").sustituir("modelo.py", 'DATASET = "desplazamientos"', 'DATASET = "secuencias"').comprobar()
        self.assertTrue(any("DATASET debe ser" in e for e in errores(informe)), errores(informe))
        entrega = self.entrega("dos_modelos")
        shutil.copyfile(entrega.carpeta / "modelo.onnx", entrega.carpeta / "otro.joblib")
        informe = entrega.comprobar()
        self.assertTrue(any("falta el archivo del modelo" in e for e in errores(informe)), errores(informe))


class Api(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.parches = [patch.object(servicio, "GAFAS", Path(self._tmp.name) / "gafas"), patch.object(servicio, "CODIGO_CLASE", "")]
        for p in self.parches:
            p.start()
        servicio._pred.clear()
        servicio._historial.clear()
        servicio._filas.clear()
        from main import app
        self.cliente = TestClient(app)

    def tearDown(self):
        for p in self.parches:
            p.stop()
        self._tmp.cleanup()

    def subir(self, gafas="T1", etl=None, modelo=None, archivos=(), codigo=""):
        files = []
        if etl is not None:
            files.append(("etl", etl))
        if modelo is not None:
            files.append(("modelo", modelo))
        files += [("archivo_modelo", a) for a in archivos]
        return self.cliente.post(f"/api/gafas/{gafas}", data={"codigo": codigo}, files=files)

    def subir_ejemplo(self, gafas="T1"):
        return self.subir(gafas, modelo=("modelo.py", (EJEMPLO / "modelo.py").read_bytes()),
                          archivos=[("mi_red.onnx", (EJEMPLO / "modelo.onnx").read_bytes())])

    def test_pagina_descargas_y_enlace_en_el_dashboard(self):
        self.assertIn("Canvas", self.cliente.get("/entregas").text)
        for nombre in ("etl.py", "modelo.py", "muestra.csv", "requirements-alumnos.txt", "CONTRATO_DE_DATOS.md"):
            self.assertEqual(self.cliente.get(f"/entregas/descargas/{nombre}").status_code, 200, nombre)
        self.assertEqual(self.cliente.get("/entregas/descargas/ejecutor.py").status_code, 404)
        self.assertIn('href="/entregas"', self.cliente.get("/dashboard").text)

    def test_subida_un_solo_modelo_y_sustitucion(self):
        r = self.subir_ejemplo()
        self.assertEqual(r.status_code, 200, r.text)
        estado = r.json()
        self.assertTrue(estado["activada"], estado["informe"]["comprobaciones"])
        self.assertEqual(estado["archivos_activos"], ["modelo.onnx", "modelo.py"])
        self.assertIsNotNone(estado["informe"]["modelo"]["metricas"]["exactitud"])

        dos = self.subir(archivos=[("a.onnx", b"1"), ("b.joblib", b"2")])
        self.assertEqual(dos.status_code, 400)
        self.assertIn("Solo se puede subir un modelo", dos.json()["detail"])

        # Otro modelo sustituye al anterior; como no funciona, las gafas siguen con el que funcionaba.
        malo = self.subir(archivos=[("nuevo.joblib", b"esto no es un modelo")]).json()
        self.assertFalse(malo["activada"])
        self.assertEqual(malo["archivos_subidos"], ["modelo.joblib", "modelo.py"])
        self.assertEqual(malo["archivos_activos"], ["modelo.onnx", "modelo.py"])
        self.assertTrue(malo["activa"])

        self.assertIn("ONNX", self.subir(archivos=[("red.h5", b"x")]).json()["detail"])
        self.assertEqual(self.subir().status_code, 400)

    def test_nombres_de_archivo_no_importan(self):
        r = self.subir(etl=("../../../evil.py", b"import pandas as pd\n"), modelo=("C:\\x\\..\\modelo.py", b"DATASET = 1\n"))
        carpeta = servicio.GAFAS / "T1" / "borrador"
        self.assertEqual(sorted(p.name for p in carpeta.iterdir()), ["etl.py", "modelo.py"])
        self.assertFalse(r.json()["activada"])
        self.assertEqual(self.subir(gafas="../T1", modelo=("modelo.py", b"")).status_code, 404)
        self.assertEqual(self.subir(gafas="T 1", modelo=("modelo.py", b"")).status_code, 400)
        self.assertEqual(self.subir(etl=("etl.txt", b"")).status_code, 400)

    def test_quitar_etl_vuelve_a_la_referencia(self):
        self.assertTrue(self.subir_ejemplo().json()["activada"])
        con_etl = self.subir(etl=("etl.py", (EJEMPLOS / "etl_profesorado.py").read_bytes())).json()
        self.assertFalse(con_etl["activada"])            # importa datasets.py: no está permitido
        self.assertIn("etl.py", con_etl["archivos_subidos"])
        self.assertTrue(any("import datasets" in e for e in errores(con_etl["informe"])))
        sin_etl = self.cliente.post("/api/gafas/T1", data={"quitar_etl": "true"}).json()
        self.assertTrue(sin_etl["activada"], errores(sin_etl["informe"]))
        self.assertNotIn("etl.py", sin_etl["archivos_subidos"])
        ambas = self.cliente.post("/api/gafas/T1", data={"quitar_etl": "true"}, files=[("etl", ("etl.py", b"x=1"))])
        self.assertEqual(ambas.status_code, 400)

    def test_codigo_de_clase_y_quitar(self):
        with patch.object(servicio, "CODIGO_CLASE", "secreto"):
            self.assertEqual(self.subir_ejemplo().status_code, 403)
            self.assertTrue(self.cliente.get("/api/entregas/config").json()["requiere_codigo"])
            self.assertEqual(self.subir(modelo=("modelo.py", (EJEMPLO / "modelo.py").read_bytes()),
                                        archivos=[("m.onnx", (EJEMPLO / "modelo.onnx").read_bytes())],
                                        codigo="secreto").status_code, 200)
            self.assertEqual(self.cliente.request("DELETE", "/api/gafas/T1", data={"codigo": "no"}).status_code, 403)
            self.assertEqual(self.cliente.request("DELETE", "/api/gafas/T1", data={"codigo": "secreto"}).status_code, 200)
        self.assertFalse(self.cliente.get("/api/gafas/t1").json()["activa"])

    def paquetes(self, filas):
        """Paquetes como los que manda la gafa, a partir de filas del CSV."""
        cab = servicio.CABECERA
        for fila in filas:
            d = dict(zip(cab, fila))
            num = lambda v: float(v) if v not in ("", None) else None  # noqa: E731
            mandos = {}
            for mano in ("left", "right"):
                if d[f"{mano}_tip_x"] not in ("", None):
                    mandos[mano] = {"tx": num(d[f"{mano}_tip_x"]), "ty": num(d[f"{mano}_tip_y"]), "tz": num(d[f"{mano}_tip_z"]),
                                    "ink": d[f"{mano}_ink"] == 1}
            yield {"seq": int(float(d["seq"])), "t": num(d["t_device"]), "session_id": "sesion" + d["session_id"][:8],
                   "controllers": mandos, "events": json.loads(d["events"]) if d["events"] else []}

    def esperar_pred(self, ws, paquete, segundos=60):
        fin = time.monotonic() + segundos
        seq = paquete["seq"]
        while time.monotonic() < fin:
            seq += 1
            ws.send_text(json.dumps({**paquete, "seq": seq, "events": []}))
            ack = json.loads(ws.receive_text())
            pred = ack.get("pred")
            if pred and not pred.get("pensando"):
                return pred
            time.sleep(0.2)
        self.fail("no llegó la predicción")

    def test_prediccion_desde_las_gafas_por_websocket(self):
        filas, _, _ = pedir_prediccion_en(filas_muestra(), 0)
        with self.cliente.websocket_connect("/ws?device_id=T1") as ws:
            # Sin modelo subido: error inmediato en el ACK.
            ultimo = None
            for paquete in self.paquetes(filas):
                ws.send_text(json.dumps(paquete))
                ack = json.loads(ws.receive_text())
                ultimo = paquete
            self.assertIn("no tienen modelo", ack["pred"]["error"])
            self.assertEqual(ack["pred"]["n"], ultimo["events"][0]["n"])

        self.assertTrue(self.subir_ejemplo().json()["activada"])
        with self.cliente.websocket_connect("/ws?device_id=t1") as ws:
            for paquete in self.paquetes(filas):
                ws.send_text(json.dumps(paquete))
                ack = json.loads(ws.receive_text())
            self.assertTrue(ack["pred"].get("pensando"))
            pred = self.esperar_pred(ws, ultimo)
            self.assertIn(pred.get("etiqueta"), ejecutor.ETIQUETAS, pred)
            self.assertEqual(pred["s"], ultimo["session_id"])

            # PREDECIR sin haber dibujado nada después: error sin ejecutar nada.
            ws.send_text(json.dumps({**ultimo, "seq": 99999, "events": [{"type": "predict", "n": 9999}]}))
            self.assertIn("Dibuja algo", json.loads(ws.receive_text())["pred"]["error"])
        historial = self.cliente.get("/api/gafas/T1").json()["predicciones"]
        self.assertEqual(historial[1]["etiqueta"], pred["etiqueta"])


if __name__ == "__main__":
    unittest.main()
