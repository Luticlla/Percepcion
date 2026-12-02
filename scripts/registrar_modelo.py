"""Registra la corrida desplegada en el Model Registry con alias `staging` (sección 8.3, Demostración 1).

Antes de registrar verifica el contrato (tracking/registry_contrato.json): DIR de validación, FAR del punto de
operación (límite superior del IC95 y p97.5 fuera de muestra), versión de config.json y MD5 de los artefactos.
Uso:  python scripts/registrar_modelo.py [--tracking-uri ...] [--contrato tracking/registry_contrato.json]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from tracking.config import configurar  # noqa: E402

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--tracking-uri")
ap.add_argument("--contrato")
a = ap.parse_args()
configurar(a.tracking_uri)

from mlflow.tracking import MlflowClient  # noqa: E402

from tracking.registry import (CriterioNoCumplido, cargar_contrato, corrida_desplegada,  # noqa: E402
                               registrar_version, verificar_corrida)

contrato = cargar_contrato(a.contrato)
cliente = MlflowClient()
try:
    run = corrida_desplegada(cliente)
    v = verificar_corrida(cliente, run, contrato)
except CriterioNoCumplido as e:
    print(f"ERROR: {e}")
    sys.exit(1)
crit = contrato["criterios"]
print(f"Corrida verificada exitosamente: {v['run_name']} (id={v['run_id']})")
print(f"  DIR validacion: {v['dir_validacion']:.4f} | Version: {v['version_modelo']}")
print(f"  Punto de operacion: FAR IC95 sup = {v['far_ic95_sup']:.4f} | FAR p97.5 fuera de muestra = "
      f"{v['far_p975']:.4f} (maximo {crit['far_pipeline_p975_max']})")
version = registrar_version(cliente, run, contrato)
print(f"Modelo: {contrato['modelo']}")
print(f"Version: {version}")
print(f"Alias: {contrato['alias_inicial']}")
