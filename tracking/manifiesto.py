"""Validación del manifiesto tracking/experimentos.json antes de registrar nada (sección 8.2.6).

Rechaza el manifiesto si falta un parámetro o una métrica obligatoria, si hay valores no numéricos o marcadores de
relleno («tbd», «<real>», «xx»…), o si un artefacto o una figura no existe en disco. Así no puede entrar a MLflow
una cifra inventada ni un archivo que no se pueda auditar.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from .config import RAIZ

ETAPAS = {"1-baseline", "2-preentrenado", "3-ajuste-fino"}
PARAMS_COMUNES = {"etapa", "clahe", "flip_tta"}
PARAMS_FT = {"semilla", "lr_extractor", "lr_cabeza", "batch_size", "optimizador", "weight_decay", "scheduler",
             "epocas_max", "paciencia", "arcface_s", "arcface_m", "fp16", "clip_grad", "capas_entrenables",
             "params_entrenables"}
METRICAS_COMUNES = {"dir_validacion", "eer_validacion"}
METRICAS_ETAPA = {
    "1-baseline": {"far_validacion", "frr_rechazo", "frr_confusion", "dir_por_identidad", "rank1_cerrado"},
    "2-preentrenado": {"far_validacion", "frr_rechazo", "frr_confusion", "dir_por_identidad", "rank1_cerrado"},
    "3-ajuste-fino": {"dir_preentrenado", "mejora_dir", "mejor_epoca", "tiempo_total_s"},
}
METRICAS_DESPLEGADA = {"tau_pipeline", "far_objetivo_pipeline", "dir_pipeline_validacion", "far_pipeline_validacion",
                       "far_pipeline_ic95_sup", "far_pipeline_p975"}
METRICAS_EPOCA = {"epoca", "train_loss", "val_loss", "dir_val", "eer_val", "segundos"}
TAGS = {"integrante", "codigo_entrenamiento", "fuente", "registro", "elegida_en_etapa", "elegida_por_regla",
        "evaluada_en_prueba", "desplegada"}
_RELLENO = re.compile(r"^\s*(tbd|todo|pendiente|xx+|n/?a|\?+|<.*>|\.\.\.|placeholder|real)\s*$", re.I)


class ManifiestoInvalido(ValueError):
    pass


def _es_numero(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validar(man: dict, raiz: Path = RAIZ) -> list:
    """Devuelve la lista de avisos (no bloqueantes); lanza ManifiestoInvalido con todos los errores."""
    errores, avisos = [], []
    corridas = man.get("corridas") or []
    if not man.get("experimento"):
        errores.append("falta «experimento»")
    if not corridas:
        errores.append("el manifiesto no tiene corridas")
    nombres = [c.get("run_name") for c in corridas]
    if len(set(nombres)) != len(nombres):
        errores.append("hay run_name repetidos")
    desplegadas = [c for c in corridas if c.get("tags", {}).get("desplegada") is True]
    if len(desplegadas) != 1:
        errores.append(f"debe haber exactamente una corrida con desplegada=true (hay {len(desplegadas)})")

    for c in corridas:
        n = c.get("run_name") or "<sin nombre>"
        p, m, t = c.get("parametros", {}), c.get("metricas_finales", {}), c.get("tags", {})
        etapa = p.get("etapa")
        if etapa not in ETAPAS:
            errores.append(f"{n}: etapa «{etapa}» no válida")
            continue
        req_p = PARAMS_COMUNES | (PARAMS_FT if etapa == "3-ajuste-fino" else set())
        for k in sorted(req_p - set(p)):
            errores.append(f"{n}: falta el parámetro «{k}»")
        for k, v in p.items():
            if v is None or (isinstance(v, str) and (not v.strip() or _RELLENO.match(v))):
                errores.append(f"{n}: parámetro «{k}» vacío o de relleno ({v!r})")
        req_m = METRICAS_COMUNES | METRICAS_ETAPA[etapa]
        if t.get("desplegada") is True:
            req_m |= METRICAS_DESPLEGADA
        for k in sorted(req_m - set(m)):
            errores.append(f"{n}: falta la métrica «{k}»")
        for k, v in m.items():
            if not _es_numero(v):
                errores.append(f"{n}: la métrica «{k}» no es numérica ({v!r})")
        for k in sorted(TAGS - set(t)):
            errores.append(f"{n}: falta la etiqueta «{k}»")
        for k, v in t.items():
            if isinstance(v, str) and (not v.strip() or _RELLENO.match(v)):
                errores.append(f"{n}: etiqueta «{k}» vacía o de relleno ({v!r})")

        epocas = c.get("metricas_epoca", [])
        if etapa == "3-ajuste-fino" and not epocas:
            avisos.append(f"{n}: sin historial por época (celda 5.4); se registra solo el resultado final")
        vistas = set()
        for fila in epocas:
            faltan = METRICAS_EPOCA - set(fila)
            if faltan:
                errores.append(f"{n}: fila de época sin {sorted(faltan)}")
            if not all(_es_numero(v) for v in fila.values()):
                errores.append(f"{n}: fila de época {fila.get('epoca')} con valores no numéricos")
            if fila.get("epoca") in vistas:
                errores.append(f"{n}: época {fila.get('epoca')} repetida")
            vistas.add(fila.get("epoca"))
        if epocas and "mejor_epoca" in m:
            mejor = max(epocas, key=lambda f: (f["dir_val"], -f["epoca"]))
            if int(mejor["epoca"]) != int(m["mejor_epoca"]):
                errores.append(f"{n}: el historial da la mejor época {mejor['epoca']} y mejor_epoca es {m['mejor_epoca']}")

        for clave in ("artefactos", "figuras", "modelo"):
            for ruta in c.get(clave, []):
                if not (raiz / ruta).is_file():
                    errores.append(f"{n}: no existe {clave[:-1] if clave != 'modelo' else 'archivo del modelo'} «{ruta}»")
    if errores:
        raise ManifiestoInvalido("manifiesto inválido:\n  - " + "\n  - ".join(errores))
    return avisos


def cargar(ruta: Path) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)
