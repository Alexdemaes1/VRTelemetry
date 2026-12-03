"""modelo.py de la entrega de ejemplo (Aprendizaje Automático y Deep Learning).

Red densa (MLP) entrenada con sklearn y exportada a ONNX con skl2onnx. Una red de Keras o
PyTorch exportada a ONNX se carga y se usa igual. Usa el dataset desplazamientos: reconstruye
el recorrido sumando dx y dy, lo remuestrea a 32 puntos y lo normaliza.
La entrenó entrenar_ejemplo.py (carpeta del profesorado).
"""
import numpy as np
import pandas as pd

DATASET = "desplazamientos"
ETIQUETAS = list("0123456789+-*/")
CLASES_SKLEARN = sorted(ETIQUETAS)   # orden de las columnas de probabilidad del ONNX
N_PUNTOS = 32


def _remuestrear(puntos: np.ndarray, n: int) -> np.ndarray:
    if len(puntos) < 2:
        return np.repeat(puntos[:1], n, axis=0)
    distancia = np.r_[0, np.cumsum(np.linalg.norm(np.diff(puntos, axis=0), axis=1))]
    if distancia[-1] == 0:
        return np.repeat(puntos[:1], n, axis=0)
    objetivo = np.linspace(0, distancia[-1], n)
    return np.column_stack([np.interp(objetivo, distancia, puntos[:, k]) for k in range(puntos.shape[1])])


def rasgos(df: pd.DataFrame):
    """(drawing_ids, X) con una fila por dibujo, en el orden en que aparecen."""
    df = df.sort_values(["stroke", "sample"], kind="stable")
    ids, filas = [], []
    for drawing_id, dibujo in df.groupby("drawing_id", sort=False):
        puntos = np.vstack([[0.0, 0.0], np.cumsum(dibujo[["dx", "dy"]].to_numpy(float), axis=0)])
        puntos = puntos - puntos.mean(axis=0)
        ancho, alto = np.ptp(puntos[:, 0]), np.ptp(puntos[:, 1])
        puntos = puntos / (max(ancho, alto) or 1.0)
        trazos = dibujo["stroke"].nunique()
        ids.append(drawing_id)
        filas.append(np.r_[_remuestrear(puntos, N_PUNTOS).ravel(), trazos / 3,
                           np.log((ancho + 1e-3) / (alto + 1e-3))])
    return ids, np.asarray(filas, dtype=np.float32).reshape(len(ids), -1)


def cargar(ruta: str):
    import onnxruntime as ort
    return ort.InferenceSession(ruta, providers=["CPUExecutionProvider"])


def predecir(modelo, df: pd.DataFrame) -> dict:
    ids, X = rasgos(df)
    _, probas = modelo.run(None, {modelo.get_inputs()[0].name: X})
    return {i: CLASES_SKLEARN[int(k)] for i, k in zip(ids, np.argmax(probas, axis=1))}
