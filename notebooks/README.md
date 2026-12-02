# Notebook de entrenamiento y evaluación

`proyecto_percepcion.ipynb` es la copia del notebook de Colab del Anexo E, con su código y **todas sus salidas de texto**. Las figuras se omiten porque varias muestran rostros de LFW y el proyecto no redistribuye imágenes del dataset (informe 4.2 y 11.1). Versión pública en Colab:
https://colab.research.google.com/drive/1H5EAbeBY7yPRANAOG2xDwLqgTLG7q4-X?usp=sharing

| Parte del notebook | Contenido | Sección del informe |
| :--- | :--- | :--- |
| 4.1–4.3 | Descarga de LFW (Kaggle), EDA de intensidad y calidad | 4.1–4.3 |
| 4.4 / 4.4-b | Partición 70/15/15 por identidad (semilla 42); auditoría de solapamiento con VGGFace2 | 4.4 |
| 4.5–4.7 | Preprocesado (CLAHE, filtros), análisis en frecuencia, aumento de datos | 4.5–4.7 |
| 4.8 | Versiones, semillas y `requirements.txt` (Tabla 6) | 4.8 |
| 5.1 | Baseline clásico HOG + LBP, PCA + LDA (72 configuraciones) | 5.1 |
| 5.2 | FaceNet preentrenado: CLAHE y reflejo (Tabla 7) | 5.2 |
| 5.4 | Ajuste fino con ArcFace, semillas 42/43/44, **historial por época** (Tabla 9, Figura B16) | 5.4 |
| 5.5 | Perfilado del entrenamiento | 5.5 |
| 6.x | Prueba sellada, desempeño desagregado, errores | 6 |

**No incluido:** las celdas 5.7 (tamaño de la galería), 5.8 (detector), 5.8-b (τ = 0.7610) y 5.9 (exportación del checkpoint desplegado, `scripts/celda_exportar_artefactos.py`). Sus resultados están en el informe (6.4, Tabla C9) y el modelo desplegado se verifica desde el repositorio (`scripts/verificar_paridad.py`, 8.4.5).

Ejecución: Colab con GPU T4, `kaggle.json` configurado y *Entorno de ejecución → Ejecutar todas* (≈ 38 min). Detalle en 8.4.6.

Para volver a cargar en MLflow el historial por época de la celda 5.4 desde este archivo: `python -m tracking.importar_historial` (revisa la tabla) y luego `--escribir`.
