#!/bin/bash
# Main table: all methods, leave-one-testbed-out, 3 seeds.
cd "$(dirname "$0")/.." && . /home/user/.venv/bin/activate
OUT=runs/main.jsonl
(python -m kcweak.train --method sup --seeds 0 1 2 --out $OUT --tag main;
 python -m kcweak.train --method mil_max --seeds 0 1 2 --out $OUT --tag main;
 python -m kcweak.train --method mil_nor --seeds 0 1 2 --out $OUT --tag main) > runs/main_baselines.log 2>&1 &
python -m kcweak.train --method nesy --seeds 0 1 2 --out $OUT --tag main > runs/main_nesy.log 2>&1
wait
tail -n 3 runs/main_baselines.log runs/main_nesy.log
