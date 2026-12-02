"""Persistencia de la garita (sección 8.1.8): historial de accesos, personas registradas y capturas.

Dos motores, misma interfaz (main.py y enrolamiento.py no saben cuál se usa):
    SQLite (por defecto)      DB_ACCESOS=/app/datos/accesos.db, volumen Docker `pc-datos`
                              capturas en capturas/AAAA/MM/DD/<uuid>.jpg (permisos 0600)
    Postgres (DATABASE_URL)   despliegue con disco efímero (Render + Neon): las capturas van en la tabla
                              `capturas` (BYTEA) y `accesos.captura` vale 'bd'

Nunca se guardan fotos de las personas registradas (solo su centroide de 512 float32) ni el frame
completo de la cámara. La ruta o el contenido de una captura no salen por la API salvo en /admin/capturas.
El anti-duplicados (cooldown por persona) vive en ingresos.py: aquí se inserta lo que llega.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

import numpy as np

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
PG = bool(DATABASE_URL)
DB_PATH = Path(os.environ.get("DB_ACCESOS", "datos/accesos.db"))
DIR_DATOS = DB_PATH.parent
DIR_CAPTURAS = DIR_DATOS / "capturas"
EN_BD = "bd"                      # valor de accesos.captura cuando la foto está en la tabla `capturas`

ESTADOS = ("identificado", "desconocido", "sin_rostro", "imagen_invalida")

_LOCK = threading.Lock()

_ESQUEMA_SQLITE = """
CREATE TABLE IF NOT EXISTS accesos (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha_utc       TEXT    NOT NULL,
    estado          TEXT    NOT NULL,
    identidad       TEXT,
    similitud       REAL,
    mejor_candidato TEXT,
    n_caras         INTEGER NOT NULL DEFAULT 0,
    version_modelo  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_accesos_fecha  ON accesos(fecha_utc);
CREATE INDEX IF NOT EXISTS idx_accesos_estado ON accesos(estado);

CREATE TABLE IF NOT EXISTS identidades (
    nombre          TEXT PRIMARY KEY,
    centroide       BLOB    NOT NULL,
    dimension       INTEGER NOT NULL,
    n_fotos         INTEGER NOT NULL,
    similitud_media REAL,
    origen          TEXT    NOT NULL,
    admin           TEXT,
    fecha_alta      TEXT    NOT NULL
)
"""

_ESQUEMA_PG = """
CREATE TABLE IF NOT EXISTS accesos (
    id              BIGSERIAL PRIMARY KEY,
    fecha_utc       TEXT    NOT NULL,
    estado          TEXT    NOT NULL,
    identidad       TEXT,
    similitud       DOUBLE PRECISION,
    mejor_candidato TEXT,
    n_caras         INTEGER NOT NULL DEFAULT 0,
    version_modelo  TEXT    NOT NULL,
    captura         TEXT
);
CREATE INDEX IF NOT EXISTS idx_accesos_fecha   ON accesos(fecha_utc);
CREATE INDEX IF NOT EXISTS idx_accesos_estado  ON accesos(estado);
CREATE INDEX IF NOT EXISTS idx_accesos_captura ON accesos(captura);
CREATE TABLE IF NOT EXISTS capturas (
    acceso_id       BIGINT PRIMARY KEY REFERENCES accesos(id) ON DELETE CASCADE,
    jpeg            BYTEA   NOT NULL
);
CREATE TABLE IF NOT EXISTS identidades (
    nombre          TEXT PRIMARY KEY,
    centroide       BYTEA   NOT NULL,
    dimension       INTEGER NOT NULL,
    n_fotos         INTEGER NOT NULL,
    similitud_media DOUBLE PRECISION,
    origen          TEXT    NOT NULL,
    admin           TEXT,
    fecha_alta      TEXT    NOT NULL
)
"""


def _conectar():
    if PG:
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=15)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=5)
    con.row_factory = sqlite3.Row
    return con


def _ex(con, sql: str, params: tuple = ()):
    """Ejecuta con el estilo de parámetros de cada motor (las consultas se escriben con `?`)."""
    return con.execute(sql.replace("?", "%s") if PG else sql, params)


def _migrar(con) -> None:
    """Bases SQLite creadas antes de las capturas no tienen la columna `captura`."""
    columnas = {r["name"] for r in con.execute("PRAGMA table_info(accesos)")}
    if "captura" not in columnas:
        con.execute("ALTER TABLE accesos ADD COLUMN captura TEXT")
    con.execute("CREATE INDEX IF NOT EXISTS idx_accesos_captura ON accesos(captura)")


def iniciar_db() -> None:
    with _LOCK, _conectar() as con:
        if not PG:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
        for sentencia in (_ESQUEMA_PG if PG else _ESQUEMA_SQLITE).split(";"):
            con.execute(sentencia)
        if not PG:
            _migrar(con)


def _ahora_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _texto_utc(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------- capturas (archivo o BYTEA)
def _guardar_archivo(jpeg: bytes, ahora: datetime) -> str:
    rel = Path(ahora.strftime("%Y/%m/%d")) / f"{uuid.uuid4().hex}.jpg"
    destino = DIR_CAPTURAS / rel
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(jpeg)
    return rel.as_posix()


def _ruta_segura(rel: str) -> Optional[Path]:
    ruta = (DIR_CAPTURAS / rel).resolve()
    base = DIR_CAPTURAS.resolve()
    return ruta if base in ruta.parents and ruta.is_file() else None


def _quitar_captura(con, acceso_id: int, rel: Optional[str]) -> None:
    """Borra la foto (archivo o fila de `capturas`) y deja el registro textual con captura NULL."""
    if PG:
        _ex(con, "DELETE FROM capturas WHERE acceso_id = ?", (acceso_id,))
    elif rel:
        ruta = _ruta_segura(rel)
        if ruta:
            ruta.unlink(missing_ok=True)
    _ex(con, "UPDATE accesos SET captura = NULL WHERE id = ?", (acceso_id,))


# ---------------------------------------------------------------------------- accesos
def registrar_acceso(resultado: dict, captura: Optional[bytes] = None) -> int:
    """Inserta el evento (el filtro de duplicados ya se aplicó en ingresos.py) y devuelve su id."""
    ahora = _ahora_utc()
    with _LOCK, _conectar() as con:
        marca = (EN_BD if PG else _guardar_archivo(captura, ahora)) if captura else None
        acceso_id = int(_ex(
            con,
            "INSERT INTO accesos (fecha_utc, estado, identidad, similitud, mejor_candidato, n_caras, "
            "version_modelo, captura) VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
            (_texto_utc(ahora), resultado["estado"], resultado.get("identidad"), resultado.get("similitud"),
             resultado.get("mejor_candidato"), int(resultado.get("n_caras") or 0),
             resultado.get("version_modelo", ""), marca),
        ).fetchone()["id"])
        if PG and captura:
            _ex(con, "INSERT INTO capturas (acceso_id, jpeg) VALUES (?, ?)", (acceso_id, captura))
        return acceso_id


def listar_accesos(pagina: int = 1, por_pagina: int = 25, estado: Optional[str] = None,
                   identidad: Optional[str] = None, desde: Optional[str] = None,
                   hasta: Optional[str] = None) -> dict:
    condiciones, params = [], []
    if estado:
        condiciones.append("estado = ?"); params.append(estado)
    if identidad:
        condiciones.append("(identidad LIKE ? OR mejor_candidato LIKE ?)")
        params += [f"%{identidad}%", f"%{identidad}%"]
    if desde:
        condiciones.append("fecha_utc >= ?"); params.append(desde)
    if hasta:
        condiciones.append("fecha_utc <= ?"); params.append(hasta)
    where = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
    with _conectar() as con:
        total = _ex(con, f"SELECT COUNT(*) AS n FROM accesos {where}", tuple(params)).fetchone()["n"]
        filas = _ex(
            con,
            f"SELECT id, fecha_utc, estado, identidad, similitud, mejor_candidato, n_caras, version_modelo, "
            f"captura IS NOT NULL AS tiene_captura FROM accesos {where} ORDER BY id DESC LIMIT ? OFFSET ?",
            tuple(params + [por_pagina, (pagina - 1) * por_pagina]),
        ).fetchall()
    items = [dict(f) | {"tiene_captura": bool(f["tiene_captura"])} for f in filas]
    return {"total": int(total), "pagina": pagina, "por_pagina": por_pagina, "items": items}


def leer_captura(acceso_id: int) -> Optional[bytes]:
    with _conectar() as con:
        if PG:
            fila = _ex(con, "SELECT jpeg FROM capturas WHERE acceso_id = ?", (acceso_id,)).fetchone()
            return bytes(fila["jpeg"]) if fila else None
        fila = _ex(con, "SELECT captura FROM accesos WHERE id = ?", (acceso_id,)).fetchone()
    ruta = _ruta_segura(fila["captura"]) if fila and fila["captura"] else None
    return ruta.read_bytes() if ruta else None


def borrar_captura(acceso_id: int) -> bool:
    """Borra la foto y conserva el registro textual del acceso."""
    with _LOCK, _conectar() as con:
        fila = _ex(con, "SELECT captura FROM accesos WHERE id = ?", (acceso_id,)).fetchone()
        if not fila or not fila["captura"]:
            return False
        _quitar_captura(con, acceso_id, fila["captura"])
    return True


def purgar_capturas(retencion_dias: int, max_mb: int) -> dict:
    """Retención: borra las capturas con más de `retencion_dias` y, si el total supera `max_mb`,
    las más antiguas hasta quedar por debajo. El registro textual se conserva."""
    limite = _texto_utc(_ahora_utc() - timedelta(days=retencion_dias))
    por_antiguedad = por_espacio = 0
    with _LOCK, _conectar() as con:
        for f in _ex(con, "SELECT id, captura FROM accesos WHERE captura IS NOT NULL AND fecha_utc < ?",
                     (limite,)).fetchall():
            _quitar_captura(con, f["id"], f["captura"])
            por_antiguedad += 1
        if PG:
            tamanos = [(f["id"], f["captura"], int(f["t"])) for f in _ex(
                con, "SELECT a.id, a.captura, COALESCE(octet_length(c.jpeg), 0) AS t FROM accesos a "
                     "LEFT JOIN capturas c ON c.acceso_id = a.id WHERE a.captura IS NOT NULL ORDER BY a.id").fetchall()]
        else:
            tamanos = []
            for f in _ex(con, "SELECT id, captura FROM accesos WHERE captura IS NOT NULL ORDER BY id").fetchall():
                ruta = _ruta_segura(f["captura"])
                tamanos.append((f["id"], f["captura"], ruta.stat().st_size if ruta else 0))
        total = sum(t for _, _, t in tamanos)
        tope = max_mb * 1024 * 1024
        for acceso_id, rel, t in tamanos:
            if total <= tope:
                break
            _quitar_captura(con, acceso_id, rel)
            total -= t
            por_espacio += 1
    return {"borradas_por_antiguedad": por_antiguedad, "borradas_por_espacio": por_espacio,
            "bytes_restantes": int(total)}


def purgar_registros(retencion_dias: int) -> int:
    """Borra las filas del historial con más de `retencion_dias` (y su captura, si aún la tuviera).
    No toca la tabla `identidades`. Devuelve cuántas filas se borraron."""
    limite = _texto_utc(_ahora_utc() - timedelta(days=retencion_dias))
    with _LOCK, _conectar() as con:
        if not PG:                 # en Postgres las capturas se van con ON DELETE CASCADE
            for f in _ex(con, "SELECT captura FROM accesos WHERE fecha_utc < ? AND captura IS NOT NULL",
                         (limite,)).fetchall():
                ruta = _ruta_segura(f["captura"])
                if ruta:
                    ruta.unlink(missing_ok=True)
        return _ex(con, "DELETE FROM accesos WHERE fecha_utc < ?", (limite,)).rowcount


# ---------------------------------------------------------------------------- identidades
def cargar_identidades(dim: int) -> List[Tuple[str, np.ndarray]]:
    with _conectar() as con:
        filas = _ex(con, "SELECT nombre, centroide, dimension FROM identidades ORDER BY fecha_alta, nombre"
                    ).fetchall()
    salida = []
    for f in filas:
        if int(f["dimension"]) != dim:
            continue                       # plantilla de otro modelo: no se puede comparar
        salida.append((f["nombre"], np.frombuffer(bytes(f["centroide"]), dtype=np.float32).copy()))
    return salida


def insertar_identidad(nombre: str, centroide: np.ndarray, n_fotos: int, similitud_media: Optional[float],
                       origen: str, admin: Optional[str]) -> None:
    v = np.asarray(centroide, dtype=np.float32).reshape(-1)
    with _LOCK, _conectar() as con:
        _ex(con,
            "INSERT INTO identidades (nombre, centroide, dimension, n_fotos, similitud_media, origen, admin, "
            "fecha_alta) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (nombre, v.tobytes(), int(v.size), int(n_fotos), similitud_media, origen, admin,
             _texto_utc(_ahora_utc())))


def eliminar_identidad(nombre: str) -> bool:
    with _LOCK, _conectar() as con:
        return _ex(con, "DELETE FROM identidades WHERE nombre = ?", (nombre,)).rowcount > 0


def listar_identidades() -> List[dict]:
    with _conectar() as con:
        filas = _ex(con, "SELECT nombre, n_fotos, similitud_media, origen, admin, fecha_alta "
                         "FROM identidades ORDER BY fecha_alta DESC, nombre").fetchall()
    return [dict(f) for f in filas]


def nombres_registrados() -> Iterable[str]:
    with _conectar() as con:
        return [r["nombre"] for r in _ex(con, "SELECT nombre FROM identidades").fetchall()]
