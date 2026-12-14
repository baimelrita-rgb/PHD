"""Phase 4 baseline: opaque neural detector on the same atoms and weak labels. Linear MIL (max-pooled window logits, the
model behind the neural proposer), threshold calibrated on the training testbeds to the same FP budget on negative bags
as the rule search; evaluated with the same window metrics under the same UA evasion + robust view."""
import argparse, json, time
import numpy as np
from . import search as S
from .learn import proposer_neural
from .events import TESTBEDS


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--bag", type=int, default=10); ap.add_argument("--tag", default="P4_mil")
    ap.add_argument("--fp_budget", type=float, default=0.02); ap.add_argument("--out", default="runs/rules.jsonl")
    ap.add_argument("--budgets", type=float, nargs="+", default=[0.005, 0.0]); a = ap.parse_args()
    S.BAG[0], S.BAG[1] = a.bag, max(1, a.bag // 2)
    data = {tb: S.load_tb(tb) for tb in TESTBEDS}
    S.ensure_vocab([S.strip_ua_name(n) for n in S.NAMES] + [S.ua_to_browser(n) for n in S.NAMES])
    Ms, Mev = S.column_map(S.strip_ua_name), S.column_map(S.ua_to_browser)
    rob = {tb: (S.remap(A, Ms), tac) for tb, (A, tac) in data.items()}
    for test in TESTBEDS:
        train = [rob[tb] for tb in TESTBEDS if tb != test]
        At = S.remap(S.remap(data[test][0], Mev), Ms)
        for t in S.ATT:
            t0 = time.time(); ti = S.TACTICS.index(t)
            if not any(tac[:, ti].any() for _, tac in train) or not data[test][1][:, ti].any():
                continue
            cols, w, b = proposer_neural(train, t, 0, return_model=True)
            bs, ys = [], []
            for A, tac in train:
                sc = A[:, cols].toarray().astype(np.float32) @ w + b
                for s, e in S.bags(A.shape[0]):
                    bs.append(sc[s:e].max()); ys.append(tac[s:e, ti].max() > 0)
            bs, ys = np.array(bs), np.array(ys)
            neg = np.sort(bs[~ys])[::-1]
            st = At[:, cols].toarray().astype(np.float32) @ w + b
            nz = int((np.abs(w) > 1e-3).sum())
            for bud in a.budgets:
                k = int(np.floor(bud * len(neg)))
                thr = neg[k] if k < len(neg) else -np.inf  # fire if score > thr: at most k negative training bags fire
                ev = S.evaluate_fire(st > thr, data[test][1], t)
                if ev is None:
                    continue
                tag = a.tag if bud == a.fp_budget else f"{a.tag}_b{bud:g}"
                with open(a.out, "a") as fh:
                    fh.write(json.dumps(dict(test=test, tactic=t, tag=tag, rule=["mil", nz], desc=f"linear MIL, {nz} non-zero weights", secs=time.time() - t0, **ev)) + "\n")
                print(f"{test:16s} {t:21s} {tag} rec={ev['win_recall']:.2f} prec={ev['stage_prec']:.2f} fp/d={ev['fp_per_day']:.1f} nz={nz} {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
