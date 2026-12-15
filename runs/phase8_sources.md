# Phase 8: more observability on V1.1 (audit execve + Suricata)

- `nesyrule/ait_v1_ext.py` streams the audit logs (~360M lines, 4 hosts) -> execve atoms
  `audit:exec <user-class> <parent>><image> <2 masked args>`; Suricata eve alerts -> `ids:<signature>`.
- Builds (`V1EXT`): `v1b` = base sources, labels from all sources (fair ablation); `v1x` = + audit + ids.
- Language: wildcard audit classes (`<user> <parent>>*`, `<user> *>image`, `<user> *>*`) and N in {1,2} (`NESY_NS=1,2,3,5,10,20`),
  i.e. Sigma User/ParentImage/Image wildcards and value_count.
- Suricata adds nothing usable: ~6.7k alerts/host, almost all benign; nmap not detected.

| detector | v1b rec | v1x rec | v1x execution | v1x fp/d | v1x ep/d |
|---|---|---|---|---|---|
| rules set_general | 0.772 | **0.793** | **0.57** (0.30 in v1b; better on 4/4 testbeds) | 0.02 | 0.08 |
| MIL 2% | 0.588 | 0.654 | | 3.46 | 12.22 |
| MIL 0.5% + causal60 | 0.569 | 0.637 | 0.22 | 0.12 | 0.40 |
| MIL 0% | 0.523 | 0.454 | 0.19 | 0.01 | 0.04 |

Rule pairs v1x vs v1b: 5 better, 1 worse (onion initial_access, single window), Wilcoxon p=0.35 (n=20 pairs).
Example rule (execution): `distinct(audit:exec www *>netstat) >= 1 OR audit:exec root dash>dash`
(webshell recon command, or a root shell after the exim exploit).
Both detectors gain from audit; rules gain on execution (+0.27) and dominate MIL at every alarm budget.
