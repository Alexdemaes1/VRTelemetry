"""modelo.py de ejemplo con una CNN (red convolucional) sobre imágenes de los dibujos.

La plataforma le pasa el dataset posiciones (x, y, z de cada muestra). Aquí cada dibujo se
pinta en una imagen de 28 x 28 píxeles solo con numpy y la CNN, entrenada en PyTorch y
exportada a ONNX, dice qué símbolo es. El servidor no tiene PyTorch: por eso la red va en ONNX
y se ejecuta con onnxruntime.

Importante: la función imagenes() tiene que ser la misma al entrenar (entrenar_cnn.py la
importa de aquí) y al predecir. Si pintáis los dibujos de otra forma en el notebook, la red
fallará en las gafas aunque la plataforma la acepte.
"""
import numpy as np
import pandas as pd

DATASET = "posiciones"
ETIQUETAS = list("0123456789+-*/")   # la salida k de la red es ETIQUETAS[k]
TAM = 28                             # imagen de TAM x TAM píxeles
MARGEN = 3                           # píxeles libres alrededor del dibujo


def _pintar(trazos: list[np.ndarray]) -> np.ndarray:
    """Pinta los trazos (cada uno, una matriz de puntos x, y) en una imagen TAM x TAM."""
    imagen = np.zeros((TAM, TAM), dtype=np.float32)
    todos = np.vstack(trazos)
    minimo, maximo = todos.min(axis=0), todos.max(axis=0)
    lado = max(maximo - minimo) or 1.0                       # misma escala en x e y: no se deforma
    centro = (minimo + maximo) / 2
    escala = (TAM - 1 - 2 * MARGEN) / lado
    for trazo in trazos:
        px = (trazo - centro) * escala + (TAM - 1) / 2
        if len(px) == 1:
            px = np.vstack([px, px])
        for a, b in zip(px[:-1], px[1:]):                    # segmento a segmento, sin huecos
            pasos = int(np.ceil(np.abs(b - a).max() * 2)) + 1
            for x, y in np.linspace(a, b, pasos):
                col, fila = int(round(x)), int(round(TAM - 1 - y))   # y hacia arriba
                imagen[max(fila - 1, 0):fila + 1, max(col - 1, 0):col + 1] = 1.0   # trazo de 2 px
    return imagen


def imagenes(df: pd.DataFrame):
    """(drawing_ids, X) con X de forma (n, 1, TAM, TAM), en el orden en que aparecen los dibujos."""
    df = df.sort_values(["stroke", "sample"], kind="stable")
    ids, X = [], []
    for drawing_id, dibujo in df.groupby("drawing_id", sort=False):
        trazos = [t[["x", "y"]].to_numpy(float) for _, t in dibujo.groupby("stroke", sort=True)]
        ids.append(drawing_id)
        X.append(_pintar(trazos))
    return ids, np.asarray(X, dtype=np.float32).reshape(len(ids), 1, TAM, TAM)


def cargar(ruta: str):
    import onnxruntime as ort
    return ort.InferenceSession(ruta, providers=["CPUExecutionProvider"])


def predecir(modelo, df: pd.DataFrame) -> dict:
    ids, X = imagenes(df)
    logits = modelo.run(None, {modelo.get_inputs()[0].name: X})[0]
    return {i: ETIQUETAS[int(k)] for i, k in zip(ids, logits.argmax(axis=1))}
