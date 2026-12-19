"""Baseline: the public SigmaHQ rule base, evaluated directly on ATLASv2 Carbon Black EDR events.

Every Windows rule of a category the EDR stream can feed (process_creation, network_connection, file_*, image_load,
registry_*, process_access) is parsed with pySigma and evaluated on the raw events, with Carbon Black fields mapped to
Sigma's Windows taxonomy (Image, ParentImage, CommandLine, ParentCommandLine, User, TargetFilename, ImageLoaded,
TargetObject, DestinationPort, DestinationIp, Initiated, SourceImage, TargetImage). Fields the EDR does not record
(OriginalFileName, Hashes, GrantedAccess, Details, ...) are treated as absent, as a SIEM would.
Hits land on the same fold/window grid as the learned rules (data/atoms_atlas2/folds.json).
A rule counts for a tactic if it carries the corresponding ATT&CK tag; we also report "any rule" (tactic-agnostic).
Usage: NESY_DS=atlas2 python -m nesyrule.sigmahq --out runs/nesy/atlas2_sigmahq.jsonl
"""
from __future__ import annotations
import os, re, json, glob, argparse, ipaddress, collections
import numpy as np
from sigma.collection import SigmaCollection
from sigma import conditions as C
from sigma import types as T
from . import search as S
from .post import episodes_per_day
from .atlas2 import RAW, SCEN, OUT as ATOMS, ts

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.path.join(ROOT, "data", "sigmahq", "sigma", "rules", "windows")
CATS = {"process_creation", "network_connection", "file_event", "file_delete", "file_rename", "file_change",
        "image_load", "registry_set", "registry_event", "registry_add", "registry_delete", "process_access"}
TAG = {"initial_access": "attack.initial-access", "execution": "attack.execution",
       "command_and_control": "attack.command-and-control", "exfil": "attack.exfiltration",
       "lateral_movement": "attack.lateral-movement"}
LEVELS = {"informational": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


def regkey(k):
    k = k or ""
    k = re.sub(r"^\\registry\\machine", "HKLM", k, flags=re.I)
    return re.sub(r"^\\registry\\user", "HKU", k, flags=re.I)


def views(e):
    """(category, field dict) views of one Carbon Black event."""
    ty = e["type"].rsplit(".", 1)[-1]
    img = e.get("process_path") or ""
    if ty == "procstart":
        return [("process_creation", {"Image": e.get("childproc_name"), "CommandLine": e.get("target_cmdline"),
                                      "ParentImage": img, "ParentCommandLine": e.get("process_cmdline"),
                                      "User": e.get("childproc_username")})]
    if ty == "netconn":
        inbound = bool(e.get("netconn_inbound"))
        port = e.get("remote_port")
        return [("network_connection", {"Image": img, "DestinationPort": int(float(port)) if port not in (None, "") else None,
                                        "DestinationIp": e.get("remote_ip"), "SourcePort": e.get("local_port"),
                                        "DestinationHostname": e.get("netconn_domain"),
                                        "Initiated": "false" if inbound else "true", "User": e.get("process_username")})]
    if ty == "filemod":
        a, f = e.get("action") or "", {"Image": img, "TargetFilename": e.get("filemod_name"), "User": e.get("process_username")}
        out = []
        if "CREATE" in a: out.append(("file_event", f))
        if "DELETE" in a: out.append(("file_delete", f))
        if "RENAME" in a: out.append(("file_rename", f))
        if "WRITE" in a: out.append(("file_change", f))
        return out
    if ty == "moduleload":
        return [("image_load", {"Image": img, "ImageLoaded": e.get("modload_name")})]
    if ty == "regmod":
        a = e.get("action") or ""
        f = {"Image": img, "TargetObject": regkey(e.get("regmod_name"))}
        out = [("registry_event", f)]
        if "VALUE" in a: out.append(("registry_set", f))
        if "CREATE_KEY" in a: out.append(("registry_add", f))
        if "DELETE" in a: out.append(("registry_delete", f))
        return out
    if ty == "crossproc":
        return [("process_access", {"SourceImage": img, "TargetImage": e.get("crossproc_name")})]
    return []


def compile_node(n):
    """pySigma condition tree -> predicate over a field dict (None for unsupported constructs)."""
    if isinstance(n, C.ConditionAND):
        ps = [compile_node(a) for a in n.args]
        return lambda f: all(p(f) for p in ps)
    if isinstance(n, C.ConditionOR):
        ps = [compile_node(a) for a in n.args]
        return lambda f: any(p(f) for p in ps)
    if isinstance(n, C.ConditionNOT):
        p = compile_node(n.args[0])
        return lambda f: not p(f)
    if isinstance(n, C.ConditionFieldEqualsValueExpression):
        field, v = n.field, n.value
        if isinstance(v, T.SigmaString):
            rx = re.compile(str(v.to_regex().regexp), re.I | re.S)
            return lambda f: f.get(field) is not None and rx.fullmatch(str(f[field])) is not None
        if isinstance(v, T.SigmaRegularExpression):
            fl = re.I if T.SigmaRegularExpressionFlag.IGNORECASE in v.flags else 0
            rx = re.compile(str(v.regexp), fl | re.S)
            return lambda f: f.get(field) is not None and rx.search(str(f[field])) is not None
        if isinstance(v, T.SigmaNumber):
            return lambda f: f.get(field) is not None and str(f[field]) == str(v.number)
        if isinstance(v, T.SigmaNull):
            return lambda f: f.get(field) in (None, "")
        if isinstance(v, T.SigmaBool):
            return lambda f: str(f.get(field)).lower() == str(v.boolean).lower()
        if isinstance(v, T.SigmaCIDRExpression):
            net = v.network
            def p(f, net=net):
                try:
                    return f.get(field) is not None and ipaddress.ip_address(f[field]) in net
                except ValueError:
                    return False
            return p
        if isinstance(v, T.SigmaExists):
            return lambda f: (f.get(field) is not None) == v.exists
        return lambda f: False  # unsupported comparison: never matches
    if isinstance(n, C.ConditionValueExpression):  # keyword search over all fields
        v = n.value
        rx = re.compile(str(v.to_regex().regexp) if isinstance(v, T.SigmaString) else re.escape(str(v)), re.I | re.S)
        return lambda f: any(x is not None and rx.search(str(x)) for x in f.values())
    return lambda f: False


def load_rules():
    rules, skipped = [], collections.Counter()
    for fn in sorted(glob.glob(f"{RULES}/**/*.yml", recursive=True)):
        try:
            col = SigmaCollection.from_yaml(open(fn).read())
        except Exception:
            skipped["parse"] += 1; continue
        for r in col.rules:
            cat = r.logsource.category
            if r.logsource.product != "windows" or cat not in CATS:
                skipped["category"] += 1; continue
            try:
                preds = [compile_node(pc.parse()) for pc in r.detection.parsed_condition]
            except Exception:
                skipped["condition"] += 1; continue
            rules.append(dict(title=r.title, cat=cat, level=LEVELS.get(str(r.level.name).lower() if r.level else "", 1),
                              tags={str(t) for t in r.tags}, pred=lambda f, ps=preds: any(p(f) for p in ps)))
    return rules, skipped


def events():
    """(fold, window, event) on the grid of nesyrule.atlas2 (same benign slices, same scenario offsets)."""
    geo = json.load(open(f"{ATOMS}/folds.json"))
    cut, span = geo["cut"], geo["span"]
    for h in ("h1", "h2"):
        for line in open(f"{RAW}/benign/{h}/cbc-edr/edr-{h}-benign.jsonl"):
            e = json.loads(line); t = ts(e["device_timestamp"])
            k = int(np.searchsorted(cut, t, side="right")) - 1
            if 0 <= k < len(SCEN):
                yield SCEN[k], int((t - cut[k]) // 60), e
    for h in ("h1", "h2"):
        seen = set()
        for fn in sorted(glob.glob(f"{RAW}/attack/{h}/cbc-edr/*.jsonl")):
            for line in open(fn):
                if line in seen:
                    continue
                seen.add(line)
                e = json.loads(line); t = ts(e["device_timestamp"])
                for k, sc in enumerate(SCEN):
                    s0, s1 = span[sc]
                    if s0 <= t <= s1 + 60:
                        off = (cut[k + 1] - cut[k]) + 3600 - s0
                        yield sc, int((t + off) // 60), e


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="runs/nesy/atlas2_sigmahq.jsonl")
    a = ap.parse_args()
    rules, skipped = load_rules()
    bycat = collections.defaultdict(list)
    for i, r in enumerate(rules):
        bycat[r["cat"]].append(i)
    print("rules", len(rules), dict(collections.Counter(r["cat"] for r in rules)), "skipped", dict(skipped), flush=True)
    hits = collections.defaultdict(set)  # (fold, window) -> rule ids
    cache = {}  # identical field views are evaluated once
    n = 0
    for fold, w, e in events():
        n += 1
        for cat, f in views(e):
            key = (cat, tuple(sorted((k, str(v)) for k, v in f.items())))
            ids = cache.get(key)
            if ids is None:
                ids = cache[key] = [i for i in bycat.get(cat, ()) if rules[i]["pred"](f)]
            if ids:
                hits[(fold, w)].update(ids)
        if n % 200000 == 0:
            print("events", n, "hit windows", len(hits), flush=True)
    fired = collections.Counter(i for v in hits.values() for i in v)
    print("rules that fired", len(fired), flush=True)
    with open(a.out, "w") as fh:
        for tb in SCEN:
            A, tac = S.load_tb(tb)
            W = tac.shape[0]
            benign = tac[:, [S.TACTICS.index(x) for x in S.ATT]].max(1) == 0
            for lvl_name, lvl in (("all", 0), ("medium+", 2), ("high+", 3)):
                anyf = np.zeros(W, bool); perf = {t: np.zeros(W, bool) for t in S.ATT}
                for (fold, w), ids in hits.items():
                    if fold != tb or w >= W:
                        continue
                    ids = [i for i in ids if rules[i]["level"] >= lvl]
                    if ids:
                        anyf[w] = True
                        for t in S.ATT:
                            if any(TAG[t] in rules[i]["tags"] for i in ids):
                                perf[t][w] = True
                if os.environ.get("NESY_DUMPF"):  # per-window firings, for combination with the learned rules
                    d = os.environ["NESY_DUMPF"]; os.makedirs(d, exist_ok=True)
                    np.savez_compressed(f"{d}/{tb}_{lvl_name}.npz", any=anyf, tagged=np.stack([perf[t] for t in S.ATT], 1),
                                        tactics=np.array(S.ATT))
                for mode, getf in (("tagged", lambda t: perf[t]), ("any", lambda t: anyf)):
                    G = np.stack([getf(t) for t in S.ATT], 1)
                    epd = episodes_per_day(G.any(1), benign)
                    for t in S.ATT:
                        ev = S.evaluate_fire(getf(t), tac, t)
                        if ev is None:
                            continue
                        fh.write(json.dumps(dict(test=tb, tactic=t, tag=f"sigmahq_{mode}_{lvl_name}|none",
                                                 episodes_per_day=epd, **ev)) + "\n")
    top = fired.most_common(25)
    json.dump([(rules[i]["title"], rules[i]["level"], c) for i, c in top], open(a.out.replace(".jsonl", "_top.json"), "w"), indent=1)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
