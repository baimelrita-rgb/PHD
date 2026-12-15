"""Phase 5b: cross-dataset transfer. Learn the policy on all 8 AIT-LDS V2 testbeds (weak bag labels, robust view)
and apply it unchanged to the 4 AIT-LDS V1.1 testbeds (different scenario, infrastructure and year), under the
user-agent evasion. Run with NESY_DS=v1 (the V1.1 vocabulary extends the V2 one, so V2 columns keep their index)."""
import argparse, json, time
import numpy as np
from scipy import sparse
from . import search as S
from .events import TESTBEDS as V1
from .learn import proposer_neural

V2 = ["fox", "harrison", "russellmitchell", "santos", "shaw", "wardbeck", "wheeler", "wilson"]


def load_v2(tb, n):
    A = (sparse.load_npz(f"data/atoms/{tb}_A.npz") > 0).astype(np.float32)
    A = sparse.hstack([A, sparse.csc_matrix((A.shape[0], n - A.shape[1]), dtype=np.float32)]).tocsc() > 0
    tac = np.load(f"data/atoms/{tb}_meta.npz")["tac"][:, :len(S.TACTICS)]
    return A, tac


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--bag", type=int, default=10); ap.add_argument("--out", default="runs/rules_v1.jsonl")
    ap.add_argument("--kinds", nargs="+", default=["r1", "r2"]); ap.add_argument("--tag", default="X_r12"); ap.add_argument("--mil", action="store_true")
    a = ap.parse_args()
    S.BAG[0], S.BAG[1] = a.bag, max(1, a.bag // 2)
    S.ensure_vocab([S.strip_ua_name(n) for n in S.NAMES] + [S.ua_to_browser(n) for n in S.NAMES])
    n = len(S.NAMES)
    Ms, Mev = S.column_map(S.strip_ua_name), S.column_map(S.ua_to_browser)
    train = [(S.remap(*[load_v2(tb, Ms.shape[0])[0]], Ms), load_v2(tb, Ms.shape[0])[1]) for tb in V2]
    test = {tb: S.load_tb(tb) for tb in V1}
    test = {tb: (S.remap(S.remap(A, Mev), Ms), tac) for tb, (A, tac) in test.items()}
    tactics = [t for t in S.ATT if any(tac[:, S.TACTICS.index(t)].any() for _, tac in test.values())]
    for t in tactics:
        t0 = time.time(); ti = S.TACTICS.index(t)
        if a.mil:
            cols, w, b = proposer_neural(train, t, 0, return_model=True)
            neg = np.sort([ (A[:, cols].toarray().astype(np.float32) @ w + b)[s:e].max() for A, tac in train for s, e in S.bags(A.shape[0]) if not tac[s:e, ti].any()])[::-1]
            thr = neg[0]  # 0 negative training bags may fire
            for tb, (A, tac) in test.items():
                ev = S.evaluate_fire((A[:, cols].toarray().astype(np.float32) @ w + b) > thr, tac, t)
                if ev:
                    with open(a.out, "a") as fh:
                        fh.write(json.dumps(dict(test=tb, tactic=t, tag=a.tag, rule=["mil"], desc="", **ev)) + "\n")
                    print(f"{tb:8s} {t:20s} rec={ev['win_recall']:.2f} prec={ev['stage_prec']:.2f} fp/d={ev['fp_per_day']:.1f} MIL", flush=True)
            continue
        best = S.select(train, t, K=25, kinds=a.kinds, scope=("same",))
        if not best or best[1] is None:
            print(t, "no rule"); continue
        rule = best[1]
        desc = " -> ".join(S.NAMES[x] for x in rule[1:3]) if rule[0] == "r2" else S.NAMES[rule[1]]
        for tb, (A, tac) in test.items():
            ev = S.evaluate_test(A, tac, rule, t)
            if ev:
                with open(a.out, "a") as fh:
                    fh.write(json.dumps(dict(test=tb, tactic=t, tag=a.tag, rule=list(rule), desc=desc, **ev)) + "\n")
                print(f"{tb:8s} {t:20s} rec={ev['win_recall']:.2f} prec={ev['stage_prec']:.2f} fp/d={ev['fp_per_day']:.1f} {rule[0]} {desc[:90]}", flush=True)


if __name__ == "__main__":
    main()
