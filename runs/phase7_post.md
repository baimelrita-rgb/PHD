# Phase 7: rule language (R3), rule sets, post-alert processing

## Rule language
- R3(c,N): >= N distinct atoms of class c in a window (Sigma `value_count`); 62 classes, N in {3,5,10,20}.
- Greedy rule sets (<= 3 rules / tactic, sequential covering); generality preference (R3 within eps=0.05 F1).

| setting | base (R12) | best variant | note |
|---|---|---|---|
| V2 LOTO | 0.703 | set_general 0.736 (p=0.125) | initial_access 0.29 -> 0.48 |
| V1.1 LOTO | 0.779 | general 0.813 | |
| V2 -> V1.1 transfer | 0.000 | general 0.155 | reconnaissance 1.00, 0 FP via distinct(http_access:* * 4xx)>=3 (MIL0: 0.86) |

## Ceiling (V2, set_general vs. full-label single-atom oracle)
recon 1.00/1.00, discovery 0.25/0.30, initial_access 0.48/0.48, execution 1.00/1.00,
credential_access 0.98/0.98, priv_esc 0.75/0.75 -> remaining gap is observability, not learning.

## Post-alert processes (none / corrH / causalH, H in {60,360})
Rules: FP and benign episodes already ~0, so corroboration only removes recall (V2 -0.012..-0.031, V1.1 up to -0.16).

MIL + post (runs/post_mil_summary.txt):

| detector | V2 rec | V2 fp/d | V2 ep/d | V1.1 rec | V1.1 ep/d |
|---|---|---|---|---|---|
| rules set_general | 0.736 | ~0 | ~0 | 0.813 | ~0 |
| MIL 0.5% none | 0.756 | 1.27 | 5.38 | 0.717 | 3.59 |
| MIL 0.5% causal60 | 0.756 | 0.33 | 1.14 | 0.717 | 0.73 |
| MIL 2% causal60 | 0.820 | 5.97 | 6.21 | 0.733 | 6.74 |
| MIL 0% none | 0.405 | 0.01 | 0.05 | 0.681 | 0.04 |

Causal kill-chain filtering cuts MIL benign episodes by ~79% at no recall cost, but MIL still
emits ~1 benign episode/day; at matched ~0 alarms MIL reaches 0.405 vs rules 0.736 (V2).
Post-processing narrows but does not close the gap; rules dominate at the zero-alarm operating point.
