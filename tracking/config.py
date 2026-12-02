"""Configuración común de MLflow Tracking y Model Registry (secciones 8.2 y 8.3)."""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent          # raíz del repositorio (/app en los contenedores)
EXPERIMENTO = "percepcion-facenet-ft"
MODELO_REGISTRADO = "percepcion-facenet-ft"
MANIFIESTO = RAIZ / "tracking" / "experimentos.json"
CONTRATO = RAIZ / "tracking" / "registry_contrato.json"
DIR_MLRUNS = Path(os.environ.get("MLFLOW_ARTIFACTS_DIR", RAIZ / "mlruns")).resolve()
TRACKING_URI_DEFECTO = f"sqlite:///{(RAIZ / 'tracking' / 'mlflow.db').as_posix()}"


def tracking_uri(explicita: str = None) -> str:
    return explicita or os.environ.get("MLFLOW_TRACKING_URI") or TRACKING_URI_DEFECTO


def configurar(explicita: str = None) -> str:
    """Fija tracking y registry en el mismo almacén SQLite y devuelve la URI usada."""
    import mlflow
    uri = tracking_uri(explicita)
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(os.environ.get("MLFLOW_REGISTRY_URI") if not explicita and
                            os.environ.get("MLFLOW_REGISTRY_URI") else uri)
    return uri
