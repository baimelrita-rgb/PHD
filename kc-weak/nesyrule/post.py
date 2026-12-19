"""Phase 7: rule-language extensions and post-alert processing.

Rule language (all exportable to Sigma):
  R1(a), R2(a, b, D) as before; NEW
  R3(c, N): at least N *distinct* atoms of class c in one window (Sigma correlation `value_count`). A class generalises
            an atom (e.g. 'GET <any path> 4xx', 'all messages of program sshd'), so R3 can express scanning and
            brute-force volume without naming one path or message.
Selection variants (weak bag labels only):
  base     R1+R2, FP budget 2% of negative bags (the reference policy)
  lang     R1+R2+R3, same budget (R3 chosen only if it strictly beats R1/R2)
  relaxed  R1+R2+R3, budget 10% (higher recall, more alerts; meant to be cleaned by post-processing)
Post-alert processes on the firing matrix of all tactics of one testbed:
  none
  corrH    corroboration with delayed confirmation: keep an alert for tactic t at window w if a rule for another
           tactic fired within +-H minutes (the alert is released when confirmed, at most H minutes late)
  causalH  kill-chain precursor: keep it only if another tactic fired within the H minutes BEFORE w
Metrics per tactic: window recall, stage precision, FP windows/day; per testbed: benign alert EPISODES/day
(consecutive benign firings with gaps <= 10 min merged = what an analyst would triage).
Settings: loto (NESY_DS=ait or v1) and transfer (NESY_DS=v1: learn on the 8 V2 testbeds, test on V1.1).
"""
from __future__ import annotations
import argparse, json, re, time
import numpy as np
from scipy import sparse
from . import search as S
from .events import TESTBEDS

import os
NS = tuple(int(x) for x in os.environ.get("NESY_NS", "3,5,10,20").split(","))


def atom_classes(name):
    src, _, rest = name.partition(":")
    out = []
    if src == "http_access":
        m = re.match(r"(\S+) \S+ (\dxx)", rest)
        if m:
            out += [f"http_access:{m.group(1)} * {m.group(2)}", f"http_access:* * {m.group(2)}"]
    elif src == "http_error":
        out.append("http_error:" + ":".join(rest.split(":")[:2]))
    elif src in ("auth", "syslog"):
        out.append(f"{src}:{rest.split(' ')[0]}")
    elif src == "dns":
        out.append("dns:" + rest.split(":")[0])
    elif src.startswith("audit"):  # exec <user> <parent>><image> <args>: wildcard classes (Sigma User + ParentImage / Image)
        t = rest.split(" ")
        if len(t) >= 3 and ">" in t[2]:
            par, img = t[2].split(">", 1)
            out += [f"audit:exec {t[1]} {par}>*", f"audit:exec {t[1]} *>{img}", f"audit:exec {t[1]} *>*"]
        else:
            out.append(f"{src}:{t[0]}")
    elif src == "ids":
        out.append("ids:" + " ".join(rest.split(" ")[:2]))
    elif src == "mail":
        out.append("mail:" + rest.split(" ")[0])
    elif src in ("h1", "h2"):  # ATLASv2 EDR: host-agnostic wildcard classes (Sigma Image / ParentImage / field)
        t = rest.split(" ")
        k = t[0]
        out.append("edr:" + rest)  # same event on either host
        if k == "proc" and len(t) >= 3 and ">" in t[2]:
            par, img = t[2].split(">", 1)
            out += [f"edr:proc {t[1]} {par}>*", f"edr:proc {t[1]} *>{img}", f"edr:proc * {par}>*", f"edr:proc * *>{img}"]
        elif k == "net" and len(t) >= 5:
            out += [f"edr:net {t[1]} {t[2]} *", f"edr:net * {t[2]} {t[3]} {t[4]}"]
        elif k == "file" and len(t) >= 4:
            out += [f"edr:file {t[1]} * *", f"edr:file * {t[2]} {t[3]}", f"edr:file * * {t[3]}"]
        elif k in ("reg", "xproc", "mod") and len(t) >= 3:
            out += [f"edr:{k} {t[1]} *", f"edr:{k} * {' '.join(t[2:])}"]
    return out


SEM = os.environ.get("NESY_SEM", "hand")  # hand | semK | hand+semK : neural semantic classes from atom embeddings


TOOLSUB = {"netstat": "lsof -i -n", "ss": "lsof -nP", "ps": "pgrep -a", "id": "groups", "whoami": "logname",
           "uname": "hostnamectl", "cat": "head -n", "ls": "find -maxdepth", "wget": "curl -O", "last": "lastlog",
           "w.procps": "who", "dpkg": "apt list", "dpkg-query": "apt-cache policy", "date": "timedatectl",
           "chmod": "install -m", "nc.traditional": "socat", "sleep": "timeout"}


def tool_sub(n):
    """Test-time tool-substitution evasion: commands run from a shell by www-data are swapped for unseen
    functional equivalents (the attacker 'lives off the land' with different binaries)."""
    if not n.startswith("audit:exec "):
        return n
    t = n.split(" ", 3)  # audit:exec <user> <parent>><image> [args]
    if len(t) < 3 or t[1] != "www" or ">" not in t[2]:  # web-user shell commands (attacker context)
        return n
    par, img = t[2].split(">", 1)
    if par not in ("bash", "dash", "sh") or img not in TOOLSUB:
        return n
    return f"audit:exec {t[1]} {par}>{TOOLSUB[img].split()[0]} {' '.join(TOOLSUB[img].split()[1:])}".strip()


def class_map(names, min_members=3):
    members = {}
    if "hand" in SEM:
        for i, n in enumerate(names):
            for c in atom_classes(n):
                members.setdefault(c, []).append(i)
    for part in SEM.split("+"):
        if part.startswith("sem"):
            from .embed import sem_labels
            lab = sem_labels(list(names), int(part[3:]), S.ATOMS)
            for i in range(len(names)):
                members.setdefault(f"sem{part[3:]}:{lab[i]}", []).append(i)
    cls = sorted(c for c, m in members.items() if len(m) >= min_members)
    rows = [i for k, c in enumerate(cls) for i in members[c]]
    colk = [k for k, c in enumerate(cls) for _ in members[c]]
    M = sparse.csr_matrix((np.ones(len(rows), np.float32), (rows, colk)), shape=(len(names), len(cls)))
    return cls, M


def distinct_counts(A, M):
    A = A.astype(np.float32)
    if A.shape[1] < M.shape[0]:
        A = sparse.hstack([A, sparse.csc_matrix((A.shape[0], M.shape[0] - A.shape[1]), dtype=np.float32)])
    return np.asarray((A @ M).todense())


def select_r3(trainC, train, t, budget):
    ti = S.TACTICS.index(t)
    BM, Y = [], []
    for C, (A, tac) in zip(trainC, train):
        for s, e in S.bags(A.shape[0]):
            BM.append(C[s:e].max(0)); Y.append(tac[s:e, ti].max() > 0)
    BM, Y = np.array(BM), np.array(Y)
    best = (-1.0, None)
    if Y.sum() == 0:
        return best
    for N in NS:
        H = BM >= N
        tp = (H & Y[:, None]).sum(0); fp = (H & ~Y[:, None]).sum(0)
        ok = (fp <= budget * (~Y).sum()) & (tp > 0)
        f1 = np.where(ok, 2 * tp / np.maximum(2 * tp + fp + (Y.sum() - tp), 1), -1)
        k = int(np.argmax(f1))
        if f1[k] > best[0] + 1e-9:
            best = (float(f1[k]), ("r3", k, N))
    return best


def candidates(train, trainC, t, K=25, Ds=(5, 15, 60)):
    """All candidate rules with their training bag-hit vectors (weak labels only)."""
    ti = S.TACTICS.index(t)
    bl = [S.bags(A.shape[0]) for A, _ in train]
    Y = np.concatenate([[tac[s:e, ti].max() > 0 for s, e in b] for (A, tac), b in zip(train, bl)])
    P = np.vstack([np.array([np.asarray(A[s:e].sum(0)).ravel() > 0 for s, e in b]) for (A, _), b in zip(train, bl)])
    score = P[Y].mean(0) - P[~Y].mean(0) if Y.any() else np.zeros(P.shape[1])
    cand = np.argsort(-score)[:K]
    dense = [A[:, cand].toarray() > 0 for A, _ in train]
    out = []
    def hits(fn):
        return np.concatenate([S.bag_hits(fn(Ad, i), b) for i, (Ad, b) in enumerate(zip(dense, bl))])
    for i in range(K):
        out.append((("r1", int(cand[i])), hits(lambda Ad, _, i=i: Ad[:, i])))
    for i in range(K):
        for j in range(K):
            if i != j and S.HOST[cand[i]] == S.HOST[cand[j]]:
                for D in Ds:
                    out.append((("r2", int(cand[i]), int(cand[j]), D), hits(lambda Ad, _, i=i, j=j, D=D: S.fire_r2(Ad, i, j, D))))
    BM = np.vstack([np.array([C[s:e].max(0) for s, e in b]) for C, b in zip(trainC, bl)])
    for k in range(BM.shape[1]):
        for N in NS:
            out.append((("r3", k, N), BM[:, k] >= N))
    return out, Y


def f1_of(h, Y, budget):
    tp, fp = int((h & Y).sum()), int((h & ~Y).sum())
    if tp == 0 or fp > budget * (~Y).sum():
        return -1.0
    return 2 * tp / (2 * tp + fp + (int(Y.sum()) - tp))


GEN = os.environ.get("NESY_GEN", "f1")  # f1 (phase 7) | size
CLASS_SIZE = np.zeros(0)


def choose(cands, Y, budget, kinds=("r1", "r2"), general=False, setcover=False, eps=0.05, max_rules=3):
    """-> list of rules. Simplicity order on ties: r1 < r2 < r3; general=True prefers r3 within eps of the best F1."""
    rank = {"r1": 0, "r2": 1, "r3": 2}
    pool = [(r, h, f1_of(h, Y, budget)) for r, h in cands if r[0] in kinds]
    pool = [x for x in pool if x[2] > 0]
    if not pool:
        return []
    fbest = max(x[2] for x in pool)
    if general:
        near = [x for x in pool if x[2] >= fbest - eps]
        if GEN == "size":  # most general = largest class among near-best rules (decided a priori, Occam)
            first = max(near, key=lambda x: (x[0][0] == "r3", CLASS_SIZE[x[0][1]] if x[0][0] == "r3" else 0, x[2], -rank[x[0][0]]))
        else:
            first = max(near, key=lambda x: (x[0][0] == "r3", x[2], -rank[x[0][0]]))
    else:
        first = max(pool, key=lambda x: (round(x[2], 9), -rank[x[0][0]]))
    rules, H = [first[0]], first[1].copy()
    while setcover and len(rules) < max_rules:
        cur = f1_of(H, Y, budget)
        best = max(((r, f1_of(H | h, Y, budget)) for r, h, _ in pool if r not in rules), key=lambda z: z[1], default=(None, -1))
        if best[0] is None or best[1] < cur + 0.01:
            break
        rules.append(best[0]); H |= dict((r, h) for r, h, _ in pool)[best[0]]
    return rules


def fire(A, C, rule):
    if rule[0] == "r3":
        return C[:, rule[1]] >= rule[2]
    return np.asarray(S.fire_rule(A, rule)).astype(bool)


def episodes_per_day(f, benign):
    x = f & benign
    idx = np.where(x)[0]
    if len(idx) == 0:
        return 0.0
    return float((1 + (np.diff(idx) > 10).sum()) / (len(f) / 1440))


def postprocess(F, kind, H):
    if kind == "none":
        return F
    out = np.zeros_like(F)
    for j in range(F.shape[1]):
        other = F[:, [k for k in range(F.shape[1]) if k != j]].any(1) if F.shape[1] > 1 else np.zeros(len(F), bool)
        back = S.lagged_any(other, H)
        near = back | S.lagged_any(other[::-1], H)[::-1] if kind == "corr" else back
        out[:, j] = F[:, j] & near
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--setting", choices=["loto", "transfer"], default="loto")
    ap.add_argument("--bag", type=int, default=10); ap.add_argument("--out", default="runs/post.jsonl"); ap.add_argument("--prefix", default="")
    a = ap.parse_args()
    S.BAG[0], S.BAG[1] = a.bag, max(1, a.bag // 2)
    EVADE = os.environ.get("NESY_EVADE", "ua")  # ua (default, as before) | tools (ua + tool substitution)
    S.ensure_vocab([S.strip_ua_name(n) for n in S.NAMES] + [S.ua_to_browser(n) for n in S.NAMES])
    if EVADE == "tools":
        S.ensure_vocab([tool_sub(n) for n in S.NAMES])
    Ms = S.column_map(S.strip_ua_name)
    Mev = S.column_map(S.ua_to_browser) @ (S.column_map(tool_sub) if EVADE == "tools" else sparse.identity(len(S.NAMES), format="csr"))
    SOFT = float(os.environ.get("NESY_SOFT", "1.0"))  # neural soft-unification threshold (1.0 = symbolic)
    Msoft = None
    if SOFT < 1.0:
        from .embed import soft_map
        Msoft = soft_map(list(S.NAMES), S.ATOMS, SOFT)
        print("soft unification theta", SOFT, "avg matches/atom", round(Msoft.sum() / Msoft.shape[0], 2), flush=True)
    cls, Mc = class_map(S.NAMES)
    print("classes", len(cls), flush=True)
    if a.setting == "loto":
        data = {tb: S.load_tb(tb) for tb in TESTBEDS}
        rob = {tb: (S.remap(A, Ms), S.train_labels(tac)) for tb, (A, tac) in data.items()}
        folds = [(tb, [rob[x] for x in S.train_of(tb)], {tb: (S.remap(S.remap(data[tb][0], Mev), Ms), data[tb][1])}) for tb in TESTBEDS]
    else:
        from .transfer import load_v2, V2
        train = [(S.remap(load_v2(tb, Ms.shape[0])[0], Ms), load_v2(tb, Ms.shape[0])[1]) for tb in V2]
        test = {tb: (S.remap(S.remap(S.load_tb(tb)[0], Mev), Ms), S.load_tb(tb)[1]) for tb in TESTBEDS}
        folds = [("V2->V1", train, test)]
    if Msoft is not None:
        folds = [(f, [(S.remap(A, Msoft), tac) for A, tac in tr], {tb: (S.remap(A, Msoft), tac) for tb, (A, tac) in te.items()})
                 for f, tr, te in folds]
    R12, R123 = ("r1", "r2"), ("r1", "r2", "r3")
    B = float(os.environ.get("NESY_BETA", "0.02"))  # FP budget sweep (recall vs alert-rate curve)
    variants = {  # kinds, budget, general, setcover
        "base": (R12, B, False, False), "lang": (R123, B, False, False), "general": (R123, B, True, False),
        "set": (R123, B, False, True), "set_general": (R123, B, True, True), "relaxed_set": (R123, 0.10, True, True)}
    posts = [("none", 0), ("corr", 60), ("corr", 360), ("causal", 60), ("causal", 360)]
    NPRED = os.environ.get("NESY_NPRED", "") == "1"
    if NPRED:
        from .embed import embeddings
        from .npred import train_predicates
        Emb = embeddings(list(S.NAMES), S.ATOMS)
    cls0, Mc0 = cls, Mc
    for fold, train, tests in folds:
        t0 = time.time()
        tactics = [t for t in S.ATT if any(tac[:, S.TACTICS.index(t)].any() for _, tac in train)]
        if NPRED:  # predicates trained on this fold's training testbeds only
            P, _, pn = train_predicates(train, Emb, tactics)
            cls = cls0 + pn
            Mc = sparse.hstack([Mc0, sparse.csr_matrix(P.astype(np.float32))]).tocsr()
            print(fold, "neural predicates", len(pn), flush=True)
        global CLASS_SIZE
        CLASS_SIZE = np.asarray(Mc.sum(0)).ravel()
        trainC = [distinct_counts(A, Mc) for A, _ in train]
        rules = {}
        for t in tactics:
            cands, Y = candidates(train, trainC, t)
            for v, (kinds, bud, gen, sc) in variants.items():
                rules[(v, t)] = choose(cands, Y, bud, kinds, gen, sc)
        for tb, (A, tac) in tests.items():
            C = distinct_counts(A, Mc)
            benign = tac[:, [S.TACTICS.index(x) for x in S.ATT]].max(1) == 0
            present = [t for t in tactics if tac[:, S.TACTICS.index(t)].any()]
            for v in variants:
                F = np.zeros((A.shape[0], len(tactics)), bool)
                for j, t in enumerate(tactics):
                    for r in rules[(v, t)]:
                        F[:, j] |= fire(A, C, r)
                DUMP = os.environ.get("NESY_DUMPF", "")
                if DUMP and v == "set_general":  # per-window firings, for combination with other detectors
                    os.makedirs(DUMP, exist_ok=True)
                    np.savez_compressed(f"{DUMP}/{tb}.npz", F=F, tactics=np.array(tactics))
                for kind, H in posts:
                    G = postprocess(F, kind, H)
                    tag = f"{a.prefix}{v}|{kind}{H if H else ''}"
                    epd = episodes_per_day(G.any(1), benign)
                    for j, t in enumerate(tactics):
                        if t not in present:
                            continue
                        ev = S.evaluate_fire(G[:, j], tac, t)
                        rs = rules[(v, t)]
                        desc = " OR ".join(f"distinct({cls[r[1]]}) >= {r[2]}" if r[0] == "r3" else
                                           " -> ".join(S.NAMES[x] for x in r[1:3]) if r[0] == "r2" else S.NAMES[r[1]] for r in rs)
                        with open(a.out, "a") as fh:
                            fh.write(json.dumps(dict(test=tb, tactic=t, tag=tag, rule=[list(r) for r in rs], desc=desc,
                                                     episodes_per_day=epd, **ev)) + "\n")
                        if v == "set_general" and kind == "none":  # tactic-agnostic: any rule of the policy counts
                            ev = S.evaluate_fire(G.any(1), tac, t)
                            with open(a.out, "a") as fh:
                                fh.write(json.dumps(dict(test=tb, tactic=t, tag=tag + "+any", episodes_per_day=epd,
                                                         **ev)) + "\n")
        print(fold, f"{time.time()-t0:.0f}s", {t: [r[0] for r in rules[("set_general", t)]] for t in tactics}, flush=True)


if __name__ == "__main__":
    main()
