"""Paired per-testbed comparison of tags against a reference tag (mean window recall over the 6 tactics; a missing rule counts as 0)."""
import json, sys
import numpy as np
from scipy.stats import wilcoxon
from .events import TESTBEDS
ATT = ["reconnaissance", "discovery", "initial_access", "execution", "credential_access", "privilege_escalation"]


def table(rows, tag):
    R = {(r["test"], r["tactic"]): r for r in rows if r["tag"] == tag}
    rec = np.array([[R[(tb, t)]["win_recall"] if (tb, t) in R else 0.0 for t in ATT] for tb in TESTBEDS])
    fp = np.array([np.mean([R[(tb, t)]["fp_per_day"] for t in ATT if (tb, t) in R] or [0]) for tb in TESTBEDS])
    return rec, fp, len(R)


def main():
    path, ref, *tags = sys.argv[1:]
    rows = [json.loads(l) for l in open(path)]
    r0, f0, n0 = table(rows, ref)
    print(f"{'tag':24s} n   rec   fp/d  " + " ".join(t[:6] for t in ATT) + "   Δrec  wins p")
    print(f"{ref:24s} {n0:2d} {r0.mean():.3f} {f0.mean():.2f}  " + " ".join(f"{x:.2f}  " for x in r0.mean(0)))
    for tg in tags:
        r, f, n = table(rows, tg)
        if n == 0:
            continue
        d = r.mean(1) - r0.mean(1)
        p = wilcoxon(d).pvalue if np.any(d) else 1.0
        print(f"{tg:24s} {n:2d} {r.mean():.3f} {f.mean():.2f}  " + " ".join(f"{x:.2f}  " for x in r.mean(0)) + f" {d.mean():+.3f} {int((d>0).sum())}/{int((d<0).sum())} {p:.3f}")


if __name__ == "__main__":
    main()
