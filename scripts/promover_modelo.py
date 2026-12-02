"""Promueve una versión del Model Registry al alias `production` si cumple el contrato (sección 8.3).

La compuerta exige la latencia O4 medida dentro del contenedor (8.1.5): mediana <= 500 ms y p95 <= 1000 ms.
Si no se cumple termina con código 1 y no toca los alias. Sin --confirmar solo evalúa.

Uso:  python scripts/promover_modelo.py --version 1 --latencia-mediana-ms 52.72 --latencia-p95-ms 63.70 --confirmar
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from tracking.config import configurar  # noqa: E402

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--version", required=True)
ap.add_argument("--latencia-mediana-ms", type=float)
ap.add_argument("--latencia-p95-ms", type=float, required=True)
ap.add_argument("--alias", default=None, help="por defecto, alias_produccion del contrato (production)")
ap.add_argument("--contrato")
ap.add_argument("--tracking-uri")
ap.add_argument("--confirmar", action="store_true", help="asignar el alias (sin esto solo se evalúa)")
a = ap.parse_args()
configurar(a.tracking_uri)

from mlflow.exceptions import MlflowException  # noqa: E402
from mlflow.tracking import MlflowClient  # noqa: E402

from tracking.registry import asignar_alias, cargar_contrato, evaluar_promocion  # noqa: E402

contrato = cargar_contrato(a.contrato)
alias = a.alias or contrato["alias_produccion"]
crit = contrato["criterios"]
errores = evaluar_promocion(contrato, a.latencia_mediana_ms, a.latencia_p95_ms)
if errores:                      # la compuerta se detiene en el primer criterio que no se cumple
    print(f"ERROR: {errores[0]}")
    sys.exit(1)

cliente = MlflowClient()
try:
    mv = cliente.get_model_version(contrato["modelo"], str(a.version))
except MlflowException as e:
    print(f"ERROR: la versión {a.version} de {contrato['modelo']} no existe ({e.message})")
    sys.exit(1)

print("=== EVALUACIÓN DE PROMOCIÓN ===")
print(f"{'Modelo:':<21}{contrato['modelo']}")
print(f"{'Versión:':<21}{mv.version}")
print(f"{'Alias objetivo:':<21}{alias}")
print(f"{'Latencia mediana:':<21}{a.latencia_mediana_ms} ms (umbral <= {crit['latencia_mediana_max_ms']} ms)")
print(f"{'Latencia p95:':<21}{a.latencia_p95_ms} ms (umbral <= {crit['latencia_p95_max_ms']} ms)")
if not a.confirmar:
    print("Estado de operación: aprobado (sin --confirmar no se asigna el alias)")
    sys.exit(0)
asignar_alias(cliente, contrato["modelo"], alias, mv.version)
print("Estado de operación: promovido")
print(f"[ÉXITO]: El alias '{alias}' ha sido asignado a la versión {mv.version}.")
