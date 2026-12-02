# Evidencias del sistema (secciones 8 y 11.5)

Todas las capturas muestran solo personas de LFW y bases de datos temporales, nunca el historial real de accesos.

| Archivo | Qué muestra | Sección |
| :--- | :--- | :--- |
| `evidencia_garita_reconocido.png` / `evidencia_garita_no_reconocido.png` | Garita en verde con nombre y en rojo con «No reconocido» | 8.1 |
| `evidencia_admin_accesos.png` / `evidencia_admin_personas.png` | Panel de administración: historial con capturas y personas registradas | 8.1 |
| `evidencia_alta_admin.png` | Login administrativo (versión anterior de la interfaz) | 8.1 |
| `evidencia_mlflow_corridas.png` / `evidencia_mlflow_graficos.png` | MLflow con las 8 corridas comparadas | 8.2 |
| `evidencia_mlflow_epocas.png` | Historial por época (`dir_val`, `eer_val`) de las tres semillas | 8.2 |
| `evidencia_registry_modelo.png` / `evidencia_registry_version.png` | Model Registry: versión 1 con alias `production` | 8.3 |
| `capturas/cap_*.png` y `.txt` | Capturas de terminal de cada evidencia (texto original en los `.txt`) | 8.1–8.4, 11 |

## Regenerar

`scripts/capturas_informe.sh` vuelve a generar las capturas de terminal con el sistema levantado (usa bases temporales y no toca el historial real). Los JSON y logs de evidencia se regeneran con los comandos de cada sección:

| Archivo | Comando (sección) |
| :--- | :--- |
| `health.json`, `predict_registrado.json`, `predict_desconocido.json` | `curl` de la Evidencia 1–3 (8.1.4) |
| `smoke_test_capturas.log` | smoke test (8.1.4, Evidencia 4) |
| `validaciones_alta.json`, `enrolamiento_5_fotos.json`, `predict_identidad_enrolada.json` | Evidencia 6 (8.1.4) |
| `bench_latencia_8_1_con_capturas.json` / `.csv` | benchmark en el peor caso (8.1.6, paso 4) |
| `registry_init.log`, `registry_compuerta.log`, `registry_health.log`, `registry_alias.log`, `registry_trazabilidad.log` | Demostraciones 1–5 (8.3.5) |
| `paridad_validacion.json`, `verificacion_reproducibilidad.json`, `versiones_servicio.json` | 8.4.4 y 8.4.5 |
