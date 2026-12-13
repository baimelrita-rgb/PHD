"""Leave-one-testbed-out training and evaluation.

Methods (same encoder everywhere):
  sup        per-window supervision with fine labels (upper bound)
  mil_max    weak bag labels, max pooling
  mil_nor    weak bag labels, noisy-OR pooling
  nesy       weak bag labels through the Scallop program (KB preconditions + history)
Every method is evaluated raw (encoder output) and after the symbolic filter
(logic_filter) with oracle or predicted history.
"""
from __future__ import annotations
import argparse, json, os, random, time, warnings
import numpy as np
import torch
import torch.nn.functional as F
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

from .data import load, make_bags, Normalizer, TESTBEDS
from .models import (Encoder, NeSyHead, mil_pool, load_kb, logic_filter,
                     HostEncoder, NeSyHostHead, load_host_kb, host_logic_filter, load_observability)
from .features import HOSTS

warnings.filterwarnings("ignore")


def set_seed(s):
    random.seed(s); np.random.seed(s); torch.manual_seed(s)


def seq_probs(enc, X):
    enc.eval()
    with torch.no_grad():
        return torch.sigmoid(enc(torch.from_numpy(X)[None]))[0].numpy()


def run_logic(p, kb, Y, chunk, history, host=False):
    """Apply the logic filter chunk by chunk with oracle or predicted history.
    host=True: p is (W, H, T), Y is the per-host label tensor, kb is the host KB."""
    W, T = p.shape[0], p.shape[-1]
    v = np.zeros_like(p)
    cum_true = np.maximum.accumulate(Y, axis=0)
    pred_best = np.zeros(p.shape[1:])
    filt = host_logic_filter if host else logic_filter
    for s in range(0, W, chunk):
        if history == "oracle":
            h = cum_true[s - 1] if s > 0 else np.zeros(p.shape[1:])
        elif history == "predicted":
            h = pred_best
        else:
            h = np.zeros(p.shape[1:])
        v[s:s + chunk] = filt(p[s:s + chunk], kb, h)
        pred_best = np.maximum(pred_best, v[s:s + chunk].max(0))
    return v


def violation_rate(p, kb, thr=0.5):
    """Share of positive (t, w) predictions whose tactic has preconditions but none of them was
    predicted positive at any w' <= w (by the same model)."""
    pos = p >= thr
    seen = np.maximum.accumulate(pos, axis=0)
    tot = bad = 0
    for t, ps in kb.items():
        if not ps:
            continue
        idx = np.where(pos[:, t])[0]
        tot += len(idx)
        bad += sum(not any(seen[w, q] for q in ps) for w in idx)
    return bad / tot if tot else float("nan")


def window_metrics(p, Y, tactics, thr=0.5):
    out = {}
    for i, t in enumerate(tactics):
        if Y[:, i].sum() == 0:
            continue
        out[t] = dict(ap=float(average_precision_score(Y[:, i], p[:, i])),
                      f1=float(f1_score(Y[:, i], p[:, i] >= thr, zero_division=0)))
    attack = [t for t in out if t != "exfiltration"]
    out["macro_attack"] = dict(ap=float(np.mean([out[t]["ap"] for t in attack])),
                               f1=float(np.mean([out[t]["f1"] for t in attack])))
    return out


def bag_metrics(p, Y, length, tactics):
    """Bag-level (scenario-level) detection on the test timeline: bag score = max window prob."""
    bags = make_bags({"x": type("T", (), {"X": p, "Y": Y, "name": "x"})()}, length)
    S = np.stack([p[b.start:b.start + length].max(0) for b in bags])
    L = np.stack([b.label for b in bags])
    aucs = [roc_auc_score(L[:, i], S[:, i]) for i in range(len(tactics)) if 0 < L[:, i].sum() < len(L)]
    return float(np.mean(aucs)) if aucs else float("nan")


def train_fold(args, data, test_tb, seed):
    set_seed(seed)
    tactics = data[test_tb].tactics
    T = len(tactics)
    corrupt = [tuple(c.split(":")) for c in args.kb_corrupt]
    if args.hosts:
        hkb = load_host_kb(tactics, drop=args.kb_drop, corrupt=corrupt)
        kb = {t: [q for q, _ in ps] for t, ps in hkb.items()}  # tactic-level projection (violation rate)
    else:
        kb = load_kb(tactics, drop=args.kb_drop, corrupt=corrupt)
    train = {k: v for k, v in data.items() if k != test_tb}
    norm = Normalizer().fit([tb.X for tb in train.values()])
    Xn = {k: norm(v.X) for k, v in data.items()}
    bags = make_bags(train, args.bag_len, args.bag_stride)
    # seed labels: a fraction of training bags keeps window-level labels
    rng = np.random.default_rng(seed)
    seeded = set(rng.choice(len(bags), int(args.seed_frac * len(bags)), replace=False).tolist()) if args.seed_frac > 0 else set()

    if args.hosts:
        tb0 = data[test_tb]
        enc = HostEncoder(tb0.src_host, tb0.per_src, T, hid=args.hid, separate=args.host_sep)
        NH = enc.H
        head = NeSyHostHead(hkb, T, NH, args.bag_len, k=args.k, retain=args.retain) if args.method == "nesy" else None
        Yfine = {k: v.YH for k, v in data.items()}
        if args.host_mask:  # observability: tactic t can only be emitted on hosts that can show it
            if args.host_mask == "attack":  # KB v2, from ATT&CK data components (no labels)
                hmask = torch.from_numpy(load_observability(list(tactics), HOSTS))
            else:  # "labels": hosts where the tactic was ever labeled in the training testbeds
                hmask = torch.from_numpy((np.stack([v.YH.max(0) for v in train.values()]).max(0) > 0).astype(np.float32))
            enc.register_buffer("obs_mask", hmask)
            _fwd = enc.forward
            enc.forward = lambda x: _fwd(x) - 30.0 * (1 - enc.obs_mask)
    else:
        enc = Encoder(Xn[test_tb].shape[1], T, hid=args.hid)
        head = NeSyHead(kb, T, args.bag_len, k=args.k, retain=args.retain) if args.method == "nesy" else None
        Yfine = {k: v.Y for k, v in data.items()}
    opt = torch.optim.AdamW(enc.parameters(), lr=args.lr, weight_decay=1e-4)

    pos_w = torch.tensor(args.pos_weight)
    t0 = time.time()
    for ep in range(args.epochs):
        enc.train()
        order = rng.permutation(len(bags))
        tot = 0.0
        for i in range(0, len(order), args.bs):
            bb = [bags[j] for j in order[i:i + args.bs]]
            x = torch.from_numpy(np.stack([Xn[b.tb][b.start:b.start + b.length] for b in bb]))
            logits = enc(x)
            p = torch.sigmoid(logits)
            ylab = torch.from_numpy(np.stack([b.label for b in bb]))
            if args.method == "sup":
                yw = torch.from_numpy(np.stack([Yfine[b.tb][b.start:b.start + b.length] for b in bb]))
                loss = F.binary_cross_entropy_with_logits(logits, yw, pos_weight=pos_w)
            else:
                if args.method == "nesy":
                    hk = "hist_host" if args.hosts else "hist_oracle"
                    hist = np.stack([getattr(b, hk) for b in bb])
                    if args.train_history != "oracle":
                        hist = np.zeros_like(hist)
                    q = head(p, torch.from_numpy(hist.astype(np.float32)))
                else:
                    pw = p.flatten(1, 2) if args.hosts else p  # hosts: pool over windows x hosts
                    q = mil_pool(pw, args.method.split("_")[1].replace("nor", "noisyor"))
                q = q.clamp(1e-6, 1 - 1e-6)
                loss = -(pos_w * ylab * torch.log(q) + (1 - ylab) * torch.log(1 - q)).mean()
                sidx = [k for k, j in enumerate(order[i:i + args.bs]) if j in seeded]
                if sidx:
                    yw = torch.from_numpy(np.stack([Yfine[bb[k].tb][bb[k].start:bb[k].start + bb[k].length] for k in sidx]))
                    loss = loss + F.binary_cross_entropy_with_logits(logits[sidx], yw, pos_weight=pos_w)
            opt.zero_grad(); loss.backward(); opt.step()
            tot += loss.item() * len(bb)
        if args.verbose:
            print(f"  [{test_tb} s{seed}] ep{ep} loss={tot/len(bags):.4f} ({time.time()-t0:.0f}s)", flush=True)
    train_time = time.time() - t0

    # ---------------------------------------------------------------- evaluation
    tb = data[test_tb]
    t1 = time.time()
    ph = seq_probs(enc, Xn[test_tb])
    p = ph.max(1) if args.hosts else ph  # window-level score = max over hosts
    infer_time = time.time() - t1
    res = dict(test=test_tb, seed=seed, method=args.method, train_time=train_time, infer_time=infer_time)
    res["raw"] = dict(win=window_metrics(p, tb.Y, tactics), cvr=violation_rate(p, kb),
                      bag_auc=bag_metrics(p, tb.Y, args.bag_len, tactics))
    for hist in ("oracle", "predicted"):
        if args.hosts:
            v = run_logic(ph, hkb, tb.YH, args.bag_len, hist, host=True).max(1)
        else:
            v = run_logic(p, kb, tb.Y, args.bag_len, hist)
        res[f"logic_{hist}"] = dict(win=window_metrics(v, tb.Y, tactics), cvr=violation_rate(v, kb),
                                    bag_auc=bag_metrics(v, tb.Y, args.bag_len, tactics))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/windows")
    ap.add_argument("--method", default="nesy", choices=["sup", "mil_max", "mil_nor", "nesy"])
    ap.add_argument("--test", nargs="*", default=TESTBEDS)
    ap.add_argument("--seeds", type=int, nargs="*", default=[0])
    ap.add_argument("--bag_len", type=int, default=60)
    ap.add_argument("--bag_stride", type=int, default=None)
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--bs", type=int, default=32)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--hid", type=int, default=128)
    ap.add_argument("--pos_weight", type=float, default=5.0)
    ap.add_argument("--k", type=int, default=3)
    ap.add_argument("--retain", type=int, default=64)
    ap.add_argument("--train_history", default="oracle", choices=["oracle", "none"])
    ap.add_argument("--seed_frac", type=float, default=0.0)
    ap.add_argument("--hosts", action="store_true", help="host-level encoder + host-scoped KB (needs data/windows_v2)")
    ap.add_argument("--host_sep", action="store_true", help="hosts: separate input projection per host")
    ap.add_argument("--host_mask", nargs="?", const="labels", default=None, choices=["labels", "attack"], help="hosts: mask tactics on hosts never labeled with them in training")
    ap.add_argument("--kb_drop", nargs="*", default=[])
    ap.add_argument("--kb_corrupt", nargs="*", default=[], help="tactic:wrong_precondition")
    ap.add_argument("--out", default="runs/results.jsonl")
    ap.add_argument("--tag", default="")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    torch.set_num_threads(max(1, os.cpu_count() // 2))
    data = load(args.data)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    done = set()  # resumable: skip (method, tag, test, seed) already in --out
    if os.path.exists(args.out):
        for line in open(args.out):
            q = json.loads(line)
            done.add((q["method"], q.get("tag", ""), q["test"], q["seed"]))
    for test_tb in args.test:
        for seed in args.seeds:
            if (args.method, args.tag, test_tb, seed) in done:
                continue
            r = train_fold(args, data, test_tb, seed)
            r["tag"], r["args"] = args.tag, vars(args)
            with open(args.out, "a") as fh:
                fh.write(json.dumps(r) + "\n")
            print(f"{args.method:8s} {test_tb:16s} s{seed} "
                  f"rawAP={r['raw']['win']['macro_attack']['ap']:.3f} rawF1={r['raw']['win']['macro_attack']['f1']:.3f} "
                  f"logicPredAP={r['logic_predicted']['win']['macro_attack']['ap']:.3f} "
                  f"CVR={r['raw']['cvr']:.3f} bagAUC={r['raw']['bag_auc']:.3f} ({r['train_time']:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
