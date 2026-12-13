#!/bin/bash
# Step 3 rerun: host-level encoder with per-host input projections + observability mask. Resumable.
cd "$(dirname "$0")/.." && . /home/user/.venv/bin/activate
A="--data data/windows_v2 --hosts --host_sep --host_mask --seeds 0 1 2 --out runs/hostfix.jsonl --tag hostfix"
python -m kcweak.train $A --method mil_max >> runs/hostfix_mil.log 2>&1 &
python -m kcweak.train $A --method nesy >> runs/hostfix_nesy.log 2>&1
wait
echo all_done
