"""Convert LCA (Load Consumption Data Algeria.xlsx: one row per day, columns 1h..24h) into hourly rows."""
import pandas as pd

lca = pd.read_excel("data/raw/LCA.xlsx")
before = len(lca)
lca = lca.drop_duplicates(subset="Date")
print(f"LCA: {before} days, removed {before - len(lca)} duplicated days, {len(lca)} remain")

long = lca.melt(id_vars="Date", var_name="hour", value_name="Consumption")
long["hour"] = long["hour"].str.replace("h", "").astype(int)
long["Datetime"] = pd.to_datetime(long["Date"]) + pd.to_timedelta(long["hour"] - 1, unit="h")
long = long[["Datetime", "Consumption"]].sort_values("Datetime")
long.to_csv("data/raw/LCA_long.csv", index=False)
print("LCA_long.csv:", len(long), "rows")
