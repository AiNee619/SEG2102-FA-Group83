"""Consumption levels (the base paper's horizontal segmentation).

StaticLevels   = the original TCB-Tree idea: k-means once at cold start (P1).
AdaptiveLevels = our extension: online k-means + drift trigger (P2).
"""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans, MiniBatchKMeans

from config import K_RANGE, RANDOM_SEED


def filter_spikes(values: np.ndarray, window: int = 5, z: float = 4.0) -> np.ndarray:
    """Drop sudden spikes/drops before clustering, as the base paper does (Section 4.1).
    A point is a spike if it is more than z robust deviations from its rolling median."""
    s = np.asarray(values, dtype=float)
    med = pd.Series(s).rolling(window, center=True, min_periods=1).median().to_numpy()
    mad = np.median(np.abs(s - med)) or 1.0
    return s[np.abs(s - med) <= z * 1.4826 * mad]


def choose_k(values: np.ndarray, k_range=K_RANGE) -> int:
    """Elbow by curvature, base paper Eq. (2):
    curvature_k = (WCSS_{k-1} - WCSS_k) / (WCSS_k - WCSS_{k+1}) - 1, pick the largest."""
    x = np.asarray(values, dtype=float).reshape(-1, 1)
    ks = list(range(min(k_range) - 1, max(k_range) + 2))
    ks = [k for k in ks if k >= 1]
    wcss = {k: KMeans(n_clusters=k, n_init=5, random_state=RANDOM_SEED).fit(x).inertia_ for k in ks}
    best, best_curv = min(k_range), -np.inf
    for k in k_range:
        if k - 1 in wcss and k + 1 in wcss:
            denom = wcss[k] - wcss[k + 1]
            curv = (wcss[k - 1] - wcss[k]) / denom - 1 if denom > 0 else -np.inf
            if curv > best_curv:
                best, best_curv = k, curv
    return best


class StaticLevels:
    """k-means on consumption values. Levels are numbered 0..k-1 from low to high.
    Level boundaries = midpoints between sorted centroids."""

    def __init__(self, k: int):
        self.k = k
        self.version = 0
        self.centroids = None
        self.bounds = None

    def _set_centroids(self, centroids):
        self.centroids = np.sort(np.asarray(centroids).ravel())
        self.bounds = (self.centroids[:-1] + self.centroids[1:]) / 2

    def fit(self, values):
        km = KMeans(n_clusters=self.k, n_init=10, random_state=RANDOM_SEED)
        km.fit(filter_spikes(values).reshape(-1, 1))
        self._set_centroids(km.cluster_centers_)
        return self

    def level_of(self, values):
        return np.searchsorted(self.bounds, np.asarray(values, dtype=float), side="right")

    def levels_overlapping(self, c1: float, c2: float):
        """All levels that can contain a value in [c1, c2]."""
        lo, hi = self.level_of([c1, c2])
        return list(range(int(lo), int(hi) + 1))

    def to_doc(self):
        """Saved in the tcb_models collection so queries know every version's boundaries."""
        return {"_id": self.version, "k": self.k, "centroids": self.centroids.tolist(),
                "bounds": self.bounds.tolist()}


class AdaptiveLevels(StaticLevels):
    """Online k-means (MiniBatchKMeans.partial_fit) with a simple drift trigger.

    Drift score = relative increase of the mean distance from new readings to their
    nearest centroid, compared with the error measured right after the last (re)fit.
    If the score passes `threshold`, the centroids are refreshed and the version goes up.
    """

    def __init__(self, k: int, threshold: float = 0.2):
        super().__init__(k)
        self.threshold = threshold
        self.model = MiniBatchKMeans(n_clusters=k, random_state=RANDOM_SEED, n_init=3, batch_size=1024)
        self.base_err = None

    def _err(self, values):
        v = np.asarray(values, dtype=float).reshape(-1, 1)
        return float(self.model.transform(v).min(axis=1).mean())

    def fit(self, values):
        clean = filter_spikes(values)
        self.model.fit(clean.reshape(-1, 1))
        self._set_centroids(self.model.cluster_centers_)
        self.base_err = self._err(clean)
        return self

    def update(self, batch) -> bool:
        """Feed a new batch. Returns True if drift was detected (caller re-segments)."""
        batch = np.asarray(batch, dtype=float)
        score = (self._err(batch) - self.base_err) / self.base_err
        self.model.partial_fit(batch.reshape(-1, 1))
        if score > self.threshold:
            self._set_centroids(self.model.cluster_centers_)
            self.base_err = self._err(batch)
            self.version += 1
            return True
        return False
