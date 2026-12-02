#!/usr/bin/env bash
# Empaqueta los datos que NO van en Git para publicarlos en el Release `datos-v1` (secciones 8.4.2 y 11.1):
#   descargas/artefactos_v1.zip       pesos y galería del modelo desplegado (facenet_ft_final.pt, galeria_final.npz)
#   descargas/lfw_validacion_v1.zip   las 1,976 imágenes de validación de LFW que usan el smoke test, el benchmark,
#                                     la evaluación reproducible y el pipeline de streaming
# Los zip son deterministas (orden fijo y fecha fija): el mismo contenido da el mismo SHA-256 en cualquier equipo.
# Al terminar actualiza data/fuentes.json con el tamaño y el SHA-256 de cada paquete.
#
# Publicación (una vez, con la CLI de GitHub):
#   gh release create datos-v1 descargas/artefactos_v1.zip descargas/lfw_validacion_v1.zip --title "Datos v1"
set -euo pipefail
cd "$(dirname "$0")/.."
command -v python3 >/dev/null || { echo "Se necesita python3 para empaquetar (solo el mantenedor)"; exit 1; }
mkdir -p descargas
python3 - <<'PY'
import csv, hashlib, json, os, zipfile
from pathlib import Path

FECHA = (2026, 11, 26, 0, 0, 0)
LFW = Path("lfw/lfw-deepfunneled/lfw-deepfunneled")

def empaquetar(destino, archivos):
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for ruta in sorted(set(archivos)):
            info = zipfile.ZipInfo(ruta.as_posix(), FECHA)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, ruta.read_bytes())

def sha256(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

cfg = json.loads(Path("artefactos/config.json").read_text(encoding="utf-8"))
for nombre, esperado in cfg["md5"].items():
    real = hashlib.md5(Path("artefactos", nombre).read_bytes()).hexdigest()
    if real != esperado:
        raise SystemExit(f"MD5 de artefactos/{nombre} no coincide con config.json: no se empaqueta")
empaquetar("descargas/artefactos_v1.zip", [Path("artefactos", n) for n in cfg["md5"]])

with open("artefactos/validacion_consultas.csv", newline="", encoding="utf-8") as f:
    imgs = [LFW / r["identidad"] / os.path.basename(r["ruta"]) for r in csv.DictReader(f)]
faltan = [p for p in imgs if not p.is_file()]
if faltan:
    raise SystemExit(f"faltan {len(faltan)} imágenes de validación, por ejemplo {faltan[0]}")
empaquetar("descargas/lfw_validacion_v1.zip", imgs)

fuentes_p = Path("data/fuentes.json")
fuentes = json.loads(fuentes_p.read_text(encoding="utf-8"))
for paquete in fuentes["paquetes"]:
    ruta = Path("descargas", paquete["archivo"])
    paquete["bytes"] = ruta.stat().st_size
    paquete["sha256"] = sha256(ruta)
    print(f"{paquete['archivo']}: {paquete['bytes'] / 1e6:.1f} MB  sha256 {paquete['sha256']}")
fuentes_p.write_text(json.dumps(fuentes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("data/fuentes.json actualizado")
PY
