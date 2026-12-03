"""Genera muestra.csv, una grabación sintética para probar las entregas.

Herramienta del profesorado: no se reparte a los alumnos. Se ejecuta desde la raíz del repo:
    python entregas/ejemplos/generar_muestra.py

muestra.csv imita una parte del dashboard (mismas columnas y formato) con dos sesiones de una
gafa, las 14 etiquetas, trazos múltiples, la mano izquierda, una corrección, una pulsación
repetida, un dibujo borrado con la botonera y un trazo con pérdida de seguimiento. Los datos
son inventados (glifos de demo_data.py), así que se pueden repartir.
"""
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from datasets import build_datasets, read_recordings  # noqa: E402
from demo_data import GLYPHS, stroke_samples  # noqa: E402

AQUI = Path(__file__).resolve().parent
COLUMNAS = ["iso_time", "server_time", "device_id", "session_id", "seq", "t_device",
            "head_x", "head_y", "head_z", "head_qx", "head_qy", "head_qz", "head_qw"]
for _lado in ("left", "right"):
    COLUMNAS += [f"{_lado}_{k}" for k in ("x", "y", "z", "qx", "qy", "qz", "qw", "tip_x", "tip_y", "tip_z",
                                          "trigger", "grip", "ink")]
COLUMNAS.append("events")

SIGNOS = {
    "+": [[(.50, .88), (.50, .22)], [(.18, .55), (.82, .55)]],
    "-": [[(.16, .52), (.84, .52)]],
    "*": [[(.24, .80), (.76, .30)], [(.76, .80), (.24, .30)], [(.50, .88), (.50, .22)]],
    "/": [[(.72, .92), (.28, .10)]],
}
GLIFOS = {**GLYPHS, **SIGNOS}

# (sesión, mano, lo que se dibuja, teclas pulsadas). "BORRAR" descarta el dibujo.
GUION = [
    ("s1", "right", "3", "3"), ("s1", "right", "+", "+"), ("s1", "right", "4", "4"),
    ("s1", "right", "7", "17"),            # corrección: pulsa 1 y después 7
    ("s1", "right", "0", "00"),            # pulsación repetida
    ("s1", "right", "*", "*"), ("s1", "right", "2", "2"), ("s1", "right", "1", "BORRAR"),
    ("s1", "right", "9", "9"), ("s1", "right", "-", "-"), ("s1", "left", "5", "5"),
    ("s1", "right", "/", "/"),
    ("s2", "right", "6", "6"), ("s2", "right", "8", "8"), ("s2", "right", "1", "1"),
    ("s2", "left", "+", "+"), ("s2", "right", "PERDIDO", ""), ("s2", "right", "2", "2"),
    ("s2", "right", "/", "/"), ("s2", "right", "0", "0"),
]
SESIONES = {"s1": "5e1c0a7f2b9d4e6a8c3f1b0d9e7a6c5b", "s2": "a4d2c6e8f0b1a3c5d7e9f1a2b4c6d8e0"}
GAFA = "DEMO1"
EPOCA = 1_796_032_800.0


class Grabadora:
    def __init__(self):
        self.filas = []
        self.sesion = None

    def nueva_sesion(self, clave):
        self.sesion = SESIONES[clave]
        self.seq = 0
        self.n = 0
        self.t = 16000.0 + 1000 * len(self.filas) % 7000
        self.reposo = {"left": (-0.25, 1.05, -0.35), "right": (0.25, 1.05, -0.35)}

    def evento(self, tipo, mano, **campos):
        self.n += 1
        return {"type": tipo, "n": self.n, "t": round(self.t, 1), "hand": mano, **campos}

    def paquete(self, puntas=None, tinta=(), eventos=()):
        self.seq += 1
        puntas = puntas or {}
        llegada = EPOCA + len(self.filas) * 0.0001 + self.t / 1000 + (0 if self.sesion == SESIONES["s1"] else 900)
        fila = {
            "iso_time": datetime.fromtimestamp(llegada, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "server_time": f"{llegada:.3f}", "device_id": GAFA, "session_id": self.sesion,
            "seq": self.seq, "t_device": round(self.t, 1),
            "head_x": 0, "head_y": 1.55, "head_z": 0.9, "head_qx": -0.07742, "head_qy": 0, "head_qz": 0, "head_qw": 0.997,
        }
        for lado in ("left", "right"):
            x, y, z = puntas.get(lado, self.reposo[lado])
            activo = lado in tinta
            fila.update({
                f"{lado}_x": round(x, 5), f"{lado}_y": round(y - 0.04, 5), f"{lado}_z": round(z + 0.06, 5),
                f"{lado}_qx": 0, f"{lado}_qy": 0, f"{lado}_qz": 0, f"{lado}_qw": 1,
                f"{lado}_tip_x": round(x, 5), f"{lado}_tip_y": round(y, 5), f"{lado}_tip_z": round(z, 5),
                f"{lado}_trigger": 1 if activo else 0, f"{lado}_grip": 0, f"{lado}_ink": 1 if activo else 0,
            })
        fila["events"] = json.dumps(list(eventos), separators=(",", ":")) if eventos else ""
        self.filas.append(fila)

    def reposar(self, ms):
        fin = self.t + ms
        while self.t < fin:
            self.t += 50
            self.paquete()

    def trazo(self, mano, vertices, variante, perdido=False):
        puntos = [(p["x"], p["y"], p["z"]) for p in stroke_samples(vertices, variante)]
        if mano == "left":
            puntos = [(x - 0.12, y, z) for x, y, z in puntos]
        for i, punto in enumerate(puntos):
            self.t += 15 + (i + variante) % 4
            tip = dict(zip("xyz", (round(v, 5) for v in punto)))
            if i == 0:
                self.paquete({mano: punto}, {mano}, [self.evento("stroke_start", mano, tip=tip)])
            elif i == len(puntos) - 1 or (perdido and i == len(puntos) // 2):
                campos = {"lost": True} if perdido else {"tip": tip}
                self.paquete({mano: punto}, (), [self.evento("stroke_end", mano, **campos)])
                break
            else:
                self.paquete({mano: punto}, {mano})
        self.reposo[mano] = puntos[-1]


def grabar():
    g = Grabadora()
    actual = None
    for variante, (sesion, mano, dibujo, teclas) in enumerate(GUION, 1):
        if sesion != actual:
            g.nueva_sesion(sesion)
            actual = sesion
            g.reposar(400)
        g.reposar(350 + 40 * (variante % 4))
        if dibujo == "PERDIDO":
            g.trazo(mano, GLIFOS["4"][0], variante, perdido=True)
            g.reposar(200)
            continue
        for vertices in GLIFOS[dibujo]:
            g.trazo(mano, vertices, variante)
            g.reposar(120)
        if teclas == "BORRAR":
            g.t += 30
            g.paquete(eventos=[g.evento("clear", mano, reason="keypad")])
            continue
        for tecla in teclas:
            g.reposar(250)
            g.t += 10
            g.paquete(eventos=[g.evento("label", mano, label=tecla), g.evento("clear", mano, reason="label")])
    g.reposar(300)
    return g.filas


def main():
    filas = grabar()
    destino = AQUI / "muestra.csv"
    with destino.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.DictWriter(f, COLUMNAS, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(filas)
    texto = destino.read_text(encoding="utf-8")
    resultado = build_datasets(read_recordings([{"name": destino.name, "text": texto}]))
    etiquetas = [d["label"] for d in resultado["drawings"]]
    print(f"{len(filas)} filas, {len(etiquetas)} dibujos: {''.join(etiquetas)} · {resultado['stats']}")


if __name__ == "__main__":
    main()
