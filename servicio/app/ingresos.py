"""Filtro del historial de ingresos (cambio 4): qué lecturas de /predict entran a la tabla `accesos`.

    · Votación 2 de 3 por flujo de cámara: la garita manda `flujo` con cada lectura y solo se registra a la
      persona cuando 2 de sus 3 últimas lecturas coinciden (lo mismo que decide la pantalla). Una llamada sin
      `flujo` (API de una imagen, smoke test, benchmark) es una decisión deliberada y no vota.
    · Cooldown por persona: identificados por nombre; desconocidos por su embedding (coseno ≥ τ con un
      desconocido visto hace poco = la misma persona). Mientras la persona siga frente a la cámara el cooldown
      se renueva, así que no se duplica; otra persona detrás tiene su propia clave y se registra enseguida.
    · Tope de fotos: como mucho `capturas_por_minuto` recortes de no reconocidos por minuto (si alguien se
      mueve tanto que su embedding no coincide, no llena el disco); por encima del tope la fila se guarda sin foto.

Los embeddings de desconocidos viven solo en memoria y caducan con el cooldown: nunca van a la BD ni a la API.
"""
from __future__ import annotations

import itertools
import threading
import time
from collections import OrderedDict, deque
from typing import Optional

import numpy as np

VOTOS, MAYORIA = 3, 2
VENTANA_VOTO_S = 5.0          # lecturas más viejas no votan (la garita lee cada 0.8 s)
MAX_FLUJOS = 50               # pestañas/cámaras recordadas a la vez
PERSONAS = ("identificado", "desconocido")


class FiltroIngresos:
    def __init__(self, cooldown_s: float, umbral_mismo: float, capturas_por_minuto: int = 6):
        self.cooldown_s = float(cooldown_s)
        self._capturas: deque = deque(maxlen=max(1, capturas_por_minuto))
        self.umbral = float(umbral_mismo)
        self._lock = threading.Lock()
        self._votos: "OrderedDict[str, deque]" = OrderedDict()   # flujo -> últimas (t, clave)
        self._desconocidos: list = []                             # [clave, vector, t_visto]
        self._activo: dict = {}                                   # clave -> último t visto tras registrarse
        self._ids = itertools.count(1)

    def _clave(self, r: dict, embedding: Optional[np.ndarray], ahora: float) -> str:
        if r["estado"] == "identificado":
            return "id:" + str(r["identidad"])
        if r["estado"] != "desconocido" or embedding is None:
            return r["estado"]
        vida = max(self.cooldown_s, VENTANA_VOTO_S)
        self._desconocidos = [d for d in self._desconocidos if ahora - d[2] <= vida]
        v = np.asarray(embedding, dtype=np.float32).reshape(-1)
        mejor, sim = None, self.umbral
        for d in self._desconocidos:
            s = float(np.dot(d[1], v))
            if s >= sim:
                mejor, sim = d, s
        if mejor is None:
            mejor = [f"desc:{next(self._ids)}", v, ahora]
            self._desconocidos.append(mejor)
        mejor[2] = ahora
        return mejor[0]

    def _confirmada(self, flujo: str, clave: str, ahora: float) -> bool:
        votos = self._votos.pop(flujo, None) or deque(maxlen=VOTOS)
        self._votos[flujo] = votos                       # al final: el más reciente
        while len(self._votos) > MAX_FLUJOS:
            self._votos.popitem(last=False)
        votos.append((ahora, clave))
        return sum(1 for t, c in votos if c == clave and ahora - t <= VENTANA_VOTO_S) >= MAYORIA

    def registrar(self, r: dict, embedding: Optional[np.ndarray] = None, flujo: Optional[str] = None,
                  ahora: Optional[float] = None) -> bool:
        """True si la lectura debe entrar al historial."""
        ahora = time.monotonic() if ahora is None else ahora
        with self._lock:
            clave = self._clave(r, embedding, ahora)
            visto = self._activo.get(clave)
            if visto is not None and ahora - visto < self.cooldown_s:
                self._activo[clave] = ahora              # sigue frente a la cámara: se renueva
                return False
            if flujo is not None and r["estado"] in PERSONAS and not self._confirmada(flujo, clave, ahora):
                return False
            self._activo = {k: t for k, t in self._activo.items() if ahora - t < self.cooldown_s}
            self._activo[clave] = ahora
            return True

    def permitir_captura(self, ahora: Optional[float] = None) -> bool:
        """True si aún cabe una foto de no reconocido en el último minuto."""
        ahora = time.monotonic() if ahora is None else ahora
        with self._lock:
            if len(self._capturas) == self._capturas.maxlen and ahora - self._capturas[0] < 60:
                return False
            self._capturas.append(ahora)
            return True
