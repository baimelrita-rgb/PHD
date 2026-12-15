# Phase 9: consistent language on V2, pooled statistics (12 testbeds), Sigma export of the full language

## V2 with the full language (NESY_NS=1,2,3,5,10,20, runs/post_v2_ns1.jsonl)
Identical to phase 7 (set_general 0.738, 0 FP): the N in {1,2} classes are never chosen on V2, so every table
can use one language.

## Pooled: V2 (8) + V1.1 with audit (4) = 12 testbeds (`python -m nesyrule.pooled`, runs/pooled_stats.txt)
Rules = set_general|none. Unit = testbed (mean over tactics); 95% bootstrap CI over testbeds; Wilcoxon.

| MIL operating point | recall rules / MIL | diff [95% CI] | W/T/L | p | benign episodes/day rules / MIL | p |
|---|---|---|---|---|---|---|
| MIL 0% (matched alarms) | 0.755 / 0.421 | +0.334 [+0.265, +0.404] | 12/0/0 | 0.0005 | 0.03 / 0.05 | 0.31 |
| MIL 0.5% | 0.755 / 0.716 | +0.039 [-0.023, +0.102] | 7/1/4 | 0.25 | 0.03 / 4.47 | 0.0005 (12/12) |
| MIL 0.5% + causal 60m | 0.755 / 0.716 | +0.039 [-0.023, +0.102] | 7/1/4 | 0.25 | 0.03 / 0.89 | 0.002 (10/12) |
| MIL 2% | 0.755 / 0.764 | -0.009 [-0.076, +0.063] | 4/1/7 | 0.70 | 0.03 / 12.5 | 0.0005 (12/12) |

Rules Pareto-dominate MIL: at matched (near-zero) alarms they recover +0.33 recall on every testbed; at matched
recall MIL needs 4.5-12.5 benign alert episodes/day (0.9 even after causal kill-chain filtering) vs 0.03.

## Sigma export (`nesyrule/export2.py`)
Full language -> Sigma v2: R1 base rules, R2 `temporal_ordered` (group-by host), R3 `value_count`
(group-by host, 1m, field cs-uri-stem / Image / CommandLine), N=1 classes as wildcard rules; audit -> process_creation.
- policy/nesyrule_v2.yml: 17 docs, pySigma 2.5.0: 0 errors.
- policy/nesyrule_v1x.yml: 10 docs, 0 errors. E.g. execution = `User: www-data, Image|endswith: /netstat`
  OR `User: root, ParentImage|endswith: /dash, Image|endswith: /dash`; initial access = value_count(Image) >= 3
  over `User: www-data, ParentImage|endswith: /dash`.

## Scallop reproduction after environment reset
scallopy 0.2.5 reinstalled from the locally built wheel; `learn --proposer contrast --selector scallop --verify 10`
reproduces the phase-3 result exactly (tag P3v2_repro: 47 rows, mean window recall 0.683 = P3v2_contrast_scallop_ver).
