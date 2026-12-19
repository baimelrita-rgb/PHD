"""Learned rules combined with the SigmaHQ library on ATLASv2 (both protocols).

Inputs are per-window firing matrices dumped by nesyrule.post (NESY_DUMPF, policy set_general) and nesyrule.sigmahq
(NESY_DUMPF). Detectors compared per held-out scenario (recall = mean over the tactics present in that scenario):
  rules                 learned policy
  sigma_high / all      SigmaHQ, level high+ / all levels
  rules | sigma_high    union: an alert fires if either fires
  rules | sigma_all     union with the full library
  sigma_all & corr60    library alerts kept only if a learned rule fired within +-60 min (rules as a triage filter)
  rules | (sigma_all & corr60)
Scoring: tactic-agnostic (any firing counts for every tactic) and per-tactic (rules for t, SigmaHQ rules tagged t).
Each combination is compared with each of its components (Wilcoxon signed-rank, Holm per protocol and scoring).
Usage: NESY_DS=atlas2 python -m nesyrule.combo_atlas
"""
import os, numpy as np
from scipy.stats import wilcoxon
from . import search as S
from .post import episodes_per_day
from .pooled_atlas import holm
from .atlas2 import SCEN


def near(x, H):
    return S.lagged_any(x, H) | S.lagged_any(x[::-1], H)[::-1]


def detectors(tb, rdir, sdir):
    A, tac = S.load_tb(tb)
    W = tac.shape[0]
    r = np.load(f"{rdir}/{tb}.npz")
    R = np.zeros((W, len(S.ATT)), bool)
    for j, t in enumerate(r["tactics"]):
        R[:, S.ATT.index(str(t))] = r["F"][:, j]
    s = {lvl: np.load(f"{sdir}/{tb}_{lvl}.npz") for lvl in ("all", "high+")}
    Sh_any, Sa_any = s["high+"]["any"], s["all"]["any"]
    Sa_tag = s["all"]["tagged"]
    Ra = R.any(1)
    gated_any = Sa_any & near(Ra, 60)
    extra = {f"SigmaHQ all, rule-confirmed ({H} min)": Sa_any & near(Ra, H) for H in (15, 30)}
    det = {"any": {"rules": Ra, "SigmaHQ high+": Sh_any, "SigmaHQ all": Sa_any,
                   "rules | SigmaHQ high+": Ra | Sh_any, "rules | SigmaHQ all": Ra | Sa_any,
                   "SigmaHQ all, rule-confirmed (60 min)": gated_any,
                   "rules | SigmaHQ all rule-confirmed": Ra | gated_any, **extra},
           "tagged": {"rules": R, "SigmaHQ all, tagged": Sa_tag, "rules | SigmaHQ tagged": R | Sa_tag}}
    return tac, det


def score(tac, f, mode):
    benign = tac[:, [S.TACTICS.index(x) for x in S.ATT]].max(1) == 0
    G = f if f.ndim == 2 else f[:, None]
    epd = episodes_per_day(G.any(1), benign)
    rec = []
    for j, t in enumerate(S.ATT):
        ev = S.evaluate_fire(G[:, j] if f.ndim == 2 else f, tac, t)
        if ev is not None:
            rec.append(ev["win_recall"])
    return float(np.mean(rec)), epd


PAIRS = {"any": [("rules | SigmaHQ high+", "rules"), ("rules | SigmaHQ high+", "SigmaHQ high+"),
                 ("rules | SigmaHQ all", "rules"), ("rules | SigmaHQ all", "SigmaHQ all"),
                 ("SigmaHQ all, rule-confirmed (60 min)", "SigmaHQ all"),
                 ("rules | SigmaHQ all rule-confirmed", "rules"), ("rules | SigmaHQ all rule-confirmed", "SigmaHQ all")],
         "tagged": [("rules | SigmaHQ tagged", "rules"), ("rules | SigmaHQ tagged", "SigmaHQ all, tagged")]}

if __name__ == "__main__":
    out = []
    for setting, rdir in (("leave-one-scenario-out", "runs/combo/rules_loso"), ("leave-family-out", "runs/combo/rules_fam")):
        res = {}
        for tb in SCEN:
            tac, det = detectors(tb, rdir, "runs/combo/sigmahq")
            for mode, d in det.items():
                for name, f in d.items():
                    res.setdefault((mode, name), {})[tb] = score(tac, f, mode)
        for mode in ("any", "tagged"):
            out.append(f"## {setting}, {'tactic-agnostic' if mode == 'any' else 'per-tactic'} scoring")
            for (m, name), v in res.items():
                if m == mode:
                    out.append(f"  {name:40s} recall {np.mean([x[0] for x in v.values()]):.3f} "
                               f"ep/day {np.mean([x[1] for x in v.values()]):5.2f}")
            rows = []
            for a, b in PAIRS[mode]:
                d = np.array([res[(mode, a)][t][0] - res[(mode, b)][t][0] for t in SCEN])
                p = wilcoxon(d).pvalue if np.any(d != 0) else 1.0
                rows.append((a, b, d.mean(), (d > 0).sum(), (d < 0).sum(), p))
            for (a, b, dm, w, l, p), ph in zip(rows, holm(np.array([r[-1] for r in rows]))):
                out.append(f"    {a} vs {b}: delta {dm:+.3f} W/L {w}/{l} p={p:.4f} holm={ph:.4f}")
        for name in ("SigmaHQ all, rule-confirmed (60 min)", "rules | SigmaHQ all rule-confirmed"):
            d = np.array([res[("any", "SigmaHQ all")][t][1] - res[("any", name)][t][1] for t in SCEN])
            out.append(f"  [{setting}, tactic-agnostic] alerts: SigmaHQ all minus {name}: {d.mean():+.2f} ep/day, fewer in {(d > 0).sum()}/10, "
                       f"more in {(d < 0).sum()}/10, p={wilcoxon(d).pvalue if np.any(d) else 1:.4f}")
    print("\n".join(out)); open("runs/combo_atlas2.txt", "w").write("\n".join(out) + "\n")
