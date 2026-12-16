# Phase 10: the neural component (neural perception of log events)

- `nesyrule/embed.py`: every atom rendered as an English phrase, encoded with BGE-small-en-v1.5 (384-d, ONNX via
  fastembed); k-means (K = 16/32/64/128) over the union vocabulary (label-free) -> semantic classes `semK:c`.
  Added atoms (UA-stripped, substituted tools) are embedded on the fly and assigned to the nearest centroid.
- `NESY_SEM=hand|semK|hand+semK` selects the classes the symbolic layer may use (R3 value_count / N=1 wildcards).

## LOTO (set_general|none)
| dataset | hand classes | neural sem32 | neural sem64 |
|---|---|---|---|
| V2 (8 testbeds) | 0.738 | 0.738 | 0.738 |
| V1.1 + audit (4) | 0.793 (exec 0.57, fp 0.016/d) | **0.831** (exec **0.76**, fp 0.008/d) | 0.827 |
Execution improves on 4/4 testbeds with one rule: `distinct(sem32:26) >= 1` (cluster = web-user shell commands, found
without labels). Pooled 12 testbeds with neural classes vs MIL 0%: 0.768 vs 0.421, +0.346 [0.296, 0.408], 12/12, p=0.0005.

## Tool-substitution evasion (unseen binaries: netstat->lsof, id->groups, ps->pgrep, ...; www-data shell commands)
| classes | execution (no evasion) | execution (tool substitution) | mean recall |
|---|---|---|---|
| hand | 0.57 | 0.26 (spiral 0.0) | 0.732 |
| neural sem32 | 0.76 | **0.76** | **0.831** |

## Negative results (kept for the paper)
- Transfer V2 -> V1.1 is not fixed by semantic classes (0.155 either way): V2 has no process-execution source,
  so the gap is observability/behaviour, not vocabulary.
- Neural predicates trained end-to-end from weak bag labels (`nesyrule/npred.py`, MIL over embeddings) latch on to
  attack-period co-occurrences (`GET *.xml 4xx`) for every tactic: weak labels cannot teach the concept.
- Threshold soft unification on raw embeddings is too loose (theta=0.9 -> ~600 matches/atom): template text dominates.

## Ceiling (nesyrule/ceiling.py; oracle = best single atom with the test testbed's full labels, <= 1 benign window/day)
V2: recon 1.00/1.00, discovery 0.25/0.36, initial 0.48/0.52, execution 1.00/0.79, credential 0.98/0.84, priv-esc 0.75/0.88.
V1.1+audit (sem32): recon 0.90/1.00, discovery 0.75/1.00, initial 0.75/1.00, execution 0.76/0.33, credential 1.00/1.00.
