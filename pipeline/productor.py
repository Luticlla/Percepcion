"""Productor: publica imágenes de validación en el tópico 'caras' a una tasa controlada (consultas/min).
Clave = "qNNNNNN|identidad_real|registrado" (solo para evaluar; el sistema decide con la imagen).
Valor = bytes JPEG. La marca de tiempo del mensaje (Kafka timestamp) es el instante de envío.
Ejemplos (dentro del contenedor):
  python pipeline/productor.py --tasa-min 100 --n 600          # V
  python pipeline/productor.py --tasa-min 10  --n 120          # V/10
  python pipeline/productor.py --tasa-min 500 --n 1500         # 5V (estrés)
  python pipeline/productor.py --rafaga --n 1976               # sin pausas (prueba de lag)"""
import argparse, os, random, time
import pandas as pd
from confluent_kafka import Producer

ap = argparse.ArgumentParser()
ap.add_argument('--csv', default='/app/artefactos/validacion_consultas.csv')
ap.add_argument('--raiz', default='/lfw')
ap.add_argument('--bootstrap', default='kafka:9093')
ap.add_argument('--topico', default='caras')
ap.add_argument('--tasa-min', type=float, default=100.0, help='consultas por minuto')
ap.add_argument('--n', type=int, default=600)
ap.add_argument('--rafaga', action='store_true', help='enviar sin pausas')
ap.add_argument('--semilla', type=int, default=0)
ap.add_argument('--prefijo', default='q', help="'w' = calentamiento (el análisis lo excluye)")
a = ap.parse_args()

df = pd.read_csv(a.csv)
rng = random.Random(a.semilla)
idx = [rng.randrange(len(df)) for _ in range(a.n)] if a.n > len(df) else rng.sample(range(len(df)), a.n)
# las imágenes se cargan ANTES de empezar: el disco no debe distorsionar la tasa de envío
carga = []
for k, i in enumerate(idx):
    r = df.iloc[i]
    ruta = os.path.join(a.raiz, r['identidad'], os.path.basename(r['ruta']))
    with open(ruta, 'rb') as f:
        carga.append((f"{a.prefijo}{k:06d}|{r['identidad']}|{int(r['registrado'])}", f.read()))
print(f'{len(carga)} imágenes cargadas ({sum(len(b) for _, b in carga) / 1e6:.1f} MB). Enviando a {a.tasa_min if not a.rafaga else "ráfaga"}...')

p = Producer({'bootstrap.servers': a.bootstrap, 'linger.ms': 5, 'acks': 'all'})
paso = 60.0 / a.tasa_min
t0 = time.perf_counter()
for k, (clave, img) in enumerate(carga):
    if not a.rafaga:
        espera = t0 + k * paso - time.perf_counter()
        if espera > 0:
            time.sleep(espera)
    p.produce(a.topico, key=clave, value=img)
    p.poll(0)
p.flush()
dur = time.perf_counter() - t0
print(f'Enviadas {len(carga)} en {dur:.1f} s = {60 * len(carga) / dur:.1f} consultas/min (objetivo: '
      f'{"ráfaga" if a.rafaga else a.tasa_min}).')
