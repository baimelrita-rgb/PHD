#!/bin/bash
# Phase 3: 2x2 ablation, proposer {neural, contrast} x selector {scallop, search}; robust atoms, UA-evaded test, bags of 10 min.
cd "$(dirname "$0")/.." && . /home/user/.venv/bin/activate
python -m nesyrule.learn --proposer neural   --selector search  --tag P3_neural_search   > runs/p3_ns.log 2>&1 &
python -m nesyrule.learn --proposer contrast --selector search  --K 15 --tag P3_contrast_search > runs/p3_cs.log 2>&1
wait
python -m nesyrule.learn --proposer neural   --selector scallop --tag P3_neural_scallop  > runs/p3_nsc.log 2>&1 &
python -m nesyrule.learn --proposer contrast --selector scallop --tag P3_contrast_scallop > runs/p3_csc.log 2>&1
wait
echo all_done
