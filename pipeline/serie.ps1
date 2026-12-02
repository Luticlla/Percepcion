# Series de corridas (cada condicion se repite -Rep veces, intercaladas para que la deriva del equipo no sesgue una condicion).
#   .\serie.ps1 -Que h2       # V/10 (60 consultas a 10/min) y V (300 a 100/min), 2 nucleos  -> H2
#   .\serie.ps1 -Que estres   # 5V (1000 consultas a 500/min), 2 nucleos
#   .\serie.ps1 -Que speedup  # rafaga de 600 con 1, 2 y 4 nucleos
#   .\serie.ps1 -Que todo     # las tres series, una tras otra (~3 h)
# Si una corrida ya tiene resumen.txt, se omite (se puede interrumpir y reanudar).
param([Parameter(Mandatory)][ValidateSet('h2','estres','speedup','todo')][string]$Que, [int]$Rep = 3)
Set-Location $PSScriptRoot
if ($Que -eq 'todo') { foreach ($q in 'h2','estres','speedup') { & $PSCommandPath -Que $q -Rep $Rep }; return }
function Corrida([string]$run, [int]$cores, [double]$tasa, [int]$n, [bool]$raf = $false) {
  if (Test-Path ".\datos\salida\$run\resumen.txt") { Write-Host "== $run ya existe, se omite"; return }
  Write-Host "`n==== $run ($(Get-Date -Format HH:mm)) ===="
  if ($raf) { .\correr.ps1 -Run $run -Cores $cores -N $n -Rafaga } else { .\correr.ps1 -Run $run -Cores $cores -Tasa $tasa -N $n }
}
for ($r = 1; $r -le $Rep; $r++) {
  switch ($Que) {
    'h2'      { Corrida "v10_c2_r$r" 2 10 60; Corrida "v100_c2_r$r" 2 100 300 }
    'estres'  { Corrida "v500_c2_r$r" 2 500 1000 }
    'speedup' { foreach ($c in 1, 2, 4) { Corrida "sp_c${c}_r$r" $c 0 600 $true } }
  }
}
Write-Host "`nSerie '$Que' terminada. Resumenes en datos\salida\*\resumen.txt"
