# Phase 5: second dataset, feasibility and first results

## UWF-HostData25 (datasets.uwf.edu) — usable only as a sanity check
Two metasploitable3 VMs (Windows 2008, Ubuntu 14.04), NXLog/syslog, ATT&CK tactic labels per record.
Folds: 4 attack weeks (Jul 20 - Aug 17, 2025), each followed by half of a benign November week; 1-min windows,
158 label-free atoms (Windows: provider + EventID + executable basename, script paths masked because they literally
contain `C:\scripts\attacks\...`; Linux: program + masked message).

| Tag | rec | FP/day | persistence | priv_esc | def_evasion | execution | collection | cred_access |
|---|---|---|---|---|---|---|---|---|
| R1 (single atom) | 0.583 | 0.38 | 0.86 | 0.88 | 0.87 | 0.89 | 0 | 0 |
| R1+R2 (same host) | 0.592 | 0.00 | 0.86 | 0.88 | 0.87 | 0.95 | 0 | 0 |

Why it cannot test the paper's claim:
* Labels follow the attack *period*, not the event: every record of an attack week carries a tactic, cron included;
  94% of attack minutes are labelled Persistence, 90% Privilege Escalation, 83% Defense Evasion (15 distinct tactic sets).
  The tactics are not separable from each other (collection / credential access: no rule meets the FP budget).
* Period confound: Linux sudo activity appears in 8,048 attack-week minutes and 6 benign minutes, so a rule mostly
  separates "July attack weeks" from "November benign weeks" (training bag F1 = 1.00, same rule for all tactics).
* No multi-stage order (scripts loop continuously): correlation adds no recall (+0.01, n.s.), it only removes FP.
What it does show: the pipeline ports to Windows + Linux host logs and transfers across weeks with 0 FP for 4/6 tactics.

## ATLAS (USENIX Security '21, github purseclab/atlas) — rejected
10 attacks (S1-S4, M1-M6), Windows security events + DNS + Firefox logs, entity-level ground truth.
S1: 98k security records but only 33 active minutes (attack: 9 minutes); DNS stamped 2018-11-02 22:43-23:01 while the
security events of the same run are stamped 2018-11-05 20:18-20:31 (sources not clock-aligned). Too short for alert
rates and no cross-source timeline, so window-level temporal correlation cannot be evaluated.

## Next: AIT-LDS V1.1 (zenodo 4264796)
Different scenario and infrastructure from V2 (mail + web servers, 2020; attack chain nmap, nikto, smtp-user-enum,
hydra, webshell upload, privilege escalation), per-line labels. Enables (a) LOTO within V1.1 and (b) cross-dataset
transfer V2 -> V1.1 of the synthesised policy.
