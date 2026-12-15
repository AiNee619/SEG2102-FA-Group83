#!/usr/bin/env bash
# One-command rerun of the whole study (macOS / Linux). Run from the repository root.
set -euo pipefail
run() { echo; echo ">>> $*"; "$@"; }
run docker compose up -d
sleep 10
run python -m mongo.setup
run python -m pytest tests -q
run python -m scripts.demo_validation
if [ -f data/raw/LCA.xlsx ] || [ -f data/raw/BDD_E.xlsx ] || [ -f "data/raw/Load Consumption Data Algeria.xlsx" ]; then run python -m data.convert_lca; fi
run python -m data.prepare --drift
for s in 9 42 83; do run python -m data.prepare --scale $s; done
for d in AEP HECPR LCA AEP_x9 AEP_x42 AEP_x83; do run python -m benchmarks.run_all --data $d; done
run python -m benchmarks.run_all --data AEP --k 5 --tag k5
run python -m benchmarks.run_all --data AEP --cap 100 --tag cap100
for d in AEP_drift HECPR_drift LCA_drift; do run python -m benchmarks.drift --data $d; done
run python -m plots.make_plots
echo "Done. Results in results/, figures in plots/."