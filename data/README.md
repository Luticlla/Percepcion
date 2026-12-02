# Datos del proyecto

Ningún dataset ni peso pesado se versiona en Git (regla 11.1). Lo que el sistema necesita se publica como paquetes del Release **`datos-v1`** de este repositorio, con su SHA-256 en `data/fuentes.json`. `iniciar.sh` / `iniciar.ps1` los descargan, los verifican y los descomprimen en la raíz.

| Paquete | Contenido | Tamaño |
| :--- | :--- | :--- |
| `artefactos_v1.zip` | `artefactos/facenet_ft_final.pt` (pesos del modelo desplegado, semilla 44, época 6) y `artefactos/galeria_final.npz` (158 centroides) | 88 MB |
| `lfw_validacion_v1.zip` | `lfw/lfw-deepfunneled/lfw-deepfunneled/`: las 1,976 imágenes de validación listadas en `artefactos/validacion_consultas.csv` (649 de personas registradas y 1,327 de desconocidas) | 17.5 MB |

`artefactos/config.json` (τ, versión del modelo, plantilla de alineamiento y MD5 de pesos y galería) y `artefactos/validacion_consultas.csv` sí están en Git porque son pequeños y definen el sistema.

## Origen y licencia

- **LFW (Labeled Faces in the Wild)**, versión *deep funneled*: 13,233 imágenes de 5,749 personas, University of Massachusetts Amherst (Huang et al., 2007). El notebook lo descarga desde el espejo de Kaggle (informe 4.2). LFW se distribuye para investigación; las imágenes son fotografías de prensa de personas públicas y el proyecto no las redistribuye más allá del subconjunto de validación necesario para reproducir las cifras.
- **Pesos y galería**: producidos por el equipo en el notebook (celdas 5.4 a 5.9) a partir de FaceNet preentrenado en VGGFace2 (`facenet-pytorch`).

## Obtenerlos a mano

```bash
BASE=https://github.com/Luticlla/Percepcion/releases/download/datos-v1
curl -fLO $BASE/artefactos_v1.zip && curl -fLO $BASE/lfw_validacion_v1.zip
sha256sum artefactos_v1.zip lfw_validacion_v1.zip      # comparar con data/fuentes.json
unzip -o artefactos_v1.zip && unzip -o lfw_validacion_v1.zip
md5sum artefactos/facenet_ft_final.pt artefactos/galeria_final.npz   # comparar con artefactos/config.json
```

Mientras el repositorio sea privado, el Release solo se descarga autenticado: `gh release download datos-v1 -R Luticlla/Percepcion`.

Para probar el arranque con los paquetes servidos desde otra URL (por ejemplo, un servidor local): `DATOS_URL=http://localhost:8080 ./iniciar.sh`.

## Regenerar y publicar los paquetes (mantenedor)

```bash
./scripts/empaquetar_datos.sh     # crea descargas/*.zip deterministas y actualiza data/fuentes.json
gh release create datos-v1 descargas/artefactos_v1.zip descargas/lfw_validacion_v1.zip --title "Datos v1"
```

Los zip son deterministas (orden y fecha fijos): con los mismos archivos y la misma versión de zlib se obtiene el mismo SHA-256. Si cambia, el script actualiza `data/fuentes.json` y ese cambio debe ir en el mismo commit que el Release.

## Datos de operación

Las fotos de los participantes (carpeta local `Participantes/`) tampoco se versionan: se registran desde el panel de administración, que guarda solo el centroide.

El historial de accesos, las personas registradas en la garita (solo su centroide) y las capturas de personas no reconocidas viven en el volumen Docker `pc-datos` del servicio. **Nunca se versionan** ni se incluyen en la imagen. `docker compose -f servicio/docker-compose.yml down -v` los borra.
