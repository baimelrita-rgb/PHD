"""Figure: recall vs benign alert episodes/day on ATLASv2 for every detector and operating point.
Columns: leave-one-scenario-out, leave-family-out. Rows: tactic-specific scoring, tactic-agnostic scoring."""
import json, os, numpy as np
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

BLUE, ORANGE, AQUA, INK, INK2 = "#257de0", "#f47230", "#00b894", "#191919", "#666666"


def pt(fn, tag):
    fn = f"runs/nesy/{fn}.jsonl"
    if not os.path.exists(fn):
        return None
    rows = [json.loads(l) for l in open(fn)]
    rows = [r for r in rows if r["tag"] == tag]
    T = sorted({r["test"] for r in rows})
    if len(T) < 10:
        return None
    rec = np.mean([np.mean([r["win_recall"] for r in rows if r["test"] == t]) for t in T])
    ep = np.mean([[r["episodes_per_day"] for r in rows if r["test"] == t][0] for t in T])
    return ep, rec


def series(pre, agn):
    s = "+any" if agn else ""
    nesy = [pt(f"{pre}hand_b{b}", "set_general|none" + s) for b in ("0.005", "0.01", "0.05")] + \
           [pt(f"{pre}hand_any", "set_general|none" + s)]
    out = [("NeSy-Policy (rules)", BLUE, "o", nesy)]
    lin = f"{pre}mil_any" if agn else f"{pre}mil"
    out += [("linear MIL", ORANGE, "s", [pt(lin, f"mil{b}|none{s}") for b in ("0", "0.005", "0.02")]),
            ("attention MIL", ORANGE, "^", [pt(f"{pre}att", f"att{b}|none{s}") for b in ("0", "0.005", "0.02")]),
            ("boosted trees", ORANGE, "D", [pt(f"{pre}gbt", f"gbt{b}|none{s}") for b in ("0", "0.005", "0.02")])]
    m = "any" if agn else "tagged"
    out += [("SigmaHQ (no training)", AQUA, "P", [pt("atlas2_sigmahq", f"sigmahq_{m}_{v}|none") for v in ("all", "medium+", "high+")]),
            ("Carbon Black alerts", AQUA, "X", [pt("atlas2_cbc", f"cbc_all_any_lag{l}|none") for l in (0, 2)] if agn else
             [pt("atlas2_cbc", f"cbc_edr_tagged_lag{l}|none") for l in (0, 2)])]
    return out


def main():
    plt.rcParams.update({"font.size": 8, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                         "ytick.color": INK2})
    fig, axs = plt.subplots(2, 2, figsize=(7.0, 5.0), sharex=True, sharey=True)
    for c, (title, pre) in enumerate((("Leave-one-scenario-out", "atlas2_"), ("Leave-family-out", "atlas2_fam_"))):
        for r, agn in enumerate((False, True)):
            ax = axs[r, c]
            for name, col, mk, pts in series(pre, agn):
                pts = sorted(p for p in pts if p)
                if not pts:
                    continue
                x, y = zip(*pts)
                ax.plot(x, y, color=col, lw=1.2 if len(pts) > 1 else 0, alpha=0.6)
                ax.scatter(x, y, color=col, marker=mk, s=34, edgecolors="white", linewidths=0.8, zorder=3, label=name)
            ax.set_xscale("log"); ax.set_xlim(0.3, 30); ax.set_ylim(0, 1)
            ax.grid(True, color="#e6e6e6", lw=0.6); ax.set_axisbelow(True)
            for sp in ("top", "right"):
                ax.spines[sp].set_visible(False)
            if r == 0:
                ax.set_title(title, color=INK, fontsize=9)
            if c == 0:
                ax.set_ylabel(("Tactic-agnostic" if agn else "Per-tactic") + " window recall")
            if r == 1:
                ax.set_xlabel("Benign alert episodes per day (log)")
    h, l = axs[0, 0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(0.5, -0.01))
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    os.makedirs("paper_cose/figs", exist_ok=True)
    fig.savefig("paper_cose/figs/atlas_curve.pdf"); fig.savefig("paper_cose/figs/atlas_curve.png", dpi=200)


if __name__ == "__main__":
    main()
