"""Evaluación reproducible del modelo desplegado en validación (sección 8.4.5 del informe).

Pasa las consultas de `artefactos/validacion_consultas.csv` por el MISMO pipeline del servicio
(src/inferencia.py: MTCNN + alineamiento + FaceNet + τ de config.json) contra la galería base de 158
identidades, sin personas registradas en la garita, y calcula:

    DIR = consultas registradas identificadas con su identidad correcta / consultas registradas
    FAR = consultas de desconocidos aceptadas como alguien / consultas de desconocidos

Solo usa la biblioteca estándar además del módulo de inferencia (no requiere pandas), para poder
ejecutarse dentro de la imagen del servicio.

Las rutas del CSV son de Colab (/content/lfw-deepfunneled/...): cada imagen se busca como
<raiz>/<identidad>/<archivo>.
"""
from __future__ import annotations

import csv
import os
import platform
import random
import time
from typing import Optional

# Cifras de referencia del informe para comparar (no intervienen en el cálculo).
REFERENCIA_INFORME = {
    "gpu_colab_tabla_C9": {"dir": 0.9461, "far": 0.0023},
    "cpu_seccion_7": {"dir": 0.9492, "far": 0.003},
}


def leer_consultas(ruta_csv: str, n: int = 0, semilla: int = 0) -> list:
    with open(ruta_csv, newline="", encoding="utf-8") as f:
        filas = [{"ruta": r["ruta"], "identidad": r["identidad"], "registrado": int(r["registrado"])}
                 for r in csv.DictReader(f)]
    if n and n < len(filas):
        filas = random.Random(semilla).sample(filas, n)
    return filas


def ruta_local(fila: dict, raiz: str) -> str:
    return os.path.join(raiz, fila["identidad"], os.path.basename(fila["ruta"]))


def evaluar(idf, filas: list, raiz: str, progreso: Optional[int] = 200) -> dict:
    """Recorre las consultas y devuelve el resumen (mismo formato que paridad_validacion.json)."""
    import torch

    t0 = time.perf_counter()
    reg = unk = ok_id = conf = fa = sin = 0
    estados: dict = {}
    for k, fila in enumerate(filas, 1):
        with open(ruta_local(fila, raiz), "rb") as f:
            res = idf.identificar(f.read())
        estados[res.estado] = estados.get(res.estado, 0) + 1
        if res.estado == "sin_rostro":
            sin += 1
        if fila["registrado"] == 1:
            reg += 1
            if res.estado == "identificado":
                if res.identidad == fila["identidad"]:
                    ok_id += 1
                else:
                    conf += 1
        else:
            unk += 1
            fa += res.estado == "identificado"
        if progreso and k % progreso == 0:
            print(f"  {k}/{len(filas)} consultas", flush=True)
    dur = time.perf_counter() - t0
    return {
        "version_modelo": idf.version,
        "tau": idf.tau,
        "n_identidades_galeria": len(idf.clases),
        "consultas": len(filas),
        "registradas": reg,
        "desconocidas": unk,
        "dir": round(ok_id / reg, 4) if reg else None,
        "identificadas_correctas": ok_id,
        "confundidas_con_otra": conf,
        "far": round(fa / unk, 4) if unk else None,
        "aceptaciones_falsas": fa,
        "sin_rostro": sin,
        "estados": dict(sorted(estados.items(), key=lambda kv: -kv[1])),
        "duracion_s": round(dur, 1),
        "dispositivo": str(idf.device),
        "torch": torch.__version__,
        "plataforma": platform.platform(),
        "referencia_informe": REFERENCIA_INFORME,
    }
