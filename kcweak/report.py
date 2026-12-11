"""Aggregate jsonl results into markdown tables (mean ± std over folds x seeds)."""
import argparse, json
from collections import defaultdict
import numpy as np


def fmt(xs):
    xs = [x for x in xs if x == x]
    return f"{np.mean(xs):.3f} ± {np.std(xs):.3f}" if xs else "–"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--group", default="method", help="field (or args.<name>) to group rows by")
    a = ap.parse_args()
    rows = [json.loads(l) for f in a.files for l in open(f)]
    key = (lambda r: r["args"][a.group[5:]]) if a.group.startswith("args.") else (lambda r: r[a.group])
    groups = defaultdict(list)
    for r in rows:
        groups[str(key(r)) + (f" [{r['tag']}]" if r.get("tag") else "")].append(r)

    print("| method | n | raw AP | raw F1 | +logic (pred. hist) AP | +logic (pred. hist) F1 | +logic (oracle hist) AP | CVR raw | bag AUC | train s |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for g, rs in sorted(groups.items()):
        m = lambda f: [f(r) for r in rs]
        print(f"| {g} | {len(rs)} | {fmt(m(lambda r: r['raw']['win']['macro_attack']['ap']))} "
              f"| {fmt(m(lambda r: r['raw']['win']['macro_attack']['f1']))} "
              f"| {fmt(m(lambda r: r['logic_predicted']['win']['macro_attack']['ap']))} "
              f"| {fmt(m(lambda r: r['logic_predicted']['win']['macro_attack']['f1']))} "
              f"| {fmt(m(lambda r: r['logic_oracle']['win']['macro_attack']['ap']))} "
              f"| {fmt(m(lambda r: r['raw']['cvr']))} | {fmt(m(lambda r: r['raw']['bag_auc']))} "
              f"| {np.mean(m(lambda r: r['train_time'])):.0f} |")

    tactics = sorted({t for r in rows for t in r["raw"]["win"] if t != "macro_attack"})
    print("\nPer-tactic window AP (raw encoder output)\n")
    print("| method | " + " | ".join(tactics) + " |")
    print("|---|" + "---|" * len(tactics))
    for g, rs in sorted(groups.items()):
        cells = [fmt([r["raw"]["win"][t]["ap"] for r in rs if t in r["raw"]["win"]]) for t in tactics]
        print(f"| {g} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
