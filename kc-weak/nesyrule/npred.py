"""Neural predicate invention from weak labels (the neural half of NeSy-Policy).

For each tactic t a predicate P_t(a) = sigmoid(w_t . e(a) + b_t) over the frozen sentence embedding e(a) of atom a
is trained on the TRAINING testbeds' weak bag labels only (multiple-instance max: a bag is positive iff some atom
present in it satisfies P_t), with negative bags weighted up so the predicate stays quiet on benign traffic.
The predicate's extension {a : P_t(a) > tau} over the WHOLE vocabulary (including atoms never seen in training)
becomes one more atom class `neural:t`; the symbolic layer (R3 value_count / N=1 wildcard, rule sets, FP budget)
decides whether and how to use it. Because P_t reads embeddings, it extends to unseen but similar events.
"""
from __future__ import annotations
import numpy as np
import torch
from scipy import sparse
from . import search as S


def bag_atom_matrix(train):
    rows, Ys = [], []
    for A, tac in train:
        A = sparse.csr_matrix(A)
        for s, e in S.bags(A.shape[0]):
            rows.append(np.unique(A[s:e].indices)); Ys.append(tac[s:e])
    return rows, Ys


TOPK = (5, 20, 50)


def train_predicates(train, E, tactics, epochs=300, neg_w=1.0, l2=1e-3, seed=0):
    """-> bool matrix (V, len(tactics)): predicate extension per tactic, and the raw probabilities."""
    torch.manual_seed(seed)
    V, d = E.shape
    rows, Ys = bag_atom_matrix(train)
    nb = len(rows)
    idx = np.concatenate(rows); bag = np.repeat(np.arange(nb), [len(r) for r in rows])
    Et = torch.tensor(E)
    idx_t, bag_t = torch.tensor(idx), torch.tensor(bag)
    out = np.zeros((V, len(tactics)), bool); prob = np.zeros((V, len(tactics)), np.float32)
    for j, t in enumerate(tactics):
        ti = S.TACTICS.index(t)
        y = torch.tensor([float(Y[:, ti].max() > 0) for Y in Ys])
        if y.sum() == 0:
            continue
        w = torch.zeros(d, requires_grad=True); b = torch.zeros(1, requires_grad=True)
        opt = torch.optim.Adam([w, b], lr=0.05)
        wt = torch.where(y > 0, float((y == 0).sum() / y.sum()), neg_w)  # class-balanced
        for _ in range(epochs):
            s = Et[idx_t] @ w + b                       # score of each (bag, atom) occurrence
            bs = torch.full((nb,), -1e4).scatter_reduce(0, bag_t, s, reduce="amax")  # MIL max per bag
            loss = (torch.nn.functional.binary_cross_entropy_with_logits(bs, y, weight=wt)) + l2 * (w @ w)
            opt.zero_grad(); loss.backward(); opt.step()
        with torch.no_grad():
            p = torch.sigmoid(Et @ w + b).numpy()
        prob[:, j] = p
    # extensions by rank (the symbolic layer chooses among them under the FP budget)
    exts, names = [], []
    for j, t in enumerate(tactics):
        o = np.argsort(-prob[:, j])
        for k in TOPK:
            m = np.zeros(V, bool); m[o[:k]] = True
            exts.append(m); names.append(f"neural:{t}@{k}")
    return np.stack(exts, 1), prob, names
