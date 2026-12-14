"""Phase 3: neural proposer + Scallop rule learner (learnable rule weights), LOTO.

Proposer (neural): a linear MIL model over atom presence per window, window score = sigmoid(w.x),
bag score = max over windows, trained on bag labels only; candidates = top-K atoms by weight.
Learner (Scallop, difftopkproofs): learnable probabilistic facts sel1(a) and sel2(a, b, d) for host-scoped
candidate rules; the rule semantics are evaluated in logic over per-bag atom occurrences occ(a, w):
    fire() = sel1(a), occ(a, w)
    fire() = sel2(a, b, d), occ(a, w1), occ(b, w2), w1 <= w2, w2 - w1 <= d
Loss = BCE(fire, bag label) + lambda * sum of rule probabilities (sparsity). The policy keeps the
highest-probability rule, evaluated exactly like the symbolic search (search.evaluate_test).
"""
from __future__ import annotations
import argparse, json, time, itertools
import numpy as np, torch, torch.nn.functional as F
from . import search as S
from .events import TESTBEDS

torch.set_num_threads(2)


def bag_data(train, t, other=False):
    ti = S.TACTICS.index(t)
    X, Y, O = [], [], []
    for A, tac in train:
        for s, e in S.bags(A.shape[0]):
            X.append((A, s, e)); Y.append(tac[s:e, ti].max()); O.append(tac[s:e].max())
    return (X, np.array(Y, np.float32), np.array(O, np.float32)) if other else (X, np.array(Y, np.float32))


def transferable(train, min_tb=3):
    pres = np.vstack([np.asarray(A.sum(0)).ravel() > 0 for A, _ in train]).sum(0)
    return np.where(pres >= min_tb)[0]


def proposer_neural(train, t, K, steps=300, seed=0, return_model=False):
    torch.manual_seed(seed)
    ti = S.TACTICS.index(t)
    cols = transferable(train)
    Xs = [torch.from_numpy(A[:, cols].toarray().astype(np.float32)) for A, _ in train]
    bl = [S.bags(A.shape[0]) for A, _ in train]
    Ys = [torch.tensor([tac[s:e, ti].max() for s, e in b], dtype=torch.float32) for (A, tac), b in zip(train, bl)]
    idx = [torch.tensor([[s, e] for s, e in b]) for b in bl]
    w = torch.zeros(len(cols), requires_grad=True); b0 = torch.tensor(-4.0, requires_grad=True)
    opt = torch.optim.Adam([w, b0], lr=0.05)
    npos = sum(y.sum() for y in Ys); nneg = sum(len(y) for y in Ys) - npos
    pw = (nneg / max(npos, 1)).clamp(max=50)
    for _ in range(steps):
        loss = 0
        for X, y, ix in zip(Xs, Ys, idx):
            lw = X @ w + b0
            cm = torch.stack([lw[s:e].max() for s, e in ix.tolist()])
            loss = loss + F.binary_cross_entropy_with_logits(cm, y, pos_weight=pw, reduction="sum")
        loss = loss / sum(len(y) for y in Ys) + 1e-3 * w.abs().sum()
        opt.zero_grad(); loss.backward(); opt.step()
    if return_model:
        return cols, w.detach().numpy(), float(b0.detach())
    order = torch.argsort(-w.detach())[:K].numpy()
    return cols[order]


def proposer_contrast(train, t, K):
    X, Y = bag_data(train, t)
    Yb = Y > 0
    P = np.vstack([np.asarray(A[s:e].max(0).todense()).ravel() > 0 for A, s, e in X])
    score = P[Yb].mean(0) - P[~Yb].mean(0)
    return np.argsort(-score)[:K]


class Learner(torch.nn.Module):
    """Differentiable rule selector. occ(a, w): atom a in bag window w. rec(a, w, i): a occurred within Ds[i] minutes up to
    window w on the full timeline (a symbolic temporal index, so the look-back may reach before the bag, as in the search).
    sel1/sel2 are learnable rule-selection facts; fire() is the bag-level OR of the selected rules."""
    def __init__(self, cand, L, Ds=(5, 15, 60), k=3):
        super().__init__()
        import scallopy
        self.cand, self.L, self.Ds = list(cand), L, tuple(Ds)
        K, nD = len(cand), len(Ds)
        self.pairs = [(i, j, di) for i, j in itertools.permutations(range(K), 2)
                      if S.HOST[cand[i]] == S.HOST[cand[j]] for di in range(nD)]
        self.th1 = torch.nn.Parameter(torch.full((K,), -3.0))
        self.th2 = torch.nn.Parameter(torch.full((len(self.pairs),), -3.0))
        prog = """
type occ(usize, usize), rec(usize, usize, usize), sel1(usize), sel2(usize, usize, usize)
rel fire() = sel1(a), occ(a, w)
rel fire() = sel2(a, b, i), rec(a, w, i), occ(b, w)
"""
        self.fn = scallopy.Module(program=prog, provenance="difftopkproofs", k=k, dispatch="serial",
                                  input_mappings={"occ": [(a, w) for a in range(K) for w in range(L)],
                                                  "rec": [(a, w, i) for a in range(K) for w in range(L) for i in range(nD)],
                                                  "sel1": [(a,) for a in range(K)],
                                                  "sel2": [tuple(p) for p in self.pairs]},
                                  output_mappings={"fire": [()]})

    def forward(self, occ, rec):  # occ: (B, K*L), rec: (B, K*L*nD), 0/1
        B = occ.shape[0]
        out = self.fn(occ=occ, rec=rec, sel1=torch.sigmoid(self.th1).expand(B, -1), sel2=torch.sigmoid(self.th2).expand(B, -1))
        out = out["fire"] if isinstance(out, dict) else out
        return out.reshape(B).clamp(1e-5, 1 - 1e-5)

    def rule(self, i):
        a, b, di = self.pairs[i]
        return ("r2", int(self.cand[a]), int(self.cand[b]), int(self.Ds[di]))

    def ranked(self, n=10):
        p = torch.cat([torch.sigmoid(self.th1), torch.sigmoid(self.th2)]).detach().numpy()
        out = []
        for i in np.argsort(-p)[:n]:
            if i < len(self.cand):
                out.append((("r1", int(self.cand[i])), float(p[i])))
            else:
                out.append((self.rule(i - len(self.cand)), float(p[i])))
        return out

    def best_rule(self):
        p1, p2 = torch.sigmoid(self.th1).detach(), torch.sigmoid(self.th2).detach()
        i1, i2 = int(p1.argmax()), int(p2.argmax()) if len(p2) else -1
        if i2 >= 0 and p2[i2] > p1[i1]:
            return self.rule(i2), float(p2[i2])
        return ("r1", int(self.cand[i1])), float(p1[i1])


def train_f1(train, rule, t, fp_budget=0.02):
    """Symbolic verifier: bag-level F1 on the training testbeds, None if the FP budget on negative bags is exceeded."""
    ti = S.TACTICS.index(t); tp = fp = fn = nneg = 0
    for A, tac in train:
        Ad = (A > 0).toarray() if hasattr(A, "toarray") else A > 0
        f = S.fire_r1(Ad, rule[1]) if rule[0] == "r1" else S.fire_r2(Ad, rule[1], rule[2], rule[3])
        bl = S.bags(A.shape[0]); h = S.bag_hits(f, bl); y = np.array([tac[s:e, ti].max() > 0 for s, e in bl])
        tp += (h & y).sum(); fp += (h & ~y).sum(); fn += (~h & y).sum(); nneg += (~y).sum()
    if fp > fp_budget * nneg or tp == 0:
        return None
    return 2 * tp / (2 * tp + fp + fn)


def selector_scallop(train, t, cand, epochs=6, neg_ratio=8, lam=0.02, bs=32, seed=0, hardneg=False, verify=0):
    rng = np.random.default_rng(seed); torch.manual_seed(seed)
    X, Y, O = bag_data(train, t, other=True)
    pos, neg = np.where(Y > 0)[0], np.where(Y == 0)[0]
    hard = np.where((Y == 0) & (O > 0))[0] if hardneg else np.array([], int)
    neg = np.setdiff1d(neg, hard)
    L = X[0][2] - X[0][1]
    m = Learner(cand, L)
    opt = torch.optim.Adam(m.parameters(), lr=0.2)

    dense = {}  # per training testbed: occurrence (W, K) and temporal index (W, K, nD) over the full timeline
    for A, _ in train:
        Ad = A[:, cand].toarray() > 0
        R = np.stack([np.stack([S.lagged_any(Ad[:, k], d) for k in range(len(cand))], 1) for d in m.Ds], 2)
        dense[id(A)] = (Ad, R)

    def occ(ix):
        o, r = [], []
        for i in ix:
            A, s0, e0 = X[i]; Ad, R = dense[id(A)]
            o.append(Ad[s0:e0].T.reshape(-1)); r.append(R[s0:e0].transpose(1, 0, 2).reshape(-1))
        return torch.from_numpy(np.stack(o).astype(np.float32)), torch.from_numpy(np.stack(r).astype(np.float32))
    for ep in range(epochs):
        ix = np.concatenate([pos, hard, rng.choice(neg, min(len(neg), neg_ratio * len(pos)), replace=False)])
        rng.shuffle(ix)
        for k in range(0, len(ix), bs):
            b = ix[k:k + bs]
            q = m(*occ(b))
            y = torch.from_numpy(Y[b])
            loss = F.binary_cross_entropy(q, y) + lam * (torch.sigmoid(m.th1).sum() + torch.sigmoid(m.th2).sum()) / 10
            opt.zero_grad(); loss.backward(); opt.step()
    if verify:
        scored = [(train_f1(train, r, t), r) for r, _ in m.ranked(verify)]
        scored = [x for x in scored if x[0] is not None]
        if scored:
            f, r = max(scored, key=lambda x: x[0])
            return r, float(f)
    return m.best_rule()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proposer", choices=["neural", "contrast"], default="neural")
    ap.add_argument("--selector", choices=["scallop", "search"], default="scallop")
    ap.add_argument("--K", type=int, default=15)
    ap.add_argument("--bag", type=int, default=10)
    ap.add_argument("--tests", nargs="*", default=TESTBEDS)
    ap.add_argument("--tactics", nargs="*", default=S.ATT)
    ap.add_argument("--out", default="runs/rules.jsonl")
    ap.add_argument("--tag", default="")
    ap.add_argument("--hardneg", action="store_true")
    ap.add_argument("--verify", type=int, default=0)
    a = ap.parse_args()
    S.BAG[0], S.BAG[1] = a.bag, max(1, a.bag // 2)
    data = {tb: S.load_tb(tb) for tb in TESTBEDS}
    S.ensure_vocab([S.strip_ua_name(n) for n in S.NAMES] + [S.ua_to_browser(n) for n in S.NAMES])
    Ms, Mev = S.column_map(S.strip_ua_name), S.column_map(S.ua_to_browser)
    rob = {tb: (S.remap(A, Ms), tac) for tb, (A, tac) in data.items()}
    for test in a.tests:
        train = [rob[tb] for tb in TESTBEDS if tb != test]
        At = S.remap(S.remap(data[test][0], Mev), Ms)  # UA evasion on the raw test logs, then the robust view
        for t in a.tactics:
            t0 = time.time()
            if t not in [x for x in S.ATT if any(tac[:, S.TACTICS.index(x)].any() for _, tac in train)]:
                continue
            cand = proposer_neural(train, t, a.K) if a.proposer == "neural" else proposer_contrast(train, t, a.K)
            if a.selector == "scallop":
                rule, conf = selector_scallop(train, t, cand, hardneg=a.hardneg, verify=a.verify)
            else:
                best = S.select(train, t, kinds=("r1", "r2"), scope=("same",), cand=cand)
                if not best or best[1] is None:
                    continue
                rule, conf = best[1], best[0]
            ev = S.evaluate_test(At, data[test][1], rule, t)
            if ev is None:
                continue
            desc = " -> ".join(S.NAMES[x] for x in rule[1:3]) if rule[0] == "r2" else S.NAMES[rule[1]]
            r = dict(test=test, tactic=t, tag=a.tag, rule=list(rule), desc=desc, train_f1=conf, secs=time.time() - t0, **ev)
            with open(a.out, "a") as fh:
                fh.write(json.dumps(r) + "\n")
            print(f"{test:16s} {t:21s} rec={ev['win_recall']:.2f} prec={ev['stage_prec']:.2f} fp/d={ev['fp_per_day']:.1f} "
                  f"{time.time()-t0:.0f}s {rule[0]} {desc[:80]}", flush=True)


if __name__ == "__main__":
    main()
