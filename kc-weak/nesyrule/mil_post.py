"""Phase 7b: post-alert processing applied to the noisy opaque detector (linear MIL, same atoms and weak labels).
For each training-calibrated threshold (2%, 0.5%, 0% of negative bags) the per-tactic firing matrix of a test testbed
is post-processed exactly like the rule policies (corroboration / causal precursor) and scored with the same metrics."""
import argparse, json
import numpy as np
from . import search as S
from .learn import proposer_neural
from .events import TESTBEDS
from .post import postprocess, episodes_per_day


def main():
    import torch; torch.set_num_threads(1)   # avoid thread stalls on a loaded machine (results unchanged)
    ap = argparse.ArgumentParser(); ap.add_argument("--bag", type=int, default=10); ap.add_argument("--out", default="runs/post_mil.jsonl")
    a = ap.parse_args()
    S.BAG[0], S.BAG[1] = a.bag, max(1, a.bag // 2)
    import os
    from scipy import sparse as _sp
    from .post import tool_sub
    S.ensure_vocab([S.strip_ua_name(n) for n in S.NAMES] + [S.ua_to_browser(n) for n in S.NAMES])
    tools = os.environ.get("NESY_EVADE", "ua") == "tools"  # test-time tool substitution (see post.tool_sub)
    if tools:
        S.ensure_vocab([tool_sub(n) for n in S.NAMES])
    Ms = S.column_map(S.strip_ua_name)
    Mev = S.column_map(S.ua_to_browser) @ (S.column_map(tool_sub) if tools else _sp.identity(len(S.NAMES), format="csr"))
    data = {tb: S.load_tb(tb) for tb in TESTBEDS}
    rob = {tb: (S.remap(A, Ms), S.train_labels(tac)) for tb, (A, tac) in data.items()}
    posts = [("none", 0), ("corr", 60), ("corr", 360), ("causal", 60), ("causal", 360)]
    budgets = [0.02, 0.005, 0.0]
    for test in TESTBEDS:
        train = [rob[tb] for tb in S.train_of(test)]
        At, tac = S.remap(S.remap(data[test][0], Mev), Ms), data[test][1]
        tactics = [t for t in S.ATT if any(tc[:, S.TACTICS.index(t)].any() for _, tc in train)]
        scores, thr = {}, {}
        for t in tactics:
            ti = S.TACTICS.index(t)
            cols, w, b = proposer_neural(train, t, 0, return_model=True)
            neg = np.sort([(A[:, cols].toarray().astype(np.float32) @ w + b)[s:e].max()
                           for A, tc in train for s, e in S.bags(A.shape[0]) if not tc[s:e, ti].any()])[::-1]
            thr[t] = {bud: (neg[int(bud * len(neg))] if int(bud * len(neg)) < len(neg) else -np.inf) for bud in budgets}
            scores[t] = At[:, cols].toarray().astype(np.float32) @ w + b
        benign = tac[:, [S.TACTICS.index(x) for x in S.ATT]].max(1) == 0
        for bud in budgets:
            F = np.stack([scores[t] > thr[t][bud] for t in tactics], 1)
            for kind, H in posts:
                G = postprocess(F, kind, H)
                epd = episodes_per_day(G.any(1), benign)
                for j, t in enumerate(tactics):
                    for tagx, f in (("", G[:, j]), ("+any", G.any(1))):
                      if tagx and kind != "none":
                        continue
                      ev = S.evaluate_fire(f, tac, t)
                      if ev:
                        with open(a.out, "a") as fh:
                            fh.write(json.dumps(dict(test=test, tactic=t, tag=f"mil{bud:g}|{kind}{H if H else ''}{tagx}", episodes_per_day=epd, **ev)) + "\n")
        print(test, "done", flush=True)


if __name__ == "__main__":
    main()
