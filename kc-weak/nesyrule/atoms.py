"""Phase 1b: atoms = (log source, normalised event type).

The normaliser is generic and label-free: it removes what differs between environments
(IPs, ports, numbers, host/domain names, user names, random file names) and keeps the event's
shape. Each atom maps to one Sigma selection (logsource + field conditions), see export.py.
"""
from __future__ import annotations
import os, re, sys, pickle
import numpy as np
from collections import Counter
from scipy import sparse
from kcweak.parse import SOURCES
from kcweak.features import SRC_HOST, HOSTS
from .events import load, TESTBEDS, ROOT

OUT = os.path.join(ROOT, "data", "atoms")
SRC = [s for s, _ in SOURCES]

R_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")
R_HEX = re.compile(r"\b(?:0x)?[0-9a-fA-F]{8,}\b")
R_NUM = re.compile(r"\d+")
R_QUOTED_USER = re.compile(r'(acct|user|id|UID|AUID|ID)="[^"]*"')
R_DNS = re.compile(r"dnsmasq\[\d+\]: (\S+?)(?:\[(\w+)\])? (\S+)(?: (from|to|is) (\S+))?")
R_ACCESS = re.compile(r"^(\S+) (\S*) (\d{3}) ua:(.*)$")
R_ERRTAG = re.compile(r"^\s*\[(\w+):(\w+)\].*?\] (?:(AH\d+): )?(.*)$")


def _bucket(n, edges):
    for i, e in enumerate(edges):
        if n <= e:
            return i
    return len(edges)


def _domain(dom: str) -> str:
    if dom.endswith(".in-addr.arpa"):
        return "ptr"
    labels = [x for x in dom.strip(".").split(".") if x]
    if not labels:
        return "none"
    longest = max(len(x) for x in labels)
    tld = labels[-1].lower()
    tld = tld if tld in ("com", "org", "net", "io", "local", "lan") else ("num" if tld.isdigit() else "other")
    return f"tld={tld},n={_bucket(len(labels), [2, 3, 4])},len={_bucket(longest, [12, 24, 40])}"


def _path(p: str) -> str:
    p = p.split("?")[0]
    segs = [s for s in p.split("/") if s]
    if not segs:
        return "/"
    ext = os.path.splitext(segs[-1])[1].lower()[:6]
    return f"/d{_bucket(len(segs), [1, 2, 4])}{ext}"


R_USERS = [(re.compile(r"CN=[\w.\-]+"), "CN=<u>"), (re.compile(r"\[[a-z][\w.\-]*\]"), "[<u>]"),
           (re.compile(r"-> [\w.\-]+/"), "-> <u>/"), (re.compile(r"\bfor [\w.\-]+ (from|by)"), r"for <u> \1"),
           (re.compile(r"\b[\w\-]+:[\w\-]+$"), "<u>:<u>"), (re.compile(r"(su for|user|by) [\w.\-]+"), r"\1 <u>")]


def _mask(s: str, n_words: int = 8) -> str:
    s = R_QUOTED_USER.sub(r'\1=<u>', s)
    for r, rep in R_USERS:
        s = r.sub(rep, s)
    s = R_IP.sub("<ip>", s)
    s = R_HEX.sub("<hex>", s)
    s = R_NUM.sub("0", s)
    s = re.sub(r"/[\w.\-/]+", "<path>", s)
    s = re.sub(r"\b[\w\-]+(\.[\w\-]+){2,}\b", "<dom>", s)
    return " ".join(s.split()[:n_words])


def normalise(src: str, text: str) -> str:
    if src == "dns":
        m = R_DNS.search(text)
        if not m:
            return "dns:" + _mask(text, 5)
        verb, qtype, obj, rel, _ = m.groups()
        dom = _domain(obj) if "." in obj else _mask(obj, 1)
        return f"dns:{verb}[{qtype or ''}]:{dom}"
    if src == "http_access":
        m = R_ACCESS.match(text)
        if not m:
            return "http_access:" + _mask(text, 4)
        meth, path, st, ua = m.groups()
        prod = re.split(r"[/ ;(]", ua.strip())[0][:20] or "-"
        return f"http_access:{meth} {_path(path)} {st[0]}xx ua={prod}"
    if src == "http_error":
        m = R_ERRTAG.match(text)
        if not m:
            return "http_error:" + _mask(text, 5)
        mod, lvl, ah, msg = m.groups()
        return f"http_error:{mod}:{lvl}:{ah and 'AH'} {_mask(msg, 5)}"
    if src == "auth":
        body = text.split(" ", 1)[1] if " " in text else text
        prog, _, msg = body.partition(":")
        prog = re.sub(r"\[\d+\]", "", prog)
        msg = re.sub(r"^\s*\S+ : ", " <u> : ", msg)  # sudo: <user> : TTY=...
        msg = re.sub(r"(for user|by|user) (\S+)", r"\1 <u>", msg)
        return f"auth:{prog} {_mask(msg, 7)}"
    if src.startswith("audit"):
        t = re.search(r"type=(\S+)", text)
        op = re.search(r"op=([\w:\-]+)", text)
        exe = re.search(r'exe="([^"]*)"', text)
        res = re.search(r"res=(\w+)", text)
        return (f"{src}:{t.group(1) if t else '?'} op={op.group(1) if op else '-'} "
                f"exe={os.path.basename(exe.group(1)) if exe else '-'} res={res.group(1) if res else '-'}")
    if src == "cpu":
        return "cpu:" + " ".join(text.split()[1:3])  # total + user CPU deciles
    return src + ":" + _mask(text, 6)


def build_vocab_and_windows(win: float = 60.0):
    """Atom strings per event -> global vocabulary -> sparse (windows x atoms) count matrix per testbed."""
    os.makedirs(OUT, exist_ok=True)
    per_tb, vocab = {}, {}
    for tb in TESTBEDS:
        d = load(tb)
        atoms = [normalise(SRC[s], t) for s, t in zip(d["src"], d["text"])]
        ids = np.array([vocab.setdefault(a, len(vocab)) for a in atoms], np.int32)
        per_tb[tb] = (d, ids)
        print(tb, len(atoms), "events", len(set(ids.tolist())), "atoms", flush=True)
    names = [None] * len(vocab)
    for a, i in vocab.items():
        names[i] = a
    atom_src = np.array([SRC.index(a.split(":", 1)[0]) for a in names], np.int8)
    for tb, (d, ids) in per_tb.items():
        t0 = np.floor(d["ts"][0] / win) * win
        w = ((d["ts"] - t0) // win).astype(np.int64)
        W = int(w.max()) + 1
        A = sparse.coo_matrix((np.ones(len(ids), np.float32), (w, ids)), shape=(W, len(vocab))).tocsr()
        # per-window labels (eval / diagnostics only) and per-atom malicious occurrences
        tac = np.zeros((W, 16), np.uint8)
        for b in range(16):
            sel = (d["tac"] >> b) & 1 == 1
            tac[np.unique(w[sel]), b] = 1
        mal_atom = sparse.coo_matrix((d["mal"].astype(np.float32), (w, ids)), shape=(W, len(vocab))).tocsr()
        sparse.save_npz(os.path.join(OUT, f"{tb}_A.npz"), A)
        sparse.save_npz(os.path.join(OUT, f"{tb}_Amal.npz"), mal_atom)
        np.savez(os.path.join(OUT, f"{tb}_meta.npz"), t0=t0, win=win, tac=tac)
    with open(os.path.join(OUT, "vocab.pkl"), "wb") as fh:
        pickle.dump(dict(names=names, atom_src=atom_src, atom_host=np.array([SRC_HOST[s] for s in atom_src])), fh)
    return names


if __name__ == "__main__":
    build_vocab_and_windows()
