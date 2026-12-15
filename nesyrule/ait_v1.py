"""Phase 5: AIT-LDS V1.1 (zenodo 4264796) in the V2 window/atom format, sharing the V2 vocabulary.

Four testbeds (mail.cup/insect/onion/spiral .com), one host each (Horde webmail + exim + dovecot), 2020-02-29 .. 03-05.
Sources: apache access/error and auth.log are parsed with the V2 parser/normaliser (so V2 atoms keep their column);
syslog (dovecot, HORDE, ...) and the exim mainlog are new sources. Per-line labels give the attack step:
nmap -> discovery, nikto/vrfy -> reconnaissance, hydra -> credential_access, upload -> initial_access,
mail-curl/webshell-* -> execution (same tactic names as the V2 map).
"""
from __future__ import annotations
import os, re, pickle
import numpy as np
from scipy import sparse
from kcweak.parse import parse_line, TACTICS
from .atoms import normalise, _mask

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "ait_v1")
# Phase 8: V1EXT=x -> all sources (+audit execve, +Suricata) in data/atoms_v1x; V1EXT=b -> base sources only but
# tactic labels from all sources (fair ablation) in data/atoms_v1b; unset -> original phase-5 build.
EXT = os.environ.get("V1EXT", "")
OUT = os.path.join(ROOT, "data", "atoms_v1" + EXT)
TESTBEDS = ["cup", "insect", "onion", "spiral"]
STEP = {"nmap": "discovery", "nikto": "reconnaissance", "vrfy": "reconnaissance", "hydra": "credential_access",
        "upload": "initial_access", "mail-curl": "execution"}
HOST_OF = {"http_access": 2, "http_error": 2, "auth": 2, "syslog": 2, "mail": 2, "audit": 2, "ids": 2}  # all on the one server (V2 'intranet' slot)
RE_SYS = re.compile(r"^(\w{3})\s+(\d+) (\d\d):(\d\d):(\d\d) (\S+) ([^:\[\s]+)(?:\[\d+\])?:\s*(.*)$")
RE_EXIM = re.compile(r"^(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d) (?:\S+ )?(.*)$")
MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


def tactic(lab):
    if lab == "0":
        return None
    if lab.startswith("webshell") or lab.startswith("okay-curl"):
        return "execution"
    if lab.startswith("okay-upload"):
        return "initial_access"
    return STEP.get(lab)


def ts_utc(y, mo, d, h, mi, s):
    import datetime as dt
    return dt.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), tzinfo=dt.timezone.utc).timestamp()


def events(tb):
    d, l = f"{RAW}/data/mail.{tb}.com", f"{RAW}/labels/mail.{tb}.com"
    files = [("http_access", f"apache2/mail.{tb}.com-access.log"), ("http_error", f"apache2/mail.{tb}.com-error.log"),
             ("auth", "auth.log"), ("syslog", "syslog"), ("mail", "exim4/mainlog")]
    out = []
    for src, f in files:
        lines = open(f"{d}/{f}", errors="replace").read().splitlines()
        labs = [x.strip().split(",")[-1] for x in open(f"{l}/{f}")]
        for line, lab in zip(lines, labs):
            if src in ("http_access", "http_error", "auth"):
                p = parse_line(src, line, 2020)
                if not p:
                    continue
                ts, _, body = p
                atom = normalise(src, body)
            elif src == "syslog":
                m = RE_SYS.match(line)
                if not m or m.group(7) in ("CRON", "sudo", "su", "sshd", "systemd-logind"):  # auth facility lives in auth.log
                    continue
                ts = ts_utc(2020, MONTHS[m.group(1)], m.group(2), m.group(3), m.group(4), m.group(5))
                msg = re.sub(r"(user=|for |Login success for )<?([\w.\-]+)>?", r"\1<u>", m.group(8))
                msg = re.sub(r"session=<[^>]*>|\[pid \d+[^\]]*\]", "", msg)
                msg = re.sub(r"[\w.\-]*@[\w.\-]+>?", "<e>", msg)
                msg = re.sub(r"Message sent to .*? from \S+", "Message sent to <r> from <u>", msg)
                msg = re.sub(r"\[[\w.\-]+\]", "[<u>]", msg)
                atom = f"syslog:{m.group(7)} {_mask(msg, 7)}"
            else:
                m = RE_EXIM.match(line)
                if not m:
                    continue
                ts = ts_utc(*m.group(1, 2, 3, 4, 5, 6))
                msg = re.sub(r"\S+@\S+", "<e>", m.group(7))
                msg = re.sub(r"^(=>|->|\*\*|==) \S+", r"\1 <u>", msg)
                msg = re.sub(r"R=(?!local_user|dnslookup|smarthost)\S+", "R=<id>", msg)
                msg = re.sub(r"\bid=\S+", "", msg)
                atom = f"mail:{_mask(msg, 5)}"
            out.append((ts, src, atom, tactic(lab)))
    if EXT:
        for src in ("audit", "ids"):
            for line in open(f"{RAW}/ext/{tb}_{src}.tsv"):
                ts, atom, lab = line.rstrip("\n").split("\t")
                out.append((float(ts), src, atom, tactic(lab)))
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    V2 = pickle.load(open(os.path.join(ROOT, "data", "atoms", "vocab.pkl"), "rb"))
    names, host = list(V2["names"]), list(V2["atom_host"])
    idx = {n: i for i, n in enumerate(names)}
    ev = {tb: events(tb) for tb in TESTBEDS}
    if EXT == "b":  # keep labels, drop the extra sources' atoms
        lab_only = {tb: [x for x in ev[tb] if x[1] in ("audit", "ids") and x[3]] for tb in TESTBEDS}
        ev = {tb: [x for x in ev[tb] if x[1] not in ("audit", "ids")] for tb in TESTBEDS}
    else:
        lab_only = {tb: [] for tb in TESTBEDS}
    for tb in TESTBEDS:
        for _, src, a, _ in ev[tb]:
            if a not in idx:
                idx[a] = len(names); names.append(a); host.append(HOST_OF[src])
    for tb in TESTBEDS:
        e = ev[tb]
        t0 = np.floor(min(x[0] for x in e) / 60) * 60
        w = ((np.array([x[0] for x in e]) - t0) // 60).astype(int)
        W = int(w.max()) + 1
        A = sparse.csr_matrix((np.ones(len(e), np.float32), (w, [idx[x[2]] for x in e])), shape=(W, len(names)))
        Amal = sparse.csr_matrix((np.ones(len(e), np.float32), (w, [idx[x[2]] for x in e])), shape=(W, len(names)))
        mal = np.array([x[3] is not None for x in e])
        Amal = sparse.csr_matrix((np.ones(mal.sum(), np.float32), (w[mal], np.array([idx[x[2]] for x in e])[mal])), shape=(W, len(names)))
        tac = np.zeros((W, 16), np.int8)
        for wi, x in zip(w, e):
            if x[3]:
                tac[wi, TACTICS.index(x[3])] = 1
        for x in lab_only[tb]:
            wi = int((x[0] - t0) // 60)
            if 0 <= wi < W:
                tac[wi, TACTICS.index(x[3])] = 1
        sparse.save_npz(f"{OUT}/{tb}_A.npz", (A > 0).astype(np.float32).tocsc())
        sparse.save_npz(f"{OUT}/{tb}_Amal.npz", (Amal > 0).astype(np.float32).tocsc())
        np.savez(f"{OUT}/{tb}_meta.npz", tac=tac, t0=t0, win=60)
        print(tb, A.shape, "days", round(W / 1440, 1), "tactic windows", dict(zip(TACTICS, tac[:, :len(TACTICS)].sum(0).tolist())), flush=True)
    pickle.dump(dict(names=names, atom_src=np.zeros(len(names), int), atom_host=np.array(host)), open(f"{OUT}/vocab.pkl", "wb"))
    new = len(names) - len(V2["names"])
    used = set(a for tb in TESTBEDS for _, _, a, _ in ev[tb])
    print("vocab", len(names), "new", new, "V1 atoms used", len(used), "shared with V2", len(used & set(V2["names"])))


if __name__ == "__main__":
    main()
