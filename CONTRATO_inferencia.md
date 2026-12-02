# Contrato del módulo de inferencia (`src/inferencia.py`)

Compartido por la sección 7 (Kafka + Spark) y la sección 8 (FastAPI + Docker + MLflow). Nadie lo modifica sin avisar: si cambia, cambian las cifras de ambas secciones.

## Uso
```python
from src.inferencia import Identificador
idf = Identificador("./artefactos", device="cpu")   # UNA vez por proceso
r = idf.identificar(bytes_jpeg)                      # -> Resultado
rs = idf.identificar_lote([b1, b2, ...])             # -> list[Resultado] (Spark)
r.a_dict()
```
`Resultado`: `estado` (identificado | desconocido | sin_rostro | imagen_invalida), `identidad`, `similitud`, `mejor_candidato`, `n_caras`, `t_deteccion_ms`, `t_embedding_ms`, `t_total_ms`, `tau`, `version_modelo`, `caja` (`[x1, y1, x2, y2]` del rostro evaluado, `null` sin rostro; sección 8.1).

`Resultado.embedding` (diciembre 2026): vector L2 de 512 del rostro evaluado (solo en `identificar`, `None` en el lote y sin rostro). Lo usa el anti-duplicados de la garita (`servicio/app/ingresos.py`) y **no** sale en `a_dict()`: la API, Spark y el smoke test no cambian.

Galería en caliente (garita, 8.1.8): `idf.agregar_identidad(nombre, centroide)` / `idf.quitar_identidad(nombre)` añaden o quitan centroides de personas registradas; `idf.configurar_galeria_base(False)` compara solo contra ellas (`GALERIA_BASE=excluir`). La red, τ y la galería base no cambian.

## Reglas
- τ no se pasa por parámetro: sale de `artefactos/config.json` (0.7610, congelado). No se reajusta.
- Cada respuesta/decisión debe registrar `version_modelo` (trazabilidad, 8.4).
- Las latencias de la sección 8 se miden **dentro del contenedor**, ≥100 llamadas, mediana y p95, descartando las de calentamiento.
- Entrada: bytes de JPEG/PNG. Salida de la API: solo la decisión y metadatos; no se guardan imágenes (Ley 29733).

## Sección 8 (quien la tome) entrega
1. `Dockerfile` con versiones fijas (torch 2.2.x, facenet-pytorch 2.6.0, numpy<2, Pillow 10.2, opencv-python-headless).
2. `app.py` FastAPI: `POST /predict` (archivo) y `GET /health` (usa `idf.info()`).
3. Medición de latencia en contenedor y MLflow (parámetros, métricas, artefactos, Registry).
4. Antes de medir: `python scripts/verificar_paridad.py ...` debe reproducir DIR ≈ 0.946 y FAR ≈ 0.25 % en validación.

## Dependencias de versiones
`facenet-pytorch 2.6.0` exige `torch>=2.2,<2.3`, `numpy<2`, `Pillow>=10.2,<10.3`. Spark (sección 7) corre en su propio contenedor con esas mismas versiones en los workers.
