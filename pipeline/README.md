# Pipeline de identificación en streaming (sección 7)

Job de streaming de la estructura del curso: **`pipeline/stream_identificacion.py`**. Guía de ejecución paso a paso y resultados de las 18 corridas en `README_seccion7.md`.

| Archivo | Función |
| :--- | :--- |
| `pipeline/stream_identificacion.py` | Job de Spark Structured Streaming: lee de Kafka (`caras`), identifica con `src/inferencia.py` (un modelo por proceso, `pandas_udf`) y escribe en Parquet (idempotente por lote) y en Kafka (`decisiones`) |
| `pipeline/productor.py` | Cámara simulada: publica imágenes JPEG de validación a una tasa fija (`--tasa-min`, `--semilla 0`) |
| `pipeline/consumidor.py` | Panel: lee `decisiones` y cuenta duplicados (entrega at-least-once) |
| `pipeline/secuencial.py` | Línea base sin Spark para el speedup |
| `pipeline/analizar.py`, `verificar_reanudacion.py` | Métricas de las 18 corridas y prueba de reanudación con checkpoint |
| `pipeline/docker-compose.yml`, `Dockerfile` | Kafka (KRaft) + Spark `local[N]` con versiones fijas |
| `pipeline/README_seccion7.md` | Ejecución paso a paso y resultados |

```bash
cd pipeline && docker compose up -d
docker compose run --rm --service-ports spark python pipeline/stream_identificacion.py --run demo --cores 2 &
docker compose run --rm productor python pipeline/productor.py --tasa-min 100 --n 300
xdg-open http://localhost:4040      # Spark UI, pestaña "Structured Streaming"
```
