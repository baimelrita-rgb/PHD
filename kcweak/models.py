"""Window encoder, MIL pooling and the Scallop neuro-symbolic head."""
from __future__ import annotations
import os
import numpy as np
import torch
import torch.nn as nn
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Encoder(nn.Module):
    """Per-window tactic probabilities with a small temporal context (1D conv)."""

    def __init__(self, n_in: int, n_tac: int, hid: int = 128, k: int = 5, drop: float = 0.2):
        super().__init__()
        self.inp = nn.Sequential(nn.Linear(n_in, hid), nn.ReLU(), nn.Dropout(drop))
        self.conv = nn.Conv1d(hid, hid, k, padding=k // 2)
        self.out = nn.Linear(hid, n_tac)

    def forward(self, x):  # x: (B, L, F) -> logits (B, L, T)
        h = self.inp(x)
        h = h + torch.relu(self.conv(h.transpose(1, 2))).transpose(1, 2)
        return self.out(h)


def mil_pool(p: torch.Tensor, kind: str) -> torch.Tensor:
    """p: (B, L, T) window probabilities -> (B, T) bag probabilities."""
    if kind == "max":
        return p.max(1).values
    if kind == "noisyor":
        return 1 - torch.exp(torch.log1p(-p.clamp(max=1 - 1e-6)).sum(1))
    raise ValueError(kind)


# ----------------------------------------------------------------------------- knowledge base
def load_kb(tactics, path=None, drop=(), corrupt=()):
    """Return {tactic_idx: [precondition_idx, ...]}.

    drop: tactics whose precondition rule is removed (they become precondition-free).
    corrupt: list of (tactic, wrong_precondition) pairs that replace the true rule.
    """
    path = path or os.path.join(ROOT, "kb", "preconditions.yaml")
    pre = yaml.safe_load(open(path))["preconditions"]
    ti = {t: i for i, t in enumerate(tactics)}
    kb = {ti[t]: [ti[p] for p in ps] for t, ps in pre.items()}
    for t in drop:
        kb[ti[t]] = []
    for t, p in corrupt:
        kb[ti[t]] = [ti[p]]
    return kb


def scallop_program(kb, n_tac):
    free = [t for t in range(n_tac) if not kb.get(t)]
    pre = [(t, p) for t, ps in kb.items() for p in ps]
    lines = [
        "type det(tac: usize, w: usize)",
        "type hist(tac: usize)",
        "rel nopre = {" + ", ".join(f"({t},)" for t in free) + "}" if free else "type nopre(tac: usize)",
        "rel requires = {" + ", ".join(f"({t}, {p})" for t, p in pre) + "}" if pre else "type requires(tac: usize, p: usize)",
        "rel valid(t, w) = det(t, w), nopre(t)",
        "rel valid(t, w) = det(t, w), requires(t, p), hist(p)",
        "rel valid(t, w) = det(t, w), requires(t, p), valid(p, w2), w2 <= w",
        "rel occurred(t) = valid(t, w)",
    ]
    return "\n".join(lines)


class NeSyHead(nn.Module):
    """Differentiable reasoning over window-level detections with Scallop (top-k proofs)."""

    def __init__(self, kb, n_tac: int, length: int, k: int = 3, retain: int | None = 64):
        super().__init__()
        import scallopy
        self.n_tac, self.length = n_tac, length
        det_map = [(t, w) for w in range(length) for t in range(n_tac)]
        kw = dict(retain_topk={"det": retain}) if retain else {}
        self.fn = scallopy.Module(
            program=scallop_program(kb, n_tac),
            provenance="difftopkproofs", k=k, dispatch="serial",
            input_mappings={"det": det_map, "hist": [(t,) for t in range(n_tac)]},
            output_mappings={"occurred": [(t,) for t in range(n_tac)]},
            **kw,
        )

    def forward(self, p, hist):  # p: (B, L, T), hist: (B, T)
        out = self.fn(det=p.reshape(p.shape[0], -1), hist=hist)
        out = out["occurred"] if isinstance(out, dict) else out
        return out.clamp(1e-6, 1 - 1e-6)


# ----------------------------------------------------------------------------- symbolic filter
def logic_filter(p: np.ndarray, kb, hist0: np.ndarray | None = None) -> np.ndarray:
    """Top-1-proof (max-product) evaluation of the same program over a whole timeline.

    p: (W, T) detection probabilities; hist0: (T,) achieved-before-start probabilities.
    Returns valid(t, w) probabilities. Used at evaluation time and as the 'symbolic over fixed
    detectors' baseline.
    """
    W, T = p.shape
    order = topo_order(kb, T)
    best = np.zeros(T) if hist0 is None else hist0.astype(float).copy()  # running max of valid
    v = np.zeros_like(p)
    for w in range(W):
        for t in order:
            ps = kb.get(t, [])
            # preconditions achieved earlier or in this very window count (w2 <= w);
            # topological order guarantees v[w, q] is already computed.
            gate = 1.0 if not ps else max(max(best[q], v[w, q]) for q in ps)
            v[w, t] = p[w, t] * gate
        best = np.maximum(best, v[w])
    return v


def topo_order(kb, T):
    seen, order = set(), []

    def visit(t):
        if t in seen:
            return
        seen.add(t)
        for q in kb.get(t, []):
            visit(q)
        order.append(t)
    for t in range(T):
        visit(t)
    return order
