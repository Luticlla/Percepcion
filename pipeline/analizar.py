"""Resume una corrida: latencia extremo a extremo, tiempo por consulta, throughput, atraso y DIR/FAR.
  python pipeline/analizar.py --run v100_c2"""
import argparse, glob, json
import numpy as np, pandas as pd

ap = argparse.ArgumentParser(); ap.add_argument('--run', required=True); ap.add_argument('--base', default='/datos'); ap.add_argument('--rapido', default='/rapido')
a = ap.parse_args(); SAL = f'{a.base}/salida/{a.run}'
d = pd.concat([pd.read_parquet(f) for f in glob.glob(f"{a.rapido}/salida/{a.run}/decisiones/lote_*")], ignore_index=True)
L = pd.read_json(f'{SAL}/lotes.jsonl', lines=True)
d = d.drop_duplicates('clave')
cal = d.clave.str.startswith('w')
limpios = (d.assign(c=cal).groupby('lote').c.sum() == 0)
L = L[L.lote.isin(limpios[limpios].index)]
print(f"(excluidos {int(cal.sum())} mensajes de calentamiento; lotes sin calentamiento: {len(L)})")
d = d[~cal]
d.drop(columns=['particion', 'desplazamiento'], errors='ignore').to_csv(f'{SAL}/filas.csv', index=False)
if len(d) == 0:
    raise SystemExit('Sin consultas reales procesadas (solo calentamiento): Spark se detuvo antes de recibir la carga.')
print(f'== {a.run}: {len(d)} consultas distintas en {len(L)} lotes')
print(f"e2e (Kafka->decisión) ms: mediana {d.e2e_ms.median():.0f} | p95 {d.e2e_ms.quantile(.95):.0f} | máx {d.e2e_ms.max():.0f}")
print(f"detección ms (mediana) {d.t_det_ms.median():.1f} | embedding ms (mediana) {d.t_emb_ms.median():.1f} | workers distintos {d.worker_pid.nunique()}")
print(f"tiempo de inferencia por consulta (lote, s): mediana {L.s_por_consulta.median():.3f} | p95 {L.s_por_consulta.quantile(.95):.3f}")
dur = (d.t_fin_ms.max() - d.t_kafka_ms.min()) / 1000
print(f"throughput sostenido: {60 * len(d) / dur:.1f} consultas/min (de primer envío a última decisión, {dur:.0f} s)")
try:
    P = pd.read_json(f'{SAL}/progreso.jsonl', lines=True)
    print(f"atraso (mensajes) máx {P.atraso_mensajes.max()} | al final {P.atraso_mensajes.iloc[-1]}")
except Exception:
    pass
partes = d.clave.str.split('|', expand=True); d['real'] = partes[1]; d['reg'] = partes[2].astype(int)
r, u = d[d.reg == 1], d[d.reg == 0]
print(f"sin rostro {(d.estado == 'sin_rostro').sum()} | DIR {((r.estado == 'identificado') & (r.identidad == r.real)).mean():.4f} ({len(r)} reg.) "
      f"| FAR {(u.estado == 'identificado').mean():.4%} ({len(u)} desc.)  [solo comparable con 5.8-b si se enviaron las 1976]")
