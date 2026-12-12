#!/bin/bash
# Step 2: label-efficiency curve (fraction of training bags that keep window labels).
# Step 3: host-level encoder + host-scoped KB (kb/preconditions_host.yaml).
cd "$(dirname "$0")/.." && . /home/user/.venv/bin/activate
while pgrep -f run_bagsize.sh > /dev/null; do sleep 60; done
for F in 0.01 0.05 0.1; do
  python -m kcweak.train --method mil_max --seed_frac $F --seeds 0 1 2 --out runs/seed.jsonl --tag seed$F >> runs/seed_mil.log 2>&1 &
  python -m kcweak.train --method nesy    --seed_frac $F --seeds 0 1 2 --out runs/seed.jsonl --tag seed$F >> runs/seed_nesy.log 2>&1
  wait
done
for M in sup mil_max; do
  python -m kcweak.train --data data/windows_v2 --hosts --method $M --seeds 0 1 2 --out runs/hosts.jsonl --tag hosts >> runs/hosts_base.log 2>&1
done &
python -m kcweak.train --data data/windows_v2 --hosts --method nesy --seeds 0 1 2 --out runs/hosts.jsonl --tag hosts >> runs/hosts_nesy.log 2>&1
wait
echo done
