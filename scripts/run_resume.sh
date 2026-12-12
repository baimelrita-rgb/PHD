#!/bin/bash
# Steps 1-3, sized for a 4-core CPU. NeSy at L=10 is limited to the 3 testbeds already run (~8 min/run).
# Resume after a container restart: NeSy L=30 had only fox done; MIL L=30 complete.
cd "$(dirname "$0")/.." && . /home/user/.venv/bin/activate
python -m kcweak.train --method nesy --bag_len 30 --test harrison russellmitchell santos shaw wardbeck wheeler wilson --seeds 0 1 2 --out runs/bagsize.jsonl --tag bag30 >> runs/bagsize_nesy.log 2>&1
for L in 120; do
  python -m kcweak.train --method mil_max --bag_len $L --seeds 0 1 2 --out runs/bagsize.jsonl --tag bag$L >> runs/bagsize_mil.log 2>&1 &
  python -m kcweak.train --method nesy    --bag_len $L --seeds 0 1 2 --out runs/bagsize.jsonl --tag bag$L >> runs/bagsize_nesy.log 2>&1
  wait
done
echo bagsize_done
for F in 0.01 0.05 0.1; do
  python -m kcweak.train --method mil_max --seed_frac $F --seeds 0 1 2 --out runs/seed.jsonl --tag seed$F >> runs/seed_mil.log 2>&1 &
  python -m kcweak.train --method nesy    --seed_frac $F --seeds 0 1 2 --out runs/seed.jsonl --tag seed$F >> runs/seed_nesy.log 2>&1
  wait
done
echo seed_done
for M in sup mil_max; do
  python -m kcweak.train --data data/windows_v2 --hosts --method $M --seeds 0 1 2 --out runs/hosts.jsonl --tag hosts >> runs/hosts_base.log 2>&1
done &
python -m kcweak.train --data data/windows_v2 --hosts --method nesy --seeds 0 1 2 --out runs/hosts.jsonl --tag hosts >> runs/hosts_nesy.log 2>&1
wait
echo all_done
