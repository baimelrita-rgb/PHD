#!/bin/bash
# second wave: FP-budget sweep for rules; attention/boosted MIL in leave-family-out and on AIT V2 / V1.1
cd "$(dirname "$0")/.."
while pgrep -f run_atlas2_labels.sh >/dev/null; do sleep 30; done
export NESY_DS=atlas2 NESY_GEN=size NESY_NS=1,2,3,5,10,20 NESY_SEM=hand
for B in 0.005 0.01 0.05; do
  NESY_FAMILY=1 NESY_BETA=$B python -m nesyrule.post --out runs/nesy/atlas2_fam_hand_b$B.jsonl > runs/nesy/atlas2_fam_hand_b$B.log 2>&1 &
  NESY_BETA=$B python -m nesyrule.post --out runs/nesy/atlas2_hand_b$B.jsonl > runs/nesy/atlas2_hand_b$B.log 2>&1
  wait
done
while pgrep -f "nesyrule.mil2" >/dev/null; do sleep 30; done
NESY_FAMILY=1 python -m nesyrule.mil2 --model att --out runs/nesy/atlas2_fam_att.jsonl > runs/nesy/atlas2_fam_att.log 2>&1 &
NESY_FAMILY=1 python -m nesyrule.mil2 --model gbt --out runs/nesy/atlas2_fam_gbt.jsonl > runs/nesy/atlas2_fam_gbt.log 2>&1
wait
echo done
