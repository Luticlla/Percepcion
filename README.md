# Percepción Computacional — Garita de control de acceso con reconocimiento facial

Sistema monomodal de identificación facial 1:N en conjunto abierto para el control de acceso peatonal del campus (curso Percepción Computacional, ISIA-111). FaceNet (InceptionResnetV1) ajustado con ArcFace, detector MTCNN, galería de 158 identidades de LFW y umbral τ = 0.7610 calibrado para un FAR del 0.25 %.

| Componente | Dónde | Sección del informe |
| :--- | :--- | :--- |
| Entrenamiento, baseline y evaluación en prueba sellada | `notebooks/` (Colab, Anexo E) | 4–6 |
| Pipeline de streaming (Kafka + Spark Structured Streaming) | `pipeline/` | 7 |
| Servicio de inferencia FastAPI en Docker + garita web | `servicio/` | 8.1 |
| MLflow Tracking (8 corridas) | `tracking/` | 8.2 |
| Model Registry (versión 1 en `production`) | `tracking/`, `scripts/` | 8.3 |
| Reproducibilidad | `reproducibilidad/`, `scripts/` | 8.4 |

## Inicio rápido

Requisitos: Docker Engine con Compose ≥ 2.24 (o Docker Desktop), conexión a internet la primera vez y unos 5 GB libres. No hace falta Python.

```bash
git clone https://github.com/Luticlla/Percepcion.git
cd Percepcion
./iniciar.sh            # Windows: doble clic en iniciar.bat
```

El script:

1. descarga los datos del Release `datos-v1` (`data/fuentes.json`), verifica su SHA-256 y los descomprime;
2. comprueba el MD5 de los pesos y de la galería contra `artefactos/config.json`;
3. crea `servicio/.env` si falta (usuario `admin`, contraseña de demostración `admin123`: cámbiala ahí);
4. levanta MLflow, que la primera vez registra las 8 corridas y registra y promueve el modelo desplegado;
5. levanta el servicio, que carga la versión `production` del Model Registry;
6. abre la garita en `http://localhost:8000/ui`.

Una segunda ejecución no vuelve a descargar ni a registrar nada. Opciones: `./iniciar.sh --mlflow` (abre también MLflow en `http://localhost:5000`) y `./iniciar.sh --detener`.

## Resultados de referencia

| Qué | Comando | Esperado |
| :--- | :--- | :--- |
| Salud del servicio | `curl -s localhost:8000/health` | `"status": "ok"`, `version_modelo` `facenet-ft-seed44-ep6-tau0.7610`, `origen_modelo.modo` `registry` |
| Smoke test (13 casos) | `docker compose -f servicio/docker-compose.yml exec -T api python smoke_test.py --url http://127.0.0.1:8000 --csv /app/artefactos/validacion_consultas.csv --raiz /lfw` | 13/13 |
| Latencia (O4) | `bench_latencia.py --n 220 --calentamiento 20 --semilla 0` (ver 8.1.6) | mediana 52.72 ms, p95 63.70 ms (< 500 / < 1000 ms) |
| Evaluación del modelo desplegado en validación | `scripts/verificar_paridad.py` (ver abajo) | DIR 0.9492 (616/649), FAR 0.30 % (4/1,327) |
| Integridad de artefactos | `scripts/verificar_reproducibilidad.py --solo-artefactos` | `"ok": true` |
| Corridas en MLflow | `scripts/listar_corridas.py` | 8 corridas; semilla 44 desplegada |
| Model Registry | `scripts/resolver_modelo.py --solo-verificar` | versión 1 con alias `production` |

```bash
# Evaluación reproducible (1,976 consultas de validación, ~95 s en CPU)
docker compose -f servicio/docker-compose.yml run --rm --no-deps \
  -v "$PWD/scripts:/app/scripts:ro" -v "$PWD/servicio/resultados:/salida" api \
  python scripts/verificar_paridad.py --artefactos /app/artefactos \
    --csv /app/artefactos/validacion_consultas.csv --raiz /lfw --out /salida/paridad_validacion.json

# Comandos de MLflow y del Registry (dentro del contenedor; en zsh usa ${=MLF})
MLF="docker exec -w /app -e PYTHONPATH=/app pc-mlflow-ui"
DB="--tracking-uri sqlite:////app/tracking/mlflow.db"
$MLF python scripts/listar_corridas.py $DB
$MLF python scripts/resolver_modelo.py --solo-verificar $DB
$MLF python scripts/promover_modelo.py --version 1 --latencia-mediana-ms 600 --latencia-p95-ms 1200 $DB   # compuerta: código 1
```

## Garita y administración

- `GET /ui`: muestra solo el rostro ampliado, con contorno verde y nombre si la persona es reconocida o rojo y «No reconocido» si no. Decide por votación de 2 de las últimas 3 lecturas (una cada 0.8 s).
- Botón **Administrador**: registrar personas (5 fotos con la cámara o de 1 a 5 fotos subidas), historial de accesos con las capturas de los no reconocidos, y personas registradas con baja.
- Registrar a una persona **no modifica el modelo**: se añade su centroide (512 valores) a la lista de comparación. No se guardan sus fotos.
- Los datos de operación (accesos, personas registradas y capturas) viven en el volumen Docker `pc-datos`, nunca en el repositorio. Las capturas de no reconocidos se borran a los 30 días (`RETENCION_DIAS`).
- `GALERIA_BASE=excluir` en `servicio/.env` compara solo contra las personas registradas (modo adecuado para un campus real).

Contrato completo de la API: sección 8.1.3 del informe y `CONTRATO_inferencia.md`.

## Estructura

```text
Percepcion/
├── README.md, requirements.txt, iniciar.sh / iniciar.ps1 / iniciar.bat
├── data/            README.md (origen, licencia y obtención de los datos) y fuentes.json (Release datos-v1, SHA-256)
├── notebooks/       notebook de Colab (código y salidas de texto) y su índice
├── src/             inferencia.py (pipeline compartido) y evaluar.py (evaluación reproducible)
├── pipeline/        job de Kafka + Spark Structured Streaming (sección 7) y su guía de ejecución
├── servicio/        API FastAPI, garita, Dockerfile, compose, smoke test, benchmark y evidencias
├── tracking/        MLflow: manifiesto de corridas, contrato del Registry, registro, Dockerfile y compose
├── reproducibilidad/ semillas.json, entorno.json, requirements_entrenamiento.txt
├── scripts/         registro, promoción y resolución del modelo; verificación; empaquetado de datos; capturas
├── artefactos/      config.json (τ, versión, MD5) y validacion_consultas.csv; pesos y galería se descargan
├── figuras/         16 figuras del informe (sin las que muestran rostros de LFW)
└── Dockerfile.vercel, vercel.json, render.yaml   despliegue en la nube (Vercel; Render de respaldo)
```

## Datos y privacidad

- LFW, los pesos (`*.pt`) y la galería (`*.npz`) no se suben al repositorio: están en el Release `datos-v1` y se verifican por SHA-256 y MD5 (`data/README.md`).
- Las capturas de pantalla del repositorio solo muestran personas de LFW. Para grabar o hacer capturas con la cámara, usa fotos de LFW mostradas en un celular o una base temporal (`DB_ACCESOS=/tmp/demo/accesos.db`).
- Análisis ético y legal (Ley N.° 29733): sección 9.2 del informe.

## Desviaciones declaradas respecto de la estructura del curso

- El modelado está en **un solo notebook de Colab**; `src/` contiene el pipeline de inferencia y la evaluación del modelo desplegado, no la carga de datos ni el entrenamiento.
- El modelo desplegado es la semilla 44, época 6; las cifras de la prueba sellada (sección 6) son de la semilla 42, época 8 (sección 8.2.4).
