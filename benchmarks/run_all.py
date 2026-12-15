"""Benchmark runner: loads one dataset into every method (B0-B5, P1), runs the base paper's query
mix, checks correctness, and writes CSVs to results/.

Examples:
    python -m benchmarks.run_all --data AEP                 # E1-E4, E9 on AEP
    python -m benchmarks.run_all --data AEP_x83 --tag cache4g   # E3 at ~10M rows
    python -m benchmarks.run_all --data AEP --k 5 --tag k5  # E7 one k value
    python -m benchmarks.run_all --data AEP --cap 100 --tag cap100   # E8
"""
import argparse
import os
import random
import time

import numpy as np
import pandas as pd
from pymongo import MongoClient

from baselines import mongo_baselines as mb
from baselines.tcb_original import TCBOriginal
from config import ADMIN_URI, ANALYST_URI, DB_NAME, CLEAN_DIR, REPS, RANDOM_SEED, SEGMENT_CAP
from mongo.setup import reset_collection
from tcb_mongo.levels import StaticLevels, choose_k
from tcb_mongo.query import TCBQuery
from tcb_mongo.segmenter import (SEGMENTS, MODELS, META, create_indexes, load_tcb,
                                 save_max_span)

RECENCY = {"recent": 0.33, "older": 0.67, "full": 1.00}      # base paper Section 7.4
LENGTH = {"tiny": 0.01, "narrow": 0.05, "small": 0.20, "medium": 0.60, "large": 1.00}  # tiny/narrow added so index benefit shows (team decision 15 Dec)


def make_queries(df, n_per_cell=5, seed=RANDOM_SEED):
    """Time windows placed in the last 33/67/100% of the data with length 1/5/20/60/100% of that
    part; consumption ranges with length 1/5/20/60/100% of the value range."""
    rnd = random.Random(seed)
    t0, t1 = df["ts"].min(), df["ts"].max()
    c0, c1 = float(df["kwh"].min()), float(df["kwh"].max())
    qs = []
    for rname, r in RECENCY.items():
        for lname, length in LENGTH.items():
            for _ in range(n_per_cell):
                part_start = t1 - (t1 - t0) * r
                width = (t1 - part_start) * length
                s = part_start + (t1 - part_start - width) * rnd.random()
                cw = (c1 - c0) * length
                cs = c0 + (c1 - c0 - cw) * rnd.random()
                base = {"recency": rname, "length": lname}
                qs.append({**base, "type": "time", "t1": s.to_pydatetime(), "t2": (s + width).to_pydatetime()})
                qs.append({**base, "type": "hybrid", "t1": s.to_pydatetime(), "t2": (s + width).to_pydatetime(),
                           "c1": cs, "c2": cs + cw})
                if rname == "full":   # consumption queries do not depend on recency
                    qs.append({**base, "type": "consumption", "c1": cs, "c2": cs + cw})
    return qs


def timed(fn, reps=REPS):
    """1 warm-up run (not counted), then `reps` timed runs.
    Returns (mean ms, standard deviation ms, result of the last run)."""
    fn()                                   # warm-up run, not counted
    times = []
    for _ in range(reps):
        t = time.perf_counter()
        out = fn()
        times.append((time.perf_counter() - t) * 1000)
    return float(np.mean(times)), float(np.std(times, ddof=1)) if reps > 1 else 0.0, out


def _find_max(obj, key):
    """Largest value of `key` anywhere in a nested explain() result."""
    best = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key and isinstance(v, (int, float)):
                best = max(best, v)
            else:
                best = max(best, _find_max(v, key))
    elif isinstance(obj, list):
        for v in obj:
            best = max(best, _find_max(v, key))
    return best


def examined(db, tcb, name, q):
    """Documents and index keys MongoDB touched for one query (explain executionStats)."""
    if name == "B0_tcb_original":          # B0 runs in Python memory: no MongoDB explain
        return None, None
    if name == "P1_tcb_mongo":
        cmd = {"aggregate": SEGMENTS, "pipeline": tcb.pipeline(q.get("t1"), q.get("t2"), q.get("c1"), q.get("c2")),
               "cursor": {}}
    else:
        f = mb.build_filter(q.get("t1"), q.get("t2"), q.get("c1"), q.get("c2"))
        cmd = {"find": mb.TS if name == "B5_timeseries" else mb.RAW, "filter": f}
        if name != "B5_timeseries":
            h = mb.HINTS[name]
            cmd["hint"] = {"$natural": 1} if name == "B1_scan" else h
    ex = db.command({"explain": cmd, "verbosity": "executionStats"})
    return _find_max(ex, "totalDocsExamined"), _find_max(ex, "totalKeysExamined")


def key_set(rows):
    return sorted((r["meter_id"], r["ts"]) for r in rows)


def storage(db):
    rows = []
    for name in [mb.RAW, mb.TS, SEGMENTS]:
        s = db.command("collStats", name)
        rows.append({"collection": name, "data_mb": s["size"] / 2**20,
                     "storage_mb": s["storageSize"] / 2**20,
                     "index_mb": s["totalIndexSize"] / 2**20,
                     "index_sizes": s.get("indexSizes", {})})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="AEP")
    ap.add_argument("--k", type=int, default=0, help="0 = choose by elbow")
    ap.add_argument("--cap", type=int, default=SEGMENT_CAP)
    ap.add_argument("--tag", default="")
    ap.add_argument("--n", type=int, default=5, help="queries per recency x length cell")
    ap.add_argument("--reps", type=int, default=REPS)
    ap.add_argument("--no-b0", dest="no_b0", action="store_true", help="skip the original TCB-Tree (B0)")
    args = ap.parse_args()
    tag = f"{args.data}{'_' + args.tag if args.tag else ''}"
    os.makedirs("results", exist_ok=True)

    df = pd.read_csv(os.path.join(CLEAN_DIR, f"{args.data}.csv"), parse_dates=["ts"])
    admin = MongoClient(ADMIN_URI)[DB_NAME]
    print(f"{tag}: {len(df):,} rows")

    # ---- load every method (E5 ingestion timings) ----
    load = []
    load.append({"method": "B1-B4 readings", **mb.load_raw(admin, df)})
    load.append({"method": "B5_timeseries", **mb.load_timeseries(admin, df)})
    k = args.k or choose_k(df["kwh"].sample(min(len(df), 50_000), random_state=RANDOM_SEED).to_numpy())
    levels = StaticLevels(k).fit(df["kwh"].to_numpy())
    reset_collection(admin, SEGMENTS)
    admin[MODELS].drop()
    admin[META].drop()
    t = time.perf_counter()
    info = load_tcb(admin, df, levels, cap=args.cap)
    create_indexes(admin)
    save_max_span(admin)
    load.append({"method": "P1_tcb_mongo", "insert_s": info["total_s"],
                 "total_s": time.perf_counter() - t, "segments": info["segments"], "k": k})

    # B0 (authors' in-memory TCB-Tree) supports a single meter only -> base datasets only.
    single = df["meter_id"].nunique() == 1
    b0 = None
    if single and not args.no_b0:
        b0 = TCBOriginal(chunk_size=len(df), n=0, k=3)          # authors' notebook settings
        b0_s = b0.build(df)
        load.append({"method": "B0_tcb_original", "insert_s": b0_s, "total_s": b0_s,
                     "memory_mb": b0.memory_mb(), "k": 3})
        print(f"B0 built in {b0_s:.1f} s")
    pd.DataFrame(load).to_csv(f"results/load_{tag}.csv", index=False)
    pd.DataFrame(storage(admin)).to_csv(f"results/storage_{tag}.csv", index=False)

    # ---- queries run as the read-only analyst user (access control) ----
    db = MongoClient(ANALYST_URI)[DB_NAME]
    tcb = TCBQuery(db)
    meter = str(df["meter_id"].iloc[0])
    methods = {}
    if b0 is not None:
        methods["B0_tcb_original"] = lambda q: b0.query_docs(meter, q.get("t1"), q.get("t2"), q.get("c1"), q.get("c2"))
    methods.update({
        "B1_scan": lambda q: mb.run(db, "B1_scan", q.get("t1"), q.get("t2"), q.get("c1"), q.get("c2")),
        "B2_time": lambda q: mb.run(db, "B2_time", q.get("t1"), q.get("t2"), q.get("c1"), q.get("c2")),
        "B3_kwh": lambda q: mb.run(db, "B3_kwh", q.get("t1"), q.get("t2"), q.get("c1"), q.get("c2")),
        "B4_time_kwh": lambda q: mb.run(db, "B4_time_kwh", q.get("t1"), q.get("t2"), q.get("c1"), q.get("c2")),
        "B5_timeseries": lambda q: mb.run(db, "B5_timeseries", q.get("t1"), q.get("t2"), q.get("c1"), q.get("c2")),
        "P1_tcb_mongo": lambda q: tcb.run(q.get("t1"), q.get("t2"), q.get("c1"), q.get("c2")),
    })
    rows = []
    for i, q in enumerate(make_queries(df, args.n)):
        # ground truth = the full collection scan (B1), computed first
        truth = key_set(mb.run(db, "B1_scan", q.get("t1"), q.get("t2"), q.get("c1"), q.get("c2")))
        for name, fn in methods.items():
            ms, sd, out = timed(lambda: fn(q), args.reps)
            docs_ex, keys_ex = examined(db, tcb, name, q)
            rows.append({"query": i, "type": q["type"], "recency": q["recency"], "length": q["length"],
                         "method": name, "ms": ms, "sd_ms": sd, "results": len(out),
                         "docs_examined": docs_ex, "keys_examined": keys_ex,
                         "correct": key_set(out) == truth})          # E9
        print(f"query {i} ({q['type']}) done")
    res = pd.DataFrame(rows)
    res.to_csv(f"results/latency_{tag}.csv", index=False)

    summary = res.groupby(["type", "method"]).agg(
        mean_ms=("ms", "mean"), p95_ms=("ms", lambda s: s.quantile(0.95)),
        mean_sd_ms=("sd_ms", "mean"),
        all_correct=("correct", "all")).reset_index()
    summary.to_csv(f"results/summary_{tag}.csv", index=False)
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()