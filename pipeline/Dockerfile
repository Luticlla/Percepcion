# Imagen única para productor, Spark (modo local[N]) y herramientas. Versiones fijas (reproducibilidad, 8.4).
FROM python:3.11-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless libglib2.0-0 procps \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir torch==2.2.2 torchvision==0.17.2 --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir facenet-pytorch==2.6.0 "numpy<2" opencv-python-headless pandas==2.2.3 \
    pyarrow==18.1.0 pyspark==4.0.1 confluent-kafka==2.6.1
WORKDIR /app
