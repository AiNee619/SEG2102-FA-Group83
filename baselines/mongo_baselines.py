"""MongoDB baselines B1-B5.

B1-B4 share one collection `readings` ({meter_id, ts, kwh}); each baseline forces its
index with hint(), so all four are tested on identical data.
B5 is a native time-series collection `readings_ts`.
"""
import time

import pandas as pd

from mongo.setup import reset_collection

RAW = "readings"
TS = "readings_ts"

INDEXES = {
    "B2_time": [("ts", 1)],
    "B3_kwh": [("kwh", 1)],
    "B4_time_kwh": [("ts", 1), ("kwh", 1)],
}
HINTS = {
    "B1_scan": [("$natural", 1)],
    "B2_time": "B2_time",
    "B3_kwh": "B3_kwh",
    "B4_time_kwh": "B4_time_kwh",
}


def to_docs(df: pd.DataFrame):
    return [{"meter_id": m, "ts": t.to_pydatetime(), "kwh": float(k)}
            for m, t, k in zip(df["meter_id"], df["ts"], df["kwh"])]


def load_raw(db, df, indexes=tuple(INDEXES), batch=10_000):
    """Load `readings` and build the chosen indexes. Returns timings (E5)."""
    reset_collection(db, RAW)
    t0 = time.perf_counter()
    docs = to_docs(df)
    for i in range(0, len(docs), batch):
        db[RAW].insert_many(docs[i:i + batch], ordered=False)
    t_insert = time.perf_counter() - t0
    for name in indexes:
        db[RAW].create_index(INDEXES[name], name=name)
    return {"insert_s": t_insert, "total_s": time.perf_counter() - t0}


def load_timeseries(db, df, batch=10_000):
    """B5: MongoDB native time-series collection (buckets by meter_id and time)."""
    db[TS].drop()
    db.create_collection(TS, timeseries={"timeField": "ts", "metaField": "meter_id",
                                         "granularity": "hours"})
    t0 = time.perf_counter()
    docs = to_docs(df)
    for i in range(0, len(docs), batch):
        db[TS].insert_many(docs[i:i + batch], ordered=False)
    return {"insert_s": time.perf_counter() - t0, "total_s": time.perf_counter() - t0}


def build_filter(t1=None, t2=None, c1=None, c2=None):
    f = {}
    if t1 is not None:
        f["ts"] = {"$gte": t1, "$lte": t2}
    if c1 is not None:
        f["kwh"] = {"$gte": c1, "$lte": c2}
    return f


def run(db, method, t1=None, t2=None, c1=None, c2=None):
    proj = {"_id": 0, "meter_id": 1, "ts": 1, "kwh": 1}
    f = build_filter(t1, t2, c1, c2)
    if method == "B5_timeseries":
        return list(db[TS].find(f, proj))
    return list(db[RAW].find(f, proj).hint(HINTS[method]))
