"""Figures for the paper, computed from the run files (run from the repository root: python paper/figs.py)."""
import json, os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = "paper/figs"
os.makedirs(OUT, exist_ok=True)
plt.rcParams.update({"font.size": 8, "font.family": "serif", "axes.spines.top": False, "axes.spines.right": False})
INK, MUTED, ACC, ACC2, GRID = "#1f2937", "#9ca3af", "#2563eb", "#dc2626", "#e5e7eb"


def rows(f, tag):
    return [json.loads(l) for l in open(f) if json.loads(l)["tag"] == tag]


def pooled(files, tag):
    """mean over testbeds (each testbed = mean over its tactics), over V2 + V1.1(+audit)."""
    per = {}
    for ds, f in files.items():
        for r in rows(f, tag):
            per.setdefault((ds, r["test"]), []).append(r)
    rec = np.mean([np.mean([r["win_recall"] for r in v]) for v in per.values()])
    epd = np.mean([np.mean([r["episodes_per_day"] for r in v]) for v in per.values()])
    return rec, epd


def pareto():
    pts = {
        "rules, neural classes": ({"V2": "runs/nesy/gs_ait_semall.jsonl", "V1": "runs/nesy/gs_v1x_semall.jsonl"}, "set_general|none"),
        "rules, expert classes": ({"V2": "runs/nesy/gs_ait_hand.jsonl", "V1": "runs/nesy/gs_v1x_hand.jsonl"}, "set_general|none"),
    }
    mil = {"V2": "runs/post_mil_v2.jsonl", "V1": "runs/post_mil_v1x.jsonl"}
    mils = [("MIL 0%", "mil0|none"), ("MIL 0.5% + causal", "mil0.005|causal60"), ("MIL 0.5%", "mil0.005|none"), ("MIL 2%", "mil0.02|none")]
    fig, ax = plt.subplots(figsize=(3.4, 2.3))
    xs, ys = [], []
    for lab, tag in mils:
        r, e = pooled(mil, tag)
        xs.append(max(e, 0.01)); ys.append(r)
        ax.scatter(max(e, 0.01), r, s=22, color=MUTED, zorder=3)
        off = {"MIL 0%": (5, -4), "MIL 0.5% + causal": (-58, -11), "MIL 0.5%": (2, -10), "MIL 2%": (-8, 6)}[lab]
        ax.annotate(lab, (max(e, 0.01), r), textcoords="offset points", xytext=off, fontsize=6.5, color=INK)
    o = np.argsort(xs)
    ax.plot(np.array(xs)[o], np.array(ys)[o], color=MUTED, lw=1, zorder=2)
    for (lab, (files, tag)), c, m in zip(pts.items(), [ACC, INK], ["*", "o"]):
        r, e = pooled(files, tag)
        ax.scatter(max(e, 0.01), r, s=70 if m == "*" else 26, marker=m, color=c, zorder=4)
        ax.annotate(lab, (max(e, 0.01), r), textcoords="offset points", xytext=(7, -2) if m == "*" else (-8, 6), fontsize=6.5, color=c)
    ax.set_xscale("log"); ax.set_xlim(0.007, 60); ax.set_ylim(0.35, 0.9)
    ax.set_xlabel("benign alert episodes per day (log)"); ax.set_ylabel("window recall")
    ax.grid(True, color=GRID, lw=0.5); ax.set_axisbelow(True)
    fig.tight_layout(); fig.savefig(f"{OUT}/pareto.pdf"); plt.close(fig)


def ceiling():
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 1.9), gridspec_kw={"width_ratios": [6, 5]})
    for ax, (f, title) in zip(axes, [("runs/ceiling_v2_fpd1.0.json", "AIT-LDS V2 (8 testbeds)"), ("runs/ceiling_v1x_fpd1.0.json", "AIT-LDS V1.1 + audit (4 testbeds)")]):
        d = json.load(open(f))
        ts = list(d)
        x = np.arange(len(ts))
        ax.bar(x - 0.2, [d[t]["rules"] for t in ts], 0.38, color=ACC, label="learned from weak labels")
        ax.bar(x + 0.2, [d[t]["atom_oracle"] for t in ts], 0.38, color=MUTED, label="single-atom oracle (full labels)")
        ax.set_xticks(x); ax.set_xticklabels([t.replace("_", "\n") for t in ts], fontsize=6.5)
        ax.set_ylim(0, 1.05); ax.set_title(title, fontsize=8); ax.grid(True, axis="y", color=GRID, lw=0.5); ax.set_axisbelow(True)
    axes[0].set_ylabel("window recall"); axes[0].legend(fontsize=6.5, frameon=False, loc="lower left")
    fig.tight_layout(); fig.savefig(f"{OUT}/ceiling.pdf"); plt.close(fig)


def tools():
    def ex(fn, tag="set_general|none"):
        r = [x for x in rows(fn, tag) if x["tactic"] == "execution"]
        return np.mean([x["win_recall"] for x in r])
    groups = [("specific rule\n($F_1$ pref.)", "runs/post_v1x_ns1.jsonl", "runs/nesy/tools_v1x_hand.jsonl", "set_general|none"),
              ("general rule\n(expert)", "runs/nesy/gs_v1x_hand.jsonl", "runs/nesy/gs_v1x_hand_tools.jsonl", "set_general|none"),
              ("general rule\n(neural)", "runs/nesy/gs_v1x_semall.jsonl", "runs/nesy/gs_v1x_semall_tools.jsonl", "set_general|none"),
              ("MIL 0%", "runs/post_mil_v1x.jsonl", "runs/nesy/tools_mil_v1x.jsonl", "mil0|none")]
    lab = [g[0] for g in groups]
    clean = [ex(g[1], g[3]) for g in groups]; ev = [ex(g[2], g[3]) for g in groups]
    fig, ax = plt.subplots(figsize=(3.4, 2.0))
    x = np.arange(len(lab))
    ax.bar(x - 0.2, clean, 0.38, color=MUTED, label="original commands")
    ax.bar(x + 0.2, ev, 0.38, color=ACC2, label="tool substitution")
    for i, (a, b) in enumerate(zip(clean, ev)):
        ax.text(i - 0.2, a + 0.02, f"{a:.2f}", ha="center", fontsize=6); ax.text(i + 0.2, b + 0.02, f"{b:.2f}", ha="center", fontsize=6)
    ax.set_xticks(x); ax.set_xticklabels(lab, fontsize=5.8); ax.set_ylim(0, 1.1); ax.set_ylabel("execution recall")
    ax.legend(fontsize=6, frameon=False, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.12)); ax.grid(True, axis="y", color=GRID, lw=0.5); ax.set_axisbelow(True)
    fig.tight_layout(); fig.savefig(f"{OUT}/tools.pdf"); plt.close(fig)


if __name__ == "__main__":
    pareto(); ceiling(); tools(); print("figures in", OUT)
