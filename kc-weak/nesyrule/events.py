"""Phase 1a: parse each testbed once into a compact event table (cached)."""
from __future__ import annotations
import os, sys, pickle
import numpy as np
from multiprocessing import Pool
from kcweak.parse import parse_testbed, template, SOURCES
from kcweak.features import SRC_HOST, HOSTS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW, OUT = os.path.join(ROOT, "data", "raw"), os.path.join(ROOT, "data", "events")
TESTBEDS = ["fox", "harrison", "russellmitchell", "santos", "shaw", "wardbeck", "wheeler", "wilson"]
DATASET = os.environ.get("NESY_DS", "ait")
if DATASET == "uwf":
    TESTBEDS = ["wk0720", "wk0727", "wk0803", "wk0810"]
elif DATASET == "atlas2":
    TESTBEDS = ["s1", "s2", "s3", "s4", "m1", "m2", "m3", "m4", "m5", "m6"]
elif DATASET.startswith("v1"):
    TESTBEDS = ["cup", "insect", "onion", "spiral"]


def build(tb):
    ev = parse_testbed(os.path.join(RAW, tb))
    d = dict(ts=np.array([e.ts for e in ev]), src=np.array([e.source for e in ev], np.int8),
             tac=np.array([e.tactics for e in ev], np.int16), mal=np.array([e.malicious for e in ev]),
             tpl=[template(e.text) for e in ev], text=[e.text for e in ev])
    with open(os.path.join(OUT, f"{tb}.pkl"), "wb") as fh:
        pickle.dump(d, fh)
    return tb, len(ev), int(d["mal"].sum())


def load(tb):
    with open(os.path.join(OUT, f"{tb}.pkl"), "rb") as fh:
        return pickle.load(fh)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    with Pool(4) as p:
        for r in p.imap_unordered(build, sys.argv[1:] or TESTBEDS):
            print(*r, flush=True)
