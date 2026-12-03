"""Correctness test (E9 in miniature). Runs WITHOUT a real MongoDB, using mongomock.

    pip install mongomock pytest
    python -m pytest tests -q

TCB-Mongo must return exactly the same readings as a brute-force pandas filter,
for time, consumption and hybrid queries, before and after drift re-segmentation.
"""
from datetime import timedelta

import mongomock
import numpy as np
import pandas as pd

from data.prepare import inject_drift, scale
from tcb_mongo.levels import AdaptiveLevels, StaticLevels, choose_k
from tcb_mongo.query import TCBQuery
from tcb_mongo.segmenter import create_indexes, load_tcb, resegment_since, save_max_span


def synthetic(hours=24 * 120, meters=3):
    ts = pd.date_range("2020-01-01", periods=hours, freq="h")
    day = np.sin(np.arange(hours) / 24 * 2 * np.pi)
    base = pd.DataFrame({"meter_id": "X", "ts": ts, "kwh": (15000 + 3000 * day).round(2)})
    return scale(base, meters)


def brute(df, t1=None, t2=None, c1=None, c2=None):
    m = pd.Series(True, index=df.index)
    if t1 is not None:
        m &= (df["ts"] >= t1) & (df["ts"] <= t2)
    if c1 is not None:
        m &= (df["kwh"] >= c1) & (df["kwh"] <= c2)
    return sorted(zip(df.loc[m, "meter_id"], df.loc[m, "ts"].dt.to_pydatetime()))


def keys(rows):
    return sorted((r["meter_id"], r["ts"]) for r in rows)


def check_all(db, df, rng):
    q = TCBQuery(db)
    t0, t1 = df["ts"].min(), df["ts"].max()
    for _ in range(30):
        a = t0 + (t1 - t0) * rng.random()
        b = a + (t1 - a) * rng.random()
        c1 = float(rng.uniform(df.kwh.min(), df.kwh.max()))
        c2 = float(rng.uniform(c1, df.kwh.max()))
        a, b = a.to_pydatetime(), b.to_pydatetime()
        assert keys(q.time_query(a, b)) == brute(df, a, b)
        assert keys(q.consumption_query(c1, c2)) == brute(df, c1=c1, c2=c2)
        assert keys(q.hybrid_query(a, b, c1, c2)) == brute(df, a, b, c1, c2)


def test_static_matches_bruteforce():
    df = synthetic()
    db = mongomock.MongoClient()["t"]
    lv = StaticLevels(choose_k(df["kwh"].to_numpy())).fit(df["kwh"].to_numpy())
    load_tcb(db, df, lv, cap=50)
    create_indexes(db)
    save_max_span(db)
    check_all(db, df, np.random.default_rng(1))


def test_adaptive_after_resegment_matches_bruteforce():
    df = inject_drift(synthetic(), growth=0.6)
    db = mongomock.MongoClient()["t"]
    half = df["ts"].quantile(0.5)
    lv = AdaptiveLevels(3, threshold=0.05).fit(df[df.ts < half]["kwh"].to_numpy())
    load_tcb(db, df, lv, cap=50)
    create_indexes(db)
    save_max_span(db)
    assert lv.update(df[df.ts >= half]["kwh"].to_numpy())      # drift must be detected
    resegment_since(db, (half - timedelta(days=10)).to_pydatetime(), lv)
    assert db["tcb_segments"].distinct("model_version") == [0, 1]   # two versions coexist
    check_all(db, df, np.random.default_rng(2))
