"""
Módulo de inferencia compartido (Secciones 7 y 8 del informe).

Una sola implementación del pipeline  imagen -> detección (MTCNN) -> alineamiento por similitud
-> embedding FaceNet (flip-TTA) -> similitud coseno contra la galería -> decisión con τ,
usada por el servicio FastAPI (sección 8) y por el consumidor Spark (sección 7).
Así ambas secciones miden EXACTAMENTE el mismo sistema que se validó en el cuaderno (celdas 5.8 / 5.8-b).

Artefactos requeridos en `dir_artefactos` (los genera la celda de exportación del cuaderno):
    facenet_ft_final.pt   state_dict del backbone InceptionResnetV1 (sin prefijo 'backbone.')
    galeria_final.npz     centroides (K x 512), clases (K)
    config.json           tau_pipeline, plantilla_px, tam_salida, flip_tta, version, md5 ...

Solo depende de torch, facenet-pytorch (pesos de MTCNN vienen dentro del paquete: no descarga nada),
opencv-python-headless, numpy y Pillow.

Sección 8 (garita): cada Resultado incluye `caja` (rostro evaluado, [x1, y1, x2, y2] en píxeles de la imagen
recibida) y la galería admite identidades registradas en caliente (agregar_identidad / quitar_identidad).
Registrar a una persona solo añade un centroide: la red, τ y la galería base no cambian.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, asdict, field
from typing import List, Optional

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as Fn
from facenet_pytorch import MTCNN, InceptionResnetV1
from PIL import Image

ESTADOS = ("identificado", "desconocido", "sin_rostro", "imagen_invalida")


@dataclass
class Resultado:
    estado: str                      # identificado | desconocido | sin_rostro | imagen_invalida
    identidad: Optional[str]         # solo si estado == 'identificado'
    similitud: Optional[float]       # coseno al centroide más cercano (también para 'desconocido')
    mejor_candidato: Optional[str]   # identidad más cercana aunque no supere τ (solo auditoría)
    n_caras: int
    t_deteccion_ms: float
    t_embedding_ms: float
    t_total_ms: float
    tau: float
    version_modelo: str
    caja: Optional[List[float]] = None   # [x1, y1, x2, y2] del rostro evaluado (None si no hay rostro)
    # Embedding L2 del rostro (512): solo para el anti-duplicados de la garita; nunca sale en a_dict()
    embedding: Optional[np.ndarray] = field(default=None, repr=False, compare=False)

    def a_dict(self) -> dict:
        d = asdict(self)
        d.pop("embedding", None)
        return d


def rostros_relevantes(cajas, probs, prob_min: float = 0.95, fraccion_area: float = 0.25) -> int:
    """Cuántas detecciones cuentan como rostro en el alta: confianza >= prob_min y área >= fraccion_area del
    mayor. Descarta objetos que MTCNN confunde con caras y caras diminutas del fondo; dos caras de tamaño
    parecido siguen contando como 2 (ambigüedad real). La garita no lo usa: siempre evalúa el rostro mayor."""
    if cajas is None or len(cajas) == 0:
        return 0
    cajas = np.asarray(cajas, dtype=np.float64)
    probs = np.asarray(probs, dtype=np.float64)
    area = (cajas[:, 2] - cajas[:, 0]) * (cajas[:, 3] - cajas[:, 1])
    return max(1, int(np.sum((probs >= prob_min) & (area >= fraccion_area * area.max()))))


_COMPARTIDO: dict = {}


def identificador_compartido(dir_artefactos: str = "./artefactos", device: str = "cpu") -> "Identificador":
    """Una sola instancia por PROCESO. Vive en un módulo importable (sys.modules), por lo que persiste entre
    las tareas de Spark; un global definido en el script se vuelve a copiar (y a cargar) en cada tarea."""
    k = (dir_artefactos, device)
    if k not in _COMPARTIDO:
        t0 = time.perf_counter()
        _COMPARTIDO[k] = Identificador(dir_artefactos, device)
        ruta = os.environ.get("LOG_CARGAS")
        if ruta:
            with open(f"{ruta}.{os.getpid()}", "a") as f:
                f.write(json.dumps({"run": os.environ.get("RUN_ID"), "pid": os.getpid(),
                                    "carga_s": round(time.perf_counter() - t0, 2), "t": time.time()}) + "\n")
    return _COMPARTIDO[k]


def md5(ruta: str) -> str:
    h = hashlib.md5()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


class Identificador:
    """Carga el modelo UNA vez por proceso y expone identificar / identificar_lote."""

    def __init__(self, dir_artefactos: str = "./artefactos", device: str = "cpu", verificar_md5: bool = True):
        self.dir = dir_artefactos
        with open(os.path.join(dir_artefactos, "config.json"), encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.device = torch.device(device)
        torch.set_grad_enabled(False)

        ck = os.path.join(dir_artefactos, "facenet_ft_final.pt")
        gal = os.path.join(dir_artefactos, "galeria_final.npz")
        if verificar_md5:
            for nombre, ruta in (("facenet_ft_final.pt", ck), ("galeria_final.npz", gal)):
                esperado = self.cfg.get("md5", {}).get(nombre)
                if esperado and md5(ruta) != esperado:
                    raise RuntimeError(f"MD5 de {nombre} no coincide con config.json: artefacto alterado o distinto")

        # Backbone sin descargar nada: pretrained=None; el checkpoint trae todos los pesos.
        self.modelo = InceptionResnetV1(pretrained=None, classify=False)
        self.modelo.logits = nn.Identity()          # igual que ModeloFacial del cuaderno
        self.modelo.load_state_dict(torch.load(ck, map_location="cpu"))
        self.modelo.eval().to(self.device)

        z = np.load(gal, allow_pickle=True)
        self._base_centroides = z["centroides"].astype(np.float32)   # (K, 512), tal como se validó
        self._base_clases = [str(c) for c in z["clases"]]
        self._extra: dict = {}           # identidades registradas en la garita: nombre -> centroide (512,)
        self.incluir_base = True         # GALERIA_BASE=excluir -> solo registradas
        self.tau = float(self.cfg["tau_pipeline"])
        self.tam = int(self.cfg.get("tam_salida", 160))
        self.mean = float(self.cfg.get("mean", 127.5))
        self.std = float(self.cfg.get("std", 128.0))
        self.tta = bool(self.cfg.get("flip_tta", True))
        self.plantilla = np.asarray(self.cfg["plantilla_px"], dtype=np.float64)   # (5, 2) en px de tam x tam
        self.version = str(self.cfg.get("version", "sin-version"))
        self._reconstruir_galeria()

        self.mtcnn = MTCNN(keep_all=True, device=self.device, post_process=False, select_largest=True)

    # ------------------------------------------------------------------ galería
    def _reconstruir_galeria(self) -> None:
        """Matriz de comparación = base (si se incluye) + registradas, en ese orden."""
        partes, clases = [], []
        if self.incluir_base:
            partes.append(self._base_centroides); clases += self._base_clases
        if self._extra:
            partes.append(np.stack(list(self._extra.values())).astype(np.float32)); clases += list(self._extra)
        self.centroides = np.concatenate(partes) if partes else np.zeros((0, 512), np.float32)
        self.clases = clases
        self._c = torch.from_numpy(self.centroides).to(self.device)

    def configurar_galeria_base(self, incluir: bool) -> None:
        self.incluir_base = bool(incluir)
        self._reconstruir_galeria()

    def agregar_identidad(self, nombre: str, centroide) -> None:
        v = np.asarray(centroide, dtype=np.float32).reshape(-1)
        self._extra[str(nombre)] = v / np.linalg.norm(v)
        self._reconstruir_galeria()

    def quitar_identidad(self, nombre: str) -> bool:
        if nombre not in self._extra:
            return False
        del self._extra[nombre]
        self._reconstruir_galeria()
        return True

    @property
    def n_base(self) -> int:
        return len(self._base_clases) if self.incluir_base else 0

    @property
    def n_registradas(self) -> int:
        return len(self._extra)

    # ------------------------------------------------------------------ pasos
    @staticmethod
    def decodificar(datos: bytes) -> Optional[np.ndarray]:
        """bytes (JPEG/PNG) -> BGR uint8, o None si no es una imagen."""
        arr = np.frombuffer(datos, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR) if arr.size else None

    def _detectar_todo(self, bgr: np.ndarray):
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        return self.mtcnn.detect(Image.fromarray(rgb), landmarks=True)   # (cajas, probs, landmarks)

    def detectar(self, bgr: np.ndarray, _det=None):
        """Cara de mayor área: (landmarks 5x2 float64, n_caras, caja) o (None, 0, None)."""
        boxes, _, lms = self._detectar_todo(bgr) if _det is None else _det
        if boxes is None or len(boxes) == 0:
            return None, 0, None
        area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
        k = int(np.argmax(area))
        caja = [round(float(v), 1) for v in boxes[k]]
        return lms[k].astype(np.float64), int(len(boxes)), caja

    def preparar(self, bgr: np.ndarray) -> dict:
        """Para el alta: rostros RELEVANTES (ver rostros_relevantes), caja del mayor y recorte alineado RGB."""
        det = self._detectar_todo(bgr)
        lm, _, caja = self.detectar(bgr, det)
        return {"n_caras": rostros_relevantes(det[0], det[1]), "caja": caja,
                "alineado": self.alinear(bgr, lm) if lm is not None else None}

    def alinear(self, bgr: np.ndarray, lm: np.ndarray) -> Optional[np.ndarray]:
        """Similitud (giro+escala+traslación) a la plantilla -> recorte RGB tam x tam; None si degenera."""
        M, _ = cv2.estimateAffinePartial2D(lm, self.plantilla, method=cv2.LMEDS)
        if M is None:
            return None
        # INTER_CUBIC fijo: en el cuaderno la rama depende de esc = 160/150 > 1 (constante), no de la matriz.
        w = cv2.warpAffine(bgr, M, (self.tam, self.tam), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return cv2.cvtColor(w, cv2.COLOR_BGR2RGB)          # sin CLAHE ni suavizado (prep del modelo final)

    def _tensor(self, rgb: np.ndarray) -> torch.Tensor:
        x = (rgb.astype(np.float32) - self.mean) / self.std
        return torch.from_numpy(x).permute(2, 0, 1).contiguous()

    def embeber(self, rgbs: List[np.ndarray]) -> torch.Tensor:
        """(B, 512) L2-normalizado; con flip-TTA = normalizar(e(x)/|e(x)| + e(flip x)/|e(flip x)|)."""
        x = torch.stack([self._tensor(r) for r in rgbs]).to(self.device)
        e = Fn.normalize(self.modelo(x).float(), dim=1)
        if self.tta:
            ef = Fn.normalize(self.modelo(torch.flip(x, dims=[3])).float(), dim=1)
            e = Fn.normalize(e + ef, dim=1)
        return e

    def decidir(self, e: torch.Tensor):
        """Coseno contra los K centroides -> (similitud máxima, índice)."""
        if self._c.shape[0] == 0:          # galería vacía (GALERIA_BASE=excluir y nadie registrado)
            return np.full(len(e), np.nan, np.float32), np.full(len(e), -1)
        s = e @ self._c.T
        v, i = s.max(dim=1)
        return v.cpu().numpy(), i.cpu().numpy()

    # ------------------------------------------------------------------ API pública
    def identificar_bgr(self, bgr: Optional[np.ndarray]) -> Resultado:
        t0 = time.perf_counter()
        base = dict(tau=self.tau, version_modelo=self.version)
        if bgr is None:
            return Resultado("imagen_invalida", None, None, None, 0, 0.0, 0.0,
                             1000 * (time.perf_counter() - t0), **base)
        lm, n, caja = self.detectar(bgr)
        t1 = time.perf_counter()
        rgb = self.alinear(bgr, lm) if lm is not None else None
        if rgb is None:
            return Resultado("sin_rostro", None, None, None, n, 1000 * (t1 - t0), 0.0,
                             1000 * (time.perf_counter() - t0), caja=None, **base)
        e = self.embeber([rgb])
        s, i = self.decidir(e)
        t2 = time.perf_counter()
        sim, cand = self._candidato(s[0], i[0])
        ident = sim is not None and sim >= self.tau
        return Resultado("identificado" if ident else "desconocido", cand if ident else None, sim, cand, n,
                         1000 * (t1 - t0), 1000 * (t2 - t1), 1000 * (t2 - t0), caja=caja,
                         embedding=e[0].cpu().numpy(), **base)

    def _candidato(self, s, i):
        if int(i) < 0:
            return None, None
        return float(s), self.clases[int(i)]

    def identificar(self, datos: bytes) -> Resultado:
        return self.identificar_bgr(self.decodificar(datos))

    def identificar_lote(self, lista_bytes: List[bytes]) -> List[Resultado]:
        """Para Spark (pandas_udf): detección por imagen (tamaños distintos), embedding en UN lote.
        Los tiempos por imagen son: detección propia; embedding = tiempo del lote / n de rostros del lote."""
        t0 = time.perf_counter()
        out: List[Optional[Resultado]] = [None] * len(lista_bytes)
        rgbs, idx, dets = [], [], {}
        for j, d in enumerate(lista_bytes):
            ta = time.perf_counter()
            bgr = self.decodificar(d)
            if bgr is None:
                out[j] = Resultado("imagen_invalida", None, None, None, 0, 0.0, 0.0, 0.0, self.tau, self.version)
                continue
            lm, n, caja = self.detectar(bgr)
            rgb = self.alinear(bgr, lm) if lm is not None else None
            td = 1000 * (time.perf_counter() - ta)
            if rgb is None:
                out[j] = Resultado("sin_rostro", None, None, None, n, td, 0.0, td, self.tau, self.version)
            else:
                rgbs.append(rgb); idx.append(j); dets[j] = (n, td, caja)
        if rgbs:
            te = time.perf_counter()
            e = self.embeber(rgbs)
            s, i = self.decidir(e)
            t_emb = 1000 * (time.perf_counter() - te) / len(rgbs)
            for k, j in enumerate(idx):
                sim, cand = self._candidato(s[k], i[k])
                ident = sim is not None and sim >= self.tau
                n, td, caja = dets[j]
                out[j] = Resultado("identificado" if ident else "desconocido", cand if ident else None, sim, cand,
                                   n, td, t_emb, td + t_emb, self.tau, self.version, caja)
        return out  # type: ignore[return-value]

    def info(self) -> dict:
        return {"version_modelo": self.version, "tau": self.tau, "n_identidades": len(self.clases),
                "dispositivo": str(self.device), "flip_tta": self.tta, "torch": torch.__version__,
                "n_base": self.n_base, "n_registradas": self.n_registradas}
