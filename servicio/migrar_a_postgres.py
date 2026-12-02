"""Migra los datos de la garita de SQLite (volumen pc-datos) a Postgres (DATABASE_URL). Idempotente.

Copia `identidades`, `accesos` (conservando los id) y las fotos de no reconocidos a la tabla `capturas`.
No borra nada del SQLite de origen. Uso (dentro del contenedor, con la URL de Neon o de un Postgres local):

    docker compose -f servicio/docker-compose.yml exec -T -e DATABASE_URL='postgresql://...' api \
        python migrar_a_postgres.py
"""
import os
import sqlite3
import sys

if not os.environ.get("DATABASE_URL", "").strip():
    sys.exit("Define DATABASE_URL (destino Postgres).")

from app import accesos  # noqa: E402  (con DATABASE_URL, accesos trabaja sobre Postgres)

origen = os.environ.get("DB_ACCESOS", "/app/datos/accesos.db")
if not os.path.isfile(origen):
    sys.exit(f"No existe la base SQLite de origen: {origen}")
src = sqlite3.connect(origen)
src.row_factory = sqlite3.Row
columnas = {r["name"] for r in src.execute("PRAGMA table_info(accesos)")}

accesos.iniciar_db()
n_ident = n_acc = n_fotos = 0
with accesos._conectar() as con:
    for f in src.execute("SELECT * FROM identidades"):
        n_ident += accesos._ex(
            con, "INSERT INTO identidades (nombre, centroide, dimension, n_fotos, similitud_media, origen, admin, "
                 "fecha_alta) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (nombre) DO NOTHING",
            (f["nombre"], bytes(f["centroide"]), f["dimension"], f["n_fotos"], f["similitud_media"], f["origen"],
             f["admin"], f["fecha_alta"])).rowcount
    for f in src.execute("SELECT * FROM accesos ORDER BY id"):
        rel = f["captura"] if "captura" in columnas else None
        ruta = accesos._ruta_segura(rel) if rel else None
        jpeg = ruta.read_bytes() if ruta else None
        nuevo = accesos._ex(
            con, "INSERT INTO accesos (id, fecha_utc, estado, identidad, similitud, mejor_candidato, n_caras, "
                 "version_modelo, captura) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING RETURNING id",
            (f["id"], f["fecha_utc"], f["estado"], f["identidad"], f["similitud"], f["mejor_candidato"], f["n_caras"],
             f["version_modelo"], accesos.EN_BD if jpeg else None)).fetchone()
        if nuevo:
            n_acc += 1
            if jpeg:
                accesos._ex(con, "INSERT INTO capturas (acceso_id, jpeg) VALUES (?, ?)", (f["id"], jpeg))
                n_fotos += 1
    # los id se copiaron a mano: la secuencia sigue desde el mayor
    con.execute("SELECT setval(pg_get_serial_sequence('accesos', 'id'), GREATEST((SELECT MAX(id) FROM accesos), 1))")
    totales = {t: accesos._ex(con, f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"]
               for t in ("identidades", "accesos", "capturas")}

print(f"Migrados: {n_ident} identidades, {n_acc} accesos, {n_fotos} fotos (ya existentes se omiten).")
print(f"Totales en Postgres: {totales}")
