from datetime import datetime
import pandas as pd
from pymongo import MongoClient
from config import ADMIN_URI, DB_NAME
from mongo.setup import reset_collection
from tcb_mongo.levels import StaticLevels, choose_k
from tcb_mongo.segmenter import load_tcb, create_indexes, save_max_span, SEGMENTS, MODELS, META
from tcb_mongo.query import TCBQuery

df = pd.read_csv("data/clean/AEP.csv", parse_dates=["ts"])
db = MongoClient(ADMIN_URI)[DB_NAME]
reset_collection(db, SEGMENTS); db[MODELS].drop(); db[META].drop()

k = choose_k(df["kwh"].sample(50_000, random_state=42).to_numpy())
levels = StaticLevels(k).fit(df["kwh"].to_numpy())
print("k =", k, "level boundaries =", levels.bounds.round(0))

info = load_tcb(db, df, levels); create_indexes(db); save_max_span(db)
print("segments:", info["segments"], "build seconds:", round(info["total_s"], 2))

q = TCBQuery(db)
t1, t2, c1, c2 = datetime(2015, 1, 1), datetime(2015, 3, 1), 18000.0, 22000.0
rows = q.hybrid_query(t1, t2, c1, c2)
truth = df[(df.ts >= t1) & (df.ts <= t2) & (df.kwh >= c1) & (df.kwh <= c2)]
print("TCB-Mongo found", len(rows), "| pandas found", len(truth))
