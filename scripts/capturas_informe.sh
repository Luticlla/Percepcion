#!/usr/bin/env bash
# =============================================================================
# capturas_informe.sh — genera las capturas que faltan en el informe (secciones 8 y 11)
#
# Ejecuta los comandos reales de cada evidencia y guarda su salida como imagen de terminal
# (con `freeze` o, si no está, con ImageMagick). Las páginas web (MLflow y Spark UI) se
# fotografían con Chromium sin ventana. Todo queda en servicio/resultados/capturas/,
# junto con un .txt con la salida en texto de cada captura.
#
# Uso (desde la raíz del repositorio, con ./iniciar.sh ya levantado):
#   bash scripts/capturas_informe.sh            # capturas seguras (no cambian el sistema)
#   bash scripts/capturas_informe.sh --spark    # además, Spark UI durante una corrida (≈ 6 min)
#   bash scripts/capturas_informe.sh --demo4    # además, Demostración 4 en vivo (quita y repone el alias)
#   bash scripts/capturas_informe.sh --clon     # además, clon limpio de GitHub de principio a fin
#   bash scripts/capturas_informe.sh --todo     # todo lo anterior
#   bash scripts/capturas_informe.sh --solo alta,benchmark,spark   # solo esas partes
#     partes: servicio, alta, benchmark, mlflow, registry, demo4, clon, repro, spark
#
# Requisitos en Arch Linux:
#   sudo pacman -S --needed docker docker-compose jq imagemagick curl chromium
#   sudo pacman -S freeze        # opcional (si no está en los repos: yay -S freeze); sin él usa ImageMagick
#
# Qué NO hace: no borra mlflow.db (cambiaría el run_id citado en el informe), no toca el
# historial real de accesos (las evidencias de alta y latencia usan una base temporal) y
# deja el servicio con su configuración normal al terminar, aunque falle algo.
# =============================================================================
set -u
cd "$(dirname "$0")/.." || exit 1
RAIZ="$PWD"
OUT="$RAIZ/servicio/resultados/capturas"
mkdir -p "$OUT"

SPARK=0; DEMO4=0; CLON=0; SOLO=""
while [ $# -gt 0 ]; do
  case "$1" in
    --spark) SPARK=1 ;;
    --demo4) DEMO4=1 ;;
    --clon)  CLON=1 ;;
    --todo)  SPARK=1; DEMO4=1; CLON=1 ;;
    --solo)  shift; SOLO=",${1:-},";
             [[ "$SOLO" == *,spark,* ]] && SPARK=1
             [[ "$SOLO" == *,demo4,* ]] && DEMO4=1
             [[ "$SOLO" == *,clon,* ]] && CLON=1 ;;
    -h|--help) sed -n '2,27p' "$0"; exit 0 ;;
    *) echo "Opción desconocida: $1 (usa --help)"; exit 1 ;;
  esac
  shift
done
parte() { [ -z "$SOLO" ] || [[ "$SOLO" == *",$1,"* ]]; }   # ¿se ejecuta esta parte?

# ---------------------------------------------------------------- utilidades
verde() { printf '\033[32m%s\033[0m\n' "$*"; }
rojo()  { printf '\033[31m%s\033[0m\n' "$*"; }
info()  { printf '\033[36m==> %s\033[0m\n' "$*"; }

OK=(); FALLO=()

for c in docker jq curl; do
  command -v "$c" >/dev/null || { rojo "Falta '$c'. Instálalo con: sudo pacman -S $c"; exit 1; }
done
RENDER=""
if command -v freeze >/dev/null; then RENDER=freeze
elif command -v magick >/dev/null; then RENDER=magick
else rojo "Falta 'freeze' o 'magick' (sudo pacman -S imagemagick)"; exit 1; fi
NAV=""
for b in chromium google-chrome-stable brave microsoft-edge-stable; do
  command -v "$b" >/dev/null && { NAV="$b"; break; }
done
[ -z "$NAV" ] && rojo "Aviso: sin Chromium no se harán las capturas web (sudo pacman -S chromium)."

# Variables de los comandos del informe (se muestran sin expandir en las capturas)
export L="lfw/lfw-deepfunneled/lfw-deepfunneled"
export MLF="docker exec -w /app -e PYTHONPATH=/app pc-mlflow-ui"
export DB="--tracking-uri sqlite:////app/tracking/mlflow.db"
ADMIN_USUARIO="$(grep -E '^ADMIN_USUARIO=' servicio/.env 2>/dev/null | cut -d= -f2-)"; export ADMIN_USUARIO="${ADMIN_USUARIO:-admin}"
ADMIN_PASSWORD="$(grep -E '^ADMIN_PASSWORD=' servicio/.env 2>/dev/null | cut -d= -f2-)"; export ADMIN_PASSWORD
COMPOSE_SRV="docker compose -f servicio/docker-compose.yml"

LOG="$OUT/diagnostico.log"
esperar_health() {   # espera a que /health responda 200 (máx. $1 s); muestra el avance
  local max="${1:-180}" t=0 codigo
  while :; do
    codigo="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://localhost:8000/health)"
    echo "$(date +%T) health=$codigo t=${t}s" >> "$LOG"
    [ "$codigo" = "200" ] && { [ "$t" -gt 0 ] && echo " listo (${t} s)"; return 0; }
    [ "$t" -ge "$max" ] && { echo; return 1; }
    printf '.'; sleep 3; t=$((t + 3))
  done
}

diagnostico() {      # muestra por qué no arrancó un contenedor
  local c="$1"
  rojo "  Diagnóstico de $c (también en $LOG):"
  { echo "---- $(date +%T) docker ps -a"; docker ps -a --filter "name=pc-servicio" --format '{{.Names}}  {{.Status}}'
    echo "---- docker logs --tail 40 $c"; docker logs --tail 40 "$c" 2>&1; } | tee -a "$LOG" | sed 's/^/    /'
}

# Para las evidencias con base temporal se detiene el contenedor original (sin recrearlo,
# así conserva su configuración) y se levanta uno temporal en el mismo puerto 8000.
TEMP=pc-servicio-temp
servicio_temporal() { # $1 = carpeta temporal dentro del contenedor; $2 = cooldown
  docker rm -f "$TEMP" >/dev/null 2>&1
  docker stop pc-servicio-api >>"$LOG" 2>&1
  CAMBIO_SERVICIO=1
  echo "---- $(date +%T) servicio temporal $1 (cooldown $2)" >> "$LOG"
  $COMPOSE_SRV run -d --no-deps --name "$TEMP" -p 8000:8000 \
    -e DB_ACCESOS="$1/accesos.db" -e GALERIA_USUARIOS="$1/no.npz" -e COOLDOWN_SEGUNDOS="${2:-30}" \
    api >>"$LOG" 2>&1 || { diagnostico "$TEMP"; return 1; }
  printf '  esperando al servicio temporal'
  esperar_health 300 || { diagnostico "$TEMP"; return 1; }
}

servicio_normal() {  # quita el temporal y vuelve a arrancar el contenedor original tal cual estaba
  docker rm -f "$TEMP" >>"$LOG" 2>&1
  docker start pc-servicio-api >>"$LOG" 2>&1
  printf '  esperando al servicio original'
  esperar_health 300 || { diagnostico pc-servicio-api; return 1; }
  CAMBIO_SERVICIO=0
}

CAMBIO_SERVICIO=0
limpiar() {
  if [ "$CAMBIO_SERVICIO" = 1 ]; then
    info "Restaurando el servicio original"
    servicio_normal && verde "Servicio restaurado" || rojo "Revisa el servicio: docker start pc-servicio-api"
  fi
}
trap limpiar EXIT

# Renderiza un .txt como imagen de terminal
render() {   # $1 txt, $2 png
  if [ "$RENDER" = freeze ]; then
    freeze -x "cat '$1'" -o "$2" --window --wrap 110 >/dev/null 2>&1 \
      || freeze -x "cat '$1'" -o "$2" >/dev/null 2>&1 && return 0
  fi
  command -v magick >/dev/null || return 1
  local estilo=(-background '#1e1e2e' -fill '#e6e6e6' -font DejaVu-Sans-Mono -pointsize 15)
  magick "${estilo[@]}" label:@"$1" -bordercolor '#1e1e2e' -border 24 "$2" 2>/dev/null \
    || magick "${estilo[@]}" -size 1400x text:"$1" -trim +repage -bordercolor '#1e1e2e' -border 24 "$2" 2>/dev/null
}

# Ejecuta líneas de comando y guarda "prompt + salida" como captura.
#   cap NOMBRE "descripción" "línea1
#   línea2 ..."      (líneas que empiezan con # se muestran como comentario y no se ejecutan)
cap() {
  local nombre="$1" desc="$2" cmds="$3" txt="$OUT/$1.txt" png="$OUT/$1.png"
  info "$desc"
  : > "$txt"
  while IFS= read -r linea; do
    [ -z "${linea// }" ] && continue
    if [[ "$linea" == \#* ]]; then
      printf '%s\n' "$linea" >> "$txt"
    else
      printf '$ %s\n' "$linea" >> "$txt"
      bash -c "$linea" >> "$txt" 2>&1
    fi
  done <<< "$cmds"
  sed -i 's/\x1b\[[0-9;]*m//g' "$txt"
  if render "$txt" "$png"; then verde "  -> $png"; OK+=("$nombre.png"); else rojo "  no se pudo renderizar $nombre"; FALLO+=("$nombre"); fi
}

# Fotografía una página web con Chromium sin ventana
web() {   # $1 nombre, $2 descripción, $3 url, $4 alto (opcional)
  local png="$OUT/$1.png"
  info "$2"
  [ -z "$NAV" ] && { rojo "  sin navegador, se omite"; FALLO+=("$1"); return; }
  local perfil; perfil="$(mktemp -d)"
  "$NAV" --headless=new --disable-gpu --hide-scrollbars --no-first-run --no-default-browser-check \
    --user-data-dir="$perfil" --window-size="1600,${4:-1000}" --virtual-time-budget=20000 \
    --screenshot="$png" "$3" >/dev/null 2>&1
  rm -rf "$perfil"
  if [ -s "$png" ]; then verde "  -> $png"; OK+=("$1.png"); else rojo "  falló la captura de $3"; FALLO+=("$1"); fi
}

# ---------------------------------------------------------------- comprobaciones previas
info "Comprobando que el sistema esté levantado"
if ! esperar_health 10; then
  rojo "El servicio no responde en http://localhost:8000/health. Ejecuta primero ./iniciar.sh"
  exit 1
fi
if ! docker ps --format '{{.Names}}' | grep -qx pc-mlflow-ui; then
  rojo "MLflow (pc-mlflow-ui) no está corriendo. Ejecuta primero ./iniciar.sh"
  exit 1
fi
[ -z "$ADMIN_PASSWORD" ] && rojo "Aviso: no se encontró ADMIN_PASSWORD en servicio/.env (la captura del alta fallará)."

# =============================================================================
# 8.1 Contenerización y servicio de inferencia
# =============================================================================
if parte servicio; then
cap cap_8_1_a_contenedor "8.1.2 Contenedor saludable y tamaño de la imagen" "\
docker compose -f servicio/docker-compose.yml ps
docker images pc-servicio:1.0.0"

cap cap_8_1_b_health "8.1.4 Evidencia 1: GET /health" "\
curl -s http://localhost:8000/health | jq"

cap cap_8_1_c_predict_registrado "8.1.4 Evidencia 2: persona de la galería" "\
curl -s -X POST http://localhost:8000/predict -F \"file=@\$L/Abdullah_Gul/Abdullah_Gul_0012.jpg\" | jq"

cap cap_8_1_d_predict_desconocido "8.1.4 Evidencia 3: persona fuera de la galería" "\
curl -s -X POST http://localhost:8000/predict -F \"file=@\$L/Abdul_Majeed_Shobokshi/Abdul_Majeed_Shobokshi_0001.jpg\" | jq"

cap cap_8_1_e_smoke_test "8.1.4 Evidencia 4: smoke test (13 casos)" "\
docker compose -f servicio/docker-compose.yml exec -T api python smoke_test.py --url http://127.0.0.1:8000 --csv /app/artefactos/validacion_consultas.csv --raiz /lfw"

fi

# --- Evidencia 6 con una base temporal (no toca el historial real ni las personas registradas)
if parte alta; then
info "Evidencia 6: servicio temporal con base vacía"
if servicio_temporal /tmp/evid 30; then
  command -v magick >/dev/null && magick "$L/Colin_Farrell/Colin_Farrell_0001.jpg" -blur 0x3 /tmp/borrosa.jpg
  cap cap_8_1_f_alta "8.1.4 Evidencia 6: rechazos del alta y alta correcta" "\
# servicio temporal (pc-servicio-temp) en el puerto 8000 con una base vacía: DB_ACCESOS=/tmp/evid/accesos.db
curl -s -c /tmp/cookies.txt -H 'Content-Type: application/json' -d \"{\\\"usuario\\\":\\\"\$ADMIN_USUARIO\\\",\\\"contrasena\\\":\\\"\$ADMIN_PASSWORD\\\"}\" http://localhost:8000/admin/login | jq
# Foto borrosa -> 400
curl -s -b /tmp/cookies.txt -F identidad=Colin_Farrell -F fotos=@/tmp/borrosa.jpg http://localhost:8000/admin/enrolar | jq
# Colisión con alguien de la galería -> 409
curl -s -b /tmp/cookies.txt -F identidad=Otra_Persona -F fotos=@\$L/Abdullah_Gul/Abdullah_Gul_0012.jpg http://localhost:8000/admin/enrolar | jq
# Antes del alta: foto que NO se usará en el registro -> desconocido
curl -s -F file=@\$L/Colin_Farrell/Colin_Farrell_0008.jpg http://localhost:8000/predict | jq '{estado,identidad,similitud}'
# Alta con 5 fotos de un solo rostro -> 201
curl -s -b /tmp/cookies.txt -F identidad=Colin_Farrell -F fuente=archivo -F fotos=@\$L/Colin_Farrell/Colin_Farrell_0001.jpg -F fotos=@\$L/Colin_Farrell/Colin_Farrell_0002.jpg -F fotos=@\$L/Colin_Farrell/Colin_Farrell_0004.jpg -F fotos=@\$L/Colin_Farrell/Colin_Farrell_0006.jpg -F fotos=@\$L/Colin_Farrell/Colin_Farrell_0007.jpg http://localhost:8000/admin/enrolar | jq
# Después del alta: la misma foto -> identificado
curl -s -F file=@\$L/Colin_Farrell/Colin_Farrell_0008.jpg http://localhost:8000/predict | jq '{estado,identidad,similitud}'
# Limpieza: dar de baja la identidad de prueba
curl -s -b /tmp/cookies.txt -X DELETE http://localhost:8000/admin/identidades/Colin_Farrell | jq"
  rm -f /tmp/borrosa.jpg /tmp/cookies.txt
else
  rojo "El servicio temporal no arrancó; se omite la Evidencia 6"; FALLO+=("cap_8_1_f_alta")
fi
servicio_normal
fi

# --- 8.1.5 Benchmark en el peor caso (COOLDOWN_SEGUNDOS=0, base temporal)
if parte benchmark; then
info "8.1.5 Benchmark: servicio temporal con COOLDOWN_SEGUNDOS=0"
if servicio_temporal /tmp/bench 0; then
  sleep 10
  cap cap_8_1_g_benchmark "8.1.5 Latencia en el peor caso (220 solicitudes)" "\
# servicio temporal (pc-servicio-temp) con DB_ACCESOS=/tmp/bench/accesos.db y COOLDOWN_SEGUNDOS=0 (peor caso de persistencia)
docker exec pc-servicio-temp python bench_latencia.py --url http://127.0.0.1:8000 --csv /app/artefactos/validacion_consultas.csv --raiz /lfw --n 220 --calentamiento 20 --semilla 0 --out-json /tmp/bench.json --out-csv /tmp/bench.csv | tail -30
docker exec pc-servicio-temp sh -c 'find /tmp/bench/capturas -name \"*.jpg\" | wc -l; du -sh /tmp/bench/capturas'"
else
  rojo "El servicio temporal no arrancó; se omite el benchmark"; FALLO+=("cap_8_1_g_benchmark")
fi
servicio_normal
fi

# =============================================================================
# 8.2 Seguimiento de experimentos
# =============================================================================
if parte mlflow; then
cap cap_8_2_a_mlflow "8.2.1 MLflow levantado y registro de las corridas" "\
docker compose -f tracking/docker-compose.yml ps
docker logs pc-mlflow-init 2>&1 | grep -v -E 'INFO|WARNING|alembic' | tail -20
\$MLF python scripts/listar_corridas.py \$DB | head -3"

IDS="$($MLF python -c "
from mlflow.tracking import MlflowClient as C
c = C('sqlite:////app/tracking/mlflow.db')
e = c.get_experiment_by_name('percepcion-facenet-ft')
r = c.search_runs([e.experiment_id], \"attributes.run_name = 'facenet-ft-seed44-ep6'\")[0]
print(e.experiment_id, r.info.run_id)" 2>/dev/null | tail -1)"
EXP_ID="${IDS%% *}"; RUN_ID="${IDS##* }"
if [ -n "$EXP_ID" ] && [ -n "$RUN_ID" ] && [ "$EXP_ID" != "$RUN_ID" ]; then
  web cap_8_2_b_mlflow_artefactos "8.2.2 Pestaña Artifacts de facenet-ft-seed44-ep6 (figura de curvas)" \
    "http://localhost:5000/#/experiments/$EXP_ID/runs/$RUN_ID/artifacts/figuras/curvas_entrenamiento_3_semillas.png" 1100
  web cap_8_2_b2_mlflow_artefactos_lista "8.2.2 Pestaña Artifacts (alternativa, sin archivo seleccionado)" \
    "http://localhost:5000/#/experiments/$EXP_ID/runs/$RUN_ID/artifacts" 1100
else
  rojo "No se pudo leer el id de la corrida en MLflow; se omite la captura de artefactos"; FALLO+=("cap_8_2_b_mlflow_artefactos")
fi

cap cap_8_2_c_listar_corridas "8.2.5 Comparación de las 8 corridas por consola" "\
docker exec -w /app -e PYTHONPATH=/app pc-mlflow-ui python scripts/listar_corridas.py --tracking-uri sqlite:////app/tracking/mlflow.db"

fi

# =============================================================================
# 8.3 Model Registry
# =============================================================================
if parte registry || [ "$DEMO4" = 1 ]; then
# Demostración 1: se muestra el log guardado del primer arranque (volver a registrar cambiaría el run_id del informe)
cap cap_8_3_a_init "8.3.5 Demostración 1: registro y promoción automáticos (log del primer arranque)" "\
# log del contenedor init en el primer arranque desde un clon limpio
grep -E 'verificada|DIR validacion|Punto de operacion|Version:|ÉXITO' servicio/resultados/registry_init.log"

cap cap_8_3_b_compuerta "8.3.5 Demostración 2: la compuerta rechaza latencias fuera de O4" "\
\$MLF python scripts/promover_modelo.py --version 1 --latencia-mediana-ms 600 --latencia-p95-ms 1200 \$DB; echo \"código: \$?\""

cap cap_8_3_c_origen "8.3.5 Demostración 3: el servicio cargó el modelo desde el Registry" "\
curl -s http://localhost:8000/health | jq '{version_modelo, origen_modelo}'"

if [ "$DEMO4" = 1 ]; then
  cap cap_8_3_d_alias "8.3.5 Demostración 4 en vivo: la versión la decide el alias" "\
\$MLF python -c \"from mlflow.tracking import MlflowClient as C; C('sqlite:////app/tracking/mlflow.db','sqlite:////app/tracking/mlflow.db').delete_registered_model_alias('percepcion-facenet-ft','production')\"
docker compose -f servicio/docker-compose.yml restart api; sleep 25
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8000/health
docker logs pc-servicio-api 2>&1 | grep -m1 -o 'RuntimeError: Fallo al resolver.*'
\$MLF python scripts/promover_modelo.py --version 1 --latencia-mediana-ms 52.72 --latencia-p95-ms 63.70 --confirmar \$DB
docker compose -f servicio/docker-compose.yml restart api; sleep 30
curl -s http://localhost:8000/health | jq .origen_modelo"
  # Garantía: si algo falló a mitad, se repone el alias y se reinicia
  $MLF python scripts/promover_modelo.py --version 1 --latencia-mediana-ms 52.72 --latencia-p95-ms 63.70 --confirmar $DB >/dev/null 2>&1
  $COMPOSE_SRV restart api >/dev/null 2>&1; esperar_health 300 || diagnostico pc-servicio-api
else
  cap cap_8_3_d_alias "8.3.5 Demostración 4 (log guardado; usa --demo4 para hacerla en vivo)" "\
# registro de la Demostración 4 ejecutada el 2026-11-26
cat servicio/resultados/registry_alias.log"
fi

cap cap_8_3_e_trazabilidad "8.3.5 Demostración 5: qué modelo tomó cada decisión" "\
\$MLF python scripts/resolver_modelo.py --solo-verificar \$DB"

fi

# =============================================================================
# 8.4 Reproducibilidad
# =============================================================================
if [ "$CLON" = 1 ]; then
  info "8.4.2 Clon limpio: se detiene el sistema actual y se arranca desde /tmp/Percepcion (varios minutos)"
  ./iniciar.sh --detener >/dev/null 2>&1
  cap cap_8_4_a_clon "8.4.2 Clon limpio arrancando de principio a fin" "\
cd /tmp && rm -rf Percepcion && git clone -q https://github.com/Luticlla/Percepcion.git && echo 'clonado en /tmp/Percepcion'
cd /tmp/Percepcion && ./iniciar.sh 2>&1 | tail -25
curl -s http://localhost:8000/health | jq '{status, version_modelo, origen_modelo}'"
  info "Deteniendo el clon y volviendo a levantar tu copia"
  (cd /tmp/Percepcion && ./iniciar.sh --detener >/dev/null 2>&1)
  ./iniciar.sh >/dev/null 2>&1; esperar_health 300 || diagnostico pc-servicio-api
fi

if parte repro; then
cap cap_8_4_b_versiones "8.4.4 Versiones leídas del contenedor" "\
docker compose -f servicio/docker-compose.yml run --rm --no-deps -v \"\$PWD/scripts:/app/scripts:ro\" api python scripts/exportar_versiones.py | jq"

info "8.4.5 Evaluación reproducible en validación (≈ 2 min)"
cap cap_8_4_c_paridad "8.4.5 Evaluación del modelo desplegado (1,976 consultas)" "\
docker compose -f servicio/docker-compose.yml run --rm --no-deps -v \"\$PWD/scripts:/app/scripts:ro\" -v \"\$PWD/servicio/resultados/capturas:/salida\" api python scripts/verificar_paridad.py --artefactos /app/artefactos --csv /app/artefactos/validacion_consultas.csv --raiz /lfw --out /salida/paridad_captura.json | tail -3
jq '{dir, far, identificadas_correctas, aceptaciones_falsas, duracion_s}' servicio/resultados/capturas/paridad_captura.json"

cap cap_8_4_d_integridad "8.4.5 Integridad de los artefactos (MD5)" "\
docker compose -f servicio/docker-compose.yml run --rm --no-deps -v \"\$PWD/scripts:/app/scripts:ro\" -v \"\$PWD/reproducibilidad:/app/reproducibilidad:ro\" -v \"\$PWD/servicio/resultados/capturas:/salida\" api python scripts/verificar_reproducibilidad.py --solo-artefactos --out /salida/integridad_captura.json | tail -3
jq '{ok, errores, md5: .detalles.artefactos.artefactos}' servicio/resultados/capturas/integridad_captura.json"

fi

# =============================================================================
# 11.3 / 11.5 Spark UI durante una corrida (opcional, --spark)
# =============================================================================
if [ "$SPARK" = 1 ]; then
  info "Sección 7: levantando Kafka y Spark para la captura de la Spark UI (≈ 6 min)"
  (
    cd pipeline || exit 1
    export SPARK_CORES=2
    RUN=captura_ui
    docker image inspect pc-streaming:1 >/dev/null 2>&1 || docker compose build spark
    docker compose up -d >/dev/null 2>&1
    # tópicos vacíos (equivale a nueva_corrida.ps1)
    for tp in caras decisiones; do docker exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --delete --topic $tp >/dev/null 2>&1; done
    sleep 5; docker compose run --rm -T topicos >/dev/null 2>&1
    # pipeline/datos lo crea Docker como root: se limpia y prepara desde un contenedor
    docker compose run --rm -T --no-deps herramientas sh -c "rm -rf /datos/salida/$RUN /datos/ckpt/$RUN /rapido/salida/$RUN /rapido/ckpt/$RUN; mkdir -p /datos/salida" >>"$LOG" 2>&1
    info "  arrancando Spark (la primera vez descarga los JAR de Kafka, ≈ 1–2 min)"
    docker compose run --rm -T --no-deps --service-ports spark python pipeline/stream_identificacion.py \
      --run $RUN --cores 2 --total 316 --ocioso-s 60 > "$OUT/spark_captura.log" 2>&1 &
    spark_listo() {   # el job escribe progreso.jsonl cuando el stream ya está esperando datos
      local sc; sc="$(docker ps -q --filter name=pc-streaming-spark-run | head -1)"
      [ -n "$sc" ] && docker exec "$sc" test -f "/datos/salida/$RUN/progreso.jsonl"
    }
    t=0; until spark_listo; do
      sleep 3; t=$((t+3)); printf '.'
      [ $t -ge 400 ] && { echo; rojo "  Spark no arrancó en 400 s; últimas líneas de $OUT/spark_captura.log:"; tail -15 "$OUT/spark_captura.log"; break; }
    done; echo
    sleep 5
    docker compose run --rm -T --no-deps productor python pipeline/productor.py --prefijo w --rafaga --n 16 >>"$LOG" 2>&1
    sleep 25
    info "  enviando 300 consultas a 100/min; la captura se toma a los 100 s"
    docker compose run --rm -T --no-deps productor python pipeline/productor.py --tasa-min 100 --n 300 >>"$LOG" 2>&1 &
    PROD=$!
    sleep 100     # unos 50 micro-lotes en los gráficos
    QID="$(curl -s http://localhost:4040/StreamingQuery/ | grep -o 'statistics/\??id=[0-9a-f-]*' | head -1)"
    if [ -n "$QID" ]; then
      web cap_11_spark_ui "11.3/11.5 Spark UI: estadísticas de la consulta en streaming" "http://localhost:4040/StreamingQuery/$QID" 2400
    else
      web cap_11_spark_ui "11.3/11.5 Spark UI: pestaña Structured Streaming" "http://localhost:4040/StreamingQuery/" 1000
    fi
    kill $PROD 2>/dev/null
    docker ps -q --filter "name=pc-streaming-productor-run" | xargs -r docker stop >/dev/null 2>&1
    docker ps -q --filter "name=pc-streaming-spark-run" | xargs -r docker stop >/dev/null 2>&1
    docker compose down >/dev/null 2>&1
  )
  [ -s "$OUT/cap_11_spark_ui.png" ] && OK+=("cap_11_spark_ui.png") || FALLO+=("cap_11_spark_ui")
fi

# ---------------------------------------------------------------- resumen
echo
info "Listo. Capturas en servicio/resultados/capturas/"
for f in "${OK[@]}"; do verde "  ✔ $f"; done
for f in "${FALLO[@]}"; do rojo "  ✘ $f"; done
echo
echo "Queda a mano: el notebook en Colab con GPU T4 y la salida de la Tabla 9 (8.4.6):"
echo "  grim -g \"\$(slurp)\" servicio/resultados/capturas/cap_8_4_e_colab.png"
[ "$SPARK" = 0 ] && echo "Spark UI (11.3/11.5): vuelve a ejecutar con --spark"
