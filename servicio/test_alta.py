"""Self-check del conteo de rostros del alta (inferencia.rostros_relevantes). Necesita torch (corre en el contenedor):

    docker compose -f servicio/docker-compose.yml exec -T api python test_alta.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from src.inferencia import rostros_relevantes  # noqa: E402

cara = [100, 100, 300, 340]                                     # rostro principal (200x240)
assert rostros_relevantes(None, None) == 0
assert rostros_relevantes([cara], [0.999]) == 1
assert rostros_relevantes([cara, [10, 10, 40, 45]], [0.999, 0.99]) == 1     # cara diminuta al fondo
assert rostros_relevantes([cara, [400, 100, 590, 330]], [0.999, 0.80]) == 1  # objeto con baja confianza
assert rostros_relevantes([cara, [400, 100, 590, 330]], [0.999, 0.99]) == 2  # dos personas: sigue rechazándose
assert rostros_relevantes([cara], [0.90]) == 1                               # el rostro principal siempre cuenta
print("OK: rostros relevantes del alta")
