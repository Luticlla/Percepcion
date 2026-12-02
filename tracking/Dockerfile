# MLflow Tracking + Model Registry (secciones 8.2 y 8.3). Almacén: SQLite en tracking/mlflow.db y
# artefactos en mlruns/ (ambos montados desde el repositorio y fuera de Git).
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY tracking/requirements.txt ./tracking/requirements.txt
RUN pip install --no-cache-dir -r tracking/requirements.txt

COPY tracking/ ./tracking/
COPY scripts/ ./scripts/
COPY src/ ./src/
COPY artefactos/ ./artefactos/

RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/mlruns /app/modelos \
    && chown -R app:app /app
USER app

EXPOSE 5000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=4).status == 200 else 1)"

CMD ["mlflow", "server", "--backend-store-uri", "sqlite:////app/tracking/mlflow.db", "--artifacts-destination", "/app/mlruns", "--host", "0.0.0.0", "--port", "5000"]
