"""Evaluación reproducible del modelo desplegado en validación (sección 8.4.5).

Reproduce DIR y FAR sobre las 1,976 consultas de validación con el mismo pipeline del servicio
(src/inferencia.py) y la galería base de 158 identidades.

Uso (dentro del contenedor del servicio, como en el informe):
    docker compose -f servicio/docker-compose.yml run --rm --no-deps \\
      -v "$PWD/scripts:/app/scripts:ro" -v "$PWD/servicio/resultados:/salida" api \\
      python scripts/verificar_paridad.py --artefactos /app/artefactos \\
        --csv /app/artefactos/validacion_consultas.csv --raiz /lfw --out /salida/paridad_validacion.json

Esperado en CPU: DIR 0.9492 (616/649) y FAR 0.30 % (4/1,327), iguales a la cifra de CPU del informe.
En GPU (Colab, celda 5.8-b) se obtuvo DIR 0.9461 y FAR 0.23 %: la diferencia es de 3 decisiones de 1,976.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from src.evaluar import evaluar, leer_consultas  # noqa: E402
from src.inferencia import Identificador  # noqa: E402

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--artefactos", default="./artefactos")
ap.add_argument("--csv", required=True)
ap.add_argument("--raiz", default=".", help="carpeta con una subcarpeta por persona")
ap.add_argument("--n", type=int, default=0, help="muestra aleatoria de n consultas (semilla 0); 0 = todas")
ap.add_argument("--out", help="ruta para guardar el resultado en JSON")
ap.add_argument("--device", default=os.environ.get("DEVICE", "cpu"))
a = ap.parse_args()

idf = Identificador(a.artefactos, device=a.device)
r = evaluar(idf, leer_consultas(a.csv, a.n, semilla=0), a.raiz)
print(f"consultas {r['consultas']} | sin rostro {r['sin_rostro']}")
print(f"DIR = {r['dir']:.4f} ({r['identificadas_correctas']}/{r['registradas']}) | "
      f"FAR = {r['far']:.3f} ({r['aceptaciones_falsas']}/{r['desconocidas']}) | {r['duracion_s']:.0f} s")
if a.out:
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    print(f"resultado guardado en {a.out}")
