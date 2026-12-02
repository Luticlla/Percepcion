"""Sesión del administrador (sección 8.1.3): cookie `pc_admin` firmada con HMAC-SHA256.

    ADMIN_USUARIO / ADMIN_PASSWORD   credenciales (si ADMIN_PASSWORD está vacía, el login responde 503)
    ADMIN_SECRET                     clave de firma; si está vacía se genera una aleatoria por proceso
                                     (las sesiones se pierden al reiniciar, que es lo seguro por defecto)
    ADMIN_SESION_MINUTOS             duración de la sesión (30)

La cookie es HttpOnly y SameSite=Strict; no contiene la contraseña, solo usuario y vencimiento firmados.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from typing import Optional

from fastapi import HTTPException, Request, Response

COOKIE = "pc_admin"
ADMIN_USUARIO = os.environ.get("ADMIN_USUARIO", "admin")
_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
_SECRETO = (os.environ.get("ADMIN_SECRET") or secrets.token_hex(32)).encode()
try:
    SESION_MINUTOS = int(os.environ.get("ADMIN_SESION_MINUTOS", "30"))
except ValueError:
    SESION_MINUTOS = 30


def login_habilitado() -> bool:
    return bool(_ADMIN_PASSWORD)


def credenciales_validas(usuario: str, contrasena: str) -> bool:
    ok_u = hmac.compare_digest((usuario or "").encode(), ADMIN_USUARIO.encode())
    ok_p = hmac.compare_digest((contrasena or "").encode(), _ADMIN_PASSWORD.encode())
    return ok_u and ok_p and login_habilitado()


def _firmar(carga: str) -> str:
    return hmac.new(_SECRETO, carga.encode(), hashlib.sha256).hexdigest()


def crear_token(usuario: str) -> str:
    vence = int(time.time()) + SESION_MINUTOS * 60
    carga = base64.urlsafe_b64encode(f"{usuario}|{vence}".encode()).decode()
    return f"{carga}.{_firmar(carga)}"


def leer_token(token: Optional[str]) -> Optional[str]:
    if not token or "." not in token:
        return None
    carga, firma = token.rsplit(".", 1)
    if not hmac.compare_digest(firma, _firmar(carga)):
        return None
    try:
        usuario, vence = base64.urlsafe_b64decode(carga.encode()).decode().rsplit("|", 1)
        if int(vence) < time.time():
            return None
    except Exception:
        return None
    return usuario


def poner_cookie(resp: Response, usuario: str) -> None:
    resp.set_cookie(COOKIE, crear_token(usuario), max_age=SESION_MINUTOS * 60, httponly=True,
                    samesite="strict", path="/")


def quitar_cookie(resp: Response) -> None:
    resp.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")


def usuario_sesion(request: Request) -> Optional[str]:
    return leer_token(request.cookies.get(COOKIE))


def requerir_admin(request: Request) -> str:
    """Dependencia de FastAPI para los endpoints administrativos: 401 sin sesión válida."""
    usuario = usuario_sesion(request)
    if not usuario:
        raise HTTPException(status_code=401, detail="sesión de administrador requerida")
    return usuario
