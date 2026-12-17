"""Baseline: the alerts Carbon Black Cloud itself raised on ATLASv2 (EDR watchlist hits, incl. the ATT&CK Framework
watchlist, and NGAV / CB Analytics alerts), placed on the same fold/window grid as the learned rules.
EDR watchlist hits carry ATT&CK tags (report_tags) and count for a tactic when tagged with it; NGAV alerts carry no
tactic and are scored tactic-agnostically ("any"). Alert time = create_time (EDR) or first_event_time (NGAV);
because alert creation can lag the event, a variant marks the alert window and the two preceding ones (lag2).
Usage: NESY_DS=atlas2 python -m nesyrule.cbc_alerts --out runs/nesy/atlas2_cbc.jsonl
"""
from __future__ import annotations
import argparse, glob, json
from datetime import datetime
import numpy as np
from . import search as S
from .post import episodes_per_day
from .atlas2 import RAW, SCEN, OUT as ATOMS

WORDS = {"initial_access": ("initial access", "initial_access", "initialaccess"), "execution": ("execution",),
         "command_and_control": ("command and control", "command_and_control", "commandandcontrol"),
         "exfil": ("exfiltration",), "lateral_movement": ("lateral movement", "lateral_movement", "lateralmovement")}


def iso(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def alerts():
    out, seen = [], set()
    for fn in sorted(glob.glob(f"{RAW}/*/*/cbc-*alerts/*.jsonl")):
        for line in open(fn):
            d = json.loads(line)
            key = d.get("id") or (d.get("report_id"), d.get("process_guid"), d.get("create_time"))
            if key in seen:
                continue
            seen.add(key)
            if d.get("type") == "watchlist.hit":
                tags = d.get("report_tags") or []
                tags = " ".join(tags) if isinstance(tags, list) else str(tags)
                text = (d.get("report_name", "") + " " + tags).lower()
                tac = {t for t, ws in WORDS.items() if any(w in text for w in ws)}
                out.append((iso(d["create_time"]), "edr", int(d.get("severity", 1)), tac, d.get("report_name", "")))
            else:
                out.append((iso(d.get("first_event_time") or d["create_time"]), "ngav", int(d.get("severity", 1)), set(),
                            d.get("reason", "")))
    return out


def grid(t, cut, span):
    res = []
    k = int(np.searchsorted(cut, t, side="right")) - 1
    if 0 <= k < len(SCEN):
        res.append((SCEN[k], int((t - cut[k]) // 60)))
    for k, sc in enumerate(SCEN):
        s0, s1 = span[sc]
        if s0 <= t <= s1 + 60:
            res.append((sc, int((t + (cut[k + 1] - cut[k]) + 3600 - s0) // 60)))
    return res


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="runs/nesy/atlas2_cbc.jsonl")
    a = ap.parse_args()
    geo = json.load(open(f"{ATOMS}/folds.json"))
    al = alerts()
    print("alerts", len(al), "edr", sum(x[1] == "edr" for x in al), "ngav", sum(x[1] == "ngav" for x in al), flush=True)
    with open(a.out, "w") as fh:
        for tb in SCEN:
            _, tac = S.load_tb(tb)
            W = tac.shape[0]
            benign = tac[:, [S.TACTICS.index(x) for x in S.ATT]].max(1) == 0
            for src in ("edr", "ngav", "all"):
                for lag in (0, 2):
                    anyf = np.zeros(W, bool); per = {t: np.zeros(W, bool) for t in S.ATT}
                    for t, kind, sev, tacs, _ in al:
                        if src != "all" and kind != src:
                            continue
                        for fold, w in grid(t, geo["cut"], geo["span"]):
                            if fold != tb:
                                continue
                            for ww in range(max(0, w - lag), min(W, w + 1)):
                                anyf[ww] = True
                                for x in tacs:
                                    if x in per:
                                        per[x][ww] = True
                    for mode, getf in (("tagged", lambda x: per[x]), ("any", lambda x: anyf)):
                        if mode == "tagged" and src == "ngav":
                            continue
                        G = np.stack([getf(x) for x in S.ATT], 1)
                        epd = episodes_per_day(G.any(1), benign)
                        for x in S.ATT:
                            ev = S.evaluate_fire(getf(x), tac, x)
                            if ev:
                                fh.write(json.dumps(dict(test=tb, tactic=x, tag=f"cbc_{src}_{mode}_lag{lag}|none",
                                                         episodes_per_day=epd, **ev)) + "\n")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
