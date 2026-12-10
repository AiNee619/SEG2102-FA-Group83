"""Turn the raw datasets into one standard format: meter_id, ts, kwh.

Usage:
    python -m data.prepare                # clean AEP, HECPR, LCA
    python -m data.prepare --scale 83     # also build a ~10M-row scaled AEP set
    python -m data.prepare --drift        # also build drifted copies
"""
import argparse
import os

import numpy as np
import pandas as pd

from config import RAW_DIR, CLEAN_DIR, RANDOM_SEED

# Check the column names against each file's header the first time you run this.
DATASETS = {
    "AEP":   {"file": "AEP_hourly.csv", "time": "Datetime", "value": "AEP_MW"},
    "HECPR": {"file": "electricityConsumptionAndProductioction.csv", "time": "DateTime", "value": "Consumption"},
    # LCA comes as a wide Excel sheet (one column per hour). Convert it to long format
    # first with transform_wide_to_long() from the authors' notebook, save as LCA_long.csv.
    "LCA":   {"file": "LCA_long.csv", "time": "Datetime", "value": "Consumption"},
}


def load_clean(name: str) -> pd.DataFrame:
    cfg = DATASETS[name]
    df = pd.read_csv(os.path.join(RAW_DIR, cfg["file"]))
    df = df[[cfg["time"], cfg["value"]]].rename(columns={cfg["time"]: "ts", cfg["value"]: "kwh"})
    df["ts"] = pd.to_datetime(df["ts"], errors="coerce")
    df["kwh"] = pd.to_numeric(df["kwh"], errors="coerce")
    df = df.dropna().drop_duplicates(subset="ts").sort_values("ts").reset_index(drop=True)
    df.insert(0, "meter_id", f"{name}-000")
    return df


def scale(df: pd.DataFrame, n_meters: int, seed: int = RANDOM_SEED) -> pd.DataFrame:
    """Simulate n_meters meters from one real profile: each copy gets its own size factor
    and 5% random noise, so values differ but daily and seasonal shapes stay real."""
    rng = np.random.default_rng(seed)
    parts = []
    for m in range(n_meters):
        part = df[["ts", "kwh"]].copy()
        factor = rng.uniform(0.7, 1.3)
        part["kwh"] = (part["kwh"] * factor * rng.normal(1.0, 0.05, len(part))).round(2)
        part.insert(0, "meter_id", f"M{m:04d}")
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def inject_drift(df: pd.DataFrame, start_frac: float = 0.5, growth: float = 0.3) -> pd.DataFrame:
    """Gradual drift: after start_frac of the time span, consumption rises linearly
    until it is (1 + growth) times higher at the end. Models new appliances / EV charging."""
    out = df.copy()
    t = (out["ts"] - out["ts"].min()) / (out["ts"].max() - out["ts"].min())
    ramp = np.clip((t - start_frac) / (1 - start_frac), 0, 1)
    out["kwh"] = (out["kwh"] * (1 + growth * ramp)).round(2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", type=int, default=0, help="number of simulated meters from AEP")
    ap.add_argument("--drift", action="store_true")
    args = ap.parse_args()
    os.makedirs(CLEAN_DIR, exist_ok=True)

    for name in DATASETS:
        path = os.path.join(RAW_DIR, DATASETS[name]["file"])
        if not os.path.exists(path):
            print(f"skip {name}: {path} not found")
            continue
        df = load_clean(name)
        df.to_csv(os.path.join(CLEAN_DIR, f"{name}.csv"), index=False)
        print(f"{name}: {len(df):,} rows")
        if args.drift:
            inject_drift(df).to_csv(os.path.join(CLEAN_DIR, f"{name}_drift.csv"), index=False)

    if args.scale:
        aep = pd.read_csv(os.path.join(CLEAN_DIR, "AEP.csv"), parse_dates=["ts"])
        big = scale(aep, args.scale)
        big.to_csv(os.path.join(CLEAN_DIR, f"AEP_x{args.scale}.csv"), index=False)
        print(f"AEP_x{args.scale}: {len(big):,} rows")


if __name__ == "__main__":
    main()
