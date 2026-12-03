"""Entrena el modelo de la entrega de ejemplo (entrega_ejemplo/modelo.onnx).

Herramienta del profesorado. Necesita, además de requirements-alumnos.txt, skl2onnx y onnx
(solo en este ordenador; el servidor no los usa). Desde la raíz del repo:
    python entregas/ejemplos/entrenar_ejemplo.py CARPETA_CON_CSV_DE_CLASE

Los CSV de clase no se guardan en el repositorio, solo el modelo entrenado. Usa la ETL de
referencia (datasets.py) y los mismos rasgos que modelo.py, que se importa desde la carpeta
de la entrega para que entrenamiento e inferencia sean idénticos.
"""
import argparse
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
ENTREGA = AQUI / "entrega_ejemplo"
sys.path[:0] = [str(RAIZ), str(ENTREGA)]

from datasets import build_datasets, dataset_csv, read_recordings  # noqa: E402
import modelo  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("carpeta", type=Path)
    args = parser.parse_args()
    rutas = sorted(args.carpeta.glob("*.csv"))
    print(f"Leyendo {len(rutas)} partes...")
    archivos = [{"name": r.name, "text": r.read_text(encoding="utf-8", errors="replace")} for r in rutas]
    texto = dataset_csv(build_datasets(read_recordings(archivos)), "displacements")
    df = pd.read_csv(io.StringIO(texto), dtype={"drawing_id": str, "label": str}, keep_default_na=False)

    from sklearn.model_selection import GroupShuffleSplit
    from sklearn.neural_network import MLPClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    ids, X = modelo.rasgos(df)
    etiquetas = df.groupby("drawing_id", sort=False)["label"].first()
    y = np.array([etiquetas[i] for i in ids])
    assert set(y) == set(modelo.ETIQUETAS), "faltan etiquetas en los datos de entrenamiento"

    # Evaluación honesta: se aparta una de cada cinco gafas completas.
    gafas = np.array([i.split(":")[0] for i in ids])
    entreno, prueba = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=0).split(X, y, gafas))
    mlp = make_pipeline(StandardScaler(), MLPClassifier((128, 64), max_iter=400, early_stopping=True, random_state=0))
    mlp.fit(X[entreno], y[entreno])
    print(f"MLP: exactitud en gafas no vistas {mlp.score(X[prueba], y[prueba]):.3f}")
    mlp.fit(X, y)

    from skl2onnx import to_onnx
    onnx = to_onnx(mlp, X[:1], options={id(mlp.steps[-1][1]): {"zipmap": False}}, target_opset=17)
    destino = ENTREGA / "modelo.onnx"
    destino.write_bytes(onnx.SerializeToString())
    print(f"{destino.name}: {destino.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
