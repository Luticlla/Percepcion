# Figuras del informe

16 de las 24 figuras del informe. Se omiten las que muestran rostros de LFW (B1, B3, B4, B6, B10, B11, B12 y B13), porque el proyecto no redistribuye imágenes del dataset. Las capturas del sistema funcionando están en `servicio/resultados/`.

| Archivo | Figura | Qué muestra |
| :--- | :--- | :--- |
| `figura_01_imagenes_por_identidad.png` | 1 | Distribución del número de imágenes por identidad |
| `figura_02_arquitectura_modelo.png` | 2 | Arquitectura del modelo avanzado y regla de decisión |
| `figura_03_dir_far_prueba.png` | 3 | Curva DIR frente a FAR en prueba |
| `figura_04_arquitectura_pipeline.png` | 4 | Arquitectura del pipeline de identificación en streaming |
| `figura_B02_histogramas_intensidad.png` | B2 | Histogramas de intensidad, brillo y contraste |
| `figura_B05_espectro_potencia.png` | B5 | Espectro de potencia, perfil radial y energía por banda |
| `figura_B07_dir_far_baseline_validacion.png` | B7 | Curva DIR–FAR del baseline en validación |
| `figura_B08_similitud_registradas_desconocidas.png` | B8 | Similitud máxima con la galería: registradas frente a desconocidas |
| `figura_B09_perfilado_entrenamiento.png` | B9 | Perfilado del entrenamiento |
| `figura_B14_dir_far_validacion.png` | B14 | Curva DIR–FAR en validación |
| `figura_B15_discriminabilidad_frecuencia.png` | B15 | Discriminabilidad de la identidad por escala y frecuencia |
| `figura_B16_curvas_entrenamiento.png` | B16 | Curvas de entrenamiento y validación con tres semillas |
| `figura_B17_matriz_confusion.png` | B17 | Matriz de confusión normalizada del sistema en prueba |
| `figura_B18_desempeno_por_subgrupo.png` | B18 | DIR y FAR por subgrupo con IC95 |
| `figura_B19_tamano_galeria.png` | B19 | FAR y DIR al crecer la galería |
| `figura_B20_speedup.png` | B20 | Speedup observado frente al ideal lineal |

`tracking/figuras/` contiene copias de B14, B16, B17 y la Figura 3, registradas como artefactos de las corridas de MLflow.
