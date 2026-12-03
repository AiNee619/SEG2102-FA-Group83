"""Database design: schema validation (data integrity) and roles (access control).

Run once after `docker compose up -d`:   python -m mongo.setup
"""
from pymongo import MongoClient

from config import ADMIN_URI, DB_NAME

SEGMENT_VALIDATOR = {
    "$and": [
        {"$jsonSchema": {
            "bsonType": "object",
            "required": ["meter_id", "level", "model_version", "t_start", "t_end",
                         "c_min", "c_max", "n", "points"],
            "properties": {
                "meter_id": {"bsonType": "string"},
                "level": {"bsonType": "int", "minimum": 0},
                "model_version": {"bsonType": "int", "minimum": 0},
                "t_start": {"bsonType": "date"},
                "t_end": {"bsonType": "date"},
                "c_min": {"bsonType": "double"},
                "c_max": {"bsonType": "double"},
                "n": {"bsonType": "int", "minimum": 1},
                "points": {"bsonType": "array", "minItems": 1,
                           "items": {"bsonType": "object", "required": ["ts", "kwh"],
                                     "properties": {"ts": {"bsonType": "date"},
                                                    "kwh": {"bsonType": "double", "minimum": 0}}}},
            },
        }},
        # rules JSON Schema cannot express: ordered time and consumption bounds
        {"$expr": {"$lte": ["$t_start", "$t_end"]}},
        {"$expr": {"$lte": ["$c_min", "$c_max"]}},
        {"$expr": {"$eq": ["$n", {"$size": "$points"}]}},
    ]
}

READING_VALIDATOR = {"$jsonSchema": {
    "bsonType": "object", "required": ["meter_id", "ts", "kwh"],
    "properties": {"meter_id": {"bsonType": "string"}, "ts": {"bsonType": "date"},
                   "kwh": {"bsonType": "double", "minimum": 0}}}}


VALIDATORS = {"tcb_segments": SEGMENT_VALIDATOR, "readings": READING_VALIDATOR}


def reset_collection(db, name):
    """Drop and re-create a collection WITH its validator (a plain drop loses the validator)."""
    db[name].drop()
    db.create_collection(name, validator=VALIDATORS[name], validationLevel="strict",
                         validationAction="error")


def main():
    db = MongoClient(ADMIN_URI)[DB_NAME]
    existing = db.list_collection_names()
    for name, validator in [("tcb_segments", SEGMENT_VALIDATOR), ("readings", READING_VALIDATOR)]:
        if name in existing:
            db.command("collMod", name, validator=validator, validationLevel="strict")
        else:
            db.create_collection(name, validator=validator, validationLevel="strict",
                                 validationAction="error")

    # Least privilege: smart meters may only insert; analysts may only read.
    roles = {r["role"] for r in db.command("rolesInfo")["roles"]}
    if "meterIngest" not in roles:
        db.command("createRole", "meterIngest", privileges=[
            {"resource": {"db": DB_NAME, "collection": c}, "actions": ["insert"]}
            for c in ["readings", "readings_ts", "tcb_segments"]], roles=[])
    users = {u["user"] for u in db.command("usersInfo")["users"]}
    if "ingest" not in users:
        db.command("createUser", "ingest", pwd="ingest123", roles=["meterIngest"])
    if "analyst" not in users:
        db.command("createUser", "analyst", pwd="analyst123", roles=["read"])
    print("validators, roles and users ready")


if __name__ == "__main__":
    main()
