"""Verificación de reproducibilidad (sección 8.4.5): integridad de artefactos, versiones y servicio.

Comprueba:
  1. artefactos: el MD5 de facenet_ft_final.pt y galeria_final.npz coincide con artefactos/config.json;
  2. (sin --solo-artefactos) versiones: los paquetes instalados coinciden con el entorno elegido de
     reproducibilidad/entorno.json (--entorno servicio | tracking | entrenamiento);
  3. (con --url) servicio: /health responde con la misma versión de modelo y τ que config.json.

Uso (dentro del contenedor del servicio):
    docker compose -f servicio/docker-compose.yml run --rm --no-deps \\
      -v "$PWD/scripts:/app/scripts:ro" -v "$PWD/reproducibilidad:/app/reproducibilidad:ro" \\
      -v "$PWD/servicio/resultados:/salida" api \\
      python scripts/verificar_reproducibilidad.py --solo-artefactos --out /salida/verificacion_reproducibilidad.json
Termina con código 0 si "ok" es true.
"""
import argparse
import hashlib
import json
import os
import platform
import sys
import urllib.request
from importlib import metadata

RAIZ = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--manifiesto", default="reproducibilidad/entorno.json")
ap.add_argument("--entorno", default="servicio", choices=["entrenamiento", "servicio", "tracking"])
ap.add_argument("--artefactos", default="artefactos")
ap.add_argument("--solo-artefactos", action="store_true")
ap.add_argument("--url", help="URL del servicio para comparar /health (p. ej. http://127.0.0.1:8000)")
ap.add_argument("--out", help="ruta del JSON de salida")
a = ap.parse_args()
os.chdir(RAIZ)

errores, detalles = [], {"sistema": {"python": platform.python_version(), "plataforma": platform.platform(),
                                     "arquitectura": platform.machine()}}


def md5(ruta):
    h = hashlib.md5()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# 1. artefactos
ruta_cfg = os.path.join(a.artefactos, "config.json")
try:
    with open(ruta_cfg, encoding="utf-8") as f:
        cfg = json.load(f)
except OSError as e:
    cfg = {}
    errores.append(f"no se pudo leer {ruta_cfg}: {e}")
arts = {}
for nombre, esperado in cfg.get("md5", {}).items():
    ruta = os.path.join(a.artefactos, nombre)
    calculado = md5(ruta) if os.path.isfile(ruta) else None
    arts[nombre] = {"ruta": ruta, "md5_calculado": calculado, "md5_esperado": esperado, "integro": calculado == esperado}
    if calculado is None:
        errores.append(f"falta {ruta}")
    elif calculado != esperado:
        errores.append(f"MD5 de {nombre} no coincide con config.json")
detalles["artefactos"] = {"config_version": cfg.get("version"), "tau_pipeline": cfg.get("tau_pipeline"),
                          "artefactos": arts}

# 2. versiones
if not a.solo_artefactos:
    with open(a.manifiesto, encoding="utf-8") as f:
        ent = json.load(f)["entornos"][a.entorno]
    paquetes = {}
    for p, esperada in ent["paquetes"].items():
        try:
            instalada = metadata.version(p)
        except metadata.PackageNotFoundError:
            instalada = None
        coincide = instalada is not None and instalada.split("+")[0] == esperada.split("+")[0]
        paquetes[p] = {"esperada": esperada, "instalada": instalada, "coincide": coincide}
        if not coincide:
            errores.append(f"{p}: instalada {instalada}, esperada {esperada}")
    py_ok = platform.python_version().startswith(ent["python"])
    if not py_ok:
        errores.append(f"Python {platform.python_version()}, esperado {ent['python']}")
    detalles["entorno"] = {"nombre": a.entorno, "python_esperado": ent["python"], "python_coincide": py_ok,
                           "paquetes": paquetes}

# 3. servicio
if a.url:
    try:
        with urllib.request.urlopen(a.url.rstrip("/") + "/health", timeout=10) as r:
            h = json.load(r)
        detalles["servicio"] = {k: h.get(k) for k in ("version_modelo", "tau", "n_identidades", "origen_modelo")}
        if h.get("version_modelo") != cfg.get("version"):
            errores.append(f"el servicio sirve {h.get('version_modelo')} y config.json dice {cfg.get('version')}")
        if h.get("tau") != cfg.get("tau_pipeline"):
            errores.append(f"τ del servicio {h.get('tau')} distinto de config.json {cfg.get('tau_pipeline')}")
    except Exception as e:
        errores.append(f"no se pudo consultar {a.url}/health: {e}")

salida = {"ok": not errores, "errores": errores, "detalles": detalles}
texto = json.dumps(salida, ensure_ascii=False, indent=2)
print(texto)
if a.out:
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(texto + "\n")
sys.exit(0 if salida["ok"] else 1)
