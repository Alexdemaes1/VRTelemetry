"""Entrena la CNN de ejemplo y la exporta a ONNX (modelo.onnx), lista para subir a /entregas.

Se ejecuta en vuestro ordenador, no en el servidor. Necesita PyTorch y onnx además de
requirements-alumnos.txt:
    pip install torch onnx
    python entrenar_cnn.py posiciones.csv

posiciones.csv es el dataset de posiciones (por ejemplo, el que sale de Procesar CSV).
La división es por gafas: los dibujos de unas gafas están o en entrenamiento o en test, nunca
en los dos. Las imágenes se pintan con modelo.imagenes(), la misma función que usa la
plataforma al predecir.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

import modelo

AQUI = Path(__file__).resolve().parent


def leer_posiciones(ruta) -> pd.DataFrame:
    return pd.read_csv(ruta, dtype={"drawing_id": str, "device_id": str, "session_id": str, "label": str},
                       keep_default_na=False)


def crear_red():
    import torch.nn as nn
    return nn.Sequential(
        nn.Conv2d(1, 16, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),     # 28 -> 14
        nn.Conv2d(16, 32, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),    # 14 -> 7
        nn.Flatten(), nn.Linear(32 * 7 * 7, 128), nn.ReLU(), nn.Dropout(0.3),
        nn.Linear(128, len(modelo.ETIQUETAS)),
    )


def entrenar(X, y, epocas=25, semilla=0):
    import torch
    torch.manual_seed(semilla)
    rng = np.random.default_rng(semilla)
    red = crear_red()
    optimizador = torch.optim.Adam(red.parameters(), lr=1e-3)
    perdida = torch.nn.CrossEntropyLoss()
    for _ in range(epocas):
        red.train()
        for lote in np.array_split(rng.permutation(len(X)), max(1, len(X) // 64)):
            xb = X[lote].copy()
            # aumento de datos sencillo: desplazar la imagen hasta 2 píxeles
            for k in range(len(xb)):
                xb[k, 0] = np.roll(xb[k, 0], tuple(rng.integers(-2, 3, size=2)), axis=(0, 1))
            optimizador.zero_grad()
            salida = red(torch.from_numpy(xb))
            perdida(salida, torch.from_numpy(y[lote])).backward()
            optimizador.step()
    return red.eval()


def exactitud(red, X, y) -> float:
    import torch
    with torch.no_grad():
        return float((red(torch.from_numpy(X)).argmax(1).numpy() == y).mean())


def exportar(red, destino: Path) -> None:
    import torch
    ejemplo = torch.zeros(1, 1, modelo.TAM, modelo.TAM)
    torch.onnx.export(red, (ejemplo,), str(destino), input_names=["imagen"], output_names=["logits"],
                      dynamic_axes={"imagen": {0: "n"}, "logits": {0: "n"}}, opset_version=17, dynamo=False)


def main(df: pd.DataFrame | None = None, destino: Path = AQUI / "modelo.onnx"):
    if df is None:
        parser = argparse.ArgumentParser()
        parser.add_argument("posiciones", type=Path)
        df = leer_posiciones(parser.parse_args().posiciones)
    df = df[df["label"].isin(modelo.ETIQUETAS)]
    ids, X = modelo.imagenes(df)
    etiquetas = df.groupby("drawing_id", sort=False)["label"].first()
    gafas = df.groupby("drawing_id", sort=False)["device_id"].first()
    y = np.array([modelo.ETIQUETAS.index(etiquetas[i]) for i in ids], dtype=np.int64)
    grupos = np.array([gafas[i] for i in ids])
    print(f"{len(ids)} dibujos de {len(set(grupos))} gafas")

    from sklearn.model_selection import GroupShuffleSplit
    entreno, prueba = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=0).split(X, y, grupos))
    red = entrenar(X[entreno], y[entreno])
    print(f"CNN: exactitud en gafas no vistas {exactitud(red, X[prueba], y[prueba]):.3f}")

    red = entrenar(X, y)          # modelo final con todos los datos
    exportar(red, destino)

    # Comprobación: ONNX y PyTorch dan lo mismo
    import onnxruntime as ort
    import torch
    sesion = ort.InferenceSession(str(destino), providers=["CPUExecutionProvider"])
    onnx = sesion.run(None, {"imagen": X[:50]})[0]
    with torch.no_grad():
        assert np.allclose(onnx, red(torch.from_numpy(X[:50])).numpy(), atol=1e-4), "ONNX y PyTorch no coinciden"
    print(f"{destino.name}: {destino.stat().st_size / 1024:.0f} KB, comprobado con onnxruntime")


if __name__ == "__main__":
    main()
