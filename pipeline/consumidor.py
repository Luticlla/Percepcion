"""Panel de la garita: lee 'decisiones', cuenta por estado y detecta DUPLICADOS por clave
(el sumidero Kafka de Spark es at-least-once). Termina tras --ocioso-s segundos sin mensajes.
  python pipeline/consumidor.py --ocioso-s 20"""
import argparse, json, time
from collections import Counter
from confluent_kafka import Consumer

ap = argparse.ArgumentParser()
ap.add_argument('--bootstrap', default='kafka:9093'); ap.add_argument('--topico', default='decisiones')
ap.add_argument('--grupo', default='panel'); ap.add_argument('--ocioso-s', type=float, default=20)
a = ap.parse_args()
c = Consumer({'bootstrap.servers': a.bootstrap, 'group.id': a.grupo, 'auto.offset.reset': 'earliest'})
c.subscribe([a.topico])
vistas, cuenta, dup, ultimo, n = set(), Counter(), 0, time.time(), 0
while time.time() - ultimo < a.ocioso_s:
    m = c.poll(1.0)
    if m is None or m.error():
        continue
    ultimo = time.time(); d = json.loads(m.value()); n += 1
    if d['clave'] in vistas: dup += 1
    vistas.add(d['clave']); cuenta[d['estado']] += 1
    if n <= 10:
        print(f"{d['clave']:<40} {d['estado']:<13} {d.get('identidad')} sim={d.get('similitud')} e2e={d.get('e2e_ms')} ms")
c.close()
print(f'\nMensajes {n} | claves distintas {len(vistas)} | duplicados {dup} | por estado {dict(cuenta)}')
