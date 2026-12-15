"""Vertical segmentation + storage in MongoDB (our P1/P2 storage layer).

Each segment = consecutive readings of ONE meter that fall in the SAME consumption level,
capped at SEGMENT_CAP readings. One segment = one MongoDB document:

{ meter_id, level, model_version, t_start, t_end, c_min, c_max, n,
  points: [ {ts, kwh}, ... ] }
"""
import time

import numpy as np
import pandas as pd

from config import SEGMENT_CAP

SEGMENTS = "tcb_segments"
MODELS = "tcb_models"
META = "tcb_meta"


def build_segments(df: pd.DataFrame, levels, cap: int = SEGMENT_CAP):
    """df: columns meter_id, ts, kwh. Returns a list of segment documents."""
    df = df.sort_values(["meter_id", "ts"]).reset_index(drop=True)
    lv = levels.level_of(df["kwh"].to_numpy())
    meter = df["meter_id"].to_numpy()
    ts = df["ts"].dt.to_pydatetime() if hasattr(df["ts"], "dt") else df["ts"].to_numpy()
    kwh = df["kwh"].to_numpy(dtype=float)

    # a new segment starts where the meter or the level changes
    change = np.ones(len(df), dtype=bool)
    change[1:] = (lv[1:] != lv[:-1]) | (meter[1:] != meter[:-1])
    starts = np.flatnonzero(change)
    ends = np.append(starts[1:], len(df))

    docs = []
    for s, e in zip(starts, ends):
        for a in range(s, e, cap):                 # split long runs at the cap
            b = min(a + cap, e)
            seg_k = kwh[a:b]
            docs.append({
                "meter_id": str(meter[a]),
                "level": int(lv[a]),
                "model_version": int(levels.version),
                "t_start": ts[a], "t_end": ts[b - 1],
                "c_min": float(seg_k.min()), "c_max": float(seg_k.max()),
                "n": int(b - a),
                "points": [{"ts": ts[i], "kwh": float(kwh[i])} for i in range(a, b)],
            })
    return docs


def create_indexes(db):
    seg = db[SEGMENTS]
    # time filter first: like the TCB-Tree's internal (time) nodes
    seg.create_index([("t_start", 1), ("t_end", 1)], name="time")
    # level then time: like the TCB-Tree's leaf (consumption) filtering
    seg.create_index([("model_version", 1), ("level", 1), ("t_start", 1)], name="level_time")


def save_max_span(db):
    """Longest segment duration. Lets queries put a LOWER bound on t_start
    (t_start >= t1 - max_span), so the time index scans a narrow range."""
    pipe = [{"$project": {"span": {"$subtract": ["$t_end", "$t_start"]}}},
            {"$group": {"_id": None, "max": {"$max": "$span"}}}]
    res = list(db[SEGMENTS].aggregate(pipe))
    max_ms = int(res[0]["max"]) if res else 0
    db[META].replace_one({"_id": "max_span_ms"}, {"_id": "max_span_ms", "value": max_ms}, upsert=True)
    return max_ms


def load_tcb(db, df: pd.DataFrame, levels, cap: int = SEGMENT_CAP, batch: int = 2000):
    """Build segments, insert them, save the level model. Returns timings for E5."""
    t0 = time.perf_counter()
    docs = build_segments(df, levels, cap)
    t_build = time.perf_counter() - t0
    for i in range(0, len(docs), batch):
        db[SEGMENTS].insert_many(docs[i:i + batch], ordered=False)
    db[MODELS].replace_one({"_id": levels.version}, levels.to_doc(), upsert=True)
    # Queries rely on max_span (t_start >= t1 - max_span); save it here so no caller can forget.
    save_max_span(db)
    t_total = time.perf_counter() - t0
    return {"segments": len(docs), "build_s": t_build, "total_s": t_total}


def resegment_since(db, since, levels, cap: int = SEGMENT_CAP):
    """Rebuild readings from `since` using the new level model.
    Readings before `since` retain their original model version.
    Returns seconds spent.
    """
    t0 = time.perf_counter()

    # Find segments that overlap or occur after the re-segmentation boundary.
    old = list(db[SEGMENTS].find(
        {"t_end": {"$gte": since}},
        {
            "_id": 0,
            "meter_id": 1,
            "level": 1,
            "model_version": 1,
            "points": 1
        }
    ))
    old_docs = []
    new_rows = []
    for d in old:
        before = [p for p in d["points"] if p["ts"] < since]
        after = [p for p in d["points"] if p["ts"] >= since]

        # Keep readings before `since` with their original version.
        if before:
            values = [p["kwh"] for p in before]
            old_docs.append({
                "meter_id": d["meter_id"],
                "level": d["level"],
                "model_version": d["model_version"],
                "t_start": before[0]["ts"],
                "t_end": before[-1]["ts"],
                "c_min": float(min(values)),
                "c_max": float(max(values)),
                "n": len(before),
                "points": before
            })

        # Rebuild readings from `since` using the new model.
        new_rows.extend([
            {
                "meter_id": d["meter_id"],
                "ts": p["ts"],
                "kwh": p["kwh"]
            }
            for p in after
        ])

    # Remove the original overlapping and later segments.
    db[SEGMENTS].delete_many({"t_end": {"$gte": since}})

    # Restore the earlier readings.
    if old_docs:
        db[SEGMENTS].insert_many(old_docs, ordered=False)

    # Insert the newly segmented readings.
    if new_rows:
        df = pd.DataFrame(new_rows)
        df["ts"] = pd.to_datetime(df["ts"])
        new_docs = build_segments(df, levels, cap)
        db[SEGMENTS].insert_many(new_docs, ordered=False)

    # Save the new model version and update maximum segment span.
    db[MODELS].replace_one(
        {"_id": levels.version},
        levels.to_doc(),
        upsert=True
    )
    save_max_span(db)
    return time.perf_counter() - t0
