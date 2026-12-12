"""Turn the event stream of a testbed into fixed-size time windows.

Window vector = concat over log sources of
  [log1p(count), log1p(#distinct entities), mean numeric line stats (6), mean hashed template tokens (H)]
Fine labels per window (multi-hot over tactics) are kept for evaluation only.
"""
from __future__ import annotations
import math, os, re, sys, zlib
import numpy as np
from collections import Counter
from .parse import parse_testbed, template, SOURCES, TACTICS

H = 64
N_NUM = 6
PER_SRC = 2 + N_NUM + H

# Which monitored host each log source belongs to (the host-level rules reason over these).
HOSTS = ["firewall", "vpn", "intranet", "share"]
HOST_OF_SOURCE = {"dns": "firewall", "vpn": "vpn", "http_access": "intranet", "http_error": "intranet",
                  "auth": "intranet", "audit_web": "intranet", "cpu": "intranet", "audit_share": "share"}
SRC_HOST = [HOSTS.index(HOST_OF_SOURCE[s]) for s, _ in SOURCES]
TOK = re.compile(r"[a-z_<>][a-z0-9_<>\-]*")


def _entropy(s: str) -> float:
    if not s:
        return 0.0
    c = Counter(s)
    n = len(s)
    return -sum(v / n * math.log2(v / n) for v in c.values())


def event_vec(text: str) -> np.ndarray:
    v = np.zeros(N_NUM + H, dtype=np.float32)
    toks_raw = re.split(r"[\s/=\"'\[\]():,]+", text)
    longest = max(toks_raw, key=len) if toks_raw else ""
    n = max(len(text), 1)
    v[0] = math.log1p(len(text))
    v[1] = math.log1p(len(longest))
    v[2] = sum(ch.isdigit() for ch in text) / n
    v[3] = sum(ch.isupper() for ch in text) / n
    v[4] = math.log1p(len(toks_raw))
    v[5] = _entropy(longest) / 6.0
    toks = TOK.findall(template(text).lower())
    for a, b in zip(toks, toks[1:] + [""]):
        v[N_NUM + zlib.crc32(a.encode()) % H] += 1.0
        v[N_NUM + zlib.crc32((a + " " + b).encode()) % H] += 0.5
    s = v[N_NUM:].sum()
    if s > 0:
        v[N_NUM:] /= s
    return v


def windowize(events, win: float = 60.0):
    t0 = math.floor(events[0].ts / win) * win
    nw = int((events[-1].ts - t0) // win) + 1
    S = len(SOURCES)
    X = np.zeros((nw, S, PER_SRC), dtype=np.float32)
    Y = np.zeros((nw, len(TACTICS)), dtype=np.uint8)
    YH = np.zeros((nw, len(HOSTS), len(TACTICS)), dtype=np.uint8)  # per-host fine labels (eval/history only)
    M = np.zeros(nw, dtype=np.uint8)
    ents = [[set() for _ in range(S)] for _ in range(nw)]
    cache: dict[str, np.ndarray] = {}
    for e in events:
        w = int((e.ts - t0) // win)
        key = e.text if len(e.text) < 400 else None
        if key is not None and key in cache:
            ev = cache[key]
        else:
            ev = event_vec(e.text)
            if key is not None and len(cache) < 200_000:
                cache[key] = ev
        X[w, e.source, 0] += 1
        X[w, e.source, 2:] += ev
        if e.entity:
            ents[w][e.source].add(e.entity)
        if e.tactics:
            for i in range(len(TACTICS)):
                if e.tactics >> i & 1:
                    Y[w, i] = 1
                    YH[w, SRC_HOST[e.source], i] = 1
        if e.malicious:
            M[w] = 1
    cnt = X[:, :, 0:1].copy()
    X[:, :, 2:] /= np.maximum(cnt, 1)
    X[:, :, 0] = np.log1p(cnt[:, :, 0])
    for w in range(nw):
        for s in range(S):
            X[w, s, 1] = math.log1p(len(ents[w][s]))
    return X.reshape(nw, -1), Y, YH, M, t0 + win * np.arange(nw)


def build(tb_dir: str, out_path: str, win: float = 60.0):
    ev = parse_testbed(tb_dir)
    X, Y, YH, M, T = windowize(ev, win)
    np.savez_compressed(out_path, X=X, Y=Y, YH=YH, M=M, T=T, tactics=np.array(TACTICS),
                        hosts=np.array(HOSTS), src_host=np.array(SRC_HOST), per_src=PER_SRC)
    return len(ev), X.shape, Y.sum(0), int(M.sum())


if __name__ == "__main__":
    raw, out = sys.argv[1], sys.argv[2]
    tb = os.path.basename(raw.rstrip("/"))
    os.makedirs(out, exist_ok=True)
    n, shape, ypos, mal = build(raw, os.path.join(out, f"{tb}.npz"))
    print(f"{tb}: events={n} windows={shape} malicious_windows={mal} per_tactic={ypos.tolist()}", flush=True)
