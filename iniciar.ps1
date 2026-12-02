# Arranque de todo el sistema con un comando en Windows (secciones 8.1 a 8.4). Equivale a iniciar.sh.
#   .\iniciar.ps1            descarga y verifica los datos, levanta MLflow + Model Registry y el servicio
#   .\iniciar.ps1 -MLflow    además abre la interfaz de MLflow
#   .\iniciar.ps1 -Detener   detiene los contenedores (los datos de operación siguen en el volumen pc-datos)
# Requisitos: Docker Desktop (Compose >= 2.24). No hace falta Python. iniciar.bat lo llama con doble clic.
param([switch]$MLflow, [switch]$Detener)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

function Paso($t) { Write-Host "`n==> $t" -ForegroundColor Cyan }
function Falla($t) { Write-Host "ERROR: $t" -ForegroundColor Red; Read-Host 'Pulsa Enter para salir' | Out-Null; exit 1 }

if ($Detener) {
    docker compose -f servicio/docker-compose.yml down
    docker compose -f tracking/docker-compose.yml down
    Write-Host 'Detenido. Los accesos y las personas registradas siguen en el volumen pc-datos (down -v los borra).'
    exit 0
}

# ------------------------------------------------------------------ requisitos
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Falla 'Docker Desktop no está instalado' }
docker info *> $null
if ($LASTEXITCODE -ne 0) { Falla 'Docker no responde: abre Docker Desktop y espera a que diga "Engine running"' }
$vc = (docker compose version --short) -replace '^v', ''
if ([version]($vc -replace '[^0-9.].*$', '') -lt [version]'2.24.0') { Falla "se necesita Docker Compose >= 2.24 (tienes $vc)" }

# ------------------------------------------------------------------ 1. datos del Release
Paso 'Comprobando los datos (data/fuentes.json)'
$fuentes = Get-Content data/fuentes.json -Raw -Encoding UTF8 | ConvertFrom-Json
$base = if ($env:DATOS_URL) { $env:DATOS_URL } else { $fuentes.base_url }
New-Item -ItemType Directory -Force descargas | Out-Null
foreach ($p in $fuentes.paquetes) {
    if (Test-Path $p.verificacion) { Write-Host "Datos completos: $($p.archivo)"; continue }
    if (-not $p.sha256) { Falla "data/fuentes.json no tiene el SHA-256 de $($p.archivo)" }
    $zip = Join-Path 'descargas' $p.archivo
    $ok = (Test-Path $zip) -and ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -eq $p.sha256)
    if (-not $ok) {
        Write-Host "Descargando $($p.archivo) ..."
        $ProgressPreference = 'SilentlyContinue'
        try { Invoke-WebRequest -Uri "$base/$($p.archivo)" -OutFile "$zip.part" -UseBasicParsing }
        catch { Falla "no se pudo descargar $base/$($p.archivo)" }
        Move-Item -Force "$zip.part" $zip
    }
    if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $p.sha256) { Falla "SHA-256 de $($p.archivo) no coincide con data/fuentes.json" }
    Write-Host "SHA-256 correcto: $($p.archivo)"
    Expand-Archive -Force $zip -DestinationPath .
    if (-not (Test-Path $p.verificacion)) { Falla "$($p.archivo) no contiene $($p.verificacion)" }
    Write-Host "Datos completos: $($p.archivo)"
}

# ------------------------------------------------------------------ 2. MD5 de pesos y galería
$cfg = Get-Content artefactos/config.json -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($n in 'facenet_ft_final.pt', 'galeria_final.npz') {
    $real = (Get-FileHash "artefactos/$n" -Algorithm MD5).Hash.ToLower()
    if ($real -ne $cfg.md5.$n) { Falla "MD5 de artefactos/$n no coincide con config.json" }
    Write-Host "MD5 correcto: artefactos/$n"
}

# ------------------------------------------------------------------ 3. servicio/.env
if (-not (Test-Path servicio/.env)) {
    $bytes = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secreto = -join ($bytes | ForEach-Object { $_.ToString('x2') })
    (Get-Content servicio/.env.example -Encoding UTF8) -replace '^ADMIN_SECRET=.*', "ADMIN_SECRET=$secreto" |
        Set-Content servicio/.env -Encoding ASCII
    Write-Host 'Creado servicio/.env (usuario admin, contraseña de demostración admin123: cámbiala en ese archivo)'
}
New-Item -ItemType Directory -Force mlruns, modelos | Out-Null
$env:GIT_COMMIT = (git rev-parse --short HEAD 2>$null); if (-not $env:GIT_COMMIT) { $env:GIT_COMMIT = 'desconocido' }

function Esperar($url, $seg, $quien) {
    Write-Host "Esperando a que $quien responda en $url ..."
    $fin = (Get-Date).AddSeconds($seg)
    while ((Get-Date) -lt $fin) {
        try { if ((Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 4).StatusCode -eq 200) { return $true } } catch {}
        Start-Sleep 3
    }
    return $false
}

# ------------------------------------------------------------------ 4. MLflow y Model Registry
Paso 'Levantando MLflow y el Model Registry...'
docker compose -f tracking/docker-compose.yml up -d --build
$codigo = docker inspect -f '{{.State.ExitCode}}' pc-mlflow-init
if ($LASTEXITCODE -ne 0 -or $codigo -ne '0') { docker logs pc-mlflow-init 2>&1 | Select-Object -Last 30; Falla 'el registro inicial de MLflow falló' }
if (-not (Esperar 'http://localhost:5000/health' 120 'MLflow')) { Falla 'MLflow no respondió' }

# ------------------------------------------------------------------ 5. servicio
Paso 'Construyendo y levantando el servicio...'
docker compose -f servicio/docker-compose.yml up -d --build
if (-not (Esperar 'http://localhost:8000/health' 240 'el servicio')) { docker logs pc-servicio-api 2>&1 | Select-Object -Last 30; Falla 'el servicio no respondió' }

Paso 'Listo: garita en http://localhost:8000/ui · MLflow en http://localhost:5000'
Start-Process 'http://localhost:8000/ui'
if ($MLflow) { Start-Process 'http://localhost:5000' }
