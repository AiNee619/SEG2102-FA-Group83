"""Shared settings. Change values here, never inside other files."""
import os

# Admin user (created by docker-compose). Used for loading data and setup.
ADMIN_URI = os.getenv("ADMIN_URI", "mongodb://admin:admin123@localhost:27017/?authSource=admin")
# Read-only analyst user (created by mongo/setup.py). Used for all benchmark queries.
ANALYST_URI = os.getenv("ANALYST_URI", "mongodb://analyst:analyst123@localhost:27017/smartgrid?authSource=smartgrid")

DB_NAME = "smartgrid"

RAW_DIR = "data/raw"            # downloaded CSV/XLSX files go here
CLEAN_DIR = "data/clean"        # prepare.py writes standard CSVs here

SEGMENT_CAP = 500               # max readings per TCB segment document (E8 varies this)
K_RANGE = range(2, 9)           # k values tried by the elbow method (E7)
RANDOM_SEED = 42
REPS = 10                       # each query repeated 10 times, like the base paper
