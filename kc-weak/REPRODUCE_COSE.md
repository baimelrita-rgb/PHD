# Reproducing *NeSy-Policy* (Computers & Security submission, `paper_cose/`)

All numbers in the paper come from the JSONL files in `runs/nesy/` and the statistics files in `runs/`;
every table row names its run file and tag below. A 4-core CPU machine suffices (no GPU).

## 1. Environment
```bash
python3.13 -m venv .venv && . .venv/bin/activate && pip install -r requirements-nesy.txt
```

## 2. Data (public)
| dataset | source | preparation |
|---|---|---|
| AIT-LDS V2 (8 testbeds) | Zenodo 10.5281/zenodo.5789064 | `python scripts/fetch_ait.py`; `python -m nesyrule.events`; `python -m nesyrule.atoms` |
| AIT-LDS V1.1 (+audit) | Zenodo 10.5281/zenodo.4264796 | `python -m nesyrule.ait_v1`; `python -m nesyrule.ait_v1_ext` |
| ATLASv2 | Riddle et al. 2023 (`atlasv2.tar.gz`); REAPr labels | extract to `data/atlasv2/`; `python -m nesyrule.atlas2` (writes `data/atoms_atlas2/`, incl. `folds.json`) |
| SigmaHQ | github.com/SigmaHQ/sigma, commit 9860d0e | `git clone https://github.com/SigmaHQ/sigma data/sigmahq/sigma && git -C data/sigmahq/sigma checkout 9860d0e` |

Neural classes: `python -m nesyrule.embed` (BGE-small-en-v1.5 via fastembed, k-means K = 16/32/64/128, seed 0).

## 3. Experiments
| paper item | command |
|---|---|
| Tables 2–4 (AIT, rules vs MIL, ablation) | `scripts/run_main.sh`, `python -m nesyrule.pooled` |
| Table 5 (neural classes) | `scripts/run_learn.sh`, `scripts/run_learn_v2.sh` |
| ATLASv2 rules / linear MIL (LOSO, leave-family-out) | `scripts/run_atlas2.sh` |
| ATLASv2 attention-MIL / boosted trees | `NESY_DS=atlas2 [NESY_FAMILY=1] python -m nesyrule.mil2 --model att\|gbt --out ...` |
| ATLASv2 SigmaHQ baseline | `NESY_DS=atlas2 python -m nesyrule.sigmahq --out runs/nesy/atlas2_sigmahq.jsonl` |
| AIT-LDS V2 SigmaHQ baseline | `NESY_DS=ait python -m nesyrule.sigmahq_ait` → `runs/nesy/ait_sigmahq.jsonl`, `runs/pooled_stats_ait_sigmahq.txt` |
| ATLASv2 Carbon Black alerts | `NESY_DS=atlas2 python -m nesyrule.cbc_alerts --out runs/nesy/atlas2_cbc.jsonl` |
| ATLASv2 label sensitivity | `scripts/run_atlas2_labels.sh` (`NESY_LABEL=dil1\|dil2\|shift2\|drop30`, training labels only) |
| Recall vs alert-rate curve | `NESY_BETA=0.005\|0.01\|0.05` with `nesyrule.post`; MIL budgets 0 / 0.5 / 2 % |
| Fig. 5 (recall vs alert rate) | `python -m nesyrule.curve_atlas` → `paper_cose/figs/atlas_curve.pdf` |
| ATLASv2 statistics (Wilcoxon, bootstrap, Holm) | `python -m nesyrule.pooled_atlas` → `runs/pooled_stats_atlas2.txt` |
| Sigma export + validation | `python -m nesyrule.export2` → `policy/*.yml` |
| SIEM conversion (Splunk SPL, ES\|QL, EQL, Lucene) | `python -m nesyrule.siem policy/*.yml` → `policy/siem/`, `runs/siem_conversion.txt` |

Environment knobs: `NESY_DS` (ait / v1x / atlas2), `NESY_SEM` (hand / semK / combinations), `NESY_GEN` (size),
`NESY_NS` (distinct-count thresholds), `NESY_FAMILY`, `NESY_LABEL`, `NESY_BETA`.

## 4. Determinism
Rule search is deterministic. k-means, MIL and bootstrap use seed 0; attention-MIL uses torch seed 0 on CPU with one
thread (`torch.set_num_threads(1)`). Learned detectors at the 0 % budget put their threshold on the single highest
negative-bag score, so their alert rate can move with floating-point summation order (thread count); recall does not.

## Learned rules combined with SigmaHQ (ATLASv2, Section "Learned rules and the library together")
```
export NESY_DS=atlas2 NESY_GEN=size NESY_NS=1,2,3,5,10,20 NESY_SEM=hand
NESY_DUMPF=runs/combo/rules_loso python -m nesyrule.post --out runs/combo/hand_loso.jsonl
NESY_FAMILY=1 NESY_DUMPF=runs/combo/rules_fam python -m nesyrule.post --out runs/combo/hand_fam.jsonl
NESY_DUMPF=runs/combo/sigmahq python -m nesyrule.sigmahq --out runs/combo/sigmahq.jsonl
python -m nesyrule.combo_atlas      # -> runs/combo_atlas2.txt
```
