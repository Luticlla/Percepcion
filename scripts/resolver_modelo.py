"""Resuelve qué versión del Model Registry carga el servicio (sección 8.3.4 y Demostración 5).

Uso:  python scripts/resolver_modelo.py --solo-verificar [--tracking-uri ...]
      python scripts/resolver_modelo.py --destino modelos        # descarga y verifica MD5, como el servicio
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from tracking.config import configurar  # noqa: E402

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--uri", default=os.environ.get("MODELO_URI", "models:/percepcion-facenet-ft@production"))
ap.add_argument("--destino", default="modelos")
ap.add_argument("--tracking-uri")
ap.add_argument("--solo-verificar", action="store_true", help="solo consultar el alias, sin descargar")
a = ap.parse_args()
configurar(a.tracking_uri)

from mlflow.exceptions import MlflowException  # noqa: E402

from tracking.registry import CriterioNoCumplido, resolver, version_por_alias  # noqa: E402

try:
    if a.solo_verificar:
        mv = version_por_alias(a.uri)
        salida = {"uri": a.uri, "version": str(mv.version), "run_id": mv.run_id, "source": mv.source,
                  "directorio": a.destino}
    else:
        directorio, info = resolver(a.uri, a.destino)
        salida = {"uri": a.uri, "version": info["version"], "run_id": info["run_id"], "source": info["source"],
                  "directorio": directorio, "md5_verificado": True}
except (MlflowException, CriterioNoCumplido, ValueError) as e:
    print(f"ERROR: {getattr(e, 'message', e)}")
    sys.exit(1)
print(json.dumps(salida, ensure_ascii=False, indent=2))
