"""Neural perception: embed every atom of the current vocabulary with a pretrained sentence encoder.

Atoms are rendered as short English phrases (placeholders spelled out), encoded with BGE-small-en-v1.5 (384-d,
L2-normalised, via fastembed/ONNX), and clustered (k-means, several K) into semantic classes. Clustering uses only
atom text, never labels, and runs over the union vocabulary (source + target), so it is label-free transductive.
Writes data/atoms_<DS>/emb.npy and sem_K.npy (cluster id per atom).
Usage: NESY_DS=v1x python -m nesyrule.embed
"""
from __future__ import annotations
import os, re, pickle
import numpy as np

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = "BAAI/bge-small-en-v1.5"
KS = (16, 32, 64, 128)
SRC = {"http_access": "web server access log", "http_error": "web server error log", "auth": "linux auth log",
       "syslog": "syslog", "mail": "mail server log", "audit": "process execution", "audit_web": "linux audit event",
       "audit_share": "linux audit event", "dns": "dns query", "vpn": "vpn log", "cpu": "cpu load", "ids": "network ids alert"}
USERS = {"www": "web server user www-data", "root": "root user", "sys": "system user", "user": "regular user"}


def render(name: str) -> str:
    src, _, body = name.partition(":")
    if src == "audit" and body.startswith("exec "):
        t = body.split(" ", 3)
        par, img = t[2].split(">", 1) if len(t) > 2 and ">" in t[2] else ("?", t[-1])
        args = t[3] if len(t) > 3 else ""
        par = "unknown parent" if par == "?" else par
        return f"process {img} {args} started by {USERS.get(t[1], t[1])} from parent {par}".strip()
    if src in ("h1", "h2"):  # ATLASv2 EDR atoms (host omitted: same semantics on both hosts)
        return render_edr(body)
    if src == "http_access":
        m = re.match(r"(\S+) (\S+) (\d)xx(?: ua=(\S+))?", body)
        if m:
            st = {"2": "success", "3": "redirect", "4": "client error not found or denied", "5": "server error"}.get(m.group(3), "")
            path = m.group(2).replace("/d", "path depth ").replace("*", "any path")
            return f"web request {m.group(1)} {path} status {m.group(3)}xx {st}" + (f" user agent {m.group(4)}" if m.group(4) not in (None, "*") else "")
    s = body.replace("<ip>", "IP address").replace("<path>", "file path").replace("<u>", "user").replace("<e>", "email address")
    s = s.replace("<hex>", "hex value").replace("<dom>", "domain").replace("<r>", "recipient").replace("<id>", "id")
    return f"{SRC.get(src, src)}: {s}"


def _loc(x):
    if "\\*." in x:
        d, e = x.split("\\*.", 1)
        return f"a .{e} file in the {d.replace(chr(92), ' ')} folder"
    return x


def render_edr(body):
    t = body.split(" ")
    k = t[0]
    if k == "proc" and len(t) >= 3 and ">" in t[2]:
        par, img = t[2].split(">", 1)
        a = " ".join(t[3:])
        return f"windows process {_loc(img)} {a} started by {_loc(par)} as {t[1]} user".replace("  ", " ")
    if k == "net" and len(t) >= 5:
        return f"windows network connection by {_loc(t[1])} {'inbound' if t[2] == 'in' else 'outbound'} {t[3]} port {t[4]}"
    if k == "file" and len(t) >= 4:
        return f"windows file {t[2]} by {_loc(t[1])}: {_loc(t[3])}"
    if k == "reg" and len(t) >= 4:
        return f"windows registry {t[2]} by {_loc(t[1])} key {' '.join(t[3:])}"
    if k == "xproc" and len(t) >= 4:
        return f"windows process {_loc(t[1])} {t[2]} on process {_loc(t[3])}"
    if k == "mod" and len(t) >= 3:
        return f"windows process {_loc(t[1])} loads module {_loc(t[2])}"
    if k == "script":
        return f"windows process {_loc(t[1])} loads a script"
    return "windows endpoint event " + body


_ENC = []


def encode(texts):
    from fastembed import TextEmbedding
    if not _ENC:
        _ENC.append(TextEmbedding(MODEL, cache_dir=os.path.join(ROOT, "data", "fe_cache")))
    E = np.array(list(_ENC[0].embed(texts, batch_size=256)), np.float32)
    return E / np.linalg.norm(E, axis=1, keepdims=True)


def embeddings(names, atoms_dir):
    """embeddings for the (possibly extended) vocabulary: stored rows + on-the-fly encoding of added names."""
    E = np.load(f"{atoms_dir}/emb.npy")
    if len(names) > len(E):
        E = np.vstack([E, encode([render(n) for n in names[len(E):]])])
    return E


def sem_labels(names, K, atoms_dir):
    """semantic class per atom: stored k-means ids; added names go to the nearest centroid."""
    lab = np.load(f"{atoms_dir}/sem_{K}.npy")
    if len(names) == len(lab):
        return lab
    E = embeddings(names, atoms_dir)
    C = np.stack([E[:len(lab)][lab == k].mean(0) for k in range(K)])
    return np.concatenate([lab, np.argmax(E[len(lab):] @ C.T, 1)]).astype(np.int32)


def main():
    from fastembed import TextEmbedding
    from sklearn.cluster import KMeans
    from . import search as S
    out = S.ATOMS
    texts = [render(n) for n in S.NAMES]
    m = TextEmbedding(MODEL, cache_dir=os.path.join(ROOT, "data", "fe_cache"))
    E = np.array(list(m.embed(texts, batch_size=256)), np.float32)
    E /= np.linalg.norm(E, axis=1, keepdims=True)
    np.save(f"{out}/emb.npy", E)
    for K in KS:
        lab = KMeans(K, n_init=4, random_state=0).fit_predict(E)
        np.save(f"{out}/sem_{K}.npy", lab.astype(np.int32))
    print(out, E.shape, "examples:", texts[:2], texts[-2:])


if __name__ == "__main__":
    main()


def soft_map(names, atoms_dir, theta):
    """Neural soft unification: (V x V) 0/1 matrix sending event atom i to every atom j of the same source with
    cos(e_i, e_j) >= theta (theta = 1 -> exact symbolic matching). A rule atom j then fires on any similar event."""
    from scipy import sparse
    E = embeddings(names, atoms_dir)
    src = np.array([n.split(":", 1)[0] for n in names])
    rows, cols = [], []
    for s in np.unique(src):
        ix = np.where(src == s)[0]
        Sim = E[ix] @ E[ix].T
        r, c = np.where(Sim >= theta - 1e-6)
        rows.append(ix[r]); cols.append(ix[c])
    rows, cols = np.concatenate(rows), np.concatenate(cols)
    return sparse.csr_matrix((np.ones(len(rows), np.float32), (rows, cols)), shape=(len(names),) * 2)
