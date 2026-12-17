"""Third dataset: ATLASv2 (Riddle, Westfall, Bates 2023), Carbon Black Cloud EDR telemetry of two Windows 7 hosts.

Four days of benign use by human operators, then ten attack scenarios on one day (S1-S4 single host h1,
M1-M6 continue to host h2 via a watering-hole portal page). Exploit families: Flash (S1, S2, M1, M2, M3) and
Office/Word (S3, S4, M4, M5, M6).

Folds ("testbeds"): one per scenario on h1 (h2 events of the same interval included), each preceded by one tenth
of the benign period of both hosts (equal wall-clock slices), so alert rates are measured on held-out benign days.

Atoms (label-free, 1-minute windows): process start (user class, parent > child image, 2 masked arguments),
network connection (image, direction, protocol, port bucket; no IP), file write (image, operation, directory class
and extension), registry write (image, key prefix), cross-process access, module load. Executables outside the
Windows / Program Files trees are masked to their directory class (`user\\downloads\\*.exe`), because the attacker
chooses their names (payload.exe).

Labels (evaluation and bag labels only): REAPr process-level ground truth (Riddle et al.) marks attacker-
controlled processes, but over-inclusively (explorer, lsass, firefox of the whole session), so window labels are
restricted to the documented attack steps of each scenario, applied to REAPr-labelled processes:
  initial_access     connection of a browser / Office / exploited helper to the attack server before the first shell
  execution          labelled process starts a shell / LOLBin (cmd, powershell, regsvr32, mshta, ...) or a user-dir exe
  command_and_control  labelled process writes an executable or web page into a user directory (ingress tool transfer)
  exfil              user-directory executable connects to the attack server (PDF exfiltration)
  lateral_movement   M scenarios: h2 browser downloads an executable from the poisoned portal and runs it
The attack server address is used for labelling only; atoms carry no IP address.
"""
from __future__ import annotations
import os, re, json, glob, pickle
from datetime import datetime, timezone
import numpy as np
from scipy import sparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "atlasv2", "atlasv2", "data")
LABELS = os.path.join(ROOT, "data", "atlasv2", "reapr")
OUT = os.path.join(ROOT, "data", "atoms_atlas2")
TACTICS = ["initial_access", "execution", "command_and_control", "exfil", "lateral_movement"]
SCEN = ["s1", "s2", "s3", "s4", "m1", "m2", "m3", "m4", "m5", "m6"]
FAMILY = {"s1": "flash", "s2": "flash", "m1": "flash", "m2": "flash", "m3": "flash",
          "s3": "office", "s4": "office", "m4": "office", "m5": "office", "m6": "office"}
ATTACKER = "10.193.66.115"
NB = 10  # benign slices

SHELLS = {"cmd.exe", "powershell.exe", "regsvr32.exe", "mshta.exe", "rundll32.exe", "wscript.exe", "cscript.exe"}
ENTRY = {"firefox.exe", "plugin-container.exe", "winword.exe", "excel.exe", "eqnedt32.exe", "iexplore.exe",
         "regsvr32.exe", "mshta.exe"}
PORTS = {53, 80, 88, 135, 137, 138, 139, 389, 443, 445, 3389, 5355, 8080}


def ts(s):
    d, t = s.split(" ")[:2]
    return datetime.fromisoformat(f"{d}T{t[:15]}").replace(tzinfo=timezone.utc).timestamp()


def dircls(p):
    p = p.lower().strip('"')
    if p.startswith("c:\\users\\"):
        rest = p.split("\\")[3:-1]
        s = "\\".join(rest)
        for k, v in (("appdata\\local\\temp", "user\\temp"), ("appdata\\locallow", "user\\appdata"),
                     ("appdata\\local", "user\\appdata"), ("appdata\\roaming", "user\\appdata"),
                     ("downloads", "user\\downloads"), ("desktop", "user\\desktop"), ("documents", "user\\documents")):
            if s.startswith(k):
                return v
        return "user" if not rest else "user\\other"
    for k, v in (("c:\\windows\\system32", "system32"), ("c:\\windows\\temp", "wintemp"), ("c:\\windows", "windows"),
                 ("c:\\program files", "programfiles"), ("c:\\programdata", "programdata")):
        if p.startswith(k):
            return v
    return "other"


def ext(p):
    b = p.lower().rsplit("\\", 1)[-1]
    if ":zone.identifier" in b:
        return "ads"
    e = b.rsplit(".", 1)[-1] if "." in b else ""
    return e if re.fullmatch(r"[a-z0-9_]{1,5}", e) else "x"


def image(p):
    p = (p or "").lower().strip('"')
    if not p:
        return "?"
    d = dircls(p)
    if d in ("system32", "windows", "programfiles"):
        return p.rsplit("\\", 1)[-1]
    return f"{d}\\*.{ext(p)}"


def user(u):
    u = (u or "").lower()
    if "system" in u:
        return "system"
    if "service" in u:
        return "service"
    return "user"


TOK = re.compile(r'"[^"]*"|\S+')


def args(cmd):
    t = TOK.findall(cmd or "")[1:3]
    out = []
    for x in t:
        x = x.strip('"').lower()
        if re.match(r"\w+://", x) or "http" in x:
            x = "<url>"
        elif "\\" in x or "/" in x[1:]:
            x = "<path>"
        elif len(x) > 20:
            x = "<x>"
        x = re.sub(r"\d+", "N", x)
        out.append(x)
    return " ".join(out)


def port(p):
    try:
        p = int(float(p))
    except (TypeError, ValueError):
        return "?"
    return str(p) if p in PORTS else ("low" if p < 1024 else "high")


def regkey(k):
    k = (k or "").lower()
    k = re.sub(r"^\\registry\\user\\s-1-5-[\d-]+(_classes)?", r"hkcu\1", k)
    k = re.sub(r"^\\registry\\machine", "hklm", k)
    k = re.sub(r"\{[0-9a-f-]+\}", "{G}", k)
    k = re.sub(r"\d+", "N", k)
    return "\\".join(k.split("\\")[:4])


def atom(e):
    ty = e["type"].rsplit(".", 1)[-1]
    img = image(e.get("process_path"))
    if ty == "procstart":
        return f"proc {user(e.get('childproc_username'))} {img}>{image(e.get('childproc_name'))} {args(e.get('target_cmdline'))}".rstrip()
    if ty == "netconn":
        d = "in" if e.get("netconn_inbound") else "out"
        p = e.get("local_port") if e.get("netconn_inbound") else e.get("remote_port")
        return f"net {img} {d} {(e.get('netconn_protocol') or '?').replace('PROTO_', '').lower()} {port(p)}"
    if ty == "filemod":
        a = (e.get("action") or "").split(" | ")[0].replace("ACTION_FILE_", "").lower()
        n = e.get("filemod_name") or ""
        return f"file {img} {a} {dircls(n)}\\*.{ext(n)}"
    if ty == "regmod":
        a = (e.get("action") or "").split(" | ")[0].replace("ACTION_", "").lower()
        return f"reg {img} {a} {regkey(e.get('regmod_name'))}"
    if ty == "crossproc":
        a = (e.get("crossproc_action") or "").split(" | ")[0].replace("ACTION_", "").lower()
        return f"xproc {img} {a} {image(e.get('crossproc_name'))}"
    if ty == "moduleload":
        return f"mod {img} {image(e.get('modload_name'))}"
    if ty == "scriptload":
        return f"script {img}"
    return None


def read(fn):
    for line in open(fn):
        e = json.loads(line)
        a = atom(e)
        if a:
            yield ts(e["device_timestamp"]), a


def label(host, events, guids):
    """Tactic per event from the documented attack steps, restricted to REAPr-labelled processes.
    explorer.exe is over-labelled by REAPr (the whole desktop session), so processes it starts count only as
    initial access when they open a downloaded document; operator tooling (python, tshark) never matches."""
    lab = [None] * len(events)
    for i, (t, _, e) in enumerate(events):
        ty = e["type"].rsplit(".", 1)[-1]
        pimg = (e.get("process_path") or "").lower().rsplit("\\", 1)[-1]
        if ty == "procstart":
            if e.get("childproc_guid") not in guids:
                continue
            child = (e.get("childproc_name") or "").lower()
            cb = child.rsplit("\\", 1)[-1]
            cmd = (e.get("target_cmdline") or "").lower()
            if host == "h2" and dircls(child) == "user\\downloads":
                lab[i] = "lateral_movement"
            elif cb in ("winword.exe", "excel.exe") and "\\downloads\\" in cmd:
                lab[i] = "initial_access"
            elif pimg == "explorer.exe":
                continue
            elif cb in SHELLS or cb == "eqnedt32.exe" or (dircls(child).startswith("user") and child.endswith(".exe")):
                lab[i] = "execution"
            continue
        if e["process_guid"] not in guids:
            continue
        if ty == "netconn" and e.get("remote_ip") == ATTACKER and not e.get("netconn_inbound"):
            if dircls(e.get("process_path") or "").startswith("user"):
                lab[i] = "exfil"
            elif pimg in ("firefox.exe", "plugin-container.exe", "winword.exe", "excel.exe", "iexplore.exe"):
                lab[i] = "initial_access"
            elif pimg in SHELLS:
                lab[i] = "command_and_control"
        elif ty == "filemod":
            n = (e.get("filemod_name") or "").lower()
            act = e.get("action") or ""
            if not dircls(n).startswith("user") or not ("CREATE" in act or "WRITE" in act or "RENAME" in act):
                continue
            if n.endswith((".exe", ".exe.part")) and host == "h2" and pimg == "firefox.exe":
                lab[i] = "lateral_movement"
            elif n.endswith((".exe", ".html", ".dll", ".ps1", ".hta")) and pimg not in ("firefox.exe", "explorer.exe"):
                lab[i] = "command_and_control"
    return lab


def guids(sc):
    fn = os.path.join(LABELS, f"{sc}.labels")
    if not os.path.exists(fn):
        return set()
    return set(l.split(",")[3].strip() for l in open(fn).readlines()[1:])


def main():
    os.makedirs(OUT, exist_ok=True)
    # attack day: per host, union of scenario exports (h2 exports overlap in time), deduplicated
    att = {}
    for h in ("h1", "h2"):
        seen, ev = set(), []
        for fn in sorted(glob.glob(f"{RAW}/attack/{h}/cbc-edr/*.jsonl")):
            for line in open(fn):
                if line in seen:
                    continue
                seen.add(line)
                e = json.loads(line)
                a = atom(e)
                if a:
                    ev.append((ts(e["device_timestamp"]), a, e))
        att[h] = ev
        print(h, "attack-day events", len(ev), flush=True)
    span = {}
    for sc in SCEN:
        t = [ts(json.loads(l)["device_timestamp"]) for l in open(f"{RAW}/attack/h1/cbc-edr/edr-h1-{sc}.jsonl")]
        span[sc] = (min(t), max(t))
    ben = {h: list(read(f"{RAW}/benign/{h}/cbc-edr/edr-{h}-benign.jsonl")) for h in ("h1", "h2")}
    b0 = min(t for h in ben for t, _ in ben[h]); b1 = max(t for h in ben for t, _ in ben[h])
    print("benign", {h: len(v) for h, v in ben.items()}, "days", round((b1 - b0) / 86400, 2), flush=True)
    names, idx, host = [], {}, []

    def col(h, a):
        n = f"{h}:{a}"
        if n not in idx:
            idx[n] = len(names); names.append(n); host.append(0 if h == "h1" else 1)
        return idx[n]
    cut = np.linspace(b0, b1 + 1, NB + 1)
    stats = {}
    for k, sc in enumerate(SCEN):
        rows = []  # (relative second, column, tactic)
        bs, be = cut[k], cut[k + 1]
        for h in ("h1", "h2"):
            for t, a in ben[h]:
                if bs <= t < be:
                    rows.append((t - bs, col(h, a), None))
        off = (be - bs) + 3600 - span[sc][0]
        for h in ("h1", "h2"):
            sel = [x for x in att[h] if span[sc][0] <= x[0] <= span[sc][1] + 60]
            lab = label(h, sel, guids(f"{h}-{sc}"))
            for (t, a, _), l in zip(sel, lab):
                rows.append((t + off, col(h, a), l))
        w = (np.array([r[0] for r in rows]) // 60).astype(int)
        W = int(w.max()) + 1
        c = np.array([r[1] for r in rows])
        tac = np.zeros((W, 16), np.int8)
        mal = np.zeros(len(rows), bool)
        for wi, r, i in zip(w, rows, range(len(rows))):
            if r[2]:
                tac[wi, TACTICS.index(r[2])] = 1; mal[i] = True
        stats[sc] = dict(windows=W, benign_days=round((be - bs) / 86400, 2),
                         **{t: int(tac[:, j].sum()) for j, t in enumerate(TACTICS)})
        np.savez(f"{OUT}/{sc}_meta.npz", tac=tac, t0=0.0, win=60)
        stats[sc]["_w"], stats[sc]["_c"], stats[sc]["_m"] = w, c, mal
        print(sc, {k: v for k, v in stats[sc].items() if not k.startswith("_")}, flush=True)
    V = len(names)
    for sc in SCEN:
        w, c, mal, W = stats[sc]["_w"], stats[sc]["_c"], stats[sc]["_m"], stats[sc]["windows"]
        A = sparse.csr_matrix((np.ones(len(w), np.float32), (w, c)), shape=(W, V))
        Am = sparse.csr_matrix((np.ones(mal.sum(), np.float32), (w[mal], c[mal])), shape=(W, V))
        sparse.save_npz(f"{OUT}/{sc}_A.npz", (A > 0).astype(np.float32).tocsc())
        sparse.save_npz(f"{OUT}/{sc}_Amal.npz", (Am > 0).astype(np.float32).tocsc())
    pickle.dump(dict(names=names, atom_src=np.zeros(V, int), atom_host=np.array(host)), open(f"{OUT}/vocab.pkl", "wb"))
    json.dump(dict(cut=[float(x) for x in cut], span={k: list(v) for k, v in span.items()}), open(f"{OUT}/folds.json", "w"))
    print("vocab", V, flush=True)


if __name__ == "__main__":
    main()
