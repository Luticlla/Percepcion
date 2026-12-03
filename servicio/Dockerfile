FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ARTEFACTOS=/app/artefactos \
    MODELOS_DIR=/app/modelos \
    MODELO_URI=models:/percepcion-facenet-ft@production \
    MODO_REGISTRY=desactivado \
    DB_ACCESOS=/app/datos/accesos.db \
    COOLDOWN_SEGUNDOS=30 \
    GALERIA_USUARIOS=/app/datos/galeria_usuarios.npz \
    ADMIN_USUARIO=admin \
    ADMIN_SESION_MINUTOS=30 \
    DEVICE=cpu \
    TORCH_THREADS=2 \
    OMP_NUM_THREADS=2 \
    MKL_NUM_THREADS=2

RUN apt-get update && apt-get install -y --no-install-recommends \
        libglib2.0-0 \
        libgomp1 \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY servicio/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY artefactos/ ./artefactos/
COPY tracking/ ./tracking/
COPY servicio/bench_latencia.py ./bench_latencia.py
COPY servicio/smoke_test.py ./smoke_test.py
COPY servicio/test_ingresos.py ./test_ingresos.py
COPY servicio/test_alta.py ./test_alta.py
COPY servicio/migrar_a_postgres.py ./migrar_a_postgres.py
COPY servicio/app/ ./app/

# Usuario no root por principio de menor privilegio
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/modelos /app/datos \
    && chown -R app:app /app
USER app

EXPOSE 8000

# Comprobación de estado nativa mediante urllib (sin requerir curl instalado)
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
