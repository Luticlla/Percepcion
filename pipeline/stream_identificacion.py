"""Spark Structured Streaming: Kafka('caras') -> identificación (MTCNN + FaceNet, src/inferencia.py)
-> Kafka('decisiones') + Parquet de auditoría + métricas (lotes.jsonl, progreso.jsonl).

Decisiones de diseño (para la sustentación):
 * El modelo se carga UNA vez por proceso Python worker (singleton perezoso), no por fila ni por lote.
 * torch/cv2 usan 1 hilo por worker: el paralelismo viene de Spark (tareas = particiones de Kafka),
   así el experimento de 1/2/4 núcleos mide a Spark y no a los hilos internos de torch.
 * foreachBatch con persist(): la inferencia se calcula UNA vez y se escribe en dos destinos.
   Dos writeStream separados la ejecutarían dos veces.
 * Garantías (doc. de Spark 4.0): foreachBatch es 'at-least-once' por defecto; el destino Parquet se
   vuelve idempotente escribiendo en una carpeta por batch_id con overwrite; el sumidero Kafka es
   'at-least-once' (puede duplicar) -> el consumidor cuenta duplicados por clave.
 * maxOffsetsPerTrigger limita lo que entra por micro-lote: sin él, tras una pausa un solo lote
   absorbería todo el atraso y la latencia del lote se dispararía."""
import argparse, json, os, threading, time
import pandas as pd
from pyspark.sql import SparkSession, functions as F, types as T
from pyspark.sql.functions import pandas_udf

ap = argparse.ArgumentParser()
ap.add_argument('--run', required=True, help='nombre de la corrida (carpeta de salida y checkpoint)')
ap.add_argument('--cores', type=int, default=2, help='local[N]; debe coincidir con SPARK_CORES de compose')
ap.add_argument('--max-offsets', type=int, default=32, help='maxOffsetsPerTrigger')
ap.add_argument('--trigger-s', type=float, default=2.0)
ap.add_argument('--empezar', default='earliest', choices=['earliest', 'latest'])
ap.add_argument('--total', type=int, default=0, help='parar al procesar este número de consultas (0 = no)')
ap.add_argument('--ocioso-s', type=float, default=30.0, help='parar tras estos segundos sin datos nuevos')
ap.add_argument('--bootstrap', default='kafka:9093')
ap.add_argument('--entrada', default='caras')
ap.add_argument('--salida-topico', default='decisiones')
ap.add_argument('--base', default='/datos', help='métricas (visibles en Windows)')
ap.add_argument('--rapido', default='/rapido', help='Parquet y checkpoint (volumen Docker)')
a = ap.parse_args()

SAL = f'{a.base}/salida/{a.run}'; PQ = f'{a.rapido}/salida/{a.run}'; CKPT = f'{a.rapido}/ckpt/{a.run}'
os.makedirs(SAL, exist_ok=True)
os.environ['RUN_ID'] = a.run; os.environ['LOG_CARGAS'] = f'{a.base}/cargas_modelo.log'

ESQ = T.StructType([
    T.StructField('estado', T.StringType()), T.StructField('identidad', T.StringType()),
    T.StructField('similitud', T.DoubleType()), T.StructField('mejor_candidato', T.StringType()),
    T.StructField('n_caras', T.IntegerType()), T.StructField('t_det_ms', T.DoubleType()),
    T.StructField('t_emb_ms', T.DoubleType()), T.StructField('version_modelo', T.StringType()),
    T.StructField('worker_pid', T.IntegerType())])

def _modelo():
    """Instancia compartida por proceso worker (src.inferencia.identificador_compartido)."""
    import torch, cv2
    torch.set_num_threads(int(os.environ.get('TORCH_THREADS', '1'))); cv2.setNumThreads(1)
    from src.inferencia import identificador_compartido
    return identificador_compartido(os.environ.get('ARTEFACTOS', '/app/artefactos'), 'cpu')

@pandas_udf(ESQ)
def identificar_udf(imgs: pd.Series) -> pd.DataFrame:
    rs = _modelo().identificar_lote([bytes(v) for v in imgs])
    pid = os.getpid()
    return pd.DataFrame({
        'estado': [r.estado for r in rs], 'identidad': [r.identidad for r in rs],
        'similitud': [r.similitud for r in rs], 'mejor_candidato': [r.mejor_candidato for r in rs],
        'n_caras': [r.n_caras for r in rs], 't_det_ms': [r.t_deteccion_ms for r in rs],
        't_emb_ms': [r.t_embedding_ms for r in rs], 'version_modelo': [r.version_modelo for r in rs],
        'worker_pid': [pid] * len(rs)})

spark = (SparkSession.builder.appName(f'identificacion-{a.run}').master(f'local[{a.cores}]')
         .config('spark.sql.execution.arrow.maxRecordsPerBatch', '16')
         .config('spark.sql.shuffle.partitions', '4').getOrCreate())
spark.sparkContext.setLogLevel('WARN')

fuente = (spark.readStream.format('kafka').option('kafka.bootstrap.servers', a.bootstrap)
          .option('subscribe', a.entrada).option('startingOffsets', a.empezar)
          .option('maxOffsetsPerTrigger', a.max_offsets).option('failOnDataLoss', 'false').load())
base = fuente.select(F.col('key').cast('string').alias('clave'), F.col('value').alias('img'),
                     (F.col('timestamp').cast('double') * 1000).cast('long').alias('t_kafka_ms'),
                     F.col('partition').alias('particion'), F.col('offset').alias('desplazamiento'))
dec = base.withColumn('r', identificar_udf(F.col('img'))).drop('img').select('*', 'r.*').drop('r')

est = {'filas': 0, 'ultimo': time.time()}
def jl(nombre, obj):
    with open(f'{SAL}/{nombre}', 'a') as f:
        f.write(json.dumps(obj, default=str) + '\n')

def proc(bdf, bid):
    t0 = time.time()
    bdf = bdf.persist()
    n = bdf.count()                      # fuerza la inferencia (una sola vez)
    if n == 0:
        bdf.unpersist(); return
    t1 = time.time(); t_fin_ms = int(t1 * 1000)
    out = (bdf.withColumn('t_fin_ms', F.lit(t_fin_ms)).withColumn('e2e_ms', F.lit(t_fin_ms) - F.col('t_kafka_ms'))
              .withColumn('lote', F.lit(int(bid))))
    out.write.mode('overwrite').parquet(f'{PQ}/decisiones/lote_{int(bid)}')       # idempotente por lote
    t_pq = time.time()
    (out.select(F.col('clave').alias('key'),
                F.to_json(F.struct('clave', 'estado', 'identidad', 'similitud', 'mejor_candidato',
                                   't_kafka_ms', 't_fin_ms', 'e2e_ms', 'version_modelo')).alias('value'))
        .write.format('kafka').option('kafka.bootstrap.servers', a.bootstrap)
        .option('topic', a.salida_topico).save())                                  # at-least-once
    t2 = time.time()
    jl('lotes.jsonl', {'lote': int(bid), 'n': n, 't_ini': t0, 't_inferencia_s': t1 - t0,
                       't_escritura_s': t2 - t1, 't_parquet_s': t_pq - t1, 't_kafka_s': t2 - t_pq, 't_lote_s': t2 - t0,
                       's_por_consulta': (t1 - t0) / n, 'cores': a.cores, 'max_offsets': a.max_offsets})
    est['filas'] += n; est['ultimo'] = time.time()
    bdf.unpersist()

q = (dec.writeStream.foreachBatch(proc).option('checkpointLocation', CKPT)
        .trigger(processingTime=f'{a.trigger_s} seconds').start())

def atraso(p):
    try:
        s = p['sources'][0]
        fin, ult = (json.loads(x) if isinstance(x, str) else x for x in (s['endOffset'], s['latestOffset']))
        return sum(int(ult[t][k]) - int(fin[t][k]) for t in ult for k in ult[t])
    except Exception:
        return None

def vigilar():
    while q.isActive:
        time.sleep(2)
        p = q.lastProgress
        if p:
            jl('progreso.jsonl', {'t': time.time(), 'lote': p.get('batchId'), 'filas': p.get('numInputRows'),
                                  'entran_por_s': p.get('inputRowsPerSecond'),
                                  'procesa_por_s': p.get('processedRowsPerSecond'),
                                  'duracion_ms': p.get('durationMs'), 'atraso_mensajes': atraso(p),
                                  'fuentes': p.get('sources')})
        if a.total and est['filas'] >= a.total:
            q.stop(); break
        if est['filas'] > 0 and time.time() - est['ultimo'] > a.ocioso_s:
            q.stop(); break
threading.Thread(target=vigilar, daemon=True).start()
q.awaitTermination()
print(f"Corrida '{a.run}' terminada: {est['filas']} consultas procesadas. Salida: {SAL}")
