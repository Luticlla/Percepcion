"""Versiones exactas del entorno en ejecución (sección 8.4.4): Python, plataforma y paquetes principales.

Uso (dentro del contenedor del servicio):
    docker compose -f servicio/docker-compose.yml run --rm --no-deps -v "$PWD/scripts:/app/scripts:ro" api \\
        python scripts/exportar_versiones.py > servicio/resultados/versiones_servicio.json
"""
import json
import platform
from importlib import metadata

PAQUETES = ["torch", "torchvision", "facenet-pytorch", "numpy", "Pillow", "opencv-python-headless", "fastapi",
            "uvicorn", "mlflow", "pandas", "scipy", "scikit-learn", "requests", "pyspark", "confluent-kafka"]


def version(paquete):
    try:
        return metadata.version(paquete)
    except metadata.PackageNotFoundError:
        return None


def versiones() -> dict:
    return {"python": platform.python_version(), "plataforma": platform.platform(),
            "arquitectura": platform.machine(), "paquetes": {p: version(p) for p in PAQUETES}}


if __name__ == "__main__":
    print(json.dumps(versiones(), ensure_ascii=False, indent=2))
