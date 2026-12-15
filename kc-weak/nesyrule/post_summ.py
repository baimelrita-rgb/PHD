"""Summarise runs/post*.jsonl: per tag mean recall over tactics, FP windows/day, benign alert episodes/day, stage
precision; paired Wilcoxon of recall and episodes against base|none over testbeds (tactics as units when 1 testbed)."""
import json, sys, collections
import numpy as np
from scipy.stats import wilcoxon

R = [json.loads(l) for l in open(sys.argv[1])]
ref = sys.argv[2] if len(sys.argv) > 2 else "base|none"
by = collections.defaultdict(lambda: collections.defaultdict(list))
for r in R:
    by[r["tag"]][r["test"]].append(r)
tests = sorted(by[ref])
unit = "test" if len(tests) > 1 else "tactic"


def vec(tag, key):
    if unit == "test":
        return np.array([np.nanmean([r[key] for r in by[tag][t]]) for t in tests])
    return np.array([r[key] for r in sorted(by[tag][tests[0]], key=lambda r: r["tactic"])])


print(f"{'tag':22s} rec    hit   prec  fp/d  ep/d   Δrec  p(rec)  Δep/d")
r0, e0 = vec(ref, "win_recall"), vec(ref, "episodes_per_day")
for tag in by:
    rec, ep = vec(tag, "win_recall"), vec(tag, "episodes_per_day")
    hit, prec, fp = vec(tag, "stage_hit"), vec(tag, "stage_prec"), vec(tag, "fp_per_day")
    d = rec - r0
    p = wilcoxon(d).pvalue if np.any(d) else 1.0
    print(f"{tag:22s} {rec.mean():.3f} {hit.mean():.2f} {np.nanmean(prec):.2f} {fp.mean():5.2f} {ep.mean():5.2f}  {d.mean():+.3f} {p:.3f}  {(ep-e0).mean():+.2f}")
