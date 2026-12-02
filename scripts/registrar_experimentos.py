"""Registra en MLflow Tracking las 8 corridas de tracking/experimentos.json (sección 8.2).

Uso:  python scripts/registrar_experimentos.py [--tracking-uri sqlite:////app/tracking/mlflow.db]
Valida el manifiesto antes de escribir nada; si es inválido termina con código 1 sin registrar.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from tracking.config import MANIFIESTO, configurar  # noqa: E402
from tracking.manifiesto import ManifiestoInvalido, cargar, validar  # noqa: E402

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--tracking-uri")
ap.add_argument("--manifiesto", default=str(MANIFIESTO))
a = ap.parse_args()

man = cargar(a.manifiesto)
try:
    for aviso in validar(man):
        print(f"AVISO: {aviso}")
except ManifiestoInvalido as e:
    print(f"ERROR: {e}")
    sys.exit(1)

uri = configurar(a.tracking_uri)
from tracking.registrar import registrar_todo  # noqa: E402

print(f"Registrando {len(man['corridas'])} corridas en {uri} (experimento {man['experimento']})")
ids = registrar_todo(man)
print(f"Listo: {len(ids)} corridas en el experimento {man['experimento']}")
