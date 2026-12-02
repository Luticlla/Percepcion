"""Importa el historial por época de la celda 5.4 del notebook a tracking/experimentos.json (sección 8.2.2).

Las métricas por época (train_loss, val_loss, dir_val, eer_val, segundos) deben salir TAL CUAL de la salida impresa
por la celda 5.4; no se reconstruyen a partir de la figura B16. Este script:
  1. extrae la salida de texto de la celda 5.4 de notebooks/proyecto_percepcion.ipynb y la guarda en
     tracking/figuras/historial_entrenamiento_5_4.txt (se adjunta como artefacto de las corridas de ajuste fino);
  2. reconoce las líneas de época de cada semilla y muestra la tabla para revisarla;
  3. con --escribir, copia las filas a `metricas_epoca` de las corridas facenet-ft-seed42/43/44.

Después hay que volver a registrar desde cero (8.2.7): el validador comprueba que la mejor época del historial
coincida con `mejor_epoca` (8, 7 y 6) antes de registrar.

Uso:  python -m tracking.importar_historial --notebook notebooks/proyecto_percepcion.ipynb [--escribir]
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from .config import MANIFIESTO, RAIZ

NUM = r"([-+]?\d+(?:\.\d+)?)"
PATRONES = {
    "train_loss": re.compile(r"train(?:[ _]?loss)?\s*[=:]?\s*" + NUM, re.I),
    "val_loss": re.compile(r"val(?:[ _]?loss)\s*[=:]?\s*" + NUM, re.I),
    "dir_val": re.compile(r"DIR[^0-9\n]{0,25}?" + NUM, re.I),
    "eer_val": re.compile(r"EER[^0-9\n]{0,12}?" + NUM, re.I),
    "segundos": re.compile(NUM + r"\s*s\b"),
}
EPOCA = re.compile(r"\b(?:época|epoca|epoch|ep)\s*[:#]?\s*(\d{1,2})\b", re.I)
SEMILLA = re.compile(r"\b(?:semilla|seed)\s*[=:]?\s*(4[234])\b", re.I)


def salida_celda(notebook: Path, marca: str = "5.4") -> str:
    nb = json.loads(notebook.read_text(encoding="utf-8"))
    for celda in nb["cells"]:
        fuente = "".join(celda.get("source", []))
        if celda.get("cell_type") == "code" and re.search(rf"\b{re.escape(marca)}\b", fuente[:400]):
            textos = []
            for o in celda.get("outputs", []):
                if o.get("output_type") == "stream":
                    textos.append("".join(o.get("text", [])))
                elif "text/plain" in o.get("data", {}):
                    textos.append("".join(o["data"]["text/plain"]))
            if any("poca" in t or "epoch" in t.lower() for t in textos):
                return "".join(textos)
    raise SystemExit(f"no se encontró una celda de código {marca} con salida de épocas en {notebook}")


def parsear(texto: str) -> dict:
    historial, semilla = {}, None
    for linea in texto.splitlines():
        s = SEMILLA.search(linea)
        if s:
            semilla = int(s.group(1))
        e = EPOCA.search(linea)
        if not e or semilla is None:
            continue
        fila = {"epoca": int(e.group(1))}
        for clave, patron in PATRONES.items():
            m = patron.search(linea)
            if m:
                fila[clave] = float(m.group(1))
        if len(fila) > 2:
            historial.setdefault(semilla, {})[fila["epoca"]] = fila
    return {s: [f[k] for k in sorted(f)] for s, f in historial.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--notebook", default=str(RAIZ / "notebooks" / "proyecto_percepcion.ipynb"))
    ap.add_argument("--escribir", action="store_true")
    a = ap.parse_args()
    texto = salida_celda(Path(a.notebook))
    destino = RAIZ / "tracking" / "figuras" / "historial_entrenamiento_5_4.txt"
    destino.write_text(texto, encoding="utf-8")
    print(f"salida de la celda 5.4 guardada en {destino.relative_to(RAIZ)} ({len(texto.splitlines())} líneas)")
    hist = parsear(texto)
    for semilla in sorted(hist):
        print(f"\nsemilla {semilla}")
        print("epoca  train_loss  val_loss  dir_val  eer_val  segundos")
        for f in hist[semilla]:
            print(f"{f['epoca']:>5}  " + "  ".join(f"{f.get(k, float('nan')):>8.4f}" for k in
                                                     ("train_loss", "val_loss", "dir_val", "eer_val", "segundos")))
    if not a.escribir:
        print("\nRevisa la tabla contra la salida guardada; con --escribir se copia al manifiesto.")
        return
    man = json.loads(MANIFIESTO.read_text(encoding="utf-8"))
    for run in man["corridas"]:
        semilla = run["parametros"].get("semilla")
        if semilla in hist:
            run["metricas_epoca"] = hist[semilla]
            print(f"{run['run_name']}: {len(hist[semilla])} filas")
    MANIFIESTO.write_text(json.dumps(man, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
