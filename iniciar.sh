#!/usr/bin/env bash
# Arranque de todo el sistema con un comando (secciones 8.1 a 8.4).
#   ./iniciar.sh             descarga y verifica los datos, levanta MLflow + Model Registry y el servicio
#   ./iniciar.sh --mlflow    lo mismo y además abre la interfaz de MLflow
#   ./iniciar.sh --detener   detiene los contenedores (los datos de operación siguen en el volumen pc-datos)
# Requisitos: Docker Engine con Compose >= 2.24 (o Docker Desktop), curl y unzip. No hace falta Python.
# DATOS_URL=<url> sustituye la URL del Release (por ejemplo, un servidor local con los paquetes).
set -euo pipefail
cd "$(dirname "$0")"

ABRIR_MLFLOW=0
case "${1:-}" in
  --mlflow) ABRIR_MLFLOW=1 ;;
  --detener)
    docker compose -f servicio/docker-compose.yml down
    docker compose -f tracking/docker-compose.yml down
    echo "Detenido. Los accesos y las personas registradas siguen en el volumen pc-datos (down -v los borra)."
    exit 0 ;;
  "") ;;
  *) echo "Uso: $0 [--mlflow | --detener]"; exit 2 ;;
esac

paso() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
falla() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

# ------------------------------------------------------------------ requisitos
command -v docker >/dev/null || falla "Docker no está instalado"
docker info >/dev/null 2>&1 || falla "Docker no responde: inicia el servicio (sudo systemctl start docker) o Docker Desktop"
VC=$(docker compose version --short 2>/dev/null | sed 's/^v//') || falla "falta el plugin docker compose"
if [ "$(printf '%s\n2.24.0\n' "$VC" | sort -V | head -1)" != "2.24.0" ]; then
  falla "se necesita Docker Compose >= 2.24 (tienes $VC)"
fi
for c in curl unzip; do command -v $c >/dev/null || falla "falta $c"; done
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }
md5() { if command -v md5sum >/dev/null; then md5sum "$1" | cut -d' ' -f1; else md5 -q "$1"; fi; }

# ------------------------------------------------------------------ 1. datos del Release
paso "Comprobando los datos (data/fuentes.json)"
BASE_URL=${DATOS_URL:-$(sed -n 's/.*"base_url": *"\([^"]*\)".*/\1/p' data/fuentes.json)}
mkdir -p descargas
# una línea por paquete: archivo sha256 verificacion
awk -F'"' '/"archivo"/{a=$4} /"verificacion"/{v=$4} /"sha256"/{print a, $4, v}' data/fuentes.json |
while read -r archivo sha verif; do
  if [ -f "$verif" ]; then echo "Datos completos: $archivo"; continue; fi
  [ -n "$sha" ] || falla "data/fuentes.json no tiene el SHA-256 de $archivo (ejecuta scripts/empaquetar_datos.sh)"
  if [ ! -f "descargas/$archivo" ] || [ "$(sha256 "descargas/$archivo")" != "$sha" ]; then
    echo "Descargando $archivo ..."
    curl -fL --retry 3 -o "descargas/$archivo.part" "$BASE_URL/$archivo" || falla "no se pudo descargar $BASE_URL/$archivo"
    mv "descargas/$archivo.part" "descargas/$archivo"
  fi
  [ "$(sha256 "descargas/$archivo")" = "$sha" ] || falla "SHA-256 de $archivo no coincide con data/fuentes.json"
  echo "SHA-256 correcto: $archivo"
  unzip -oq "descargas/$archivo" -d .
  [ -f "$verif" ] || falla "$archivo no contiene $verif"
  echo "Datos completos: $archivo"
done

# ------------------------------------------------------------------ 2. MD5 de pesos y galería
for nombre in facenet_ft_final.pt galeria_final.npz; do
  esperado=$(sed -n "s/.*\"$nombre\": *\"\([0-9a-f]\{32\}\)\".*/\1/p" artefactos/config.json)
  [ "$(md5 "artefactos/$nombre")" = "$esperado" ] || falla "MD5 de artefactos/$nombre no coincide con config.json"
  echo "MD5 correcto: artefactos/$nombre"
done

# ------------------------------------------------------------------ 3. servicio/.env
if [ ! -f servicio/.env ]; then
  secreto=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
  sed "s/^ADMIN_SECRET=.*/ADMIN_SECRET=$secreto/" servicio/.env.example > servicio/.env
  chmod 600 servicio/.env
  echo "Creado servicio/.env (usuario admin, contraseña de demostración admin123: cámbiala en ese archivo)"
fi

# carpetas que escriben los contenedores (usuario uid 1000)
mkdir -p mlruns modelos
if [ "$(id -u)" != "1000" ]; then chmod a+rwX mlruns modelos tracking; fi
export GIT_COMMIT=$(git rev-parse --short HEAD 2>/dev/null || echo desconocido)

esperar() {  # url segundos
  local fin=$((SECONDS + $2))
  echo "Esperando a que $3 responda en $1 ..."
  until curl -fs -o /dev/null "$1"; do
    [ $SECONDS -lt $fin ] || return 1
    sleep 3
  done
}

# ------------------------------------------------------------------ 4. MLflow y Model Registry
paso "Levantando MLflow y el Model Registry..."
docker compose -f tracking/docker-compose.yml up -d --build || {
  docker logs pc-mlflow-init 2>&1 | tail -30; falla "no se pudo levantar MLflow"; }
codigo=$(docker inspect -f '{{.State.ExitCode}}' pc-mlflow-init 2>/dev/null || echo 1)
[ "$codigo" = "0" ] || { docker logs pc-mlflow-init 2>&1 | tail -30; falla "el registro inicial de MLflow falló"; }
esperar http://localhost:5000/health 120 MLflow || falla "MLflow no respondió"

# ------------------------------------------------------------------ 5. servicio
paso "Construyendo y levantando el servicio..."
docker compose -f servicio/docker-compose.yml up -d --build
esperar http://localhost:8000/health 240 "el servicio" || {
  docker logs pc-servicio-api 2>&1 | tail -30; falla "el servicio no respondió"; }

abrir() { (xdg-open "$1" || open "$1") >/dev/null 2>&1 & }
paso "Listo: garita en http://localhost:8000/ui · MLflow en http://localhost:5000"
abrir http://localhost:8000/ui
[ "$ABRIR_MLFLOW" = "1" ] && abrir http://localhost:5000
exit 0
