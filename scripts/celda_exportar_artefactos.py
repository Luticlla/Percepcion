# ============================================================
# CELDA 5.9 (Colab) — Empaquetar artefactos para el servicio (sección 8) y el streaming (sección 7)
# No entrena ni decide nada: copia lo ya validado y congela τ_pipeline = 0.7610 (celda 5.8-b).
# Ejecutar DESPUÉS de 5.8 y 5.8-b, en la misma sesión (usa PLANTILLA si sigue en memoria).
# ============================================================
import json, shutil, hashlib, datetime
from pathlib import Path
import numpy as np

SRC = Path('./modelos'); DST = Path('./artefactos'); DST.mkdir(exist_ok=True)

def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()

fin = json.loads((SRC / 'modelo_final.json').read_text())
det = json.loads((SRC / 'efecto_detector.json').read_text())
tp = json.loads((SRC / 'tau_pipeline.json').read_text())

# plantilla a precisión completa si la sesión la conserva (el JSON la guarda a 3 decimales)
try:
    plantilla = np.asarray(PLANTILLA, dtype=np.float64).tolist(); fuente_pl = 'memoria de la sesión (precisión completa)'
except NameError:
    plantilla = det['plantilla_px']; fuente_pl = 'efecto_detector.json (3 decimales)'

shutil.copy(fin['checkpoint_backbone'], DST / 'facenet_ft_final.pt')
shutil.copy(SRC / 'galeria_final.npz', DST / 'galeria_final.npz')

z = np.load(DST / 'galeria_final.npz', allow_pickle=True)
norms = np.linalg.norm(z['centroides'], axis=1)
cfg = {
    'version': f"facenet-ft-seed{fin.get('seed')}-ep{fin.get('epoca')}-tau{tp['tau_pipeline']:.4f}",
    'tau_pipeline': float(tp['tau_pipeline']), 'far_objetivo': float(tp['far_objetivo']),
    'tam_salida': 160, 'mean': 127.5, 'std': 128.0, 'flip_tta': bool(fin['flip_tta']),
    'prep': fin['prep'], 'plantilla_px': plantilla, 'plantilla_fuente': fuente_pl,
    'n_identidades': int(len(z['clases'])), 'norma_centroides_min_max': [float(norms.min()), float(norms.max())],
    'md5': {'facenet_ft_final.pt': md5(DST / 'facenet_ft_final.pt'), 'galeria_final.npz': md5(DST / 'galeria_final.npz')},
    'generado': datetime.datetime.now().isoformat(timespec='seconds'),
    'nota': 'τ_pipeline calibrado en validación (celda 5.8-b); congelado antes del piloto y del servicio.'}
(DST / 'config.json').write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
print(json.dumps({k: cfg[k] for k in ('version', 'tau_pipeline', 'flip_tta', 'prep', 'n_identidades',
                                      'norma_centroides_min_max', 'plantilla_fuente', 'md5')}, indent=2, ensure_ascii=False))

# ---- lista de paridad: consultas de validación (rutas relativas) con la decisión esperada se calcula con scripts/verificar_paridad.py
try:
    import pandas as pd
    q = df8.loc[~es_gal, ['ruta', 'identidad', 'registrado']].copy()
    q.to_csv(DST / 'validacion_consultas.csv', index=False)
    print(f'validacion_consultas.csv: {len(q)} consultas (copiar también las imágenes o montar el dataset en la máquina local)')
except NameError:
    print('df8/es_gal no están en memoria: genera validacion_consultas.csv a mano (ruta, identidad, registrado).')
print('Copia la carpeta ./artefactos a tu equipo (Drive -> repo/artefactos). Pásame la salida de arriba.')
