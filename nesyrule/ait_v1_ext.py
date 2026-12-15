"""Phase 8: extra V1.1 sources -> per-testbed TSV (ts, atom, raw_label).

audit: execve syscalls (syscall=59) with the EXECVE argv; atom = uid class, parent image, image, first two masked args.
ids:   Suricata eve.json alerts; atom = signature (IPs/numbers masked).
Labels are line-aligned files (time,label); a record's label is the first non-'0' label of its lines.
Usage: python -m nesyrule.ait_v1_ext {audit|ids} TB
"""
from __future__ import annotations
import os, re, sys, json, subprocess
from .atoms import _mask

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "ait_v1")
OUT = os.path.join(RAW, "ext")
R_ID = re.compile(r"msg=audit\((\d+)\.\d+:(\d+)\)")
R_KV = re.compile(r'(\w+)=("[^"]*"|\S+)')
HEXRE = re.compile(r"^[0-9A-F]+$")


def stream(path):
    p = subprocess.Popen(["unzip", "-p", path], stdout=subprocess.PIPE, bufsize=1 << 20)
    for b in p.stdout:
        yield b.decode("utf-8", "replace")


def base(x):
    x = x.strip('"')
    return os.path.basename(x) or x


def arg(v):
    if v.startswith('"'):
        return v.strip('"')
    if HEXRE.match(v) and len(v) % 2 == 0:
        try:
            return bytes.fromhex(v).decode("utf-8", "replace").replace("\x00", " ")
        except ValueError:
            return v
    return v


def uidc(u):
    return "root" if u == "0" else "www" if u == "33" else "sys" if u.isdigit() and int(u) < 1000 else "user"


def audit(tb):
    d = f"{RAW}/data/mail.{tb}.com/audit/audit.zip"
    l = f"{RAW}/labels/mail.{tb}.com/audit/audit.zip"
    pexe, pend = {}, {}
    out = open(f"{OUT}/{tb}_audit.tsv", "w")
    n = 0
    for line, lab in zip(stream(d), stream(l)):
        n += 1
        lab = lab.strip().split(",")[-1]
        if line.startswith("type=SYSCALL") and " syscall=59 " in line:
            m = R_ID.search(line)
            kv = dict(R_KV.findall(line))
            pid, ppid = kv.get("pid"), kv.get("ppid")
            exe = base(kv.get("exe", "?"))
            pend[m.group(2)] = [float(m.group(1)), uidc(kv.get("uid", "")), pexe.get(ppid, "?"), exe, kv.get("success"), lab]
            if pid:
                pexe[pid] = exe
                if len(pexe) > 200000:
                    pexe.clear()
        elif line.startswith("type=EXECVE"):
            m = R_ID.search(line)
            r = pend.pop(m.group(2), None) if m else None
            if r is None:
                continue
            kv = dict(R_KV.findall(line.split("):", 1)[1]))
            argv = [arg(kv[f"a{i}"]) for i in range(1, 3) if f"a{i}" in kv]
            ts, u, par, exe, ok, lab0 = r
            lab = lab0 if lab0 != "0" else lab
            a = _mask(" ".join(argv), 3).replace("\t", " ")
            atom = f"audit:exec {u} {par}>{exe} {a}".strip() + ("" if ok == "yes" else " FAIL")
            out.write(f"{ts}\t{atom}\t{lab}\n")
            if len(pend) > 10000:
                pend.clear()
    out.close()
    print(tb, "audit lines", n, flush=True)


def ids(tb):
    d = open(f"{RAW}/data/mail.{tb}.com/suricata/eve.json", errors="replace")
    l = open(f"{RAW}/labels/mail.{tb}.com/suricata/eve.json")
    out = open(f"{OUT}/{tb}_ids.tsv", "w")
    import datetime as dt
    for line, lab in zip(d, l):
        if '"event_type":"alert"' not in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        ts = dt.datetime.strptime(e["timestamp"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()
        off = e["timestamp"][-5:]
        ts -= (int(off[:3]) * 3600 + int(off[0] + off[3:]) * 60) if off[0] in "+-" else 0
        sig = _mask(e["alert"]["signature"], 10).replace("\t", " ")
        out.write(f"{ts}\tids:{sig}\t{lab.strip().split(',')[-1]}\n")
    out.close()
    print(tb, "ids done", flush=True)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    {"audit": audit, "ids": ids}[sys.argv[1]](sys.argv[2])
