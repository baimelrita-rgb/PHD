# NeSy correlation-rule synthesis: phase 3 (learner) and phase 4 (baselines)

Setting for every row: AIT-LDS V2, leave-one-testbed-out over 8 testbeds, weak bag labels (10-min bags), robust atom view
(user-agent stripped), user-agent evasion on the test testbed. Metric: window recall averaged over the 6 attack tactics
(a tactic with no rule counts 0), FP windows/day on benign windows. Paired Wilcoxon over testbeds against the reference
(symbolic search, single atom + host-scoped correlation, `r12_b10_rob_ua`).

| Method | rec | FP/day | Δrec vs ref | wins/losses | p |
|---|---|---|---|---|---|
| **Symbolic search, R1+R2 same-host (ref)** | **0.690** | 0.00 | – | – | – |
| Symbolic search, R1 only | 0.544 | 0.05 | −0.146 | 0/8 | 0.008 |
| PrefixSpan (length ≤ 2, no host scope, bag window) | 0.621 | 0.15 | −0.069 | 0/7 | 0.016 |
| Linear MIL detector, same atoms, FP-calibrated threshold | 0.804 | 7.39 | +0.114 | 8/0 | 0.008 |
| Contrast proposer + search (K=15) | 0.690 | 0.00 | 0.000 | 0/0 | 1.0 |
| Neural (MIL-weight) proposer + search (K=15) | 0.538 | 0.01 | −0.152 | 0/8 | 0.008 |
| Contrast proposer + Scallop learner | 0.634 | 0.20 | −0.056 | 1/5 | 0.094 |
| Contrast proposer + Scallop learner + top-10 symbolic verifier | 0.669 | 0.05 | −0.021 | 1/2 | 0.750 |

## Findings
1. **Host scope + explicit temporal window is what matters.** PrefixSpan finds the same execution correlation but loses
   credential access (0.43 vs 0.85): without the same-host constraint it prefers `cpu → dns`, which does not transfer.
2. **Gate G3 (learner at least as good as search): passed only with the symbolic verifier.** The differentiable selector
   alone is biased toward single atoms (R2 in 2% of chosen rules vs 45% for the search): under the noisy-OR relaxation
   a frequent single atom always explains more positive bags. Re-ranking its top-10 with the discrete verifier (training
   F1 under the FP budget) raises R2 to 23% and closes the gap to −0.02 (n.s.). The learner never beats the search and is
   ~8x slower (28 s vs 3.6 s per tactic).
3. **Candidate generation:** the contrast score beats the MIL-weight proposer (−0.15, 8/8): MIL weights reward atoms
   frequent in attack bags of *other* stages (e.g. recon `php7` errors for execution).
4. A v1 of the learner (occurrences only inside the bag, d ≤ 5, top-k truncation of facts) collapsed to 0.14; the fix was
   a symbolic temporal-index fact `rec(a, w, d)` computed over the full timeline, matching the search semantics.

5. **The opaque detector buys recall with alerts.** At the same training FP budget (2% of negative bags) the linear MIL
   detector has higher window recall (0.80, 8/8) but 7.4 FP/day (median 1.6, max 84.6 on one testbed) against 0.00 for the
   rules, and stage precision 0.49 against 0.92: half of its in-attack alerts name the wrong stage. Stricter calibrations
   (0.5% and 0% of negative bags) are running (`P4_mil_b0.005`, `P4_mil_b0`) to compare recall at matched alert rates.

| Method | stage precision | FP/day median | FP/day max |
|---|---|---|---|
| Symbolic search (ref) | 0.917 | 0.00 | 0.0 |
| Scallop + verifier | 0.878 | 0.00 | 1.2 |
| PrefixSpan | 0.909 | 0.00 | 2.2 |
| Linear MIL | 0.488 | 1.60 | 84.6 |

## Consequence for the paper
The defensible contribution is *verified synthesis* (weak-label search over a typed rule language with host scope and
temporal windows, a symbolic verifier, Sigma correlation export), with the differentiable learner as an ablation showing
that the verifier, not gradient learning, carries the result. "Neuro" is limited to the candidate ranking.
