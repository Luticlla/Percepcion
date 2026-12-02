# Crea el entorno aislado del proyecto (.venv-pc) con las versiones fijas. Ejecutar con clic derecho > "Ejecutar con PowerShell"
Set-Location $PSScriptRoot
$py = $null
foreach ($v in '3.11','3.12','3.10') { & py "-$v" --version 2>$null; if ($LASTEXITCODE -eq 0) { $py = $v; break } }
if (-not $py) { Write-Host 'No encuentro Python 3.10/3.11/3.12. Instala Python 3.11 desde python.org y vuelve a ejecutar.'; exit 1 }
Write-Host "Usando Python $py"
py "-$py" -m venv .venv-pc
& .\.venv-pc\Scripts\python.exe -m pip install --upgrade pip
& .\.venv-pc\Scripts\python.exe -m pip install torch==2.2.2 torchvision==0.17.2 --index-url https://download.pytorch.org/whl/cpu
& .\.venv-pc\Scripts\python.exe -m pip install facenet-pytorch==2.6.0 "numpy<2" opencv-python-headless pandas
& .\.venv-pc\Scripts\python.exe -c "import torch, numpy, cv2, facenet_pytorch; print('OK torch', torch.__version__, 'numpy', numpy.__version__)"
