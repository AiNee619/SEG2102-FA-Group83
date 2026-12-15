"""E6: static vs adaptive vs full rebuild on drifting data.

Data arrives month by month (streaming). Three variants, built one after another:
  static   = P1: levels fitted on the first half only, never updated
  adaptive = P2: online k-means; on drift, re-segment only the last `window_days`
  rebuild  = oracle: levels refitted on ALL data and the whole index rebuilt (best possible, most costly)

Usage:  python -m benchmarks.drift --data AEP_drift
"""
import argparse
import os
import time
from datetime import timedelta

import pandas as pd
from pymongo import MongoClient

from benchmarks.run_all import key_set, make_queries, timed
from config import ADMIN_URI, ANALYST_URI, DB_NAME, CLEAN_DIR, SEGMENT_CAP
from mongo.setup import reset_collection
from tcb_mongo.levels import StaticLevels, AdaptiveLevels, choose_k
from tcb_mongo.query import TCBQuery
from tcb_mongo.segmenter import (SEGMENTS, MODELS, META, build_segments, create_indexes,
                                 load_tcb, resegment_since, save_max_span)


def fresh(db):
    reset_collection(db, SEGMENTS)
    db[MODELS].drop()
    db[META].drop()
    create_indexes(db)


def stream(db, df, levels, adaptive, window_days):
    """Insert month by month. Returns (total insert seconds, re-segment seconds, drift events)."""
    df = df.copy()
    df["month"] = df["ts"].dt.to_period("M")
    ins_s = reseg_s = 0.0
    events = 0
    db[MODELS].replace_one({"_id": levels.version}, levels.to_doc(), upsert=True)
    for _, part in df.groupby("month"):
        part = part.drop(columns="month")
        drift = adaptive and levels.update(part["kwh"].to_numpy())
        t = time.perf_counter()
        db[SEGMENTS].insert_many(build_segments(part, levels, SEGMENT_CAP), ordered=False)
        ins_s += time.perf_counter() - t
        if drift:
            events += 1
            since = part["ts"].min() - timedelta(days=window_days)
            reseg_s += resegment_since(db, since.to_pydatetime(), levels)
    save_max_span(db)
    return ins_s, reseg_s, events


def brute(df, q):
    """Ground truth from pandas on the WHOLE inserted dataset."""
    m = ((df["ts"] >= q["t1"]) & (df["ts"] <= q["t2"]) &
         (df["kwh"] >= q["c1"]) & (df["kwh"] <= q["c2"]))
    return sorted(zip(df.loc[m, "meter_id"], df.loc[m, "ts"].dt.to_pydatetime()))


def query_cost(df):
    """Hybrid queries over the drifted second half only.
    Returns (latency Series in ms, True if every query matched the brute-force result)."""
    late = df[df["ts"] >= df["ts"].quantile(0.5)]
    db = MongoClient(ANALYST_URI)[DB_NAME]
    tcb = TCBQuery(db)
    qs = [q for q in make_queries(late) if q["type"] == "hybrid"]
    lat, ok = [], True
    for q in qs:
        ms, _, out = timed(lambda: tcb.run(q["t1"], q["t2"], q["c1"], q["c2"]))
        lat.append(ms)
        ok = ok and key_set(out) == brute(df, q)
    return pd.Series(lat), ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="AEP_drift")
    ap.add_argument("--threshold", type=float, default=0.2)
    ap.add_argument("--window_days", type=int, default=90)
    args = ap.parse_args()
    df = pd.read_csv(os.path.join(CLEAN_DIR, f"{args.data}.csv"), parse_dates=["ts"])
    admin = MongoClient(ADMIN_URI)[DB_NAME]
    first = df[df["ts"] < df["ts"].quantile(0.5)]["kwh"].to_numpy()
    k = choose_k(first[:50_000])
    rows = []

    # static (P1)
    fresh(admin)
    lv = StaticLevels(k).fit(first)
    ins, _, _ = stream(admin, df, lv, adaptive=False, window_days=args.window_days)
    lat, ok = query_cost(df)
    rows.append({"variant": "static_P1", "insert_s": ins, "reseg_s": 0, "events": 0,
                 "mean_ms": lat.mean(), "p95_ms": lat.quantile(0.95), "all_correct": ok})

    # adaptive (P2)
    fresh(admin)
    lv = AdaptiveLevels(k, threshold=args.threshold).fit(first)
    ins, reseg, ev = stream(admin, df, lv, adaptive=True, window_days=args.window_days)
    lat, ok = query_cost(df)
    rows.append({"variant": "adaptive_P2", "insert_s": ins, "reseg_s": reseg, "events": ev,
                 "mean_ms": lat.mean(), "p95_ms": lat.quantile(0.95), "all_correct": ok})

    # full rebuild (oracle)
    fresh(admin)
    lv = StaticLevels(k).fit(df["kwh"].to_numpy())
    t = time.perf_counter()
    load_tcb(admin, df, lv)
    save_max_span(admin)
    rebuild = time.perf_counter() - t
    lat, ok = query_cost(df)
    rows.append({"variant": "full_rebuild", "insert_s": rebuild, "reseg_s": rebuild, "events": 1,
                 "mean_ms": lat.mean(), "p95_ms": lat.quantile(0.95), "all_correct": ok})

    out = pd.DataFrame(rows)
    os.makedirs("results", exist_ok=True)
    out.to_csv(f"results/drift_{args.data}.csv", index=False)
    print(out.to_string(index=False))


if __name__ == "__main__":
    main()