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
import argparse, json, os, pickle, time, itertools
import numpy as np
from scipy import sparse
from kcweak.parse import TACTICS
from .events import TESTBEDS, DATASET

ATOMS = "data/atoms"
if DATASET == "uwf":
    from .uwf import TACTICS
    ATOMS = "data/atoms_uwf"
elif DATASET == "atlas2":
    from .atlas2 import TACTICS, FAMILY
    ATOMS = "data/atoms_atlas2"
elif DATASET.startswith("v1"):
    ATOMS = "data/atoms_" + DATASET
ATT = [t for t in TACTICS if t != "exfiltration"]
V = pickle.load(open(f"{ATOMS}/vocab.pkl", "rb"))
NAMES, HOST = V["names"], V["atom_host"]


FAMILY_OUT = os.environ.get("NESY_FAMILY", "") == "1"  # ATLASv2: leave the held-out scenario's exploit family out


def train_of(test):
    """Training testbeds for a held-out testbed: all others, or (NESY_FAMILY=1) those of the other exploit family."""
    if FAMILY_OUT:
        return [tb for tb in TESTBEDS if FAMILY[tb] != FAMILY[test]]
    return [tb for tb in TESTBEDS if tb != test]


def load_tb(tb):
    A = (sparse.load_npz(f"{ATOMS}/{tb}_A.npz") > 0).tocsc()
    tac = np.load(f"{ATOMS}/{tb}_meta.npz")["tac"][:, :len(TACTICS)]
    return A, tac


def train_labels(tac):
    """Label-sensitivity perturbations applied to TRAINING labels only (NESY_LABEL); test labels stay as annotated.
    dilK: every tactic label widened by +-K windows; shiftK: labels K windows late; dropP: P% of each tactic's
    labelled episodes (maximal runs of labelled windows) removed, i.e. stages the annotator missed."""
    lab = os.environ.get("NESY_LABEL", "")
    if not lab:
        return tac
    tac, src = tac.copy(), tac.copy()
    if lab.startswith("dil"):
        for d in range(1, int(lab[3:]) + 1):
            tac[d:] |= src[:-d]; tac[:-d] |= src[d:]
    elif lab.startswith("shift"):
        k = int(lab[5:]); tac[:] = 0; tac[k:] = src[:-k]
    elif lab.startswith("drop"):
        rng = np.random.default_rng(int(src.sum()))
        for j in range(tac.shape[1]):
            y = src[:, j] > 0
            starts = np.where(y & ~np.r_[False, y[:-1]])[0]
            for s0 in starts:
                if rng.random() < int(lab[4:]) / 100:
                    e = s0
                    while e < len(y) and y[e]:
                        e += 1
                    tac[s0:e, j] = 0
    return tac


BAG = [60, 30]
AMAL = {}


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


def select(train, t, K=40, Ds=(5, 15, 60), fp_budget=0.02, kinds=("r1", "r2"), scope=("same", "any"), cand=None):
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
    if cand is None:
        score = P[Y].mean(0) - P[~Y].mean(0)
        cand = np.argsort(-score)[:K]
    cand = np.asarray(cand); K = len(cand)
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
    return evaluate_fire(np.asarray(fire_rule(A, rule)).astype(bool), tac, t, tol)


def evaluate_fire(f, tac, t, tol=5):
    """Window-level metrics for any detector given its per-window firing vector f (bool, W)."""
    ti = TACTICS.index(t)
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


import re as _re
_UA = _re.compile(r" ua=\S+$")


def column_map(f):
    """Sparse (V x V) 0/1 matrix sending atom i to atom j = index of f(name_i) (must exist in the vocabulary)."""
    idx = {n: i for i, n in enumerate(NAMES)}
    cols = [idx.get(f(n), i) for i, n in enumerate(NAMES)]
    return sparse.csr_matrix((np.ones(len(NAMES), np.float32), (np.arange(len(NAMES)), cols)), shape=(len(NAMES),) * 2)


def strip_ua_name(n):
    return _UA.sub(" ua=*", n) if n.startswith("http_access") else n


def ua_to_browser(n):
    return _UA.sub(" ua=Mozilla", n) if n.startswith("http_access") else n


def ensure_vocab(names):
    """Add derived atom names (e.g. 'ua=*') to the global vocabulary so column_map can target them."""
    global NAMES, HOST
    new = [n for n in dict.fromkeys(names) if n not in set(NAMES)]
    if new:
        src_host = {n.split(":", 1)[0]: h for n, h in zip(NAMES, HOST)}
        HOST = np.concatenate([HOST, [src_host[n.split(":", 1)[0]] for n in new]])
        NAMES = NAMES + new


def remap(A, M):
    A = A.astype(np.float32)
    if A.shape[1] < M.shape[0]:
        A = sparse.hstack([A, sparse.csc_matrix((A.shape[0], M.shape[0] - A.shape[1]), dtype=np.float32)])
    return ((A @ M) > 0).tocsc()


def delay_stage(A, tac, t, minutes, Amal):
    """Timing evasion: the attacker waits `minutes` before stage t. In every t-labelled window the atoms with
    malicious occurrences are moved `minutes` later (window labels and line labels are used only to build the
    evaded test set, never by the learner)."""
    ti = TACTICS.index(t)
    rows = np.where(tac[:, ti] > 0)[0]
    if len(rows) == 0 or minutes == 0:
        return A, tac
    A = A.tolil(copy=True); tac = tac.copy(); Amal = Amal.tocsr()
    W = A.shape[0]
    for r in sorted(rows, reverse=True):
        cols = Amal[r].indices
        d = min(W - 1, r + minutes)
        for c in cols:
            A[r, c] = 0
            A[d, c] = 1
        tac[d, ti] = 1; tac[r, ti] = 0
    return A.tocsc(), tac

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kinds", nargs="+", default=["r1", "r2"])
    ap.add_argument("--scope", nargs="+", default=["same", "any"])
    ap.add_argument("--K", type=int, default=40)
    ap.add_argument("--fp_budget", type=float, default=0.02)
    ap.add_argument("--out", default="runs/rules.jsonl")
    ap.add_argument("--tag", default="")
    ap.add_argument("--bag", type=int, default=60)
    ap.add_argument("--robust", action="store_true", help="verifier constraint: atoms may not use the user-agent (attacker-controlled)")
    ap.add_argument("--evade", nargs="*", default=[], help="test-time evasion: ua, delay:<minutes>")
    a = ap.parse_args()
    BAG[0], BAG[1] = a.bag, max(1, a.bag // 2)
    data = {tb: load_tb(tb) for tb in TESTBEDS}
    if any(e.startswith("delay") for e in (a.evade or [])):
        AMAL.update({tb: sparse.load_npz(f"{ATOMS}/{tb}_Amal.npz") for tb in TESTBEDS})
    if a.robust or "ua" in a.evade:
        ensure_vocab([strip_ua_name(n) for n in NAMES] + [ua_to_browser(n) for n in NAMES])
    raw = data
    Ms = column_map(strip_ua_name) if a.robust else None
    if a.robust:
        data = {tb: (remap(A, Ms), tac) for tb, (A, tac) in data.items()}
    for test in TESTBEDS:
        train = [data[tb] for tb in TESTBEDS if tb != test]
        for t in ATT:
            t0 = time.time()
            best = select(train, t, K=a.K, fp_budget=a.fp_budget, kinds=a.kinds, scope=a.scope)
            if not best or best[1] is None:
                continue
            At, tact = raw[test]  # evasion acts on the raw logs; the robust view is applied afterwards
            for e in a.evade:
                if e == "ua":
                    At = remap(At, column_map(ua_to_browser))
                elif e.startswith("delay:"):
                    At, tact = delay_stage(At, tact, t, int(e.split(":")[1]), AMAL[test])
            if a.robust:
                At = remap(At, Ms)
            ev = evaluate_test(At, tact, best[1], t)
            if ev is None:
                continue
            rule = best[1]
            desc = " -> ".join(NAMES[x] for x in rule[1:3] if isinstance(x, int)) if rule[0] == "r2" else NAMES[rule[1]]
            r = dict(test=test, tactic=t, tag=a.tag, kinds=a.kinds, scope=a.scope, evade=a.evade, robust=a.robust, rule=list(rule), desc=desc,
                     train_f1=best[0], secs=time.time() - t0, **ev)
            with open(a.out, "a") as fh:
                fh.write(json.dumps(r) + "\n")
            print(f"{test:16s} {t:21s} hit={ev['stage_hit']:d} prec={ev['stage_prec']:.2f} rec={ev['win_recall']:.2f} fp/d={ev['fp_per_day']:.1f} "
                  f"f1tr={best[0]:.2f} {rule[0]} {desc[:90]}", flush=True)


if __name__ == "__main__":
    main()
