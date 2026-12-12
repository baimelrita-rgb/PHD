#!/bin/bash
# Step 1: weak-label granularity sweep (bag length in minutes). L=60 comes from runs/main.jsonl.
cd "$(dirname "$0")/.." && . /home/user/.venv/bin/activate
OUT=runs/bagsize.jsonl
for L in 10 30 120; do
  python -m kcweak.train --method mil_max --bag_len $L --seeds 0 1 2 --out $OUT --tag bag$L >> runs/bagsize_mil.log 2>&1 &
  python -m kcweak.train --method nesy    --bag_len $L --seeds 0 1 2 --out $OUT --tag bag$L >> runs/bagsize_nesy.log 2>&1
  wait
done
echo done
