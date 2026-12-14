"""Phase 2: rule search from WEAK labels (bag-level tactic sets), LOTO evaluation.

Rules for tactic t:
  R1(a)              fires at window w if atom a occurs in w
  R2(a, b, D, scope) fires at w if b occurs in w and a occurred in [w-D, w]; scope 'same' = a, b on one host
Selection uses only bag labels (60-min bags, stride 30) of the training testbeds:
  candidate atoms = top-K by (presence rate in positive bags - presence rate in negative bags),
  rule score = bag-level F1 subject to a false-positive budget on negative bags.
Evaluation on the held-out testbed (window labels used ONLY here):
  stage detected = the rule fires inside the tactic's labelled span (+-5 min),
  FP windows/day = firing windows with no attack label at all (exfil background excluded).
"""
from __future__ import annotations
import argparse, json, pickle, time, itertools
import numpy as np
from scipy import sparse
from kcweak.parse import TACTICS
from .events import TESTBEDS

ATT = [t for t in TACTICS if t != "exfiltration"]
V = pickle.load(open("data/atoms/vocab.pkl", "rb"))
NAMES, HOST = V["names"], V["atom_host"]


def load_tb(tb):
    A = (sparse.load_npz(f"data/atoms/{tb}_A.npz") > 0).tocsc()
    tac = np.load(f"data/atoms/{tb}_meta.npz")["tac"][:, :len(TACTICS)]
    return A, tac


BAG = [60, 30]


def bags(W, L=None, S=None):
    L, S = L or BAG[0], S or BAG[1]
    return [(s, s + L) for s in range(0, W - L + 1, S)]


def lagged_any(x, D):
    """x: (W,) bool -> y[w] = any(x[w-D .. w])"""
    c = np.concatenate([[0], np.cumsum(x)])
    w = np.arange(len(x))
    return (c[w + 1] - c[np.maximum(0, w - D)]) > 0


def fire_r1(Ad, a):
    return Ad[:, a]


def fire_r2(Ad, a, b, D):
    return Ad[:, b] & lagged_any(Ad[:, a], D)


def bag_hits(fire, bl):
    c = np.concatenate([[0], np.cumsum(fire)])
    return np.array([c[e] - c[s] > 0 for s, e in bl])


def select(train, t, K=40, Ds=(5, 15, 60), fp_budget=0.02, kinds=("r1", "r2"), scope=("same", "any")):
    ti = TACTICS.index(t)
    # bag-level presence per atom and bag labels (weak supervision only)
    P, Y = [], []
    for A, tac in train:
        bl = bags(A.shape[0])
        cs = np.vstack([np.zeros((1, A.shape[1])), np.cumsum(A.toarray(), 0)])
        P.append(np.array([cs[e] - cs[s] > 0 for s, e in bl]))
        Y.append(np.array([tac[s:e, ti].max() for s, e in bl]))
    P, Y = np.vstack(P), np.concatenate(Y).astype(bool)
    if Y.sum() == 0:
        return None
    score = P[Y].mean(0) - P[~Y].mean(0)
    cand = np.argsort(-score)[:K]
    dense = [(A[:, cand].toarray(), bags(A.shape[0])) for A, _ in train]

    def evaluate(f):
        h = np.concatenate([bag_hits(f(Ad), bl) for Ad, bl in dense])
        tp, fp = (h & Y).sum(), (h & ~Y).sum()
        if fp > fp_budget * (~Y).sum() or tp == 0:
            return -1.0
        return 2 * tp / (2 * tp + fp + (Y.sum() - tp))

    best = (-1.0, None)
    if "r1" in kinds:
        for i in range(K):
            s = evaluate(lambda Ad, i=i: fire_r1(Ad, i))
            best = max(best, (s, ("r1", int(cand[i]))), key=lambda z: z[0])
    if "r2" in kinds:
        for i, j in itertools.permutations(range(K), 2):
            if "any" not in scope and HOST[cand[i]] != HOST[cand[j]]:
                continue
            for D in Ds:
                s = evaluate(lambda Ad, i=i, j=j, D=D: fire_r2(Ad, i, j, D))
                # prefer the simpler rule on ties: r2 must beat r1 strictly
                if s > best[0] + 1e-9:
                    best = (s, ("r2", int(cand[i]), int(cand[j]), D))
    return best


def fire_rule(A, rule):
    if rule[0] == "r1":
        return A[:, rule[1]].toarray().ravel()
    _, a, b, D = rule
    return fire_r2(A[:, [a, b]].toarray(), 0, 1, D)


def evaluate_test(A, tac, rule, t, tol=5):
    ti = TACTICS.index(t)
    f = fire_rule(A, rule)
    y = tac[:, ti] > 0
    if y.sum() == 0:
        return None
    span = np.zeros_like(y)
    idx = np.where(y)[0]
    span[max(0, idx.min() - tol): idx.max() + tol + 1] = True
    benign = tac[:, [TACTICS.index(x) for x in ATT]].max(1) == 0
    ytol = lagged_any(y, 1) | lagged_any(y[::-1], 1)[::-1]  # t-window +-1
    fa = f & ~benign  # firings inside the attack (any stage)
    return dict(detected=bool((f & span).any()), win_recall=float((f & y).sum() / y.sum()),
                stage_hit=bool((f & ytol).any()),
                stage_prec=float((fa & ytol).sum() / fa.sum()) if fa.sum() else float("nan"),
                fp_per_day=float((f & benign).sum() / (len(y) / 1440)))


def evasion(A, rule):
    """Semantics-preserving evasion: the attacker swaps its tool user-agent for a browser one.
    Atoms whose only difference is the UA product are remapped to the Mozilla variant."""
    return A  # placeholder, implemented in phase 4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kinds", nargs="+", default=["r1", "r2"])
    ap.add_argument("--scope", nargs="+", default=["same", "any"])
    ap.add_argument("--K", type=int, default=40)
    ap.add_argument("--fp_budget", type=float, default=0.02)
    ap.add_argument("--out", default="runs/rules.jsonl")
    ap.add_argument("--tag", default="")
    ap.add_argument("--bag", type=int, default=60)
    a = ap.parse_args()
    BAG[0], BAG[1] = a.bag, max(1, a.bag // 2)
    data = {tb: load_tb(tb) for tb in TESTBEDS}
    for test in TESTBEDS:
        train = [data[tb] for tb in TESTBEDS if tb != test]
        for t in ATT:
            t0 = time.time()
            best = select(train, t, K=a.K, fp_budget=a.fp_budget, kinds=a.kinds, scope=a.scope)
            if not best or best[1] is None:
                continue
            ev = evaluate_test(*data[test], best[1], t)
            if ev is None:
                continue
            rule = best[1]
            desc = " -> ".join(NAMES[x] for x in rule[1:3] if isinstance(x, int)) if rule[0] == "r2" else NAMES[rule[1]]
            r = dict(test=test, tactic=t, tag=a.tag, kinds=a.kinds, scope=a.scope, rule=list(rule), desc=desc,
                     train_f1=best[0], secs=time.time() - t0, **ev)
            with open(a.out, "a") as fh:
                fh.write(json.dumps(r) + "\n")
            print(f"{test:16s} {t:21s} hit={ev['stage_hit']:d} prec={ev['stage_prec']:.2f} rec={ev['win_recall']:.2f} fp/d={ev['fp_per_day']:.1f} "
                  f"f1tr={best[0]:.2f} {rule[0]} {desc[:90]}", flush=True)


if __name__ == "__main__":
    main()
