"""Query engine for TCB-Mongo: time-based, consumption-based and hybrid queries.

Step 1 (index): pick candidate segments by time overlap + level (per model version)
               + segment min/max overlap.
Step 2 (exact): unwind the candidate segments' points and keep only exact matches.
Both steps run inside MongoDB (one aggregation), so only matching readings travel back.
"""
from datetime import timedelta

import numpy as np

from tcb_mongo.segmenter import SEGMENTS, MODELS, META


class TCBQuery:
    def __init__(self, db):
        self.db = db
        self.refresh()

    def refresh(self):
        """Reload level models and max span (call after loading or re-segmenting)."""
        self.models = {m["_id"]: np.array(m["bounds"]) for m in self.db[MODELS].find()}
        meta = self.db[META].find_one({"_id": "max_span_ms"})
        self.max_span = timedelta(milliseconds=meta["value"] if meta else 0)

    def _levels(self, version, c1, c2):
        b = self.models[version]
        lo, hi = np.searchsorted(b, [c1, c2], side="right")
        return list(range(int(lo), int(hi) + 1))

    def pipeline(self, t1=None, t2=None, c1=None, c2=None):
        seg, pt = {}, {}
        if t1 is not None:
            # segment overlaps [t1, t2]: t_start <= t2 and t_end >= t1
            seg["t_start"] = {"$gte": t1 - self.max_span, "$lte": t2}
            seg["t_end"] = {"$gte": t1}
            pt["points.ts"] = {"$gte": t1, "$lte": t2}
        if c1 is not None:
            # level filter, one branch per model version (old segments keep old boundaries)
            seg["$or"] = [{"model_version": v, "level": {"$in": self._levels(v, c1, c2)}}
                          for v in self.models]
            seg["c_max"] = {"$gte": c1}
            seg["c_min"] = {"$lte": c2}
            pt["points.kwh"] = {"$gte": c1, "$lte": c2}
        pipe = [{"$match": seg}, {"$unwind": "$points"}]
        if pt:
            pipe.append({"$match": pt})
        pipe.append({"$project": {"_id": 0, "meter_id": 1, "ts": "$points.ts", "kwh": "$points.kwh"}})
        return pipe

    def run(self, t1=None, t2=None, c1=None, c2=None):
        return list(self.db[SEGMENTS].aggregate(self.pipeline(t1, t2, c1, c2)))

    # convenience names matching the base paper's three query types
    def time_query(self, t1, t2):
        return self.run(t1=t1, t2=t2)

    def consumption_query(self, c1, c2):
        return self.run(c1=c1, c2=c2)

    def hybrid_query(self, t1, t2, c1, c2):
        return self.run(t1, t2, c1, c2)
