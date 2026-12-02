"""Revisa la prueba de caída y reanudación: pérdidas, duplicados en Parquet y lotes reprocesados.
  python pipeline/verificar_reanudacion.py --run ckpt_r1 --n 300"""
import argparse, glob, json
import pandas as pd
ap = argparse.ArgumentParser(); ap.add_argument('--run', required=True); ap.add_argument('--n', type=int, default=300)
ap.add_argument('--calentamiento', type=int, default=16)
a = ap.parse_args()
fs = glob.glob(f'/rapido/salida/{a.run}/decisiones/lote_*')
d = pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True)
esperadas = {f'w{k:06d}' for k in range(a.calentamiento)} | {f'q{k:06d}' for k in range(a.n)}
vistas = set(d.clave.str.split('|').str[0])
L = [json.loads(l) for l in open(f'/datos/salida/{a.run}/lotes.jsonl')]
ids = pd.Series([l['lote'] for l in L])
rep = sorted(ids[ids.duplicated()].unique().tolist())
res = {'carpetas_lote': len(fs), 'filas_parquet': len(d), 'claves_distintas': d.clave.nunique(),
       'duplicadas_en_parquet': int(len(d) - d.clave.nunique()), 'esperadas': len(esperadas),
       'perdidas': len(esperadas - vistas), 'lotes_procesados_dos_veces': rep}
print(json.dumps(res, indent=1))
json.dump(res, open(f'/datos/salida/{a.run}/reanudacion.json', 'w'), indent=1)
