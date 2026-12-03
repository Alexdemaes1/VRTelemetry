"""ETL del profesorado para los tests (se copia como etl.py). No se reparte ni se puede subir.

Llama a datasets.py, la ETL de referencia, que el servidor no deja importar desde /entregas.
Los tests copian datasets.py junto a ella. Para probar en /entregas, dejad etl.py vacío.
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
