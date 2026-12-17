"""ATLASv2 statistics: per-scenario recall (mean over present tactics), learned rules vs every baseline,
Wilcoxon signed-rank + bootstrap CI, with Holm correction over the comparisons of each protocol."""
import json, os, numpy as np
from scipy.stats import wilcoxon


def per_test(fn, tag):
    if not os.path.exists(fn):
        return None
    rows = [json.loads(l) for l in open(fn)]
    rows = [r for r in rows if r["tag"] == tag]
    tests = sorted({r["test"] for r in rows})
    if len(tests) < 10:
        return None
    rec = {t: np.mean([r["win_recall"] for r in rows if r["test"] == t]) for t in tests}
    ep = {t: [r["episodes_per_day"] for r in rows if r["test"] == t][0] for t in tests}
    return rec, ep


def holm(ps):
    o = np.argsort(ps); m = len(ps); adj = np.empty(m); run = 0
    for k, i in enumerate(o):
        run = max(run, min(1.0, (m - k) * ps[i])); adj[i] = run
    return adj


def table(ref, others):
    ra, ea = ref; T = sorted(ra); rows = []
    rng = np.random.default_rng(0)
    for name, (rb, eb) in others:
        d = np.array([ra[t] - rb[t] for t in T])
        bs = [rng.choice(d, len(d)).mean() for _ in range(10000)]
        p = wilcoxon(d).pvalue if np.any(d != 0) else 1.0
        rows.append([name, np.mean([rb[t] for t in T]), np.mean([eb[t] for t in T]), d.mean(),
                     np.percentile(bs, 2.5), np.percentile(bs, 97.5), (d > 0).sum(), (d < 0).sum(), p])
    adj = holm(np.array([r[-1] for r in rows]))
    return [r + [a] for r, a in zip(rows, adj)]


BASE = [("NeSy neural classes", "{pre}semall", "set_general|none"),
        ("linear MIL 0%", "{pre}mil", "mil0|none"), ("linear MIL 0.5%", "{pre}mil", "mil0.005|none"),
        ("linear MIL 2%", "{pre}mil", "mil0.02|none"),
        ("attention MIL 0%", "{pre}att", "att0|none"), ("attention MIL 0.5%", "{pre}att", "att0.005|none"),
        ("attention MIL 2%", "{pre}att", "att0.02|none"),
        ("boosted trees 0%", "{pre}gbt", "gbt0|none"), ("boosted trees 0.5%", "{pre}gbt", "gbt0.005|none"),
        ("boosted trees 2%", "{pre}gbt", "gbt0.02|none"),
        ("SigmaHQ high+, any tactic", "atlas2_sigmahq", "sigmahq_any_high+|none"),
        ("SigmaHQ all, any tactic", "atlas2_sigmahq", "sigmahq_any_all|none"),
        ("SigmaHQ all, ATT&CK-tagged", "atlas2_sigmahq", "sigmahq_tagged_all|none"),
        ("Carbon Black alerts, any", "atlas2_cbc", "cbc_all_any_lag2|none"),
        ("Carbon Black EDR, tagged", "atlas2_cbc", "cbc_edr_tagged_lag2|none")]
ANY = [("linear MIL 0%", "{pre}mil_any", "mil0|none+any"), ("attention MIL 0%", "{pre}att", "att0|none+any"),
       ("boosted trees 0%", "{pre}gbt", "gbt0|none+any"),
       ("SigmaHQ high+", "atlas2_sigmahq", "sigmahq_any_high+|none"),
       ("SigmaHQ all", "atlas2_sigmahq", "sigmahq_any_all|none"),
       ("Carbon Black alerts", "atlas2_cbc", "cbc_all_any_lag2|none")]
SENS = [("FP budget 0.005", "{pre}hand_b0.005"), ("FP budget 0.01", "{pre}hand_b0.01"), ("FP budget 0.05", "{pre}hand_b0.05"),
        ("labels dilated +-1", "{pre}hand_dil1"), ("labels dilated +-2", "{pre}hand_dil2"),
        ("labels 2 windows late", "{pre}hand_shift2"), ("30% of episodes dropped", "{pre}hand_drop30")]

if __name__ == "__main__":
    out = []
    for setting, pre in (("leave-one-scenario-out", "atlas2_"), ("leave-family-out", "atlas2_fam_")):
        ref = per_test(f"runs/nesy/{pre}hand.jsonl", "set_general|none")
        others = [(n, r) for n, f, tag in BASE if (r := per_test(f"runs/nesy/{f.format(pre=pre)}.jsonl", tag))]
        out.append(f"## {setting}: NeSy expert recall {np.mean(list(ref[0].values())):.3f} "
                   f"ep/day {np.mean(list(ref[1].values())):.2f}")
        for n, rb, eb, d, lo, hi, w, l, p, ph in table(ref, others):
            out.append(f"{n:30s} recall {rb:.3f} ep/day {eb:5.2f} | delta {d:+.3f} [{lo:+.3f}, {hi:+.3f}] "
                       f"W/L {w}/{l} p={p:.4f} holm={ph:.4f}")
        refa = per_test(f"runs/nesy/{pre}hand_any.jsonl", "set_general|none+any")
        if refa:
            others = [(n, r) for n, f, tag in ANY if (r := per_test(f"runs/nesy/{f.format(pre=pre)}.jsonl", tag))]
            out.append(f"# tactic-agnostic (any firing counts for every tactic): NeSy expert recall "
                       f"{np.mean(list(refa[0].values())):.3f} ep/day {np.mean(list(refa[1].values())):.2f}")
            for n, rb, eb, d, lo, hi, w, l, p, ph in table(refa, others):
                out.append(f"  {n:28s} recall {rb:.3f} ep/day {eb:5.2f} | delta {d:+.3f} [{lo:+.3f}, {hi:+.3f}] "
                           f"W/L {w}/{l} p={p:.4f} holm={ph:.4f}")
        others = [(n, r) for n, f in SENS if (r := per_test(f"runs/nesy/{f.format(pre=pre)}.jsonl", "set_general|none"))]
        if others:
            out.append("# sensitivity of the rules (training labels perturbed / budget changed; test labels as annotated)")
            for n, rb, eb, d, lo, hi, w, l, p, ph in table(ref, others):
                out.append(f"  {n:28s} recall {rb:.3f} ep/day {eb:5.2f} | delta {d:+.3f} [{lo:+.3f}, {hi:+.3f}] W/L {w}/{l}")
    print("\n".join(out)); open("runs/pooled_stats_atlas2.txt", "w").write("\n".join(out) + "\n")
