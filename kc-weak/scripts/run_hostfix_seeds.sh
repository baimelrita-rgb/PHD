#!/bin/bash
# Step 2: seeds 3-4 for the host model with the label-derived observability mask (resumable).
cd "$(dirname "$0")/.." && . /home/user/.venv/bin/activate
A="--data data/windows_v2 --hosts --host_sep --host_mask --seeds 3 4 --out runs/hostfix.jsonl --tag hostfix"
python -m kcweak.train $A --method mil_max >> runs/hostfix_mil.log 2>&1 &
python -m kcweak.train $A --method nesy >> runs/hostfix_nesy.log 2>&1
wait
echo all_done
