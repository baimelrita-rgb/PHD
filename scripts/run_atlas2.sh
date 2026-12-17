#!/bin/bash
# ATLASv2 (third dataset): a-priori configuration (size preference, distinct counts 1..20), LOSO and leave-family-out
cd "$(dirname "$0")/.."
export NESY_DS=atlas2 NESY_GEN=size NESY_NS=1,2,3,5,10,20
run() { echo "== $1"; env $2 python -m nesyrule.$3 --out runs/nesy/$1.jsonl > runs/nesy/$1.log 2>&1; }
rm -f runs/nesy/atlas2_*.jsonl
run atlas2_hand "NESY_SEM=hand" post &
run atlas2_semall "NESY_SEM=sem16+sem32+sem64+sem128" post &
run atlas2_mil "NESY_SEM=hand" mil_post &
wait
run atlas2_fam_hand "NESY_SEM=hand NESY_FAMILY=1" post &
run atlas2_fam_semall "NESY_SEM=sem16+sem32+sem64+sem128 NESY_FAMILY=1" post &
run atlas2_fam_mil "NESY_FAMILY=1" mil_post &
wait
echo done
