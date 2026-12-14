import json, sys, collections, numpy as np
rows = [json.loads(l) for f in sys.argv[1:] for l in open(f)]
g = collections.defaultdict(list)
for r in rows: g[(r["tag"], r["tactic"])].append(r)
tags = sorted({r["tag"] for r in rows})
tacs = ["reconnaissance", "discovery", "initial_access", "execution", "credential_access", "privilege_escalation"]
print("%-14s" % "tag" + "".join("%22s" % t[:20] for t in tacs) + "   | mean hit / prec / rec / fp/d")
for tag in tags:
    cells, allr = [], []
    for t in tacs:
        v = g[(tag, t)]; allr += v
        cells.append("%5.2f/%4.2f/%4.2f" % (np.mean([x["stage_hit"] for x in v]), np.nanmean([x["stage_prec"] for x in v]), np.mean([x["win_recall"] for x in v])) if v else "-")
    print("%-14s" % tag + "".join("%22s" % c for c in cells) + "   | %.2f / %.2f / %.2f / %.2f" % (
        np.mean([x["stage_hit"] for x in allr]), np.nanmean([x["stage_prec"] for x in allr]), np.mean([x["win_recall"] for x in allr]), np.mean([x["fp_per_day"] for x in allr])))
