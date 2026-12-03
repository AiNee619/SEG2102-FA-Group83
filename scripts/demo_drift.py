import pandas as pd
from tcb_mongo.levels import AdaptiveLevels

df = pd.read_csv("data/clean/AEP_drift.csv", parse_dates=["ts"])
half = df.ts.quantile(0.5)
lv = AdaptiveLevels(k=4, threshold=0.2).fit(df[df.ts < half].kwh.to_numpy())
print("start boundaries:", lv.bounds.round(0))
for month, part in df[df.ts >= half].groupby(df.ts.dt.to_period("M")):
    if lv.update(part.kwh.to_numpy()):
        print(month, "drift -> version", lv.version, "boundaries:", lv.bounds.round(0))
