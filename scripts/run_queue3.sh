#!/bin/bash
# third wave: tactic-agnostic scoring for linear MIL (after the earlier queues finish)
cd "$(dirname "$0")/.."
while pgrep -f "run_atlas2_labels.sh|nesyrule.mil2" >/dev/null; do sleep 60; done
export NESY_DS=atlas2 OMP_NUM_THREADS=2
python -m nesyrule.mil_post --out runs/nesy/atlas2_mil_any.jsonl > runs/nesy/atlas2_mil_any.log 2>&1 &
NESY_FAMILY=1 python -m nesyrule.mil_post --out runs/nesy/atlas2_fam_mil_any.jsonl > runs/nesy/atlas2_fam_mil_any.log 2>&1
wait; echo done
