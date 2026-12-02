"""Servicio de inferencia de la garita (sección 8.1): FastAPI + Uvicorn, un solo worker.

El modelo (MTCNN + FaceNet ajustado + galería de 158 centroides + τ) se carga UNA vez por proceso en el
`lifespan`, desde la versión `production` del Model Registry (MODO_REGISTRY=activado, sección 8.3) o desde
`artefactos/` (MODO_REGISTRY=desactivado). En los dos casos se verifican los MD5 de config.json.

Endpoints: GET /health · POST /predict · GET /ui · /admin/* (cookie de sesión). Contrato en 8.1.3.
"""
from __future__ import annotations

import asyncio
import hmac
import os
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

import cv2
import numpy as np
import torch
from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

RAIZ = Path(__file__).resolve().parent.parent          # /app en el contenedor
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from src.inferencia import identificador_compartido  # noqa: E402

from . import auth  # noqa: E402
from .accesos import (ESTADOS, borrar_captura, iniciar_db, listar_accesos, purgar_capturas,  # noqa: E402
                      leer_captura, purgar_registros, registrar_acceso)
from .enrolamiento import ErrorAlta, GaleriaUsuarios, construir_plantilla, validar_nombre  # noqa: E402
from .ingresos import FiltroIngresos  # noqa: E402

ARTEFACTOS = os.environ.get("ARTEFACTOS", str(RAIZ / "artefactos"))
MODELOS_DIR = os.environ.get("MODELOS_DIR", str(RAIZ / "modelos"))
MODELO_URI = os.environ.get("MODELO_URI", "models:/percepcion-facenet-ft@production")
MODO_REGISTRY = os.environ.get("MODO_REGISTRY", "desactivado").strip().lower()
DEVICE = os.environ.get("DEVICE", "cpu")
GALERIA_BASE = os.environ.get("GALERIA_BASE", "incluir").strip().lower()
RETENCION_DIAS = int(os.environ.get("RETENCION_DIAS", "30"))
CAPTURAS_MAX_MB = int(os.environ.get("CAPTURAS_MAX_MB", "1024"))
COOLDOWN_SEGUNDOS = int(os.environ.get("COOLDOWN_SEGUNDOS", "30"))
CAPTURAS_POR_MINUTO = int(os.environ.get("CAPTURAS_POR_MINUTO", "6"))
# Registro textual (candidato + fecha y hora): mínimo 3 meses por requisito; 0 = no se borra nunca.
MIN_REGISTROS_DIAS = 90
RETENCION_REGISTROS_DIAS = int(os.environ.get("RETENCION_REGISTROS_DIAS", str(MIN_REGISTROS_DIAS)))
if 0 < RETENCION_REGISTROS_DIAS < MIN_REGISTROS_DIAS:
    print(f"[retencion] RETENCION_REGISTROS_DIAS={RETENCION_REGISTROS_DIAS} es menor que el mínimo; "
          f"se usan {MIN_REGISTROS_DIAS} días", flush=True)
    RETENCION_REGISTROS_DIAS = MIN_REGISTROS_DIAS
MAX_BYTES = 10 * 1024 * 1024
FORMATOS = {"image/jpeg", "image/jpg", "image/pjpeg", "image/png"}
PURGA_CADA_S = 3600
STATIC = Path(__file__).resolve().parent / "static"

torch.set_num_threads(int(os.environ.get("TORCH_THREADS", "2")))
_LOCK = threading.Lock()          # el modelo no es seguro para hilos concurrentes


# ---------------------------------------------------------------------------- arranque
def resolver_artefactos():
    """Directorio con facenet_ft_final.pt, galeria_final.npz y config.json, y de dónde salió."""
    if MODO_REGISTRY in ("activado", "1", "true", "si", "sí"):
        try:
            from tracking.registry import resolver
            directorio, info = resolver(MODELO_URI, MODELOS_DIR)
        except Exception as e:  # sin recaída silenciosa a archivos locales: el servicio no arranca
            raise RuntimeError(f"Fallo al resolver modelo desde Model Registry ({MODELO_URI}): {e}") from e
        return directorio, {"modo": "registry", "uri": MODELO_URI, "version_registry": str(info["version"]),
                            "run_id": info["run_id"]}
    return ARTEFACTOS, {"modo": "local", "directorio": ARTEFACTOS}


def purgar_una_vez() -> dict:
    """Retención: fotos de no reconocidos (RETENCION_DIAS, CAPTURAS_MAX_MB) y registro textual (RETENCION_REGISTROS_DIAS)."""
    r = purgar_capturas(RETENCION_DIAS, CAPTURAS_MAX_MB)
    r["registros_borrados"] = purgar_registros(RETENCION_REGISTROS_DIAS) if RETENCION_REGISTROS_DIAS else 0
    if r["borradas_por_antiguedad"] or r["borradas_por_espacio"] or r["registros_borrados"]:
        print(f"[retencion] {r}", flush=True)
    return r


async def purga_periodica():
    """Cada hora y al arrancar. En Vercel la instancia se apaga sin tráfico: ahí la garantiza el cron diario."""
    while True:
        try:
            await run_in_threadpool(purgar_una_vez)
        except Exception as e:
            print(f"[retencion] error: {e}", flush=True)
        await asyncio.sleep(PURGA_CADA_S)


@asynccontextmanager
async def lifespan(app: FastAPI):
    iniciar_db()
    dir_modelo, app.state.origen = resolver_artefactos()
    app.state.idf = identificador_compartido(dir_modelo, DEVICE)
    app.state.idf.configurar_galeria_base(GALERIA_BASE != "excluir")
    app.state.filtro = FiltroIngresos(COOLDOWN_SEGUNDOS, app.state.idf.tau, CAPTURAS_POR_MINUTO)
    app.state.galeria_usuarios = GaleriaUsuarios(dimension=app.state.idf.centroides.shape[1])
    for nombre, centroide in app.state.galeria_usuarios.items():
        app.state.idf.agregar_identidad(nombre, centroide)
    tarea_purga = asyncio.create_task(purga_periodica())
    yield
    tarea_purga.cancel()


app = FastAPI(title="Garita de control de acceso - Percepción Computacional", version="1.0.0",
              lifespan=lifespan)
if STATIC.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.exception_handler(Exception)
async def error_no_controlado(request: Request, exc: Exception):
    print(f"[error] {request.method} {request.url.path}: {type(exc).__name__}: {exc}", flush=True)
    return JSONResponse(status_code=500, content={"detail": "error interno"})


# ---------------------------------------------------------------------------- utilidades
def formato_valido(content_type: Optional[str]) -> bool:
    return (content_type or "").split(";")[0].strip().lower() in FORMATOS


async def leer_archivo(archivo: UploadFile) -> bytes:
    datos = await archivo.read(MAX_BYTES + 1)
    if not datos:
        raise HTTPException(status_code=400, detail="archivo vacío")
    if len(datos) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="archivo demasiado grande")
    return datos


def inferir(datos: bytes):
    with _LOCK, torch.inference_mode():
        return app.state.idf.identificar(datos)


def recortar_rostro(datos: bytes, caja: Optional[List[float]]) -> Optional[bytes]:
    """Recorte del rostro con 30 % de margen, lado mayor ≤ 320 px, JPEG calidad 85. Nunca el frame entero."""
    if not caja:
        return None
    bgr = cv2.imdecode(np.frombuffer(datos, np.uint8), cv2.IMREAD_COLOR)
    if bgr is None:
        return None
    h, w = bgr.shape[:2]
    x1, y1, x2, y2 = caja
    mx, my = 0.3 * (x2 - x1), 0.3 * (y2 - y1)
    a, b = max(0, int(x1 - mx)), max(0, int(y1 - my))
    c, d = min(w, int(x2 + mx)), min(h, int(y2 + my))
    if c <= a or d <= b:
        return None
    rec = bgr[b:d, a:c]
    escala = 320 / max(rec.shape[:2])
    if escala < 1:
        rec = cv2.resize(rec, (int(rec.shape[1] * escala), int(rec.shape[0] * escala)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", rec, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return buf.tobytes() if ok else None


# ---------------------------------------------------------------------------- API pública
@app.get("/health")
def health() -> dict:
    idf = app.state.idf
    return {"status": "ok", **{k: v for k, v in idf.info().items() if k not in ("n_base", "n_registradas")},
            "galeria_base": "excluir" if not idf.incluir_base else "incluir",
            "n_base": idf.n_base, "n_registradas": idf.n_registradas,
            "retencion_capturas_dias": RETENCION_DIAS, "retencion_registros_dias": RETENCION_REGISTROS_DIAS,
            "origen_modelo": app.state.origen}


@app.post("/predict")
async def predict(file: UploadFile = File(...), flujo: Optional[str] = Form(None, min_length=1, max_length=64)) -> dict:
    """`flujo` (opcional): id de la cámara/pestaña de la garita; con él, el historial vota 2 de 3 (ingresos.py)."""
    datos = await leer_archivo(file)
    if not formato_valido(file.content_type):
        raise HTTPException(status_code=415, detail="formato no soportado")
    resultado = await run_in_threadpool(inferir, datos)
    datos_resultado = resultado.a_dict()
    for k in ("t_deteccion_ms", "t_embedding_ms", "t_total_ms"):
        datos_resultado[k] = round(datos_resultado[k], 2)
    if app.state.filtro.registrar(datos_resultado, resultado.embedding, flujo):
        captura = None
        if datos_resultado["estado"] == "desconocido" and app.state.filtro.permitir_captura():
            captura = await run_in_threadpool(recortar_rostro, datos, datos_resultado.get("caja"))
        await run_in_threadpool(registrar_acceso, datos_resultado, captura)
    return datos_resultado


@app.get("/tareas/purga", include_in_schema=False)
async def tarea_purga(request: Request) -> dict:
    """Cron diario de Vercel (vercel.json): llega con `Authorization: Bearer <CRON_SECRET>`."""
    secreto = os.environ.get("CRON_SECRET", "")
    if not secreto:
        raise HTTPException(status_code=404, detail="no encontrado")
    if not hmac.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {secreto}".encode()):
        raise HTTPException(status_code=401, detail="no autorizado")
    return await run_in_threadpool(purgar_una_vez)


@app.get("/", include_in_schema=False)
def raiz():
    return RedirectResponse("/ui")


@app.get("/ui", include_in_schema=False)
def ui():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------------------- administración
@app.post("/admin/login")
def admin_login(response: Response, cuerpo: dict = Body(...)) -> dict:
    if not auth.login_habilitado():
        raise HTTPException(status_code=503, detail="ADMIN_PASSWORD no está definida en servicio/.env")
    usuario = str(cuerpo.get("usuario", ""))
    if not auth.credenciales_validas(usuario, str(cuerpo.get("contrasena", ""))):
        raise HTTPException(status_code=401, detail="usuario o contraseña incorrectos")
    auth.poner_cookie(response, usuario)
    return {"autenticado": True, "usuario": usuario}


@app.get("/admin/sesion")
def admin_sesion(request: Request) -> dict:
    usuario = auth.usuario_sesion(request)
    return {"autenticado": bool(usuario), "usuario": usuario, "login_habilitado": auth.login_habilitado()}


@app.post("/admin/logout")
def admin_logout(response: Response) -> dict:
    auth.quitar_cookie(response)
    return {"autenticado": False}


def _alta(identidad: str, fotos: List[bytes], fuente: str, admin: str) -> dict:
    galeria: GaleriaUsuarios = app.state.galeria_usuarios
    idf = app.state.idf
    with _LOCK:
        if identidad in galeria or (idf.incluir_base and identidad in idf._base_clases):
            raise ErrorAlta(409, f"ya existe una persona registrada con el nombre «{identidad}»")
        p = construir_plantilla(idf, fotos)
        galeria.agregar(identidad, p["centroide"], p["n_fotos"], p["similitud_media"], fuente, admin)
        idf.agregar_identidad(identidad, p["centroide"])
        n = len(idf.clases)
    r6 = lambda v: None if v is None else round(v, 6)  # noqa: E731
    return {"estado": "registrado", "identidad": identidad, "n_fotos": p["n_fotos"], "fuente": fuente,
            "similitud_media": r6(p["similitud_media"]), "similitud_mas_parecido": r6(p["similitud_mas_parecido"]),
            "advertencia": p["advertencia"], "n_identidades": n, "version_modelo": idf.version}


@app.post("/admin/enrolar", status_code=201)
async def admin_enrolar(identidad: str = Form(...), fotos: List[UploadFile] = File(...),
                        fuente: str = Form("archivo"), admin: str = Depends(auth.requerir_admin)) -> dict:
    if fuente not in ("camara", "archivo"):
        raise HTTPException(status_code=400, detail="fuente debe ser «camara» o «archivo»")
    if not 1 <= len(fotos) <= 5:
        raise HTTPException(status_code=400, detail="envía entre 1 y 5 fotos")
    datos = []
    for k, f in enumerate(fotos, 1):
        if not formato_valido(f.content_type):
            raise HTTPException(status_code=415, detail=f"foto {k}: formato no soportado (usa JPEG o PNG)")
        try:
            datos.append(await leer_archivo(f))
        except HTTPException as e:
            raise HTTPException(status_code=e.status_code, detail=f"foto {k}: {e.detail}")
    try:
        nombre = validar_nombre(identidad)
        return await run_in_threadpool(_alta, nombre, datos, fuente, admin)
    except ErrorAlta as e:
        raise HTTPException(status_code=e.codigo, detail=e.detalle)


@app.get("/admin/identidades")
def admin_identidades(admin: str = Depends(auth.requerir_admin)) -> dict:
    idf = app.state.idf
    items = app.state.galeria_usuarios.listar()
    return {"total": len(items), "galeria_base": "incluir" if idf.incluir_base else "excluir",
            "n_base": idf.n_base, "items": items}


@app.delete("/admin/identidades/{nombre}")
def admin_baja(nombre: str, admin: str = Depends(auth.requerir_admin)) -> dict:
    galeria: GaleriaUsuarios = app.state.galeria_usuarios
    with _LOCK:
        if nombre not in galeria:
            raise HTTPException(status_code=404, detail=f"«{nombre}» no está registrada")
        galeria.eliminar(nombre)
        app.state.idf.quitar_identidad(nombre)
        n = len(app.state.idf.clases)
    return {"eliminada": True, "n_identidades": n}


@app.get("/admin/accesos")
def admin_accesos(pagina: int = Query(1, ge=1), por_pagina: int = Query(25, ge=1, le=100),
                  estado: Optional[str] = None, identidad: Optional[str] = None,
                  desde: Optional[str] = None, hasta: Optional[str] = None,
                  admin: str = Depends(auth.requerir_admin)) -> dict:
    if estado and estado not in ESTADOS:
        raise HTTPException(status_code=422, detail=f"estado no válido; usa uno de {list(ESTADOS)}")
    return listar_accesos(pagina, por_pagina, estado, identidad, desde, hasta)


@app.get("/admin/capturas/{acceso_id}")
def admin_captura(acceso_id: int, admin: str = Depends(auth.requerir_admin)):
    jpeg = leer_captura(acceso_id)
    if not jpeg:
        raise HTTPException(status_code=404, detail="ese acceso no tiene captura")
    return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@app.delete("/admin/capturas/{acceso_id}")
def admin_borrar_captura(acceso_id: int, admin: str = Depends(auth.requerir_admin)) -> dict:
    if not borrar_captura(acceso_id):
        raise HTTPException(status_code=404, detail="ese acceso no tiene captura")
    return {"borrada": True, "id": acceso_id}
