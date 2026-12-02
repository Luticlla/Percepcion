"""Self-check del anti-duplicados y de la retención (cambios 2 y 4). Sin modelo ni red.

    docker compose -f servicio/docker-compose.yml exec -T api python test_ingresos.py
"""
import os
import tempfile
from datetime import datetime, timedelta, timezone

import numpy as np

# Con DATABASE_URL prueba Postgres (usa una base vacía de pruebas); sin ella, un SQLite temporal.
os.environ["DB_ACCESOS"] = os.path.join(tempfile.mkdtemp(), "accesos.db")
from app import accesos  # noqa: E402
from app.ingresos import FiltroIngresos  # noqa: E402

rng = np.random.default_rng(0)


def vec():
    v = rng.normal(size=512).astype(np.float32)
    return v / np.linalg.norm(v)


ID_A = {"estado": "identificado", "identidad": "Ana"}
ID_B = {"estado": "identificado", "identidad": "Beto"}
DESC = {"estado": "desconocido", "identidad": None}

# --- sin flujo (API de una imagen): registra al instante, cooldown por persona
f = FiltroIngresos(cooldown_s=30, umbral_mismo=0.761)
assert f.registrar(ID_A, ahora=0)
assert not f.registrar(ID_A, ahora=10)               # misma persona: no se duplica
assert f.registrar(ID_B, ahora=11)                   # otra persona detrás: entra de inmediato
assert not f.registrar(ID_A, ahora=35)               # Ana sigue frente a la cámara (renovado en t=10)
assert f.registrar(ID_A, ahora=70)                   # Ana vuelve tras 35 s sin verla

# --- desconocidos: por embedding
p, q = vec(), vec()
casi_p = p + 0.05 * vec(); casi_p /= np.linalg.norm(casi_p)
f = FiltroIngresos(cooldown_s=30, umbral_mismo=0.761)
assert f.registrar(DESC, p, ahora=0)
assert not f.registrar(DESC, casi_p, ahora=5)        # mismo desconocido (coseno alto)
assert f.registrar(DESC, q, ahora=6)                 # otro desconocido: su propia entrada

# --- con flujo (cámara): 2 de 3
f = FiltroIngresos(cooldown_s=30, umbral_mismo=0.761)
assert not f.registrar(ID_A, flujo="g", ahora=0.0)   # 1 de 3
assert f.registrar(ID_A, flujo="g", ahora=0.8)       # 2 de 3 → se registra
assert not f.registrar(ID_A, flujo="g", ahora=1.6)   # ya registrada
assert not f.registrar(ID_B, flujo="g", ahora=2.4)   # Beto 1 de 3 (lectura aislada no basta)
assert f.registrar(ID_B, flujo="g", ahora=3.2)       # Beto confirmado
assert not f.registrar(DESC, p, flujo="g", ahora=4.0)
assert f.registrar(DESC, casi_p, flujo="g", ahora=4.8)
sin = {"estado": "sin_rostro", "identidad": None}
assert f.registrar(sin, flujo="g", ahora=5) and not f.registrar(sin, flujo="g", ahora=6)

# --- tope de fotos por minuto
f = FiltroIngresos(cooldown_s=30, umbral_mismo=0.761, capturas_por_minuto=2)
assert f.permitir_captura(0) and f.permitir_captura(1) and not f.permitir_captura(2)
assert f.permitir_captura(61)                        # la primera ya salió de la ventana

# --- retención: fotos 30 días, registro textual 90
accesos.iniciar_db()
ahora = datetime.now(timezone.utc)
for dias in (10, 40, 100):
    accesos.registrar_acceso({"estado": "desconocido", "mejor_candidato": f"c{dias}", "version_modelo": "t"},
                             captura=b"\xff\xd8\xff\xe0jpeg")
    with accesos._conectar() as con:
        accesos._ex(con, "UPDATE accesos SET fecha_utc = ? WHERE mejor_candidato = ?",
                    ((ahora - timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M:%SZ"), f"c{dias}"))
accesos.purgar_capturas(30, 1024)
assert accesos.purgar_registros(90) == 1
filas = {i["mejor_candidato"]: i["tiene_captura"] for i in accesos.listar_accesos()["items"]}
assert filas == {"c10": True, "c40": False}, filas
c10 = [i["id"] for i in accesos.listar_accesos()["items"] if i["mejor_candidato"] == "c10"][0]
assert accesos.leer_captura(c10) == b"\xff\xd8\xff\xe0jpeg"
assert accesos.borrar_captura(c10) and accesos.leer_captura(c10) is None
accesos.insertar_identidad("Ana", np.ones(512, np.float32), 5, 0.8, "camara", "admin")
assert [n for n, _ in accesos.cargar_identidades(512)] == ["Ana"] and accesos.eliminar_identidad("Ana")
print("OK: anti-duplicados y retención con", "Postgres" if accesos.PG else "SQLite")
