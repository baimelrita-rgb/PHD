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


# ============================================================================ host-level variant
class HostEncoder(nn.Module):
    """Shared encoder applied to each monitored host's own log sources -> (B, L, H, T) logits."""

    def __init__(self, src_host, per_src: int, n_tac: int, hid: int = 128, k: int = 5, drop: float = 0.2,
                 separate: bool = False):
        super().__init__()
        self.separate = separate
        self.H = int(max(src_host)) + 1
        self.groups = [[s for s, h in enumerate(src_host) if h == hh] for hh in range(self.H)]
        self.per_src, self.slots = per_src, max(len(g) for g in self.groups)
        self.inp = nn.Linear(self.slots * per_src, hid)
        if separate:  # one input projection per host (its own sources only, no slot sharing across hosts)
            self.inps = nn.ModuleList(nn.Linear(len(g) * per_src, hid) for g in self.groups)
        self.host_emb = nn.Embedding(self.H, hid)
        self.drop = nn.Dropout(drop)
        self.conv = nn.Conv1d(hid, hid, k, padding=k // 2)
        self.out = nn.Linear(hid, n_tac)

    def split(self, x):  # (B, L, S*P) -> (B, L, H, slots*P), zero-padded per host
        B, L, _ = x.shape
        xs = x.view(B, L, -1, self.per_src)
        hs = []
        for g in self.groups:
            h = xs[:, :, g]
            if len(g) < self.slots:
                h = torch.cat([h, h.new_zeros(B, L, self.slots - len(g), self.per_src)], 2)
            hs.append(h.reshape(B, L, -1))
        return torch.stack(hs, 2)

    def forward(self, x):
        B, L, _ = x.shape
        if self.separate:
            xs = x.view(B, L, -1, self.per_src)
            h = torch.stack([f(xs[:, :, g].reshape(B, L, -1)) for f, g in zip(self.inps, self.groups)], 2)
        else:
            h = self.inp(self.split(x))
        h = h + self.host_emb.weight  # (B, L, H, hid)
        h = self.drop(torch.relu(h))
        hc = h.permute(0, 2, 3, 1).reshape(B * self.H, -1, L)
        hc = torch.relu(self.conv(hc)).reshape(B, self.H, -1, L).permute(0, 3, 1, 2)
        return self.out(h + hc)


def load_host_kb(tactics, path=None, drop=(), corrupt=()):
    """{tactic: [(precondition, 'any'|'same'), ...]}"""
    path = path or os.path.join(ROOT, "kb", "preconditions_host.yaml")
    pre = yaml.safe_load(open(path))["preconditions"]
    ti = {t: i for i, t in enumerate(tactics)}
    kb = {ti[t]: [(ti[d["tactic"]], d["scope"]) for d in ps] for t, ps in pre.items()}
    for t in drop:
        kb[ti[t]] = []
    for t, p in corrupt:
        kb[ti[t]] = [(ti[p], "any")]
    return kb


def host_program(kb, n_tac):
    free = [t for t in range(n_tac) if not kb.get(t)]
    anyp = [(t, p) for t, ps in kb.items() for p, s in ps if s == "any"]
    same = [(t, p) for t, ps in kb.items() for p, s in ps if s == "same"]
    rel = lambda name, xs, ar: (f"rel {name} = {{" + ", ".join(str(x) if ar > 1 else f"({x},)" for x in xs) + "}") if xs \
        else f"type {name}(" + ", ".join(f"a{i}: usize" for i in range(ar)) + ")"
    return "\n".join([
        "type det(tac: usize, h: usize, w: usize)",
        "type hist(tac: usize, h: usize)",
        rel("nopre", free, 1), rel("req_any", anyp, 2), rel("req_same", same, 2),
        "rel valid(t, h, w) = det(t, h, w), nopre(t)",
        "rel valid(t, h, w) = det(t, h, w), req_any(t, p), hist(p, h2)",
        "rel valid(t, h, w) = det(t, h, w), req_any(t, p), valid(p, h2, w2), w2 <= w",
        "rel valid(t, h, w) = det(t, h, w), req_same(t, p), hist(p, h)",
        "rel valid(t, h, w) = det(t, h, w), req_same(t, p), valid(p, h, w2), w2 <= w",
        "rel occurred(t) = valid(t, h, w)",
    ])


class NeSyHostHead(nn.Module):
    def __init__(self, kb, n_tac: int, n_host: int, length: int, k: int = 3, retain: int | None = 128):
        super().__init__()
        import scallopy
        det_map = [(t, h, w) for w in range(length) for h in range(n_host) for t in range(n_tac)]
        kw = dict(retain_topk={"det": retain}) if retain else {}
        self.fn = scallopy.Module(
            program=host_program(kb, n_tac), provenance="difftopkproofs", k=k, dispatch="serial",
            input_mappings={"det": det_map, "hist": [(t, h) for h in range(n_host) for t in range(n_tac)]},
            output_mappings={"occurred": [(t,) for t in range(n_tac)]}, **kw)

    def forward(self, p, hist):  # p: (B, L, H, T), hist: (B, H, T)
        out = self.fn(det=p.reshape(p.shape[0], -1), hist=hist.reshape(hist.shape[0], -1))
        out = out["occurred"] if isinstance(out, dict) else out
        return out.clamp(1e-6, 1 - 1e-6)


def host_logic_filter(p: np.ndarray, kb, hist0: np.ndarray | None = None) -> np.ndarray:
    """Max-product evaluation of the host program. p: (W, H, T); hist0: (H, T). Returns valid (W, H, T)."""
    W, H, T = p.shape
    order = topo_order({t: [q for q, _ in ps] for t, ps in kb.items()}, T)
    best = np.zeros((H, T)) if hist0 is None else hist0.astype(float).copy()
    v = np.zeros_like(p)
    for w in range(W):
        for t in order:
            ps = kb.get(t, [])
            if not ps:
                v[w, :, t] = p[w, :, t]
                continue
            gate = np.zeros(H)
            for q, scope in ps:
                cur = np.maximum(best[:, q], v[w, :, q])
                gate = np.maximum(gate, cur.max() if scope == "any" else cur)
            v[w, :, t] = p[w, :, t] * gate
        best = np.maximum(best, v[w])
    return v


def load_observability(tactics, hosts, path=None):
    """KB v2: (H, T) mask from ATT&CK data components (no labels). See kb/observability.yaml."""
    path = path or os.path.join(ROOT, "kb", "observability.yaml")
    obs = yaml.safe_load(open(path))
    tmap = yaml.safe_load(open(os.path.join(ROOT, "kb", "tactic_map.yaml")))["labels"]
    tac_comp = {t: set() for t in tactics}
    for m in tmap.values():
        tac_comp[m["tactic"]] |= set(obs["techniques"][m["technique"]])
    return np.array([[float(bool(set(obs["hosts"][h]) & tac_comp[t])) for t in tactics] for h in hosts],
                    dtype=np.float32)
