from datetime import datetime
import pandas as pd
from pymongo import MongoClient
from config import ADMIN_URI, DB_NAME
from baselines import mongo_baselines as mb

df = pd.read_csv("data/clean/AEP.csv", parse_dates=["ts"])
db = MongoClient(ADMIN_URI)[DB_NAME]
print(mb.load_raw(db, df))
print(mb.load_timeseries(db, df))
t1, t2, c1, c2 = datetime(2015, 1, 1), datetime(2015, 3, 1), 18000.0, 22000.0
for m in ["B1_scan", "B2_time", "B3_kwh", "B4_time_kwh", "B5_timeseries"]:
    print(m, len(mb.run(db, m, t1, t2, c1, c2)))
