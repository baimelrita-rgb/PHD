"""SigmaHQ baseline on AIT-LDS V2: every community rule whose log source the testbeds record
(web server access logs: category webserver; Apache error logs: service apache; Linux auth/syslog: product linux
without category or with an auth-type service; Linux audit: service auditd; DNS queries: category dns) is evaluated
on the parsed events with the same pySigma condition semantics as on ATLASv2 (nesyrule.sigmahq.compile_node).
Hits land on the windows of data/atoms/{tb}_meta.npz. Usage: NESY_DS=ait python -m nesyrule.sigmahq_ait"""
from __future__ import annotations
import os, re, glob, json, argparse, collections
import numpy as np
from sigma.collection import SigmaCollection
from . import search as S
from .events import load, TESTBEDS
from .post import episodes_per_day
from .sigmahq import compile_node, LEVELS, ROOT
from kcweak.parse import SOURCES

RULES = os.path.join(ROOT, "data", "sigmahq", "sigma", "rules")
SRC = [s for s, _ in SOURCES]
TAG = {t: "attack." + t.replace("_", "-") for t in S.ATT}
AUTH = {None, "auth", "sshd", "sudo", "su", "syslog", "cron", "pam"}
KV = re.compile(r'(\w+)=("[^"]*"|\'[^\']*\'|\S+)')


def kind(ls):
    if ls.category == "webserver":
        return "web"
    if ls.service == "apache":
        return "apache"
    if ls.category == "dns":
        return "dns"
    if ls.product == "linux" and ls.service == "auditd":
        return "audit"
    if ls.product == "linux" and ls.category is None and ls.service in AUTH:
        return "auth"
    return None


def load_rules():
    rules = []
    for fn in sorted(glob.glob(f"{RULES}/**/*.yml", recursive=True)):
        try:
            col = SigmaCollection.from_yaml(open(fn).read())
        except Exception:
            continue
        for r in col.rules:
            k = kind(r.logsource)
            if k is None:
                continue
            try:
                ps = [compile_node(pc.parse()) for pc in r.detection.parsed_condition]
            except Exception:
                continue
            rules.append(dict(title=r.title, kind=k, level=LEVELS.get(str(r.level.name).lower() if r.level else "", 1),
                              tags={str(t) for t in r.tags}, pred=lambda f, ps=ps: any(p(f) for p in ps)))
    return rules


def view(src, text):
    """(kind, field dict) of one parsed AIT event; '_raw' carries the line for keyword selections."""
    if src == "http_access":
        m = re.match(r"(\S+) (\S+) (\d+)(?: ua:(.*))?", text.strip())
        if not m:
            return None
        uri = m.group(2); stem, _, q = uri.partition("?")
        return "web", {"cs-method": m.group(1), "cs-uri-stem": stem, "cs-uri-query": q or None, "cs-uri": uri,
                       "sc-status": m.group(3), "cs-user-agent": m.group(4), "_raw": text}
    if src == "http_error":
        return "apache", {"_raw": text}
    if src == "auth":
        return "auth", {"_raw": text}
    if src.startswith("audit"):
        f = {k: v.strip("\"'") for k, v in KV.findall(text)}
        f["_raw"] = text
        return "audit", f
    if src == "dns":
        m = re.search(r"query\[(\w+)\] (\S+) from (\S+)", text)
        return ("dns", {"query": m.group(2), "record_type": m.group(1), "src_ip": m.group(3), "_raw": text}) if m else None
    return None


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="runs/nesy/ait_sigmahq.jsonl")
    a = ap.parse_args()
    rules = load_rules()
    byk = collections.defaultdict(list)
    for i, r in enumerate(rules):
        byk[r["kind"]].append(i)
    print("rules", {k: len(v) for k, v in byk.items()}, flush=True)
    fired = collections.Counter()
    with open(a.out, "w") as fh:
        for tb in TESTBEDS:
            d = load(tb)
            meta = np.load(f"{S.ATOMS}/{tb}_meta.npz")
            _, tac = S.load_tb(tb)
            W = tac.shape[0]
            w = ((d["ts"] - float(meta["t0"])) // float(meta["win"])).astype(np.int64)
            hits = collections.defaultdict(set); cache = {}
            for j in range(len(w)):
                if not 0 <= w[j] < W:
                    continue
                v = view(SRC[d["src"][j]], d["text"][j])
                if v is None:
                    continue
                k, f = v
                key = (k, d["text"][j])
                ids = cache.get(key)
                if ids is None:
                    ids = cache[key] = [i for i in byk[k] if rules[i]["pred"](f)]
                if ids:
                    hits[w[j]].update(ids)
            for ids in hits.values():
                fired.update(ids)
            benign = tac[:, [S.TACTICS.index(x) for x in S.ATT]].max(1) == 0
            for lvl_name, lvl in (("all", 0), ("medium+", 2), ("high+", 3)):
                anyf = np.zeros(W, bool); perf = {t: np.zeros(W, bool) for t in S.ATT}
                for ww, ids in hits.items():
                    ids = [i for i in ids if rules[i]["level"] >= lvl]
                    if ids:
                        anyf[ww] = True
                        for t in S.ATT:
                            perf[t][ww] |= any(TAG[t] in rules[i]["tags"] for i in ids)
                for mode, getf in (("tagged", lambda t: perf[t]), ("any", lambda t: anyf)):
                    epd = episodes_per_day(np.stack([getf(t) for t in S.ATT], 1).any(1), benign)
                    for t in S.ATT:
                        ev = S.evaluate_fire(getf(t), tac, t)
                        if ev:
                            fh.write(json.dumps(dict(test=tb, tactic=t, tag=f"sigmahq_{mode}_{lvl_name}|none",
                                                     episodes_per_day=epd, **ev)) + "\n")
            print(tb, "hit windows", len(hits), flush=True)
    json.dump([(rules[i]["title"], rules[i]["level"], c) for i, c in fired.most_common(25)],
              open(a.out.replace(".jsonl", "_top.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
