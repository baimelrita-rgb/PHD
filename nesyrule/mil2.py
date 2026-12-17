"""Stronger neural / ML baselines on the same atoms and weak bag labels as the rules (reviewer request).

att  attention-based deep MIL (Ilse et al., 2018): window embedding h = ReLU(W x), gated attention pooling over the
     ten windows of a bag, bag logit c.z + b; a window's score is the logit of the bag consisting of that window.
gbt  single-instance learning with gradient-boosted trees (each window inherits the label of the bags containing it;
     Ray & Craven 2005 show this is a strong MIL baseline); window score = predicted probability.
Calibration and evaluation are identical to the linear MIL detector (mil_post.py): the threshold is the score of the
(budget x |negative bags|)-th highest negative training bag (bag score = max window score), budgets 2%, 0.5%, 0%.
Usage: NESY_DS=atlas2 python -m nesyrule.mil2 --model att --out runs/nesy/atlas2_att.jsonl
"""
from __future__ import annotations
import argparse, json, os
import numpy as np
import torch
import torch.nn.functional as F
from . import search as S
from .learn import transferable
from .events import TESTBEDS
from .post import postprocess, episodes_per_day


def bag_index(W):
    return np.array([[s + i for i in range(S.BAG[0])] for s, _ in S.bags(W)], dtype=np.int64)


def fit_att(train, t, cols, steps=300, dim=64, seed=0):
    torch.manual_seed(seed)
    ti = S.TACTICS.index(t)
    Xs = [torch.from_numpy(A[:, cols].toarray().astype(np.float32)) for A, _ in train]
    Bs = [torch.from_numpy(bag_index(A.shape[0])) for A, _ in train]
    Ys = [torch.tensor([tac[s:e, ti].max() for s, e in S.bags(A.shape[0])], dtype=torch.float32) for A, tac in train]
    d = len(cols)
    W1 = torch.nn.Linear(d, dim); V = torch.nn.Linear(dim, 32); U = torch.nn.Linear(dim, 32); u = torch.nn.Linear(32, 1)
    c = torch.nn.Linear(dim, 1)
    params = [p for m in (W1, V, U, u, c) for p in m.parameters()]
    opt = torch.optim.Adam(params, lr=0.005, weight_decay=1e-4, foreach=False)
    npos = sum(float(y.sum()) for y in Ys); nneg = sum(len(y) for y in Ys) - npos
    pw = torch.tensor(min(nneg / max(npos, 1), 50.0))
    for _ in range(steps):
        loss = 0
        for X, B, y in zip(Xs, Bs, Ys):
            if len(y) == 0:
                continue
            H = F.relu(W1(X))                                 # (W, dim)
            g = u(torch.tanh(V(H)) * torch.sigmoid(U(H))).squeeze(-1)  # gated attention logits (W,)
            a = torch.softmax(g[B], dim=1)                    # (nb, L)
            z = (a.unsqueeze(-1) * H[B]).sum(1)               # (nb, dim)
            loss = loss + F.binary_cross_entropy_with_logits(c(z).squeeze(-1), y, pos_weight=pw, reduction="sum")
        loss = loss / sum(len(y) for y in Ys)
        opt.zero_grad(); loss.backward(); opt.step()

    def score(A):
        with torch.no_grad():
            return c(F.relu(W1(torch.from_numpy(A[:, cols].toarray().astype(np.float32))))).squeeze(-1).numpy()
    return score


def fit_gbt(train, t, cols, seed=0):
    from sklearn.ensemble import HistGradientBoostingClassifier
    ti = S.TACTICS.index(t)
    X = np.vstack([A[:, cols].toarray().astype(np.float32) for A, _ in train])
    ys = []
    for A, tac in train:
        y = np.zeros(A.shape[0], bool)
        for s, e in S.bags(A.shape[0]):
            if tac[s:e, ti].any():
                y[s:e] = True
        ys.append(y)
    y = np.concatenate(ys)
    m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.1, max_leaf_nodes=15, l2_regularization=1.0,
                                       class_weight="balanced", random_state=seed)
    m.fit(X, y)

    def score(A):
        return m.predict_proba(A[:, cols].toarray().astype(np.float32))[:, 1]
    return score


def main():
    torch.set_num_threads(1)   # small models: multi-threaded ops only add synchronization cost (and stall under load)
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=["att", "gbt"], required=True)
    ap.add_argument("--bag", type=int, default=10); ap.add_argument("--out", required=True)
    ap.add_argument("--resume", action="store_true", help="keep finished folds of --out and run the rest")
    a = ap.parse_args()
    S.BAG[0], S.BAG[1] = a.bag, max(1, a.bag // 2)
    S.ensure_vocab([S.strip_ua_name(n) for n in S.NAMES] + [S.ua_to_browser(n) for n in S.NAMES])
    Ms = S.column_map(S.strip_ua_name)
    Mev = S.column_map(S.ua_to_browser)
    data = {tb: S.load_tb(tb) for tb in TESTBEDS}
    rob = {tb: (S.remap(A, Ms), S.train_labels(tac)) for tb, (A, tac) in data.items()}
    posts = [("none", 0), ("causal", 60)]
    budgets = [0.02, 0.005, 0.0]
    done = set()
    if a.resume and os.path.exists(a.out):
        done = {json.loads(l)["test"] for l in open(a.out)}
        last = [json.loads(l)["test"] for l in open(a.out)][-1:]   # the last fold may be partial: redo it
        done -= set(last)
        keep = [l for l in open(a.out) if json.loads(l)["test"] in done]
        open(a.out, "w").writelines(keep)
    else:
        open(a.out, "w").close()
    fit = fit_att if a.model == "att" else fit_gbt
    for test in TESTBEDS:
        if test in done:
            continue
        train = [rob[tb] for tb in S.train_of(test)]
        At, tac = S.remap(S.remap(data[test][0], Mev), Ms).tocsr(), data[test][1]
        train = [(A.tocsr(), tc) for A, tc in train]
        tactics = [t for t in S.ATT if any(tc[:, S.TACTICS.index(t)].any() for _, tc in train)]
        cols = transferable(train)
        scores, thr = {}, {}
        for t in tactics:
            ti = S.TACTICS.index(t)
            sc = fit(train, t, cols)
            neg = []
            for A, tc in train:
                w = sc(A)
                neg += [w[s:e].max() for s, e in S.bags(A.shape[0]) if not tc[s:e, ti].any()]
            neg = np.sort(neg)[::-1]
            thr[t] = {bud: (neg[int(bud * len(neg))] if int(bud * len(neg)) < len(neg) else -np.inf) for bud in budgets}
            scores[t] = sc(At)
        benign = tac[:, [S.TACTICS.index(x) for x in S.ATT]].max(1) == 0
        for bud in budgets:
            Fm = np.stack([scores[t] > thr[t][bud] for t in tactics], 1)
            for kind, H in posts:
                G = postprocess(Fm, kind, H)
                epd = episodes_per_day(G.any(1), benign)
                for j, t in enumerate(tactics):
                    for tagx, f in (("", G[:, j]), ("+any", G.any(1))):
                      if tagx and kind != "none":
                        continue
                      ev = S.evaluate_fire(f, tac, t)
                      if ev:
                        with open(a.out, "a") as fh:
                            fh.write(json.dumps(dict(test=test, tactic=t, tag=f"{a.model}{bud:g}|{kind}{H if H else ''}{tagx}",
                                                     episodes_per_day=epd, **ev)) + "\n")
        print(test, "done", flush=True)


if __name__ == "__main__":
    main()
