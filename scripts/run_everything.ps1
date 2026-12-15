# One-command rerun of the whole study (Windows PowerShell).
# Run from the repository root:   powershell -ExecutionPolicy Bypass -File scripts\run_everything.ps1
# Needs: Docker Desktop running, py with `pip install -r requirements.txt` done,
#        raw files in data\raw\ (see README). Full run takes several hours (10M-row datasets).
$ErrorActionPreference = "Stop"
function Run($cmd) { Write-Host "`n>>> $cmd" -ForegroundColor Cyan; Invoke-Expression $cmd; if ($LASTEXITCODE) { throw "failed: $cmd" } }

Run "docker compose up -d"
Start-Sleep -Seconds 10
Run "py -m mongo.setup"
Run "py -m pytest tests -q"
Run "py -m scripts.demo_validation"

# data (LCA conversion only if the workbook is present)
if ((Test-Path "data\raw\LCA.xlsx") -or (Test-Path "data\raw\BDD_E.xlsx") -or (Test-Path "data\raw\Load Consumption Data Algeria.xlsx")) { Run "py -m data.convert_lca" }
Run "py -m data.prepare --drift"
Run "py -m data.prepare --scale 9"
Run "py -m data.prepare --scale 42"
Run "py -m data.prepare --scale 83"

# main experiments (B0-B5 + P1) on the three real datasets
Run "py -m benchmarks.run_all --data AEP"
Run "py -m benchmarks.run_all --data HECPR"
Run "py -m benchmarks.run_all --data LCA"
# scalability (B0 skipped automatically: multi-meter data)
Run "py -m benchmarks.run_all --data AEP_x9"
Run "py -m benchmarks.run_all --data AEP_x42"
Run "py -m benchmarks.run_all --data AEP_x83"
# sensitivity
Run "py -m benchmarks.run_all --data AEP --k 5 --tag k5"
Run "py -m benchmarks.run_all --data AEP --cap 100 --tag cap100"
# drift (P1 vs P2 vs full rebuild)
Run "py -m benchmarks.drift --data AEP_drift"
Run "py -m benchmarks.drift --data HECPR_drift"
Run "py -m benchmarks.drift --data LCA_drift"
# figures
Run "py -m plots.make_plots"
Write-Host "`nDone. Results in results\, figures in plots\." -ForegroundColor Green