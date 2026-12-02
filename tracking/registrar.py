"""Registro retroactivo de las corridas en MLflow Tracking a partir de tracking/experimentos.json (sección 8.2.6).

El entrenamiento se hizo en Colab sin MLflow; aquí se registran después, con las cifras que imprimió el notebook y
las que reporta el informe. Cada corrida lleva la etiqueta `fuente` (tabla, sección o celda) y `registro`.
Es idempotente: una corrida cuyo run_name ya existe en el experimento no se vuelve a registrar.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import mlflow
from mlflow.tracking import MlflowClient

from .config import DIR_MLRUNS, RAIZ


def commit_hash() -> str:
    """Commit del repositorio al registrar (GIT_COMMIT lo pasa iniciar.sh al contenedor, que no tiene git)."""
    entorno = os.environ.get("GIT_COMMIT")
    if entorno and entorno != "desconocido":
        return entorno
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ, text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:
        return entorno or "desconocido"


def crear_experimento(nombre: str) -> str:
    """Id del experimento; lo crea con los artefactos en mlruns/<id> (carpeta montada en los dos contenedores)."""
    exp = mlflow.get_experiment_by_name(nombre)
    if exp is not None:
        return exp.experiment_id
    DIR_MLRUNS.mkdir(parents=True, exist_ok=True)
    # el id del primer experimento creado por el usuario en un almacén nuevo es "1"
    siguiente = str(len(MlflowClient().search_experiments(view_type=3)))
    return mlflow.create_experiment(nombre, artifact_location=(DIR_MLRUNS / siguiente).as_posix())


def _texto(v) -> str:
    return ("true" if v else "false") if isinstance(v, bool) else str(v)


def registrar_corrida(run: dict) -> str:
    with mlflow.start_run(run_name=run["run_name"]) as activo:
        mlflow.log_params({k: _texto(v) for k, v in run["parametros"].items()})
        tags = {k: _texto(v) for k, v in run.get("tags", {}).items()}
        tags.setdefault("commit", commit_hash())          # git rev-parse --short HEAD
        for clave, valor in tags.items():
            mlflow.set_tag(clave, valor)
        for fila in run["metricas_epoca"]:                 # historial de la celda 5.4, una fila por época
            mlflow.log_metrics({k: v for k, v in fila.items() if k != "epoca"}, step=int(fila["epoca"]))
        mlflow.log_metrics(run["metricas_finales"])
        for ruta in run.get("artefactos", []):             # pesos, galería, config.json
            mlflow.log_artifact(str(RAIZ / ruta), artifact_path="artefactos")
        for ruta in run.get("modelo", []):                 # carpeta que versiona el Model Registry (8.3)
            mlflow.log_artifact(str(RAIZ / ruta), artifact_path="modelo")
        for ruta in run.get("figuras", []):                # B14, B16, B17, Figura 3
            mlflow.log_artifact(str(RAIZ / ruta), artifact_path="figuras")
        historial = RAIZ / "tracking" / "figuras" / "historial_entrenamiento_5_4.txt"
        if run["parametros"].get("etapa") == "3-ajuste-fino" and historial.is_file():
            mlflow.log_artifact(str(historial), artifact_path="figuras")
        return activo.info.run_id


def registrar_todo(man: dict) -> dict:
    """Registra las corridas que falten. Devuelve {run_name: run_id}."""
    exp_id = crear_experimento(man["experimento"])
    mlflow.set_experiment(experiment_id=exp_id)
    existentes = {r.data.tags.get("mlflow.runName"): r.info.run_id
                  for r in MlflowClient().search_runs([exp_id], max_results=1000)}
    ids = {}
    for run in man["corridas"]:
        nombre = run["run_name"]
        if nombre in existentes:
            ids[nombre] = existentes[nombre]
            print(f"  ya registrada: {nombre} (id={existentes[nombre]})")
            continue
        ids[nombre] = registrar_corrida(run)
        print(f"  registrada: {nombre} (id={ids[nombre]})")
    return ids
