#!/bin/bash
# Phase 3 v2: Scallop selector with a full-timeline temporal index (rec facts, D up to 60) and optional top-k symbolic verifier.
cd "$(dirname "$0")/.." && . /home/user/.venv/bin/activate
python -m nesyrule.learn --proposer contrast --selector scallop --verify 10 --tag P3v2_contrast_scallop_ver > runs/p3v2_csv.log 2>&1 &
python -m nesyrule.learn --proposer contrast --selector scallop             --tag P3v2_contrast_scallop     > runs/p3v2_cs.log 2>&1 &
wait
python -m nesyrule.learn --proposer neural   --selector scallop --verify 10 --tag P3v2_neural_scallop_ver   > runs/p3v2_nsv.log 2>&1
echo all_done
