"""Phase 5: UWF-HostData25 (host syslog of two metasploitable3 VMs, ATT&CK tactic labels) in the same window/atom format.

Folds ("testbeds"): each attack week (Jul 20 - Aug 17, 2025; every record of these weeks carries a tactic label) followed,
after a 2-hour gap, by one half of a benign November week (no attack labels) so that alert rates can be measured.
Only the two hosts present in both periods are kept (win2k8 -> source 'win', ub1404 -> source 'lin').
Atoms are label-free: Windows = channel/provider + EventID + executable basename (script arguments such as
C:\\scripts\\attacks\\*.ps1 are masked: they name the attack); Linux = program + message with users, numbers and file
names masked. Window = 1 minute.
"""
from __future__ import annotations
import os, re, sys, pickle
import numpy as np
import pyarrow.parquet as pq
from collections import Counter
from multiprocessing import Pool
from scipy import sparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW, OUT = os.path.join(ROOT, "data", "uwf_host"), os.path.join(ROOT, "data", "atoms_uwf")
TACTICS = ["persistence", "privilege_escalation", "defense_evasion", "execution", "collection", "credential_access"]
LAB = {"Persistence": 0, "Privilege Escalation": 1, "Defense Evasion": 2, "Execution": 3, "Collection": 4, "Credential Access": 5}
ATTACK_WEEKS = ["2025-07-20", "2025-07-27", "2025-08-03", "2025-08-10"]
BENIGN_WEEKS = ["2025-11-09", "2025-11-16"]
FOLDS = ["wk0720", "wk0727", "wk0803", "wk0810"]
HOSTS = {"metasploitable3-win2k8": "win", "metasploitable3-ub1404": "lin"}

R5424 = re.compile(r"^1 (\S+) (\S+) (\S+) \S+ - \[NXLOG@\d+ (.*?)\] ?(.*)$", re.S)
RBSD = re.compile(r"^\w{3}\s+\d+ [\d:]+ (\S+) ([^:\[\s]+)(?:\[\d+\])?:\s*(.*)$", re.S)
KV = re.compile(r'(\w+)="([^"]*)"')
EXE_KEYS = ("NewProcessName", "ProcessName", "Application", "ImagePath")


def base(p):
    p = p.strip().strip('"').replace("\\\\", "\\")
    return re.split(r"[\\/]", p)[-1].lower() if p else ""


def mask_lin(prog, msg):
    m = msg[:300]
    if prog == "sudo" and "COMMAND=" in m:
        cmd = m.split("COMMAND=", 1)[1].split()
        arg = next((a for a in cmd[1:] if a.startswith("/")), "")
        return f"COMMAND={base(cmd[0]) if cmd else ''} {os.path.dirname(arg)}"
    m = re.sub(r"(?i)\b(name|user|USER|uid|gid|home|shell|group|for|by|account|logname|ruser|rhost)(=|\s+)\S+", r"\1\2<u>", m)
    m = re.sub(r"(/[\w.\-]+)+/([\w.\-]+)", lambda x: os.path.dirname(x.group(0)) + "/<f>", m)
    m = re.sub(r"\b[0-9a-fA-F]{6,}\b", "<h>", m)
    m = re.sub(r"\d+", "0", m)
    return re.sub(r"\s+", " ", m)[:80]


def normalise(msg):
    """-> (source, atom) or None"""
    if msg.startswith("1 "):
        r = R5424.match(msg[:3000])
        if not r or r.group(2) not in HOSTS:
            return None
        kv = dict(KV.findall(r.group(4)))
        exe = next((base(kv[k]) for k in EXE_KEYS if kv.get(k)), "")
        if not exe and "HostApplication=" in r.group(5):
            exe = base(r.group(5).split("HostApplication=", 1)[1].split()[0])
        return HOSTS[r.group(2)], f"{r.group(3)}:{kv.get('EventID', '?')}:{kv.get('Category', '')[:30]}:{exe}"
    r = RBSD.match(msg[:600])
    if not r or r.group(1) not in HOSTS:
        return None
    return HOSTS[r.group(1)], f"{r.group(2)}:{mask_lin(r.group(2), r.group(3))}"


def scan(week, t0=None, t1=None):
    """-> list of (ts, atom 'src:...', tactic bitmask)"""
    pf = pq.ParquetFile(os.path.join(RAW, f"w_{week}.parquet"))
    out = []
    for b in pf.iter_batches(batch_size=100_000, columns=["syslog-ts", "syslog-message", "label_tactic"]):
        ts = b.column(0).to_numpy(zero_copy_only=False).astype(float)
        ms = b.column(1).to_pylist(); lb = b.column(2).to_pylist()
        for t, m, l in zip(ts, ms, lb):
            if m is None or (t0 is not None and not (t0 <= t < t1)):
                continue
            a = normalise(m)
            if a:
                out.append((t, f"{a[0]}:{a[1]}", 1 << LAB[l] if l in LAB else 0))
    return out


def job(arg):
    kind, week, part = arg
    if kind == "a":
        ev = scan(week)
    else:
        start = np.datetime64(week).astype("datetime64[s]").astype(float)
        h = 3.5 * 86400
        ev = scan(week, start + part * h, start + (part + 1) * h)
    with open(os.path.join(OUT, f"ev_{kind}_{week}_{part}.pkl"), "wb") as fh:
        pickle.dump(ev, fh)
    return arg, len(ev)


def windows(ev, vocab, ntac, W=None):
    t0 = np.floor(min(e[0] for e in ev) / 60) * 60
    w = ((np.array([e[0] for e in ev]) - t0) // 60).astype(int)
    W = W or int(w.max()) + 1
    cols = np.array([vocab.get(e[1], -1) for e in ev])
    k = (cols >= 0) & (w < W)
    A = sparse.csr_matrix((np.ones(k.sum(), np.float32), (w[k], cols[k])), shape=(W, len(vocab)))
    tac = np.zeros((W, ntac), np.int8)
    for wi, e in zip(w, ev):
        if wi >= W:
            continue
        for j in range(ntac):
            if e[2] >> j & 1:
                tac[wi, j] = 1
    return A, tac


def main():
    os.makedirs(OUT, exist_ok=True)
    jobs = [("a", w, 0) for w in ATTACK_WEEKS] + [("b", w, p) for w in BENIGN_WEEKS for p in (0, 1)]
    jobs = [j for j in jobs if not os.path.exists(os.path.join(OUT, f"ev_{j[0]}_{j[1]}_{j[2]}.pkl"))]
    with Pool(4) as p:
        for r in p.imap_unordered(job, jobs):
            print("scanned", r, flush=True)
    load = lambda k, w, p: pickle.load(open(os.path.join(OUT, f"ev_{k}_{w}_{p}.pkl"), "rb"))
    benign = [("b", w, p) for w in BENIGN_WEEKS for p in (0, 1)]
    folds = [(f, load("a", w, 0), load(*benign[i])) for i, (f, w) in enumerate(zip(FOLDS, ATTACK_WEEKS))]
    cnt = Counter()
    for _, ea, eb in folds:
        cnt.update(set(e[1] for e in ea) | set(e[1] for e in eb))
    names = sorted(cnt)
    vocab = {n: i for i, n in enumerate(names)}
    for f, ea, eb in folds:
        Aa, ta = windows(ea, vocab, len(TACTICS), W=7 * 1440)
        Ab, tb = windows(eb, vocab, len(TACTICS), W=int(3.5 * 1440))
        gap = 120
        A = sparse.vstack([Aa, sparse.csr_matrix((gap, len(names))), Ab]).tocsc()
        tac = np.vstack([ta, np.zeros((gap, len(TACTICS)), np.int8), tb])
        tac16 = np.zeros((tac.shape[0], 16), np.int8); tac16[:, :len(TACTICS)] = tac
        sparse.save_npz(os.path.join(OUT, f"{f}_A.npz"), A)
        np.savez(os.path.join(OUT, f"{f}_meta.npz"), tac=tac16, t0=0, win=60)
        print(f, A.shape, "attack windows", int((tac.max(1) > 0).sum()), "benign-label in attack part", int((ta.max(1) == 0).sum()),
              "tactic windows", tac.sum(0).tolist(), flush=True)
    src_id = {"win": 0, "lin": 1}
    pickle.dump(dict(names=names, atom_src=np.array([src_id[n.split(":", 1)[0]] for n in names]),
                     atom_host=np.array([src_id[n.split(":", 1)[0]] for n in names])),
                open(os.path.join(OUT, "vocab.pkl"), "wb"))
    print("vocab", len(names), "in all 4 folds:", sum(1 for n in names if cnt[n] == 4))


if __name__ == "__main__":
    main()
