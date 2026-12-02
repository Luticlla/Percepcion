"""Línea base SECUENCIAL (sin Spark ni Kafka): las mismas 600 imágenes de la ráfaga del speedup,
una por una, con src/inferencia.py en un solo proceso. Sirve para ubicar el punto de cruce (7.4).
  python pipeline/secuencial.py --hilos 1 --etiqueta h1_r1"""
import argparse, json, os, random, time
import numpy as np, pandas as pd, torch, cv2
from src.inferencia import Identificador

ap = argparse.ArgumentParser()
ap.add_argument('--csv', default='/app/artefactos/validacion_consultas.csv'); ap.add_argument('--raiz', default='/lfw')
ap.add_argument('--n', type=int, default=600); ap.add_argument('--semilla', type=int, default=0)
ap.add_argument('--hilos', type=int, default=1, help='hilos de torch (paralelismo interno, sin Spark)')
ap.add_argument('--etiqueta', required=True)
a = ap.parse_args()
torch.set_num_threads(a.hilos); cv2.setNumThreads(1)
df = pd.read_csv(a.csv); rng = random.Random(a.semilla)
idx = rng.sample(range(len(df)), a.n)                       # mismo muestreo que productor.py
imgs = []
for i in idx:
    r = df.iloc[i]
    with open(os.path.join(a.raiz, r['identidad'], os.path.basename(r['ruta'])), 'rb') as f:
        imgs.append(f.read())
t0 = time.perf_counter(); idf = Identificador(os.environ.get('ARTEFACTOS', '/app/artefactos')); carga = time.perf_counter() - t0
for b in imgs[:16]:                                         # calentamiento, igual que en Spark
    idf.identificar(b)
t = []; t0 = time.perf_counter()
for b in imgs:
    s = time.perf_counter(); idf.identificar(b); t.append(time.perf_counter() - s)
tot = time.perf_counter() - t0
res = {'etiqueta': a.etiqueta, 'hilos': a.hilos, 'n': a.n, 'total_s': tot, 'consultas_min': 60 * a.n / tot,
       'ms_mediana': 1000 * float(np.median(t)), 'ms_p95': 1000 * float(np.percentile(t, 95)), 'carga_modelo_s': carga}
os.makedirs('/datos/salida/secuencial', exist_ok=True)
json.dump(res, open(f'/datos/salida/secuencial/{a.etiqueta}.json', 'w'), indent=1)
print(json.dumps(res))
