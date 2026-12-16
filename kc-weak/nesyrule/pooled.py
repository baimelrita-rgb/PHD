"""Pooled statistics over V2 (8 testbeds) + V1.1 (4 testbeds): rules vs. MIL operating points.

Unit = testbed (mean over its tactics) and, as a secondary view, (testbed, tactic) pairs.
Reports mean difference, 95% bootstrap CI (resampling testbeds, 10k), Wilcoxon signed-rank p, wins/ties/losses.
Usage: python -m nesyrule.pooled
"""
import os, json, collections
import numpy as np
from scipy.stats import wilcoxon

SETS = {  # dataset -> (rule file, MIL file)
    "V2": (os.environ.get("POOL_V2", "runs/post_v2_ns1.jsonl"), "runs/post_mil_v2.jsonl"),
    "V1.1+audit": (os.environ.get("POOL_V1", "runs/post_v1x_ns1.jsonl"), "runs/post_mil_v1x.jsonl"),
}
RULE = "set_general|none"
MILS = ["mil0|none", "mil0.005|none", "mil0.005|causal60", "mil0.02|none"]
METRICS = ["win_recall", "episodes_per_day", "fp_per_day"]


def load(f):
    return [json.loads(l) for l in open(f)]


def per(rows, tag, metric, ds):
    d = {}
    for r in rows:
        if r["tag"] == tag and r[metric] == r[metric]:
            d[(ds, r["test"], r["tactic"])] = r[metric]
    return d


def boot(x, n=10000, seed=0):
    rng = np.random.default_rng(seed)
    x = np.asarray(x)
    m = x[rng.integers(0, len(x), (n, len(x)))].mean(1)
    return np.percentile(m, [2.5, 97.5])


def main():
    R, M = {}, {}
    for ds, (fr, fm) in SETS.items():
        R[ds], M[ds] = load(fr), load(fm)
    out = []
    for mil in MILS:
        for metric in METRICS:
            a, b = {}, {}
            for ds in SETS:
                a.update(per(R[ds], RULE, metric, ds)); b.update(per(M[ds], mil, metric, ds))
            keys = sorted(set(a) & set(b))
            tb = collections.defaultdict(list)
            for k in keys:
                tb[k[:2]].append(a[k] - b[k])
            dt = np.array([np.mean(v) for v in tb.values()])
            dp = np.array([a[k] - b[k] for k in keys])
            ra = np.mean([np.mean([a[k] for k in keys if k[:2] == t]) for t in tb])
            rb = np.mean([np.mean([b[k] for k in keys if k[:2] == t]) for t in tb])
            p_t = wilcoxon(dt).pvalue if np.any(dt) else 1.0
            p_p = wilcoxon(dp).pvalue if np.any(dp) else 1.0
            lo, hi = boot(dt)
            line = (f"{mil:20s} {metric:16s} rules {ra:6.3f} mil {rb:6.3f} diff {dt.mean():+.3f} CI[{lo:+.3f},{hi:+.3f}] "
                    f"testbeds n={len(dt)} W/T/L {sum(dt>0)}/{sum(dt==0)}/{sum(dt<0)} p={p_t:.4f} | pairs n={len(dp)} p={p_p:.4g}")
            print(line); out.append(line)
    open(os.environ.get("POOL_OUT", "runs/pooled_stats.txt"), "w").write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
