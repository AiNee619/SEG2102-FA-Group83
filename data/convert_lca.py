"""Convert LCA (one row per day, columns 1h..24h) into hourly rows: data/raw/LCA_long.csv.

Download the LCA workbook from Mendeley Data (https://doi.org/10.17632/z5x2d3mhw7.1) and save it
in data/raw/ as LCA.xlsx. The original file name inside the Mendeley zip, BDD_E.xlsx, also works.

Usage:  python -m data.convert_lca
"""
import os

import pandas as pd

from config import RAW_DIR

CANDIDATES = ["LCA.xlsx", "BDD_E.xlsx", "Load Consumption Data Algeria.xlsx"]


def find_input():
    for name in CANDIDATES:
        path = os.path.join(RAW_DIR, name)
        if os.path.exists(path):
            return path
    raise FileNotFoundError(f"put the LCA workbook in {RAW_DIR}/ as one of: {CANDIDATES}")


def main():
    src = find_input()
    lca = pd.read_excel(src)
    before = len(lca)
    lca = lca.drop_duplicates(subset="Date")
    print(f"LCA ({os.path.basename(src)}): {before} days, removed {before - len(lca)} duplicated days, "
          f"{len(lca)} remain")

    long = lca.melt(id_vars="Date", var_name="hour", value_name="Consumption")
    long["hour"] = long["hour"].astype(str).str.replace("h", "").astype(int)
    long["Datetime"] = pd.to_datetime(long["Date"]) + pd.to_timedelta(long["hour"] - 1, unit="h")
    long = long[["Datetime", "Consumption"]].sort_values("Datetime")
    out = os.path.join(RAW_DIR, "LCA_long.csv")
    long.to_csv(out, index=False)
    print(f"{out}: {len(long):,} rows")


if __name__ == "__main__":
    main()