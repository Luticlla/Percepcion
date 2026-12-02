# Sección 7 — Streaming con Kafka + Spark (guía de ejecución)

Flujo: `productor` → Kafka `caras` → Spark Structured Streaming (MTCNN + FaceNet, `src/inferencia.py`) → Kafka `decisiones` + Parquet de auditoría → `consumidor` (panel).

## 0. Limitar recursos de Docker (una vez)
Crea `C:\Users\AMD\.wslconfig` con:
```
[wsl2]
processors=6
memory=8GB
swap=2GB
```
Luego `wsl --shutdown` y reabre Docker Desktop. Presupuesto: Kafka 1 CPU/1 GB, Spark hasta 4 CPU/5 GB (cada worker de Python carga torch + modelo, ~0.7–1 GB), productor 1 CPU/1 GB.

## 1. Construir y levantar Kafka
```powershell
cd C:\Users\AMD\Documents\PROYECTOS\PC_RP\pipeline
docker compose build spark          # 5–15 min la primera vez
docker compose up -d                # kafka + creación de tópicos
docker compose logs topicos         # debe listar: caras, decisiones
```

## 2. Prueba de humo (20 imágenes)
Terminal A (Spark, 2 núcleos):
```powershell
$env:SPARK_CORES=2
docker compose run --rm spark python pipeline/stream_identificacion.py --run humo --cores 2 --total 20
```
Terminal B (cuando A muestre el stream arrancado, ~1 min la primera vez por la descarga de JAR):
```powershell
docker compose run --rm productor python pipeline/productor.py --tasa-min 100 --n 20
```
Luego:
```powershell
docker compose run --rm herramientas python pipeline/consumidor.py --ocioso-s 15
docker compose run --rm herramientas python pipeline/analizar.py --run humo
```
Esperado: 20 decisiones, 0 duplicados, `workers distintos` ≤ 2. Spark UI en http://localhost:4040 mientras corre.

## 3. Experimentos (no escribir conclusiones antes de medirlos)
Antes de CADA corrida: `.\nueva_corrida.ps1` (tópicos vacíos). Arrancar primero Spark y después el productor.
Calentamiento (obligatorio): cuando Spark ya esté esperando datos, envía primero 16 mensajes de calentamiento y espera ~20 s a que se procesen (cada worker carga el modelo en su primer lote; en la prueba de humo eso inflaba la latencia a 12 s):
```powershell
docker compose run --rm productor python pipeline/productor.py --prefijo w --rafaga --n 16
```
`--total` debe contarlos (p. ej. 60 + 16). `analizar.py` los excluye. Revisa `datos\cargas_modelo.log`: debe haber **una** carga por proceso (pid) por corrida.

| Corrida | Spark | Productor | Propósito |
|---|---|---|---|
| `v10_c2` | `--run v10_c2 --cores 2 --total 60` | `--tasa-min 10 --n 60` | H2: carga V/10 |
| `v100_c2` | `--run v100_c2 --cores 2 --total 300` | `--tasa-min 100 --n 300` | H2: carga V |
| `v500_c2` | `--run v500_c2 --cores 2 --total 1000` | `--tasa-min 500 --n 1000` | estrés 5V: ¿crece el atraso? |
| `sp_c1`, `sp_c2`, `sp_c4` | `--cores 1/2/4 --total 600` (y `$env:SPARK_CORES` igual) | `--rafaga --n 600` | speedup 1/2/4 núcleos |
| `ckpt` | `--run ckpt` con corte (Ctrl+C) y reinicio | `--tasa-min 100 --n 300` | recuperación desde checkpoint, sin duplicados en Parquet |

H2 (tabla 2): tiempo de inferencia por consulta (`s_por_consulta`, mediana) con V frente a V/10; criterio ≤ +20 %. `analizar.py` lo imprime. Repetir cada corrida ≥ 3 veces y reportar mediana y rango.

## 4. Qué se puede y qué no afirmar
- La latencia e2e incluye la espera del micro-lote (disparo de 2 s) y la cola; no es la latencia del servicio de la sección 8.
- LFW ya está alineado y detectable por construcción: el streaming mide infraestructura, no la tasa de detección en cámara.
- En `identificar_lote` el embedding se reparte entre las imágenes del lote: `t_emb_ms` es un promedio por lote.
- Garantías: Parquet idempotente por `lote_{id}`; Kafka at-least-once (el consumidor cuenta duplicados). No afirmar "exactly-once de extremo a extremo".
