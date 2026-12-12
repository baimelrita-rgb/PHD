# kc-weak: kill-chain stage detection from scenario-level (weak) labels

Neuro-symbolic detection of ATT&CK tactics in host and network logs, trained only with
"this time span contains tactics {X, Y, Z}" labels. An ATT&CK-derived knowledge base of
tactic preconditions is applied through differentiable reasoning in [Scallop](https://github.com/scallop-lang/scallop).

## Layout

| path | content |
|---|---|
| `scripts/fetch_ait.py` | fetches only the needed files of AIT-LDS V2 from Zenodo (HTTP range reads, ~1 GB instead of ~130 GB) |
| `kb/tactic_map.yaml` | AIT-LDS line labels → ATT&CK tactic / technique |
| `kb/preconditions.yaml` | KB v0: tactic preconditions with rationale |
| `kcweak/parse.py` | log parsers (dnsmasq, OpenVPN, Apache access/error, auth, auditd ×2, metricbeat CPU) |
| `kcweak/features.py` | 60 s windows, per-source counts + line statistics + hashed template tokens |
| `kcweak/data.py` | loading, normalisation, weakly-labelled bags (+ oracle history) |
| `kcweak/models.py` | encoder, MIL pooling, Scallop head, max-product logic filter |
| `kcweak/train.py` | leave-one-testbed-out training/evaluation for all methods |
| `kcweak/report.py` | result tables |

## Setup

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install torch remotezip pandas numpy pyyaml scikit-learn maturin
# scallopy is not on PyPI: build from source (Rust nightly), with the patch in scripts/
git clone https://github.com/scallop-lang/scallop && cd scallop && rustup override set nightly
git apply ../scripts/scallopy_iter.patch   # adds __iter__ to the collection iterator (pyo3 / Python 3.13)
maturin build --release --manifest-path etc/scallopy/Cargo.toml --out wheels && pip install wheels/*.whl
```

Scallop is run with `dispatch="serial"` because the parallel dispatcher panics under Python 3.13.

## Data

```bash
python scripts/fetch_ait.py --out data/raw
ls data/raw | xargs -P 4 -I{} python -m kcweak.features data/raw/{} data/windows
```

Notes on AIT-LDS V2 found while building the pipeline:
* The multi-step attack (VPN foothold → scans → WordPress web shell → password cracking → su/sudo)
  lasts ~1.5 h on the last day of each testbed.
* DNS exfiltration (`dnsteal`) runs in the background for almost the whole observation period of
  7 testbeds (not in `shaw`), independent of the multi-step chain. Its KB rule therefore has no
  in-window precondition, and it is excluded from the macro attack scores.
* Password cracking is labelled only in the intranet server's metricbeat CPU log
  (none in `wheeler`).

## Experiments

```bash
python -m kcweak.train --method nesy --seeds 0 1 2 --out runs/main.jsonl   # sup | mil_max | mil_nor | nesy
python -m kcweak.report runs/main.jsonl
```

Options for the planned studies: `--bag_len` (weak-label granularity), `--seed_frac`
(label-efficiency curve), `--kb_drop` / `--kb_corrupt` (KB robustness), `--train_history`.
Evaluation always reports the raw encoder and the logic filter with oracle vs. predicted history.
