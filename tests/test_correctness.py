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


def test_resegment_since_splits_crossing_segment_without_losing_readings():
    # Create six readings belonging to one meter and one consumption level.
    df = pd.DataFrame({
        "meter_id": ["M1"] * 6,
        "ts": pd.date_range("2020-01-01", periods=6, freq="D"),
        "kwh": [10.0, 11.0, 12.0, 13.0, 14.0, 15.0]
    })
    # Use a simple fixed-level model so all readings initially
    # belong to the same segment.
    class FixedLevels:
        def __init__(self, version):
            self.version = version

        def level_of(self, values):
            return np.zeros(len(values), dtype=int)

        def to_doc(self):
            return {
                "_id": self.version,
                "k": 1,
                "centroids": [12.5],
                "bounds": []
            }
    db = mongomock.MongoClient()["boundary_test"]

    # Initially, all six readings belong to Version 0.
    old_levels = FixedLevels(version=0)
    load_tcb(db, df, old_levels, cap=50)
    original_segments = list(db["tcb_segments"].find())
    assert len(original_segments) == 1

    # The original segment crosses this boundary.
    since = pd.Timestamp("2020-01-04").to_pydatetime()
    assert original_segments[0]["t_start"] < since
    assert original_segments[0]["t_end"] >= since

    # Re-segment readings from the boundary using Version 1.
    new_levels = FixedLevels(version=1)
    resegment_since(db, since, new_levels, cap=50)
    segments = list(db["tcb_segments"].find())

    # Check that both model versions coexist.
    assert sorted(db["tcb_segments"].distinct("model_version")) == [0, 1]

    # Collect all readings after re-segmentation.
    old_points = [
        p
        for segment in segments
        if segment["model_version"] == 0
        for p in segment["points"]
    ]
    new_points = [
        p
        for segment in segments
        if segment["model_version"] == 1
        for p in segment["points"]
    ]

    # Readings before 'since' must retain Version 0.
    assert len(old_points) == 3
    assert all(p["ts"] < since for p in old_points)

    # Readings from 'since' onwards must use Version 1.
    assert len(new_points) == 3
    assert all(p["ts"] >= since for p in new_points)

    # Check that no readings are lost or duplicated.
    all_points = old_points + new_points
    actual = sorted(
        (p["ts"], p["kwh"])
        for p in all_points
    )
    expected = sorted(
        (row.ts.to_pydatetime(), float(row.kwh))
        for row in df.itertuples()
    )
    assert actual == expected
    assert len(all_points) == len(df)

