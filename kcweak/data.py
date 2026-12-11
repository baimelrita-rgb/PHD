"""Loading windowed testbeds and building weakly-labeled bags."""
from __future__ import annotations
import os
from dataclasses import dataclass
import numpy as np

TESTBEDS = ["fox", "harrison", "russellmitchell", "santos", "shaw", "wardbeck", "wheeler", "wilson"]


@dataclass
class Testbed:
    name: str
    X: np.ndarray  # (W, F) window features
    Y: np.ndarray  # (W, T) fine tactic labels  -- evaluation / seed only
    M: np.ndarray  # (W,) any malicious line in window
    tactics: list


def load(root: str, names=TESTBEDS) -> dict[str, Testbed]:
    out = {}
    for n in names:
        d = np.load(os.path.join(root, f"{n}.npz"))
        out[n] = Testbed(n, d["X"], d["Y"].astype(np.float32), d["M"], list(d["tactics"]))
    return out


class Normalizer:
    def fit(self, Xs):
        X = np.concatenate(Xs)
        self.mu, self.sd = X.mean(0), X.std(0) + 1e-4
        return self

    def __call__(self, X):
        return ((X - self.mu) / self.sd).clip(-10, 10).astype(np.float32)


@dataclass
class Bag:
    tb: str
    start: int
    length: int
    label: np.ndarray       # (T,) weak label: tactics present anywhere in the bag
    hist_oracle: np.ndarray  # (T,) tactics achieved before the bag (ground truth)


def make_bags(tbs: dict[str, Testbed], length: int, stride: int | None = None) -> list[Bag]:
    stride = stride or max(1, length // 2)
    bags = []
    for tb in tbs.values():
        W = len(tb.X)
        cum = np.maximum.accumulate(tb.Y, axis=0)
        for s in range(0, W - length + 1, stride):
            hist = cum[s - 1] if s > 0 else np.zeros(tb.Y.shape[1], np.float32)
            bags.append(Bag(tb.name, s, length, tb.Y[s:s + length].max(0), hist))
    return bags
