#!/bin/bash
# ATLASv2 label sensitivity: training labels perturbed (test labels as annotated); rules LOSO + family-out,
# linear MIL family-out
cd "$(dirname "$0")/.."
export NESY_DS=atlas2 NESY_GEN=size NESY_NS=1,2,3,5,10,20 NESY_SEM=hand OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for L in dil1 dil2 shift2 drop30; do
  NESY_LABEL=$L python -m nesyrule.post --out runs/nesy/atlas2_hand_$L.jsonl > runs/nesy/atlas2_hand_$L.log 2>&1
  NESY_LABEL=$L NESY_FAMILY=1 python -m nesyrule.post --out runs/nesy/atlas2_fam_hand_$L.jsonl > runs/nesy/atlas2_fam_hand_$L.log 2>&1
done
for L in dil2 drop30; do
  NESY_LABEL=$L NESY_FAMILY=1 python -m nesyrule.mil_post --out runs/nesy/atlas2_fam_mil_$L.jsonl > runs/nesy/atlas2_fam_mil_$L.log 2>&1
done
echo done
