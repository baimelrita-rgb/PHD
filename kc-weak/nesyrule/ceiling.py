"""Observability ceiling: the best single-atom detector chosen WITH the test testbed's full window labels.

For each testbed and tactic, oracle = max window recall over single atoms whose benign-window firing rate is
at most CEIL_FPD benign windows per day (default 1), evaluated on that testbed (optimistic upper
bound for an R1 rule; no weak-label noise, no train/test shift). Also reports the class oracle (any atom of one
atom class, N = 1). Compares with a rules file (variant set_general|none).
Usage: NESY_DS=ait python -m nesyrule.ceiling runs/post_v2_ns1.jsonl
"""
import sys, json, collections
import numpy as np
from scipy import sparse
from . import search as S
from .events import TESTBEDS
from .post import class_map

import os
FPD = float(os.environ.get("CEIL_FPD", "1.0"))  # oracle may raise at most this many benign windows per day


def oracle(A, tac, t, M=None):
    X = sparse.csc_matrix(A if M is None else (sparse.csc_matrix(A) @ M) > 0).astype(np.float32)
    ti = S.TACTICS.index(t)
    pos = tac[:, ti] > 0
    benign = tac[:, [S.TACTICS.index(x) for x in S.ATT]].max(1) == 0
    fpd = np.asarray(X[benign].sum(0)).ravel() / (X.shape[0] / 1440)
    tp = np.asarray(X[pos].sum(0)).ravel()
    ok = fpd <= FPD
    if not ok.any() or pos.sum() == 0:
        return 0.0
    j = int(np.argmax(np.where(ok, tp, -1)))
    return float(S.evaluate_fire(np.asarray(X[:, j].todense()).ravel() > 0, tac, t)["win_recall"])


def main():
    rules = {(r["test"], r["tactic"]): r["win_recall"] for r in map(json.loads, open(sys.argv[1])) if r["tag"] == "set_general|none"}
    S.ensure_vocab([S.strip_ua_name(n) for n in S.NAMES])
    Ms = S.column_map(S.strip_ua_name)
    cls, Mc = class_map(S.NAMES)
    agg = collections.defaultdict(lambda: [[], [], []])
    for tb in TESTBEDS:
        A, tac = S.load_tb(tb)
        A = S.remap(A, Ms)
        for t in S.ATT:
            if not tac[:, S.TACTICS.index(t)].any() or (tb, t) not in rules:
                continue
            a, c = oracle(A, tac, t), oracle(A, tac, t, Mc)
            agg[t][0].append(rules[(tb, t)]); agg[t][1].append(a); agg[t][2].append(c)
    out = {}
    print(f"{'tactic':22s} rules  atom-oracle  class-oracle")
    for t, (r, a, c) in agg.items():
        out[t] = dict(rules=float(np.mean(r)), atom_oracle=float(np.mean(a)), class_oracle=float(np.mean(c)), n=len(r))
        print(f"{t:22s} {np.mean(r):.2f}   {np.mean(a):.2f}         {np.mean(c):.2f}")
    if len(sys.argv) > 2:
        json.dump(out, open(sys.argv[2], "w"), indent=1)


if __name__ == "__main__":
    main()
