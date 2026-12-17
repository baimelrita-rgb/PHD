"""ATLASv2 statistics: per-scenario recall (mean over present tactics), rules vs MIL, Wilcoxon + bootstrap CI."""
import json, sys, numpy as np
from scipy.stats import wilcoxon


def per_test(fn, tag):
    rows = [json.loads(l) for l in open(fn)]
    rows = [r for r in rows if r["tag"] == tag]
    tests = sorted({r["test"] for r in rows})
    rec = {t: np.mean([r["win_recall"] for r in rows if r["test"] == t]) for t in tests}
    ep = {t: [r["episodes_per_day"] for r in rows if r["test"] == t][0] for t in tests}
    return rec, ep


def compare(ref, other, name):
    (ra, ea), (rb, eb) = ref, other
    T = sorted(ra)
    d = np.array([ra[t] - rb[t] for t in T])
    rng = np.random.default_rng(0)
    bs = [rng.choice(d, len(d)).mean() for _ in range(10000)]
    p = wilcoxon(d).pvalue if np.any(d != 0) else 1.0
    print(f"{name:34s} recall {np.mean([rb[t] for t in T]):.3f} ep/day {np.mean([eb[t] for t in T]):.2f} | "
          f"delta {d.mean():+.3f} [{np.percentile(bs, 2.5):+.3f}, {np.percentile(bs, 97.5):+.3f}] "
          f"W/L {(d > 0).sum()}/{(d < 0).sum()} p={p:.4f}")


if __name__ == "__main__":
    for setting, pre in (("leave-one-scenario-out", "atlas2_"), ("leave-family-out", "atlas2_fam_")):
        ref = per_test(f"runs/nesy/{pre}hand.jsonl", "set_general|none")
        print(f"## {setting}: NeSy expert recall {np.mean(list(ref[0].values())):.3f} ep/day {np.mean(list(ref[1].values())):.2f}")
        compare(ref, per_test(f"runs/nesy/{pre}semall.jsonl", "set_general|none"), "NeSy neural classes")
        for tag in ("mil0|none", "mil0.005|none", "mil0.005|causal60", "mil0.02|none"):
            compare(ref, per_test(f"runs/nesy/{pre}mil.jsonl", tag), tag)
