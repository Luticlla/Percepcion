"""Model Registry del modelo desplegado (sección 8.3): verificación, registro, promoción y resolución.

Flujo:
    corrida desplegada (8.2) --verificar(DIR, FAR del punto de operación, versión, MD5)--> versión N, alias `staging`
    versión N --promover(latencia O4 medida en el contenedor)--> alias `production`
    servicio  --resolver(models:/percepcion-facenet-ft@production)--> descarga modelo/, verifica MD5 y carga

Los criterios están en tracking/registry_contrato.json: ningún paso se decide a mano. MLflow 3 reemplaza los
stages (Staging/Production, obsoletos) por alias de versión; aquí se usan los alias `staging` y `production`.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import Optional, Tuple

import mlflow
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from .config import CONTRATO, EXPERIMENTO


class CriterioNoCumplido(RuntimeError):
    pass


def cargar_contrato(ruta: Optional[str] = None) -> dict:
    with open(ruta or CONTRATO, encoding="utf-8") as f:
        return json.load(f)


def md5(ruta: Path) -> str:
    h = hashlib.md5()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def verificar_directorio(directorio: Path, contrato: dict) -> dict:
    """Comprueba que estén los artefactos del contrato y que los MD5 coincidan con config.json."""
    directorio = Path(directorio)
    faltan = [a for a in contrato["artefactos"] if not (directorio / a).is_file()]
    if faltan:
        raise CriterioNoCumplido(f"faltan artefactos en {directorio}: {faltan}")
    cfg = json.loads((directorio / "config.json").read_text(encoding="utf-8"))
    for nombre, esperado in cfg.get("md5", {}).items():
        calculado = md5(directorio / nombre)
        if calculado != esperado:
            raise CriterioNoCumplido(f"MD5 de {nombre} no coincide con config.json ({calculado} != {esperado})")
    return cfg


# ---------------------------------------------------------------------------- registro
def corrida_desplegada(cliente: MlflowClient, experimento: str = EXPERIMENTO):
    exp = cliente.get_experiment_by_name(experimento)
    if exp is None:
        raise CriterioNoCumplido(f"no existe el experimento «{experimento}»; registra primero las corridas (8.2)")
    runs = cliente.search_runs([exp.experiment_id], filter_string="tags.desplegada = 'true'")
    if len(runs) != 1:
        raise CriterioNoCumplido(f"se esperaba una corrida con desplegada=true y hay {len(runs)}")
    return runs[0]


def verificar_corrida(cliente: MlflowClient, run, contrato: dict) -> dict:
    """Criterios de entrada a `staging`: DIR de selección, FAR del punto de operación, versión y MD5."""
    c, m = contrato["criterios"], run.data.metrics
    errores = []
    for clave in ("dir_validacion", "far_pipeline_ic95_sup", "far_pipeline_p975"):
        if clave not in m:
            errores.append(f"la corrida no tiene la métrica {clave}")
    if not errores:
        if m["dir_validacion"] < c["dir_validacion_min"]:
            errores.append(f"DIR de validación {m['dir_validacion']:.4f} < {c['dir_validacion_min']}")
        if m["far_pipeline_ic95_sup"] > c["far_pipeline_ic95_sup_max"]:
            errores.append(f"FAR IC95 sup {m['far_pipeline_ic95_sup']:.4f} > {c['far_pipeline_ic95_sup_max']}")
        if m["far_pipeline_p975"] > c["far_pipeline_p975_max"]:
            errores.append(f"FAR p97.5 fuera de muestra {m['far_pipeline_p975']:.4f} > {c['far_pipeline_p975_max']}")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            local = Path(mlflow.artifacts.download_artifacts(run_id=run.info.run_id, artifact_path="modelo",
                                                            dst_path=tmp))
            cfg = verificar_directorio(local, contrato)
            if cfg.get("version") != c["version_esperada"]:
                errores.append(f"versión {cfg.get('version')} distinta de la esperada {c['version_esperada']}")
        except (CriterioNoCumplido, MlflowException, OSError) as e:
            errores.append(str(e))
            cfg = {}
    if errores:
        raise CriterioNoCumplido("la corrida no cumple el contrato: " + "; ".join(errores))
    return {"run_id": run.info.run_id, "run_name": run.data.tags.get("mlflow.runName"),
            "dir_validacion": m["dir_validacion"], "far_ic95_sup": m["far_pipeline_ic95_sup"],
            "far_p975": m["far_pipeline_p975"], "version_modelo": cfg.get("version")}


def registrar_version(cliente: MlflowClient, run, contrato: dict) -> str:
    """Crea (o reutiliza) la versión del modelo con la carpeta modelo/ de la corrida y le pone `staging`."""
    nombre = contrato["modelo"]
    try:
        cliente.get_registered_model(nombre)
    except MlflowException:
        cliente.create_registered_model(nombre, description="FaceNet (InceptionResnetV1) ajustado con ArcFace + "
                                        "galería de 158 centroides + τ del pipeline. Sección 8.3 del informe.")
    fuente = f"{run.info.artifact_uri}/modelo"
    for mv in cliente.search_model_versions(f"name='{nombre}'"):
        if mv.run_id == run.info.run_id and mv.source == fuente:
            version = mv.version
            break
    else:
        version = cliente.create_model_version(nombre, source=fuente, run_id=run.info.run_id,
                                               tags={"version_modelo": contrato["criterios"]["version_esperada"]},
                                               description=f"Corrida {run.data.tags.get('mlflow.runName')}").version
    cliente.set_registered_model_alias(nombre, contrato["alias_inicial"], version)
    return str(version)


# ---------------------------------------------------------------------------- promoción
def evaluar_promocion(contrato: dict, latencia_mediana_ms: Optional[float], latencia_p95_ms: float) -> list:
    c = contrato["criterios"]
    errores = []
    if latencia_mediana_ms is None:
        errores.append("falta la latencia mediana medida en el contenedor (--latencia-mediana-ms)")
    elif latencia_mediana_ms > c["latencia_mediana_max_ms"]:
        errores.append(f"latencia mediana ({float(latencia_mediana_ms):.1f} ms) excede el umbral O4 "
                       f"({float(c['latencia_mediana_max_ms']):.1f} ms)")
    if latencia_p95_ms > c["latencia_p95_max_ms"]:
        errores.append(f"latencia p95 ({float(latencia_p95_ms):.1f} ms) excede el umbral O4 "
                       f"({float(c['latencia_p95_max_ms']):.1f} ms)")
    return errores


def asignar_alias(cliente: MlflowClient, nombre: str, alias: str, version: str) -> None:
    cliente.get_model_version(nombre, str(version))          # falla si la versión no existe
    cliente.set_registered_model_alias(nombre, alias, str(version))


# ---------------------------------------------------------------------------- resolución (servicio)
def _partir_uri(uri: str) -> Tuple[str, str]:
    if not uri.startswith("models:/") or "@" not in uri:
        raise ValueError(f"URI no soportada: {uri} (se espera models:/<nombre>@<alias>)")
    nombre, alias = uri[len("models:/"):].split("@", 1)
    return nombre, alias


def version_por_alias(uri: str, cliente: Optional[MlflowClient] = None):
    nombre, alias = _partir_uri(uri)
    cliente = cliente or MlflowClient()
    return cliente.get_model_version_by_alias(nombre, alias)


def resolver(uri: str, destino: str, contrato: Optional[dict] = None) -> Tuple[str, dict]:
    """Descarga la carpeta modelo/ de la versión con ese alias a `destino`, verifica MD5 y devuelve la ruta.
    Si algo falla se borra la descarga y se lanza la excepción: el servicio no arranca (sin recaída silenciosa)."""
    contrato = contrato or cargar_contrato()
    mv = version_por_alias(uri)
    destino_p = Path(destino)
    destino_p.mkdir(parents=True, exist_ok=True)
    for viejo in destino_p.iterdir():                    # el volumen se reutiliza entre arranques
        shutil.rmtree(viejo) if viejo.is_dir() else viejo.unlink()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(mlflow.artifacts.download_artifacts(artifact_uri=mv.source, dst_path=tmp))
            for archivo in local.iterdir():
                shutil.copy2(archivo, destino_p / archivo.name)
        verificar_directorio(destino_p, contrato)
    except Exception:
        for viejo in destino_p.iterdir():
            shutil.rmtree(viejo) if viejo.is_dir() else viejo.unlink()
        raise
    return str(destino_p), {"version": str(mv.version), "run_id": mv.run_id, "source": mv.source}
