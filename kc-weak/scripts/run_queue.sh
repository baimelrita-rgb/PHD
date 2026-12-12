#!/bin/bash
# Resumable queue for steps 1-3, ordered by decision value. Safe to re-run after a restart:
# kcweak.train skips (method, tag, test, seed) already present in the output file.
cd "$(dirname "$0")/.." && . /home/user/.venv/bin/activate
T="python -m kcweak.train"
# A. label-efficiency at 5% (cheap, decisive)
$T --method mil_max --seed_frac 0.05 --seeds 0 1 2 --out runs/seed.jsonl --tag seed0.05 >> runs/seed_mil.log 2>&1 &
$T --method nesy    --seed_frac 0.05 --seeds 0 1 2 --out runs/seed.jsonl --tag seed0.05 >> runs/seed_nesy.log 2>&1; wait
# B. NeSy L=10 on all testbeds, seed 0 first (MIL L=10 is complete)
$T --method nesy --bag_len 10 --seeds 0 --out runs/bagsize.jsonl --tag bag10 >> runs/bagsize_nesy.log 2>&1
# C. host-level rules
$T --data data/windows_v2 --hosts --method mil_max --seeds 0 1 2 --out runs/hosts.jsonl --tag hosts >> runs/hosts_base.log 2>&1 &
$T --data data/windows_v2 --hosts --method nesy    --seeds 0 1 2 --out runs/hosts.jsonl --tag hosts >> runs/hosts_nesy.log 2>&1; wait
# D. the rest
for F in 0.01 0.1; do
  $T --method mil_max --seed_frac $F --seeds 0 1 2 --out runs/seed.jsonl --tag seed$F >> runs/seed_mil.log 2>&1 &
  $T --method nesy    --seed_frac $F --seeds 0 1 2 --out runs/seed.jsonl --tag seed$F >> runs/seed_nesy.log 2>&1; wait
done
$T --data data/windows_v2 --hosts --method sup --seeds 0 1 2 --out runs/hosts.jsonl --tag hosts >> runs/hosts_base.log 2>&1 &
$T --method nesy --bag_len 30 --seeds 0 1 2 --out runs/bagsize.jsonl --tag bag30 >> runs/bagsize_nesy.log 2>&1; wait
$T --method mil_max --bag_len 120 --seeds 0 1 2 --out runs/bagsize.jsonl --tag bag120 >> runs/bagsize_mil.log 2>&1 &
$T --method nesy    --bag_len 120 --seeds 0 1 2 --out runs/bagsize.jsonl --tag bag120 >> runs/bagsize_nesy.log 2>&1; wait
$T --method nesy --bag_len 10 --seeds 1 2 --out runs/bagsize.jsonl --tag bag10 >> runs/bagsize_nesy.log 2>&1
echo all_done
