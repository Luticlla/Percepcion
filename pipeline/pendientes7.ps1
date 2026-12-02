# Cierra la sección 7: (1) línea base secuencial sin Spark y (2) prueba de caída y reanudación desde el checkpoint. ~25 min.
Set-Location $PSScriptRoot
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

# ---------- (1) Línea base secuencial: 600 imágenes, 1/2/4 hilos de torch, 3 repeticiones ----------
for ($r = 1; $r -le 3; $r++) {
  foreach ($h in 1, 2, 4) {
    $et = "h${h}_r$r"
    if (Test-Path ".\datos\salida\secuencial\$et.json") { continue }
    Write-Host "Secuencial $et ($(Get-Date -Format HH:mm))"
    $env:SPARK_CORES = $h
    docker compose run --rm -T spark python pipeline/secuencial.py --hilos $h --etiqueta $et
  }
}

# ---------- (2) Caída y reanudación ----------
$Run = 'ckpt_r1'
docker compose run --rm -T herramientas rm -rf /rapido/salida/$Run /rapido/ckpt/$Run | Out-Null
if (Test-Path ".\datos\salida\$Run") { Remove-Item -Recurse -Force ".\datos\salida\$Run" }
.\nueva_corrida.ps1 | Out-Null
$env:SPARK_CORES = 2
$sargs = @('compose','run','--rm','-T','spark','python','pipeline/stream_identificacion.py','--run',$Run,'--cores',2,'--total',0,'--ocioso-s',60)
$a = Start-Process docker -PassThru -NoNewWindow -RedirectStandardOutput ".\datos\salida\$Run.a.log" -RedirectStandardError ".\datos\salida\$Run.a.err" -ArgumentList $sargs
while (-not (Test-Path ".\datos\salida\$Run\progreso.jsonl")) { Start-Sleep 2; if ($a.HasExited) { throw 'Spark A no arrancó' } }
Start-Sleep 5
docker compose run --rm -T productor python pipeline/productor.py --prefijo w --rafaga --n 16 | Out-Null
Start-Sleep 25
Write-Host 'Enviando 300 consultas a 100/min; Spark se matará a los 70 s...'
$p = Start-Process docker -PassThru -NoNewWindow -RedirectStandardOutput ".\datos\salida\$Run.prod.log" -RedirectStandardError ".\datos\salida\$Run.prod.err" -ArgumentList @('compose','run','--rm','-T','productor','python','pipeline/productor.py','--tasa-min',100,'--n',300)
Start-Sleep 70
docker ps -q --filter "name=pc-streaming-spark-run" | ForEach-Object { docker kill $_ | Out-Null }
Write-Host "Spark A detenido a la fuerza ($(Get-Date -Format HH:mm:ss)). Reinicio en 10 s con el MISMO checkpoint..."
Start-Sleep 10
$b = Start-Process docker -PassThru -NoNewWindow -RedirectStandardOutput ".\datos\salida\$Run.b.log" -RedirectStandardError ".\datos\salida\$Run.b.err" -ArgumentList $sargs
$p.WaitForExit()
if (-not $b.WaitForExit(400000)) { docker ps -q --filter "name=pc-streaming-spark-run" | ForEach-Object { docker stop $_ | Out-Null } }
docker compose run --rm -T herramientas python pipeline/verificar_reanudacion.py --run $Run --n 300
docker compose run --rm -T herramientas python pipeline/consumidor.py --grupo $Run --ocioso-s 15
Write-Host 'Listo: pendientes de la sección 7 terminados.'
