"""Phase 4 baseline: frequent sequential patterns (PrefixSpan semantics, length <= 2), the classic alert-correlation route.
A bag is the sequence of atoms by first appearance. Patterns <a> and <a,b> (a no later than b) with support >= minsup among
positive bags are enumerated exactly (equivalent to PrefixSpan truncated at length 2, computed vectorised); no host scope,
whole-bag window. The pattern with the best bag-level F1 under the same FP budget becomes the rule."""
import argparse, json, time
import numpy as np
from . import search as S
from .events import TESTBEDS


def bag_firstlast(A, bags):
    A = A.tocsr(); n = A.shape[1]
    F = np.full((len(bags), n), 10**6, np.int32); L = np.full((len(bags), n), -1, np.int32)
    for i, (s, e) in enumerate(bags):
        sub = (A[s:e] > 0).toarray()
        has = sub.any(0)
        F[i, has] = sub[:, has].argmax(0)
        L[i, has] = (e - s - 1) - sub[::-1, has].argmax(0)
    return F, L


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--bag", type=int, default=10); ap.add_argument("--tag", default="P4_prefixspan")
    ap.add_argument("--minsup", type=float, default=0.5); ap.add_argument("--fp_budget", type=float, default=0.02)
    ap.add_argument("--out", default="runs/rules.jsonl"); a = ap.parse_args()
    S.BAG[0], S.BAG[1] = a.bag, max(1, a.bag // 2)
    data = {tb: S.load_tb(tb) for tb in TESTBEDS}
    S.ensure_vocab([S.strip_ua_name(n) for n in S.NAMES] + [S.ua_to_browser(n) for n in S.NAMES])
    Ms, Mev = S.column_map(S.strip_ua_name), S.column_map(S.ua_to_browser)
    pre = {}
    for tb, (A, tac) in data.items():
        Ar = S.remap(A, Ms); bg = S.bags(Ar.shape[0])
        F, L = bag_firstlast(Ar, bg)
        pre[tb] = (F, L, np.array([tac[s:e].max(0) for s, e in bg]))
    for test in TESTBEDS:
        tr = [tb for tb in TESTBEDS if tb != test]
        F = np.vstack([pre[tb][0] for tb in tr]); L = np.vstack([pre[tb][1] for tb in tr]); T = np.vstack([pre[tb][2] for tb in tr])
        P = L >= 0
        At = S.remap(S.remap(data[test][0], Mev), Ms)
        for t in S.ATT:
            t0 = time.time(); ti = S.TACTICS.index(t); Y = T[:, ti] > 0
            if Y.sum() == 0:
                continue
            nneg = (~Y).sum(); budget = a.fp_budget * nneg
            freq = np.where(P[Y].mean(0) >= a.minsup)[0]
            best = (-1.0, None)

            def consider(h, rule):
                nonlocal best
                tp, fp = int((h & Y).sum()), int((h & ~Y).sum())
                if tp == 0 or fp > budget:
                    return
                f1 = 2 * tp / (2 * tp + fp + (int(Y.sum()) - tp))
                if f1 > best[0] + 1e-9:
                    best = (f1, rule)
            for x in freq:
                consider(P[:, x], ("r1", int(x)))
            for x in freq:
                for y in freq:
                    if x == y:
                        continue
                    h = P[:, x] & P[:, y] & (F[:, x] <= L[:, y])
                    if h[Y].mean() >= a.minsup:
                        consider(h, ("r2", int(x), int(y), S.BAG[0], "any"))
            if best[1] is None:
                print(f"{test:16s} {t:21s} no rule ({len(freq)} frequent atoms)", flush=True); continue
            rule = best[1]
            ev = S.evaluate_test(At, data[test][1], rule[:4], t)
            if ev is None:
                continue
            desc = " -> ".join(S.NAMES[x] for x in rule[1:3]) if rule[0] == "r2" else S.NAMES[rule[1]]
            with open(a.out, "a") as fh:
                fh.write(json.dumps(dict(test=test, tactic=t, tag=a.tag, rule=list(rule), desc=desc, train_f1=best[0], secs=time.time() - t0, **ev)) + "\n")
            print(f"{test:16s} {t:21s} rec={ev['win_recall']:.2f} prec={ev['stage_prec']:.2f} fp/d={ev['fp_per_day']:.1f} {time.time()-t0:.0f}s nf={len(freq)} {rule[0]} {desc[:90]}", flush=True)


if __name__ == "__main__":
    main()
