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

## AIT-LDS V1.1 (zenodo 4264796) — second dataset
4 testbeds (mail.cup/insect/onion/spiral), one Horde/exim/dovecot server each, 6.2 days, 1-min windows. Sources: apache
access/error and auth (V2 parser and normaliser, so V2 atoms keep their columns) + syslog (dovecot, HORDE) + exim
mainlog. Per-line labels name the step: nmap -> discovery, nikto -> reconnaissance, hydra -> credential_access,
upload -> initial_access, mail-curl/webshell -> execution. Attacks are fast: each tactic covers 1-17 windows per testbed
(webshell commands mostly leave traces only in the audit log, not used here).
1,495 atoms after masking e-mail recipients and queue ids; 53 shared with V2.

### Within V1.1 (LOTO over 4 testbeds, robust view, UA evasion, 10-min bags)
| Tag | rec | FP/day | stage precision | recon | discovery | initial_access | execution | credential_access |
|---|---|---|---|---|---|---|---|---|
| R1 (single atom) | 0.846 | 0.00 | 0.926 | 0.61 | 0.75 | 1.00 | 0.88 | 1.00 |
| R1+R2 (same host) | 0.779 | 0.03 | 1.000 | 0.61 | 0.75 | 1.00 | 0.62 | 0.92 |

* Correlation does not add recall here (−0.067; 2/0 testbeds favour R1; with 4 testbeds no Wilcoxon test can reach
  p < 0.125). It raises precision: credential access R1 = `HORDE PHP ERROR: Cannot modify header information`
  (stage precision 0.43-0.83, it also fires on benign errors) versus R2 = that error followed by `POST /login 2xx`
  on the same host (1.00 on 4/4).
* Learned rules are readable attack semantics: hydra = Horde PHP error -> POST to login; webshell = `HEAD /x.php` ->
  `POST /x.php`.
* The chosen execution R2 overfits (onion: 0): with 3 training testbeds and 1-2 positive windows each, "R2 must beat
  R1 on training F1" is too weak a guard.

### Cross-dataset transfer (learn on all 8 V2 testbeds, apply unchanged to V1.1)
Zero recall for every tactic, for R1 and R1+R2 alike. The V2 rules use WordPress/php7 and CPU atoms that do not exist
on the V1.1 servers, and the same tactic is implemented differently (V2 credential access = offline cracking with CPU
load; V1.1 = online hydra brute force). Synthesised policies are environment-specific: they transfer across testbeds of
one environment family (LOTO), not across scenarios, so the claim must be "cheap re-synthesis from weak labels"
(3.6 s per tactic), not "one policy for all".

### MIL on V1.1 (same atoms, threshold calibrated on training bags)
| Method | rec | FP/day (mean / max) | stage precision |
|---|---|---|---|
| Rules R1 | 0.846 | 0.00 / 0.0 | 0.93 |
| Rules R1+R2 | 0.779 | 0.03 / 0.5 | 1.00 |
| MIL, 0.5% negative bags | 0.717 | 0.83 / 3.4 | 0.44 |
| MIL, 0% negative bags | 0.681 | 0.01 / 0.2 | 0.90 |
| Transfer V2 -> V1.1: rules | 0.000 | 0.00 | – |
| Transfer V2 -> V1.1: MIL (0%) | 0.173 (recon 0.86, rest 0) | 0.00 | 0.83 |

MIL misses discovery entirely (nmap leaves 1 window) and at matched alert rate is below both rule variants (not
significant with 4 testbeds). In cross-dataset transfer MIL keeps reconnaissance (0.86): a weighted sum over many
4xx/scanner atoms generalises from dirb/wpscan to nikto where a single-atom rule cannot. This is the one place the
opaque model is better, and it points to a rule-language extension (counting / disjunction over atom classes).
