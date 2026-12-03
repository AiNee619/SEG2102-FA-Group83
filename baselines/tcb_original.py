"""B0: the original in-memory TCB-Tree, wrapped so the benchmark can call it.

Source: A. Brahmia et al., "Hybrid tree-based indexing for efficient data retrieval in
Smart Grids," Computers and Electrical Engineering, vol. 131, 2026.
Code: https://github.com/abdelbacet-brahmia/TCB-Tree (TCB-Tree.ipynb)

HOW TO FILL THIS FILE (Member B, Step 4):
1. Copy from the notebook, unchanged, the functions that (a) compute consumption ranges with
   k-means, (b) build the vertical groups, (c) build the tree, (d) search by time,
   consumption and both. Paste them below the line marked PASTE HERE.
2. Fill in the three methods of TCBOriginal so they call those functions.
3. Do not "improve" their code: B0 must be the authors' method.
"""
import time

import pandas as pd

# ---------------- PASTE HERE: functions copied from TCB-Tree.ipynb ----------------


# -----------------------------------------------------------------------------------


class TCBOriginal:
    def build(self, df: pd.DataFrame) -> float:
        """Build the tree from one meter's data (columns ts, kwh). Returns seconds."""
        t = time.perf_counter()
        # self.tree = <notebook build function>(df ...)
        raise NotImplementedError("paste the notebook functions first")
        return time.perf_counter() - t

    def query(self, t1=None, t2=None, c1=None, c2=None):
        """Return the list of matching (ts, kwh) readings."""
        # time only -> notebook time search; consumption only -> consumption search;
        # both -> hybrid search
        raise NotImplementedError

    def memory_mb(self) -> float:
        """Size of the tree in memory, e.g. measured with tracemalloc as the notebook does."""
        raise NotImplementedError
