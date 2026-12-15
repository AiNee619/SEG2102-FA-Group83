# One-command rerun of the whole study (Windows PowerShell).
# Run from the repository root:   powershell -ExecutionPolicy Bypass -File scripts\run_everything.ps1
# Needs: Docker Desktop running, Python with `pip install -r requirements.txt` done,
#        raw files in data\raw\ (see README). Full run takes several hours (10M-row datasets).
$ErrorActionPreference = "Stop"
function Run($cmd) { Write-Host "`n>>> $cmd" -ForegroundColor Cyan; Invoke-Expression $cmd; if ($LASTEXITCODE) { throw "failed: $cmd" } }

Run "docker compose up -d"
Start-Sleep -Seconds 10
Run "python -m mongo.setup"
Run "python -m pytest tests -q"
Run "python -m scripts.demo_validation"

# data (LCA conversion only if the workbook is present)
if ((Test-Path "data\raw\LCA.xlsx") -or (Test-Path "data\raw\BDD_E.xlsx") -or (Test-Path "data\raw\Load Consumption Data Algeria.xlsx")) { Run "python -m data.convert_lca" }
Run "python -m data.prepare --drift"
Run "python -m data.prepare --scale 9"
Run "python -m data.prepare --scale 42"
Run "python -m data.prepare --scale 83"

# main experiments (B0-B5 + P1) on the three real datasets
Run "python -m benchmarks.run_all --data AEP"
Run "python -m benchmarks.run_all --data HECPR"
Run "python -m benchmarks.run_all --data LCA"
# scalability (B0 skipped automatically: multi-meter data)
Run "python -m benchmarks.run_all --data AEP_x9"
Run "python -m benchmarks.run_all --data AEP_x42"
Run "python -m benchmarks.run_all --data AEP_x83"
# sensitivity
Run "python -m benchmarks.run_all --data AEP --k 5 --tag k5"
Run "python -m benchmarks.run_all --data AEP --cap 100 --tag cap100"
# drift (P1 vs P2 vs full rebuild)
Run "python -m benchmarks.drift --data AEP_drift"
Run "python -m benchmarks.drift --data HECPR_drift"
Run "python -m benchmarks.drift --data LCA_drift"
# figures
Run "python -m plots.make_plots"
Write-Host "`nDone. Results in results\, figures in plots\." -ForegroundColor Green