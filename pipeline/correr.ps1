# Una corrida completa y automática: tópicos limpios -> Spark -> calentamiento -> productor -> análisis.
# Ejemplos (desde PC_RP\pipeline):
#   .\correr.ps1 -Run v10_c2_r1  -Cores 2 -Tasa 10  -N 60
#   .\correr.ps1 -Run v100_c2_r1 -Cores 2 -Tasa 100 -N 300
#   .\correr.ps1 -Run v500_c2_r1 -Cores 2 -Tasa 500 -N 1000
#   .\correr.ps1 -Run sp_c1_r1   -Cores 1 -Rafaga -N 600      (speedup: repetir con -Cores 2 y 4)
param([Parameter(Mandatory)][string]$Run, [int]$Cores = 2, [double]$Tasa = 100, [int]$N = 300, [switch]$Rafaga, [int]$Calentamiento = 16)
Set-Location $PSScriptRoot
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
foreach ($p in ".\datos\ckpt\$Run", ".\datos\salida\$Run") { if (Test-Path $p) { Remove-Item -Recurse -Force $p } }
docker compose run --rm -T herramientas rm -rf /rapido/salida/$Run /rapido/ckpt/$Run | Out-Null
.\nueva_corrida.ps1 | Out-Null
$env:SPARK_CORES = $Cores
New-Item -ItemType Directory -Force ".\datos\salida" | Out-Null
$logS = ".\datos\salida\$Run.spark.log"
$total = $N + $Calentamiento
$sp = Start-Process docker -PassThru -NoNewWindow -RedirectStandardOutput $logS -RedirectStandardError "$logS.err" -ArgumentList @(
  'compose','run','--rm','-T','spark','python','pipeline/stream_identificacion.py','--run',$Run,'--cores',$Cores,'--total',$total,'--ocioso-s',180)
Write-Host "Spark arrancando ($Cores núcleos)..."
while (-not (Test-Path ".\datos\salida\$Run\progreso.jsonl")) { Start-Sleep -Seconds 2; if ($sp.HasExited) { throw "Spark terminó antes de arrancar: revisa $logS.err" } }
Start-Sleep -Seconds 5
Write-Host "Calentamiento ($Calentamiento mensajes)..."
docker compose run --rm -T productor python pipeline/productor.py --prefijo w --rafaga --n $Calentamiento | Out-Null
Start-Sleep -Seconds 25
Write-Host "Carga real: N=$N, " $(if ($Rafaga) { 'ráfaga' } else { "$Tasa consultas/min" })
$args2 = @('--n', $N); if ($Rafaga) { $args2 += '--rafaga' } else { $args2 += @('--tasa-min', $Tasa) }
docker compose run --rm -T productor python pipeline/productor.py @args2
$limite = if ($Rafaga) { 600 } else { [int]($N / $Tasa * 60) + 300 }
if (-not $sp.WaitForExit($limite * 1000)) { Write-Host "Tiempo límite: se detiene Spark (el atraso quedó registrado)"; docker ps -q --filter "name=pc-streaming-spark-run" | ForEach-Object { docker stop $_ | Out-Null } }
docker compose run --rm -T herramientas python pipeline/analizar.py --run $Run | Tee-Object ".\datos\salida\$Run\resumen.txt"
Write-Host "Resumen guardado en datos\salida\$Run\resumen.txt"
