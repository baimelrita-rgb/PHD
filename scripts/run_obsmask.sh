#!/bin/bash
# KB v2: host encoder + observability mask from ATT&CK data components (no labels). Resumable.
cd "$(dirname "$0")/.." && . /home/user/.venv/bin/activate
A="--data data/windows_v2 --hosts --host_sep --host_mask attack --seeds 0 1 2 --out runs/obsmask.jsonl --tag obsmask"
python -m kcweak.train $A --method mil_max >> runs/obsmask_mil.log 2>&1 &
python -m kcweak.train $A --method nesy >> runs/obsmask_nesy.log 2>&1
wait
echo all_done
