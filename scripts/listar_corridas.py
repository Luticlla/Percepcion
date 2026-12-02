"""Comparación de las corridas de MLflow en consola (sección 8.2.5).

Uso:  python scripts/listar_corridas.py [--tracking-uri ...] [--ordenar-por dir_validacion] [--run-name NOMBRE]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from tracking.config import EXPERIMENTO, configurar  # noqa: E402

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--tracking-uri")
ap.add_argument("--experimento", default=EXPERIMENTO)
ap.add_argument("--ordenar-por", default="dir_validacion", help="métrica para ordenar (descendente)")
ap.add_argument("--run-name", help="mostrar el detalle de una corrida")
a = ap.parse_args()
configurar(a.tracking_uri)

from mlflow.tracking import MlflowClient  # noqa: E402

cliente = MlflowClient()
exp = cliente.get_experiment_by_name(a.experimento)
if exp is None:
    print(f"ERROR: no existe el experimento «{a.experimento}»")
    sys.exit(1)
runs = cliente.search_runs([exp.experiment_id], order_by=[f"metrics.{a.ordenar_por} DESC",
                                                          "attributes.start_time DESC"], max_results=1000)
if a.run_name:
    runs = [r for r in runs if r.data.tags.get("mlflow.runName") == a.run_name]
    for r in runs:
        print(f"run_name: {a.run_name}\nrun_id: {r.info.run_id}\nartifact_uri: {r.info.artifact_uri}")
        for titulo, d in (("parametros", r.data.params), ("metricas", r.data.metrics),
                          ("etiquetas", {k: v for k, v in r.data.tags.items() if not k.startswith("mlflow.")})):
            print(f"{titulo}:")
            for k in sorted(d):
                print(f"  {k}: {d[k]}")
    sys.exit(0 if runs else 1)

COLS = [("run_name", 45), ("etapa", 16), ("semilla", 9), ("dir_validacion", 15), ("eer_validacion", 15),
        ("tau_far1", 10), ("elegida_regla", 14), ("desplegada", 10)]


def valor(r, col):
    m, p, t = r.data.metrics, r.data.params, r.data.tags
    if col == "run_name":
        return t.get("mlflow.runName", r.info.run_id)
    if col in ("etapa", "semilla"):
        return p.get(col, "-")
    if col in ("dir_validacion", "eer_validacion", "tau_far1"):
        return f"{m[col]:.4f}" if col in m else "-"
    if col == "elegida_regla":
        return t.get("elegida_por_regla", "-")
    return t.get(col, "-")


print("".join(n.ljust(w) for n, w in COLS))
print("-" * sum(w for _, w in COLS))
for r in runs:
    print("".join(str(valor(r, n)).ljust(w) for n, w in COLS))
