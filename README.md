# Adaptive TCB-Mongo

**A drift-aware hybrid temporal-consumption indexing framework on MongoDB for scalable smart grid data retrieval**

## SEG2102 Database Management Systems
## Final Assessment - Group 83

| Member | Role |
| --- | --- |
| Alyssa | Research and Background (Group leader) |
| Kai Qi | Methodology and Technical Work |
| Ainee | Evaluation and Findings |

---

## What this project does

Smart meters record electricity use every hour, so a grid quickly collects millions of readings. A common question is a **hybrid query**: "find readings between time t1 and t2 where consumption is between c1 and c2". These are the only two conditions that are well-served by normal single-key indexes.

Our base paper, the **TCB-Tree** [1], groups consecutive readings with the same consumption level (found by k-means) into segments and indexes them by time and level. It is an in-memory Python structure with fixed levels, tested on about 121K readings.

This project extends it in three ways:

1. **TCB-Mongo:** Each segment is stored as a MongoDB document (a "bucket") with its time range, level and min/max consumption. Indexes on these fields let MongoDB skip most segments.
2. **Adaptive levels:** Online k-means detects when consumption patterns drift and re-segments only recent data, instead of rebuilding the whole index.
3. **Large-scale evaluation:** Comparison with MongoDB's own indexes and time-series collections on up to 10 million readings, measuring latency, storage, ingestion cost and correctness.

The design also enforces **data integrity** (schema validation) and **access control** (role-based users).

---

## Repository structure

```
.
├── config.py                  all settings (connection strings, segment cap, k range, repetitions)
├── docker-compose.yml         MongoDB 7.0 Community container (mongo:7.0)
├── requirements.txt           Python libraries
├── data/
│   ├── convert_lca.py         converts LCA from daily-wide to hourly-long format
│   ├── prepare.py             cleans datasets, builds scaled and drift copies
│   ├── raw/                   downloaded datasets (not in git)
│   └── clean/                 cleaned datasets: AEP, HECPR, LCA + drift copies (in git);
│                              scaled copies AEP_x9/42/83 are rebuilt, not stored
├── mongo/
│   └── setup.py               schema validators, roles and users
├── tcb_mongo/
│   ├── levels.py              static and adaptive k-means consumption levels
│   ├── segmenter.py           builds segments and stores them in MongoDB
│   └── query.py               time, consumption and hybrid queries
├── baselines/
│   ├── mongo_baselines.py     MongoDB baselines B1-B5
│   ├── tcb_original.py        wrapper for the original TCB-Tree (B0)
│   └── original_tcb_tree/     authors' original notebook, unchanged
├── benchmarks/
│   ├── run_all.py             main experiments (E1-E5, E7-E9)
│   └── drift.py               drift experiment (E6)
├── plots/
│   └── make_plots.py          figures for the paper
├── scripts/
│   ├── run_everything.ps1     one-command rerun of the whole study (Windows)
│   ├── run_everything.sh      the same for macOS / Linux
│   ├── demo_validation.py     shows rejected invalid documents and denied actions
│   └── demo_*.py              small demos of TCB-Mongo, baselines and drift detection
├── tests/
│   └── test_correctness.py    3 tests: P1 and P2 vs a brute-force filter, re-segmentation boundary
└── results/                   experiment CSV outputs
```

---

## Requirements

- Python 3.12 or 3.13
- Docker Desktop (runs MongoDB 7.0 Community, image mongo:7.0)
- Git
- About 20 GB free disk space; 16 GB RAM recommended for the 10M-reading runs

---

## Setup

```powershell
git clone https://github.com/AiNee619/SEG2102-FA-Group83.git
cd SEG2102-FA-Group83

docker compose up -d                 # start MongoDB 7.0 Community (container mongo7)
python -m venv venv
venv\Scripts\activate                # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

python -m mongo.setup                # validators, roles and users
python -m pytest tests -q            # expected: 3 passed
python -m scripts.demo_validation    # expected: 5/5 invalid documents rejected, 2/2 actions denied
```

---

## Reproduce everything with one command

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_everything.ps1     # Windows
bash scripts/run_everything.sh                                          # macOS / Linux
```

This starts MongoDB, runs the setup, tests and validation demo, prepares all datasets, runs every
experiment and draws the figures. The 10M-reading runs take several hours. Each step is listed
below if you want to run them one by one.

---

## Datasets

The cleaned datasets used in the paper are already in `data/clean/` (AEP, HECPR, LCA and their drift
copies), so the experiments can run without downloading anything. To rebuild them from the original
sources, download the raw files into `data/raw/`:

| Dataset | Source | File | Records |
| --- | --- | --- | --- |
| AEP (American Electric Power, hourly) | https://www.kaggle.com/datasets/robikscube/hourly-energy-consumption | `AEP_hourly.csv` | 121,273 raw / 121,269 clean |
| HECPR (hourly electricity consumption and production) | https://www.kaggle.com/datasets/stefancomanita/hourly-electricity-consumption-and-production | `electricityConsumptionAndProductioction.csv` | 62,810 raw / 62,799 clean |
| LCA (load consumption, Algeria) | https://doi.org/10.17632/z5x2d3mhw7.1 | file `BDD_E.xlsx` inside the zip (or save as `LCA.xlsx`) | 4,907 raw days (117,768 hourly values); 492 duplicated days removed, leaving 4,415 days after removing duplicates = 105,960 hourly rows |

Cleaning removes unreadable values and duplicate timestamps. Check each dataset's licence on its page
before redistributing the raw files.

HECPR has more records than the 46,011 reported in [1] because the dataset has since been extended.

Prepare the data:

```powershell
python -m data.convert_lca            # LCA: daily rows with 24 hour columns -> hourly rows (prints duplicate days)
python -m data.prepare --drift        # clean all datasets into (meter_id, ts, kwh) + drift copies
python -m data.prepare --scale 9      # ~1.1M readings
python -m data.prepare --scale 42     # ~5.1M readings
python -m data.prepare --scale 83     # ~10M readings
```

---

## Running the experiments

```powershell
# quick check (about 1 minute)
python -m benchmarks.run_all --data HECPR --n 1 --reps 2 --tag quick

# main experiments
python -m benchmarks.run_all --data AEP
python -m benchmarks.run_all --data LCA
python -m benchmarks.run_all --data HECPR

# scalability (B0 is skipped automatically: it supports one meter only)
python -m benchmarks.run_all --data AEP_x9
python -m benchmarks.run_all --data AEP_x42
python -m benchmarks.run_all --data AEP_x83

# sensitivity
python -m benchmarks.run_all --data AEP --k 5 --tag k5
python -m benchmarks.run_all --data AEP --cap 100 --tag cap100

# drift (P1 vs P2 vs full rebuild, with a correctness check)
python -m benchmarks.drift --data AEP_drift
python -m benchmarks.drift --data HECPR_drift
python -m benchmarks.drift --data LCA_drift

# figures
python -m plots.make_plots
```

Results are written to `results/` as CSV files and figures to `plots/`.

### Methods compared

| ID | Method |
| --- | --- |
| B0 | Original TCB-Tree (in-memory, authors' code) |
| B1 | MongoDB collection scan |
| B2 | MongoDB index on time |
| B3 | MongoDB index on consumption |
| B4 | MongoDB compound index on time and consumption |
| B5 | MongoDB native time-series collection |
| P1 | TCB-Mongo with static levels |
| P2 | Adaptive TCB-Mongo (proposed) |

### Measurement protocol

Each query: 1 warm-up run, then 10 timed runs. Per query the mean and standard deviation are recorded;
per method and query type the mean and p95 are reported. Every method's answer is checked against the
full collection scan (B1); in the drift experiment, against a brute-force pandas filter. Queries run as
the read-only `analyst` user. B0 runs in Python memory with the authors' settings (n = 0, k = 3, whole
dataset as one chunk), on the single-meter datasets only; its latency has no client/server round trip.

Output files in `results/`: `load_*` (ingestion time, B0 memory), `storage_*` (collStats sizes),
`latency_*` (every query x method: mean, sd, docs/keys examined, correct), `summary_*` (mean, p95,
mean sd, all_correct per method and query type), `drift_*` (P1 / P2 / rebuild).

---

## Execution evidence

Screenshots of the real runs on our test laptop (Windows 11, 32 GB RAM, MongoDB 7.0 in Docker) are in
`docs/screenshots/`. Every number in the report's tables comes from the CSV files in `results/`, which
these runs produced.

| Screenshot | What it shows | Report |
| --- | --- | --- |
| `run_docker.png` | MongoDB 7.0 container `mongo7` running | Section III-H |
| `run_pytest.png` | `pytest tests -q`: 3 correctness tests passed | Section IV-E |
| `validator.png`, `bad_insert.png`, `demo_validation.png` | Schema validator and rejected invalid inserts | Section IV-B, Figs. 3-4 |
| `ingest_denied.png`, `analyst_denied.png` | Role-based access control: denied read and denied insert | Section IV-B, Fig. 5 |
| `results_AEP_HECPR_LCA.png` | Git history and saved summaries of the AEP, HECPR and LCA runs (175 queries, 10 reps) | Table XI |
| `run_AEP_x9.png` | `run_all --data AEP_x9 --reps 2 --n 2` (1,091,421 rows), all results correct | Tables VIII, XV |
| `run_AEP_x42.png` | `run_all --data AEP_x42 --reps 2 --n 2` (5,093,298 rows), all results correct | Table XV |
| `results_AEP_x83.png` | Git history and saved summary of the AEP_x83 run (10,065,327 rows) | Table XV |
| `run_drift.png` | `drift` on AEP, HECPR and LCA: static vs adaptive vs full rebuild | Table XVI |
| `run_AEP_k5_1.png`, `run_AEP_k5_2.png` | Sensitivity run with k = 5 levels | Section V-C |
| `run_AEP_cap100_1.png`, `run_AEP_cap100_2.png` | Sensitivity run with a segment cap of 100 | Section V-C |
| `run_plots.png` | `python plots/make_plots.py` drawing the figures in `plots/` | Figures |

Notes: the scaled datasets (AEP_x9, AEP_x42, AEP_x83) use 2 queries per workload cell (70 queries) and
2 timed runs per query; the base datasets use 5 queries per cell (175 queries) and 10 timed runs. B0 runs
only on the single-meter base datasets.

## Experimental environment

| Component | Value |
| --- | --- |
| OS | Windows 11 Home Single Language |
| CPU | Intel Core Ultra 5 125H |
| RAM | 32 GB (32,189 MB) |
| Docker | 29.10.1 |
| MongoDB | 7.0 Community, Docker image `mongo:7.0`, container `mongo7`; exact patch 7.0.x (check with `docker exec mongo7 mongod --version`), standalone, WiredTiger cache 4 GB (a 0.5 GB memory-pressure setting is prepared in `docker-compose.yml` but was not run) |
| Python | 3.13.7; library versions in `results/versions.txt` |

Save files from PowerShell with `Out-File -Encoding utf8` (plain `>` writes UTF-16, which GitHub shows garbled):
`pip freeze | Out-File -Encoding utf8 results/versions.txt`.

---

## References

[1] A. Brahmia, Z. Kouahla, A. E. Benrazek, B. Farou, and H. Seridi, "Hybrid tree-based indexing for efficient data retrieval in Smart Grids," *Computers and Electrical Engineering*, vol. 131, 110973, 2026, doi: 10.1016/j.compeleceng.2026.110973. Code: https://github.com/abdelbacet-brahmia/TCB-Tree

The original TCB-Tree notebook in `baselines/original_tcb_tree/` is the authors' work, included for
reproduction as baseline B0. It is unchanged except for two fixes marked `FIX (our team)`: two
variables the notebook left undefined are set to the authors' own values, and Python's recursion limit
is raised for the deep tree (details in `baselines/original_tcb_tree/SOURCE.md`). In
`baselines/tcb_original.py`, only the wrapper class `TCBOriginal` is our code.