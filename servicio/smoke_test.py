"""Pruebas funcionales de humo del servicio (sección 8.1.4, Evidencia 4): 13 casos del contrato de la API.

Uso (dentro del contenedor, como en el informe):
    docker compose -f servicio/docker-compose.yml exec -T api python smoke_test.py \\
        --url http://127.0.0.1:8000 --csv /app/artefactos/validacion_consultas.csv --raiz /lfw

Los casos 12 y 13 inician sesión con ADMIN_USUARIO / ADMIN_PASSWORD del entorno (servicio/.env).
Termina con código 0 solo si los 13 casos pasan.
"""
import argparse
import csv
import os
import sys

import cv2
import numpy as np
import requests

CAMPOS = {"estado", "identidad", "similitud", "mejor_candidato", "n_caras", "t_deteccion_ms", "t_embedding_ms",
          "t_total_ms", "tau", "version_modelo", "caja"}
ESTADOS = ("identificado", "desconocido", "sin_rostro", "imagen_invalida")
PROHIBIDOS = {"captura", "ruta", "path", "imagen", "foto", "frame", "video", "archivo"}

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://127.0.0.1:8000")
ap.add_argument("--csv", default="/app/artefactos/validacion_consultas.csv")
ap.add_argument("--raiz", default="/lfw")
a = ap.parse_args()
U = a.url.rstrip("/")
resultados = []


def caso(nombre, ok, detalle):
    resultados.append(bool(ok))
    print(f"{nombre}: {'OK' if ok else 'FALLA'} ({detalle})", flush=True)


def leer_filas():
    with open(a.csv, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ruta(fila):
    return os.path.join(a.raiz, fila["identidad"], os.path.basename(fila["ruta"]))


def predict(datos, nombre="f.jpg", tipo="image/jpeg"):
    return requests.post(f"{U}/predict", files={"file": (nombre, datos, tipo)}, timeout=60)


def primera(filas, registrado, estado_buscado, intentos=15):
    """Primera consulta del CSV (registrada o no) que obtiene el estado esperado; si ninguna, la última."""
    ultima = None
    for fila in [f for f in filas if int(f["registrado"]) == registrado][:intentos]:
        with open(ruta(fila), "rb") as fh:
            r = predict(fh.read())
        ultima = r
        if r.status_code == 200 and r.json().get("estado") == estado_buscado:
            return r
    return ultima


filas = leer_filas()

# 1
r = requests.get(f"{U}/health", timeout=10)
h = r.json() if r.ok else {}
caso("GET /health", r.status_code == 200 and {"version_modelo", "tau", "n_identidades"} <= set(h), f"http={r.status_code}")

# 2-3
for registrado, nombre, esperado in ((1, "POST /predict registrada", "identificado"),
                                     (0, "POST /predict desconocida", "desconocido")):
    r = primera(filas, registrado, esperado)
    d = r.json() if r is not None and r.ok else {}
    caso(nombre, r is not None and r.status_code == 200 and CAMPOS <= set(d) and d.get("estado") == esperado,
         f"http={getattr(r, 'status_code', None)} estado={d.get('estado')}")

# 4
_, png = cv2.imencode(".png", np.full((240, 240, 3), 128, np.uint8))
r = predict(png.tobytes(), "gris.png", "image/png")
caso("gris sin rostro", r.status_code == 200 and r.json().get("estado") == "sin_rostro",
     f"http={r.status_code} estado={r.json().get('estado') if r.ok else None}")

# 5
r = predict(b"esto no es una imagen JPEG " * 40)
caso("bytes inválidos", r.status_code == 200 and r.json().get("estado") == "imagen_invalida",
     f"http={r.status_code} estado={r.json().get('estado') if r.ok else None}")

# 6-9
r = predict(b"hola", "nota.txt", "text/plain")
caso("content-type inválido", r.status_code == 415, f"http={r.status_code}")
r = predict(b"")
caso("archivo vacío", r.status_code == 400, f"http={r.status_code}")
r = predict(b"\xff" * (10 * 1024 * 1024 + 1))
caso("archivo grande", r.status_code == 413, f"http={r.status_code}")
r = requests.post(f"{U}/predict", files={"otro": ("f.jpg", b"123", "image/jpeg")}, timeout=30)
caso("sin campo file", r.status_code == 422, f"http={r.status_code}")

# 10-11
r = requests.get(f"{U}/ui", timeout=10)
caso("GET /ui", r.status_code == 200 and "<html" in r.text.lower(), f"http={r.status_code}")
r = requests.get(f"{U}/admin/accesos", timeout=10)
caso("accesos sin sesión", r.status_code == 401, f"http={r.status_code}")

# 12
s = requests.Session()
rl = s.post(f"{U}/admin/login", json={"usuario": os.environ.get("ADMIN_USUARIO", "admin"),
                                     "contrasena": os.environ.get("ADMIN_PASSWORD", "")}, timeout=10)
r = s.get(f"{U}/admin/accesos", params={"por_pagina": 100}, timeout=10)
items = r.json().get("items", []) if r.ok else []
presentes = {e for e in ESTADOS if s.get(f"{U}/admin/accesos", params={"estado": e, "por_pagina": 1},
                                         timeout=10).json().get("total", 0) > 0} if r.ok else set()
claves = set().union(*(set(i) for i in items)) if items else set()
ok12 = (rl.status_code == 200 and r.status_code == 200 and presentes == set(ESTADOS)
        and "mejor_candidato" in claves and "tiene_captura" in claves and not (claves & PROHIBIDOS))
caso("GET /admin/accesos", ok12, f"login={rl.status_code} http={r.status_code} filas={len(items)}")

# 13
con = [i for i in items if i.get("tiene_captura")]
solo_desc = all(i["estado"] == "desconocido" for i in con)
http13, n_bytes, jpeg_ok = None, 0, False
if con:
    rc = s.get(f"{U}/admin/capturas/{con[0]['id']}", timeout=10)
    http13, n_bytes = rc.status_code, len(rc.content)
    jpeg_ok = (rc.ok and rc.content[:3] == b"\xff\xd8\xff"
               and cv2.imdecode(np.frombuffer(rc.content, np.uint8), cv2.IMREAD_COLOR) is not None)
caso("captura de desconocido", bool(con) and solo_desc and jpeg_ok,
     f"con_captura={len(con)} solo_desconocidos={solo_desc} http={http13} bytes={n_bytes}")

print(f"\n{sum(resultados)}/{len(resultados)} casos correctos")
sys.exit(0 if all(resultados) else 1)
