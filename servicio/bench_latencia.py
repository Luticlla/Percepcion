"""Benchmark de latencia de POST /predict (sección 8.1.5, Objetivo O4).

Protocolo del informe: 220 solicitudes secuenciales con imágenes de validación (semilla 0), las 20 primeras de
calentamiento descartadas y 200 medidas. Se mide el tiempo de pared del cliente (incluye HTTP, inferencia y
escritura en SQLite / disco) y se resumen los tiempos internos que devuelve el servicio.

Uso (dentro del contenedor):
    python bench_latencia.py --url http://127.0.0.1:8000 --csv /app/artefactos/validacion_consultas.csv \\
        --raiz /lfw --n 220 --calentamiento 20 --semilla 0 --out-json /tmp/bench.json --out-csv /tmp/bench.csv

Criterio O4 (fijado antes de medir): mediana < 500 ms y p95 < 1000 ms.
"""
import argparse
import csv
import json
import os
import platform
import random
import statistics
import time
from datetime import datetime, timezone

import numpy as np
import requests

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://127.0.0.1:8000")
ap.add_argument("--csv", default="/app/artefactos/validacion_consultas.csv")
ap.add_argument("--raiz", default="/lfw")
ap.add_argument("--n", type=int, default=220, help="solicitudes totales, incluido el calentamiento")
ap.add_argument("--calentamiento", type=int, default=20)
ap.add_argument("--semilla", type=int, default=0)
ap.add_argument("--out-json")
ap.add_argument("--out-csv")
a = ap.parse_args()

with open(a.csv, newline="", encoding="utf-8") as f:
    filas = list(csv.DictReader(f))
rng = random.Random(a.semilla)
muestra = rng.sample(filas, a.n) if a.n <= len(filas) else [rng.choice(filas) for _ in range(a.n)]

sesion = requests.Session()
URL = a.url.rstrip("/") + "/predict"
mediciones = []
t_inicio_medido = None
for k, fila in enumerate(muestra):
    ruta = os.path.join(a.raiz, fila["identidad"], os.path.basename(fila["ruta"]))
    with open(ruta, "rb") as fh:
        datos = fh.read()
    if k == a.calentamiento:
        t_inicio_medido = time.perf_counter()
    t0 = time.perf_counter()
    r = sesion.post(URL, files={"file": (os.path.basename(ruta), datos, "image/jpeg")}, timeout=60)
    t_pared = 1000 * (time.perf_counter() - t0)
    if k < a.calentamiento:
        continue
    d = r.json() if r.ok else {}
    mediciones.append({"i": k - a.calentamiento, "archivo": f"{fila['identidad']}/{os.path.basename(ruta)}",
                       "registrado": int(fila["registrado"]), "http": r.status_code, "estado": d.get("estado"),
                       "t_pared_ms": t_pared, "t_total_ms": d.get("t_total_ms"),
                       "t_deteccion_ms": d.get("t_deteccion_ms"), "t_embedding_ms": d.get("t_embedding_ms")})
duracion = time.perf_counter() - t_inicio_medido if t_inicio_medido else float("nan")


def serie(clave):
    return [m[clave] for m in mediciones if m[clave] is not None]


def pct(v, q):
    return float(np.percentile(v, q)) if v else None


pared, total = serie("t_pared_ms"), serie("t_total_ms")
det, emb = serie("t_deteccion_ms"), serie("t_embedding_ms")
estados = {}
for m in mediciones:
    estados[m["estado"]] = estados.get(m["estado"], 0) + 1
resumen = {
    "n": len(mediciones),
    "http_correcto": sum(m["http"] == 200 for m in mediciones),
    "estados": dict(sorted(estados.items(), key=lambda kv: -kv[1])),
    "t_pared_ms": {"media": statistics.fmean(pared), "mediana": statistics.median(pared), "p95": pct(pared, 95),
                   "p99": pct(pared, 99), "min": min(pared), "max": max(pared)},
    "t_total_ms": {"media": statistics.fmean(total), "mediana": statistics.median(total), "p95": pct(total, 95)},
    "t_deteccion_ms": {"media": statistics.fmean(det), "mediana": statistics.median(det)},
    "t_embedding_ms": {"media": statistics.fmean(emb), "mediana": statistics.median(emb)},
    "throughput_rps": len(mediciones) / duracion,
}
print(json.dumps(resumen, ensure_ascii=False, indent=2))
o4 = resumen["t_pared_ms"]["mediana"] < 500 and resumen["t_pared_ms"]["p95"] < 1000
print(f"O4: mediana {resumen['t_pared_ms']['mediana']:.2f} ms (< 500) y p95 {resumen['t_pared_ms']['p95']:.2f} ms "
      f"(< 1000) -> {'cumple' if o4 else 'NO cumple'}")

if a.out_json:
    parametros = {"url": a.url, "n_total": a.n, "calentamiento": a.calentamiento, "semilla": a.semilla,
                  "cooldown_segundos": os.environ.get("COOLDOWN_SEGUNDOS"), "db_accesos": os.environ.get("DB_ACCESOS"),
                  "torch_threads": os.environ.get("TORCH_THREADS"), "plataforma": platform.platform(),
                  "fecha_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    with open(a.out_json, "w", encoding="utf-8") as f:
        json.dump({"resumen": resumen, "criterio_o4_cumple": o4, "parametros": parametros, "mediciones": mediciones},
                  f, ensure_ascii=False, indent=2)
if a.out_csv:
    with open(a.out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(mediciones[0].keys()))
        w.writeheader()
        w.writerows(mediciones)
