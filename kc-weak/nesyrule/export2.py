"""Phase 9: export the full rule language (R1, R2, R3, rule sets) to Sigma and validate with pySigma.

The policy (variant set_general) is learned on ALL testbeds of NESY_DS with the robust atom view.
- R1 atom        -> one Sigma base rule.
- R2 (a, b, D)   -> two base rules + `temporal_ordered` correlation, group-by host, timespan D minutes.
- R3 (class, N)  -> one wildcard base rule for the class + `value_count` correlation (field = the varying field),
                    group-by host, timespan 1 minute, condition gte N.
- audit execve atoms map to `category: process_creation` (User, ParentImage, Image, CommandLine).
Usage: NESY_DS=v1x NESY_NS=1,2,3,5,10,20 python -m nesyrule.export2 --out policy/nesyrule_v1x.yml
"""
from __future__ import annotations
import os, re, uuid, yaml, argparse
from . import search as S
from .events import TESTBEDS
from .export import LOGSOURCE, ATTACK, NS, detection as det_v2
from .post import class_map, distinct_counts, candidates, choose

LOGSOURCE = dict(LOGSOURCE, syslog={"product": "linux", "service": "syslog"}, mail={"product": "exim", "service": "mainlog"},
                 audit={"category": "process_creation", "product": "linux"}, ids={"product": "suricata"})
USERS = {"www": "www-data", "root": "root"}


def proc_sel(user, par, img, args=None):
    sel = {}
    if user in USERS:
        sel["User"] = USERS[user]
    if par not in ("*", "?"):
        sel["ParentImage|endswith"] = "/" + par
    if img != "*":
        sel["Image|endswith"] = "/" + img
    if args:
        words = [w for w in args.split() if "<" not in w and w != "FAIL"]
        if words:
            sel["CommandLine|contains|all"] = words
    return sel


def detection(atom: str) -> dict:
    src, body = atom.split(":", 1)
    if src == "audit":
        t = body.split(" ", 3)  # exec user par>img args
        par, img = t[2].split(">", 1)
        return {"selection": proc_sel(t[1], par, img, t[3] if len(t) > 3 else None), "condition": "selection"}
    if src == "http_access" and "/d" not in body:
        m = re.match(r"(\S+) \S+ (\d)xx", body)
        sel = {"sc-status|startswith": m.group(2)}
        if m.group(1) != "*":
            sel["cs-method"] = m.group(1)
        return {"selection": sel, "condition": "selection"}
    return det_v2(atom)


def neural_members(c: str):
    """explicit member atoms of a neural class semK:j (compiled at export time: no model runs in production)."""
    from .embed import sem_labels
    K, j = c[3:].split(":")
    lab = sem_labels(list(S.NAMES), int(K), S.ATOMS)
    return [S.NAMES[i] for i in range(len(lab)) if lab[i] == int(j)]


def class_rule(c: str):
    """wildcard selection for an atom class and the field whose distinct values are counted."""
    src, body = c.split(":", 1)
    if src.startswith("sem"):
        mem = neural_members(c)
        srcs = [m.split(":", 1)[0] for m in mem]
        main_src = max(set(srcs), key=srcs.count)  # one Sigma logsource per rule: the class's dominant source
        mem = [m for m in mem if m.split(":", 1)[0] == main_src]
        det = {f"selection_{i}": list(detection(m).values())[0] for i, m in enumerate(mem)}
        det["condition"] = "1 of selection_*"
        field = {"audit": "Image", "http_access": "cs-uri-stem"}.get(main_src, "message")
        return det, field, main_src
    if src == "audit":
        _, user, pi = body.split(" ")
        par, img = pi.split(">", 1)
        return {"selection": proc_sel(user, par, img), "condition": "selection"}, ("Image" if img == "*" else "CommandLine"), src
    if src == "http_access":
        return detection(c), "cs-uri-stem", src
    words = [w for w in re.split(r"[\s\[\]:'\"]+", body) if w and "<" not in w and w != "*"]
    return {"keywords": words[:4], "condition": "keywords"}, "message", src


def base(title, key, src, det, tactic, name):
    return {"title": title[:100], "id": str(uuid.uuid5(NS, key)), "name": name, "status": "experimental",
            "description": "Learned from weak bag labels by nesyrule.", "logsource": LOGSOURCE[src],
            "detection": det, "level": "low", "tags": [ATTACK[tactic]], "fields": ["host"]}


def policy_docs(rules, cls):
    docs = []
    for tactic, rs in rules.items():
        for i, r in enumerate(rs):
            nm = f"nesyrule_{tactic}_{i}"
            if r[0] == "r1":
                a = S.NAMES[r[1]]
                b = base(f"atom: {a}", a, a.split(":")[0], detection(a), tactic, nm); b["level"] = "high"; docs.append(b)
            elif r[0] == "r2":
                a, c, D = S.NAMES[r[1]], S.NAMES[r[2]], r[3]
                ba = base(f"atom: {a}", a + nm, a.split(":")[0], detection(a), tactic, nm + "_a")
                bc = base(f"atom: {c}", c + nm, c.split(":")[0], detection(c), tactic, nm + "_b")
                docs += [ba, bc, {"title": f"nesyrule {tactic}: {a[:40]} then {c[:40]}", "id": str(uuid.uuid5(NS, f"{nm}:{a}:{c}:{D}")),
                                  "name": nm, "status": "experimental", "tags": [ATTACK[tactic]], "level": "high",
                                  "correlation": {"type": "temporal_ordered", "rules": [ba["name"], bc["name"]],
                                                  "group-by": ["host"], "timespan": f"{D}m"}}]
            else:
                c, N = cls[r[1]], int(r[2])
                det, field, csrc = class_rule(c)
                if N == 1:  # any member of the class: a plain wildcard rule
                    bb = base(f"class: {c}", c + nm, csrc, det, tactic, nm); bb["level"] = "high"; docs.append(bb)
                    continue
                bb = base(f"class: {c}", c + nm, csrc, det, tactic, nm + "_c")
                docs += [bb, {"title": f"nesyrule {tactic}: >= {N} distinct {field} in {c}"[:100], "id": str(uuid.uuid5(NS, f"{nm}:{c}:{N}")),
                              "name": nm, "status": "experimental", "tags": [ATTACK[tactic]], "level": "high",
                              "correlation": {"type": "value_count", "rules": [bb["name"]], "group-by": ["host"],
                                              "timespan": "1m", "condition": {"field": field, "gte": N}}}]
    return docs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bag", type=int, default=10); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    S.BAG[0], S.BAG[1] = a.bag, max(1, a.bag // 2)
    S.ensure_vocab([S.strip_ua_name(n) for n in S.NAMES])
    Ms = S.column_map(S.strip_ua_name)
    cls, Mc = class_map(S.NAMES)
    train = [(S.remap(A, Ms), tac) for A, tac in (S.load_tb(tb) for tb in TESTBEDS)]
    import numpy as _np
    from . import post as P
    P.CLASS_SIZE = _np.asarray(Mc.sum(0)).ravel()  # size-based generality preference (NESY_GEN=size)
    trainC = [distinct_counts(A, Mc) for A, _ in train]
    rules = {}
    for t in S.ATT:
        if not any(tac[:, S.TACTICS.index(t)].any() for _, tac in train):
            continue
        cands, Y = candidates(train, trainC, t)
        rs = choose(cands, Y, 0.02, ("r1", "r2", "r3"), True, True)
        if rs:
            rules[t] = rs
            print(t, [r[0] for r in rs])
    docs = policy_docs(rules, cls)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w") as fh:
        yaml.safe_dump_all(docs, fh, sort_keys=False, allow_unicode=True)
    from sigma.collection import SigmaCollection
    col = SigmaCollection.from_yaml(open(a.out).read(), collect_errors=True)
    errs = [e for r in col.rules for e in getattr(r, "errors", [])] + list(getattr(col, "errors", []))
    print("wrote", a.out, "docs", len(docs), "pySigma rules", len(col.rules), "errors", len(errs))
    for e in errs[:10]:
        print("  ", e)


if __name__ == "__main__":
    main()
