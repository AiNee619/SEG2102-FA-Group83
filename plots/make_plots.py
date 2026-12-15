"""Make the paper's figures from results/*.csv.   python -m plots.make_plots"""
import glob
import os

import matplotlib.pyplot as plt
import pandas as pd

plt.rcParams.update({"font.family": "serif", "font.size": 9, "figure.dpi": 300})
OUT = "plots"
ORDER = ["B0_tcb_original", "B1_scan", "B2_time", "B3_kwh", "B4_time_kwh", "B5_timeseries", "P1_tcb_mongo"]


def fig_latency_by_type(tag="AEP"):
    """Fig: mean latency per method for time / consumption / hybrid queries (grouped bars)."""
    s = pd.read_csv(f"results/summary_{tag}.csv")
    p = s.pivot(index="method", columns="type", values="mean_ms")
    p = p.reindex([m for m in ORDER if m in p.index])
    ax = p.plot(kind="bar", figsize=(3.5, 2.4), log=True)
    ax.set_ylabel("Mean latency (ms)")
    ax.set_xlabel("")
    ax.legend(title="Query type", fontsize=7)
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    plt.savefig(f"{OUT}/latency_by_type_{tag}.png")
    plt.close()


def fig_scalability(tags=("AEP", "AEP_x9", "AEP_x42", "AEP_x83"), qtype="hybrid"):
    """Fig: hybrid-query latency vs dataset size (one line per method)."""
    rows = []
    for t in tags:
        f = f"results/summary_{t}.csv"
        if not os.path.exists(f):
            continue
        n = sum(1 for _ in open(f"data/clean/{t}.csv")) - 1
        s = pd.read_csv(f)
        s = s[s["type"] == qtype].copy()
        s["rows"] = n
        rows.append(s)
    d = pd.concat(rows)
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    for m in ORDER:
        dm = d[d["method"] == m].sort_values("rows")
        if dm.empty:
            continue
        ax.plot(dm["rows"] / 1e6, dm["mean_ms"], marker="o", label=m)
    ax.set_xlabel("Dataset size (million readings)")
    ax.set_ylabel(f"Mean {qtype} latency (ms)")
    ax.set_yscale("log")
    ax.legend(fontsize=6)
    plt.tight_layout()
    plt.savefig(f"{OUT}/scalability_{qtype}.png")
    plt.close()


def fig_storage(tag="AEP"):
    """Fig: data size vs index size per collection (stacked bars = parts of the whole)."""
    s = pd.read_csv(f"results/storage_{tag}.csv").set_index("collection")
    ax = s[["storage_mb", "index_mb"]].plot(kind="bar", stacked=True, figsize=(3.5, 2.4))
    ax.set_ylabel("Size on disk (MB)")
    ax.legend(["Data", "Indexes"], fontsize=7)
    plt.xticks(rotation=0)
    plt.tight_layout()
    plt.savefig(f"{OUT}/storage_{tag}.png")
    plt.close()


def fig_drift(tag="AEP_drift"):
    d = pd.read_csv(f"results/drift_{tag}.csv").set_index("variant")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(3.5, 2.2))
    d["mean_ms"].plot(kind="bar", ax=a1, yerr=None)
    a1.set_ylabel("Hybrid latency (ms)")
    d["reseg_s"].plot(kind="bar", ax=a2)
    a2.set_ylabel("Re-segmentation time (s)")
    for a in (a1, a2):
        a.set_xlabel("")
        a.tick_params(axis="x", rotation=30)
    plt.tight_layout()
    plt.savefig(f"{OUT}/drift_{tag}.png")
    plt.close()


if __name__ == "__main__":
    for f in glob.glob("results/summary_*.csv"):
        fig_latency_by_type(f.split("summary_")[1][:-4])
    for f in glob.glob("results/storage_*.csv"):
        fig_storage(f.split("storage_")[1][:-4])
    if glob.glob("results/summary_AEP_x*.csv"):
        fig_scalability()
    for f in glob.glob("results/drift_*.csv"):
        fig_drift(f.split("drift_")[1][:-4])
    print("figures saved in plots/")