"""etl.py de la entrega de ejemplo. Solo para el profesorado: no se reparte.

Llama a datasets.py, la ETL de referencia, para probar la plataforma. Para usarla hay que
copiar datasets.py (raíz del repositorio) junto a este archivo; los tests lo hacen solos.
"""
import io

import pandas as pd

from datasets import build_datasets, dataset_csv, read_recordings


def _leer(texto: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(texto), dtype={"drawing_id": str, "device_id": str, "session_id": str,
                                                "label": str, "hand": str}, keep_default_na=False)
    return df


def transformar(crudo: pd.DataFrame) -> dict:
    resultado = build_datasets(read_recordings([{"name": "crudo.csv", "text": crudo.to_csv(index=False)}]))
    return {
        "posiciones": _leer(dataset_csv(resultado, "positions")),
        "desplazamientos": _leer(dataset_csv(resultado, "displacements")),
    }
