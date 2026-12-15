"""Data integrity and access control demo (evidence for Section III, data integrity design).

Shows that MongoDB itself rejects invalid documents and blocks actions a user has no right to.
Run after `docker compose up -d`:    python -m scripts.demo_validation
"""
from datetime import datetime

from pymongo import MongoClient
from pymongo.errors import OperationFailure, WriteError

from config import ADMIN_URI, DB_NAME
from mongo import setup

INGEST_URI = "mongodb://ingest:ingest123@localhost:27017/smartgrid?authSource=smartgrid"
ANALYST_URI = "mongodb://analyst:analyst123@localhost:27017/smartgrid?authSource=smartgrid"

T1, T2 = datetime(2020, 1, 1, 0), datetime(2020, 1, 1, 1)

BAD_READINGS = [
    ("negative consumption", {"meter_id": "M1", "ts": T1, "kwh": -5.0}),
    ("consumption as text", {"meter_id": "M1", "ts": T1, "kwh": "abc"}),
    ("missing timestamp", {"meter_id": "M1", "kwh": 10.0}),
]
BAD_SEGMENTS = [
    ("t_start after t_end", {"meter_id": "M1", "level": 0, "model_version": 0, "t_start": T2, "t_end": T1,
                             "c_min": 1.0, "c_max": 2.0, "n": 1, "points": [{"ts": T1, "kwh": 1.0}]}),
    ("n does not match points", {"meter_id": "M1", "level": 0, "model_version": 0, "t_start": T1, "t_end": T2,
                                 "c_min": 1.0, "c_max": 2.0, "n": 3,
                                 "points": [{"ts": T1, "kwh": 1.0}, {"ts": T2, "kwh": 2.0}]}),
]


def try_insert(coll, label, doc):
    try:
        coll.insert_one(doc)
        print(f"  ACCEPTED (unexpected): {label}")
        return False
    except WriteError as e:
        print(f"  REJECTED: {label}  ->  {e.details.get('errmsg', e)}")
        return True


def main():
    setup.main()                                   # validators, roles and users exist
    db = MongoClient(ADMIN_URI)[DB_NAME]

    print("\n1) Schema validation (data integrity)")
    rejected = sum(try_insert(db["readings"], l, d) for l, d in BAD_READINGS)
    rejected += sum(try_insert(db["tcb_segments"], l, d) for l, d in BAD_SEGMENTS)
    good = db["readings"].insert_one({"meter_id": "DEMO", "ts": T1, "kwh": 12.5})
    print("  ACCEPTED: valid reading")
    db["readings"].delete_one({"_id": good.inserted_id})   # leave benchmark data untouched

    print("\n2) Access control (least privilege)")
    denied = 0
    try:
        MongoClient(ANALYST_URI)[DB_NAME]["readings"].insert_one({"meter_id": "X", "ts": T1, "kwh": 1.0})
        print("  ALLOWED (unexpected): analyst insert")
    except OperationFailure as e:
        denied += 1
        print(f"  DENIED: analyst tried to insert  ->  {e.details.get('errmsg', e)}")
    try:
        MongoClient(INGEST_URI)[DB_NAME]["readings"].find_one()
        print("  ALLOWED (unexpected): ingest read")
    except OperationFailure as e:
        denied += 1
        print(f"  DENIED: ingest tried to read  ->  {e.details.get('errmsg', e)}")

    total = len(BAD_READINGS) + len(BAD_SEGMENTS)
    print(f"\nSummary: {rejected}/{total} invalid documents rejected, 1 valid document accepted, "
          f"{denied}/2 unauthorised actions denied")


if __name__ == "__main__":
    main()