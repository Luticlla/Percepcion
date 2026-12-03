"""Alta de personas en la garita (sección 8.1.8).

Registrar a una persona NO modifica el modelo: cada foto pasa por la red congelada (MTCNN + alineamiento +
FaceNet), los embeddings se promedian y normalizan en un centroide y ese centroide se añade a la lista de
comparación. Pesos, τ y galería base no cambian.

Controles del alta (todos antes de guardar):
    un único rostro relevante por foto (inferencia.rostros_relevantes) · lado del rostro ≥ 60 px · varianza del Laplaciano del recorte alineado ≥ 15 ·
    similitud media entre pares de fotos ≥ 0.5 · similitud del nuevo centroide con cualquier identidad
    existente < τ (si no, la garita confundiría a ambas personas).
"""
from __future__ import annotations

import os
import re
import threading
from itertools import combinations
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

import cv2
import numpy as np
import torch

from .accesos import (DIR_DATOS, cargar_identidades, eliminar_identidad, insertar_identidad,
                      listar_identidades)

RUTA_NPZ_ANTERIOR = Path(os.environ.get("GALERIA_USUARIOS", str(DIR_DATOS / "galeria_usuarios.npz")))

MAX_FOTOS = 5
LADO_MIN_PX = 60
NITIDEZ_MIN = 15.0
COHERENCIA_MIN = 0.5
SIMILITUD_MEDIA_AVISO = 0.6
FUENTES = {"camara": "Cámara", "archivo": "Fotos subidas"}
_NOMBRE_VALIDO = re.compile(r"^[\w .'\-áéíóúÁÉÍÓÚñÑüÜ]{2,60}$")


class ErrorAlta(Exception):
    def __init__(self, codigo: int, detalle: str):
        super().__init__(detalle)
        self.codigo = codigo
        self.detalle = detalle


def _normalizar(centroide, dimension: int) -> Optional[np.ndarray]:
    v = np.asarray(centroide, dtype=np.float32).reshape(-1)
    if v.size != dimension or not np.all(np.isfinite(v)):
        return None
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else None


def validar_nombre(nombre: str) -> str:
    nombre = (nombre or "").strip()
    if not _NOMBRE_VALIDO.match(nombre):
        raise ErrorAlta(400, "nombre no válido: usa de 2 a 60 letras, números, espacios, guiones o «_»")
    return nombre


class GaleriaUsuarios:
    """Personas registradas en la garita. La fuente de verdad es SQLite (tabla `identidades`)."""

    def __init__(self, dimension: int):
        self.dimension = dimension
        self._lock = threading.Lock()
        self._migrar_npz()
        self._nombres = {n for n, _ in cargar_identidades(dimension)}

    def _migrar_npz(self) -> None:
        """Formato anterior (.npz con nombres y centroides): se pasa a SQLite una sola vez."""
        ruta = RUTA_NPZ_ANTERIOR
        if not ruta.is_file():
            return
        try:
            z = np.load(ruta, allow_pickle=False)
            nombres = [str(n) for n in z["nombres"]]
            centroides = z["centroides"]
        except Exception as e:  # archivo corrupto o de otro formato: no se borra, se avisa
            print(f"[galeria] no se pudo migrar {ruta}: {e}", flush=True)
            return
        existentes = {n for n, _ in cargar_identidades(self.dimension)}
        for nombre, c in zip(nombres, centroides):
            v = _normalizar(c, self.dimension)
            if v is not None and nombre not in existentes:
                insertar_identidad(nombre, v, n_fotos=0, similitud_media=None, origen="migrado", admin=None)
        ruta.rename(ruta.with_suffix(ruta.suffix + ".migrado"))
        print(f"[galeria] {len(nombres)} identidades migradas de {ruta} a SQLite", flush=True)

    def items(self) -> Iterator[Tuple[str, np.ndarray]]:
        return iter(cargar_identidades(self.dimension))

    def __contains__(self, nombre: str) -> bool:
        return nombre in self._nombres

    def __len__(self) -> int:
        return len(self._nombres)

    def agregar(self, nombre: str, centroide: np.ndarray, n_fotos: int, similitud_media: Optional[float],
                origen: str, admin: Optional[str]) -> None:
        with self._lock:
            if nombre in self._nombres:
                raise ErrorAlta(409, f"ya existe una persona registrada con el nombre «{nombre}»")
            insertar_identidad(nombre, centroide, n_fotos, similitud_media, origen, admin)
            self._nombres.add(nombre)

    def eliminar(self, nombre: str) -> bool:
        with self._lock:
            ok = eliminar_identidad(nombre)
            self._nombres.discard(nombre)
            return ok

    def listar(self) -> List[dict]:
        filas = listar_identidades()
        for f in filas:
            f["origen_texto"] = FUENTES.get(f["origen"], f["origen"])
        return filas


# ---------------------------------------------------------------------------- controles de calidad
def nitidez(rgb: np.ndarray) -> float:
    gris = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    return float(cv2.Laplacian(gris, cv2.CV_64F).var())


def preparar_foto(idf, datos: bytes, k: int) -> np.ndarray:
    """Devuelve el recorte alineado 160x160 RGB de la foto k (1-based) o lanza ErrorAlta(400)."""
    bgr = idf.decodificar(datos)
    if bgr is None:
        raise ErrorAlta(400, f"foto {k}: no es una imagen válida")
    p = idf.preparar(bgr)
    if p["n_caras"] == 0 or p["alineado"] is None:
        raise ErrorAlta(400, f"foto {k}: no se detectó ningún rostro")
    if p["n_caras"] > 1:
        raise ErrorAlta(400, f"foto {k}: se detectaron {p['n_caras']} rostros de tamaño parecido; "
                             "deja solo a la persona que se registra en el encuadre")
    x1, y1, x2, y2 = p["caja"]
    lado = min(x2 - x1, y2 - y1)
    if lado < LADO_MIN_PX:
        raise ErrorAlta(400, f"foto {k}: el rostro es demasiado pequeño ({lado:.0f} px < {LADO_MIN_PX} px); acércate a la cámara")
    if nitidez(p["alineado"]) < NITIDEZ_MIN:
        raise ErrorAlta(400, f"foto {k}: la foto está borrosa; mantente quieto y con buena luz")
    return p["alineado"]


def construir_plantilla(idf, fotos: List[bytes]) -> dict:
    """Controles + centroide. Debe llamarse con el lock de inferencia tomado."""
    if not 1 <= len(fotos) <= MAX_FOTOS:
        raise ErrorAlta(400, f"envía entre 1 y {MAX_FOTOS} fotos")
    alineados = [preparar_foto(idf, d, k) for k, d in enumerate(fotos, 1)]
    with torch.inference_mode():
        e = idf.embeber(alineados).cpu().numpy().astype(np.float32)      # (n, 512) L2-normalizados
    pares = [float(e[i] @ e[j]) for i, j in combinations(range(len(e)), 2)]
    sim_media = float(np.mean(pares)) if pares else None
    if sim_media is not None and sim_media < COHERENCIA_MIN:
        raise ErrorAlta(400, f"las fotos parecen de personas distintas (similitud media entre fotos "
                             f"{sim_media:.3f} < {COHERENCIA_MIN}); usa fotos de una sola persona")
    centroide = e.mean(axis=0)
    centroide = centroide / np.linalg.norm(centroide)
    mas_parecido, sim_max = None, None
    if len(idf.clases):
        s = idf.centroides @ centroide
        j = int(np.argmax(s))
        mas_parecido, sim_max = idf.clases[j], float(s[j])
        if sim_max >= idf.tau:
            raise ErrorAlta(409, f"esta persona se parece demasiado a «{mas_parecido}» (similitud {sim_max:.3f} "
                                 f"≥ τ {idf.tau:.3f}); si es la misma persona ya está registrada")
    advertencia = None
    if sim_media is not None and sim_media < SIMILITUD_MEDIA_AVISO:
        advertencia = (f"las fotos son poco parecidas entre sí (similitud media {sim_media:.3f}); "
                       "conviene repetir el registro con la cámara de la garita")
    elif len(fotos) < 3:
        advertencia = "con menos de 3 fotos la plantilla es menos fiable; se recomiendan 5"
    return {"centroide": centroide, "n_fotos": len(fotos), "similitud_media": sim_media,
            "mas_parecido": mas_parecido, "similitud_mas_parecido": sim_max, "advertencia": advertencia}
