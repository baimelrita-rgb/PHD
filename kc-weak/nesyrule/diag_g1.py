"""Gate G1 diagnostic: how well does the best single atom per tactic transfer (LOTO)?
Uses window labels to PICK the atom -> an upper bound for single-atom rules, not a method."""
import numpy as np, pickle
from scipy import sparse
from kcweak.parse import TACTICS
from .events import TESTBEDS

ATT = [t for t in TACTICS if t != "exfiltration"]
V = pickle.load(open("data/atoms/vocab.pkl", "rb"))
data = {tb: (sparse.load_npz(f"data/atoms/{tb}_A.npz") > 0, np.load(f"data/atoms/{tb}_meta.npz")["tac"]) for tb in TESTBEDS}
anyatt = lambda tac: tac[:, [TACTICS.index(t) for t in ATT]].max(1)
rows = []
for test in TESTBEDS:
    tr = [tb for tb in TESTBEDS if tb != test]
    for t in ATT:
        ti = TACTICS.index(t)
        A = sparse.vstack([data[tb][0] for tb in tr]).tocsc().astype(np.float32)
        y = np.concatenate([data[tb][1][:, ti] for tb in tr]).astype(np.float32)
        if y.sum() == 0:
            continue
        tp = A.T @ y; fp = np.asarray(A.sum(0)).ravel() - tp
        f1 = 2 * tp / (2 * tp + fp + (y.sum() - tp))
        a = int(np.argmax(f1))
        At, tac = data[test]; yt = tac[:, ti]
        if yt.sum() == 0:
            continue
        hit = np.asarray(At[:, a].todense()).ravel()
        days = len(yt) / 1440
        rows.append((test, t, V["names"][a][:60], yt[hit].sum() / yt.sum(), ((hit) & (anyatt(tac) == 0)).sum() / days))
import collections
agg = collections.defaultdict(list)
for r in rows:
    agg[r[1]].append(r[3:])
print("%-22s %8s %10s   example atom (last fold)" % ("tactic", "recall", "FPwin/day"))
for t in ATT:
    a = np.array(agg[t]); ex = [r[2] for r in rows if r[1] == t][-1]
    print("%-22s %8.2f %10.1f   %s" % (t, a[:, 0].mean(), a[:, 1].mean(), ex))
