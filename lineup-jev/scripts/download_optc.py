"""Extract PROCESS/CREATE events of DARPA OpTC (eCAR) by HTTP range requests, without full downloads.

Source: huggingface.co/datasets/equalNull/labelled-optc-sepDD (unofficial, undocumented parquet mirror of
DARPA's public-domain release; `is_malicious` was added by the mirror and is not an official label).
Hosts: every client named in the official red-team report + N_OTHER random other hosts (fixed seed).
Usage: download_optc.py [max_seconds]   (resumable: finished host-days are skipped)
"""
import io, json, random, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq, requests

ROOT = Path(__file__).resolve().parents[1] / "data/optc"
PARTS = ROOT / ".parts"
DAYS, N_OTHER, SEED, WORKERS = range(17, 26), 100, 20261229, 24
COLS = ["timestamp", "hostname", "principal", "pid", "ppid", "image_path", "parent_image_path", "command_line", "is_malicious"]
HF = "https://huggingface.co"
tl, NET = threading.local(), [0]

def get(url, **kw):
    s = getattr(tl, "s", None) or requests.Session(); tl.s = s
    for k in range(6):
        try:
            r = s.get(url, timeout=60, **kw)
            if r.status_code in (200, 206): return r
            if r.status_code not in (429, 500, 502, 503, 504): r.raise_for_status()
            time.sleep(float(r.headers.get("Retry-After", 2 ** k)))
        except (requests.ConnectionError, requests.Timeout): time.sleep(2 ** k)
    raise RuntimeError(f"giving up: {url[:120]}")

class Sparse(io.RawIOBase):
    """Read-only file view: resolves the CDN URL once, fetches merged byte ranges, serves reads from them."""
    def __init__(s, url, size):
        r = get(url, headers={"Range": f"bytes={max(0, size-262144)}-{size-1}"})
        s.url, s.size, s.p, s.blocks = r.url, size, 0, [(size - len(r.content), r.content)]
        NET[0] += len(r.content)
    def plan(s, md, cols, gap=131072):
        rs = []
        for g in range(md.num_row_groups):
            for i in range(md.num_columns):
                c = md.row_group(g).column(i)
                if c.path_in_schema in cols:
                    o = min(x for x in (c.dictionary_page_offset, c.data_page_offset) if x is not None and x > 0)
                    rs.append([o, o + c.total_compressed_size])
        rs.sort(); m = [rs[0]]
        for o, e in rs[1:]:
            if o - m[-1][1] <= gap: m[-1][1] = max(m[-1][1], e)
            else: m.append([o, e])
        for o, e in m: s.blocks.append((o, s._net(o, e)))
    def _net(s, o, e):
        b = get(s.url, headers={"Range": f"bytes={o}-{e-1}"}).content
        if len(b) != e - o: raise IOError(f"short read {len(b)} != {e-o}")
        NET[0] += len(b); return b
    def readable(s): return True
    def seekable(s): return True
    def tell(s): return s.p
    def seek(s, o, w=0): s.p = o if w == 0 else (s.p + o if w == 1 else s.size + o); return s.p
    def read(s, n=-1):
        e = s.size if n is None or n < 0 else min(s.p + n, s.size)
        if e <= s.p: return b""
        for o, b in s.blocks:
            if o <= s.p and e <= o + len(b): r = b[s.p - o:e - o]; break
        else: r = s._net(s.p, e)
        s.p = e; return r

def listing(day):
    url, out = f"{HF}/api/datasets/equalNull/labelled-optc-sep{day}/tree/main/data?limit=1000", {}
    while url:
        r = get(url)
        for f in r.json():
            m = re.search(r"sysclient(\d{4})\.parquet$", f["path"], re.I)
            if m: out.setdefault(m.group(1), []).append((f["path"], f["size"]))
        url = r.links.get("next", {}).get("url")
    return out

def fetch(job):
    day, host, files = job
    dst = PARTS / f"{day}_{host}.parquet"
    if dst.exists(): return "skip"
    if time.time() > DEADLINE: return "later"
    ts = []
    for path, size in files:
        u = f"{HF}/datasets/equalNull/labelled-optc-sep{day}/resolve/main/{path}"
        f = Sparse(u, size); want = ["object", "action"] + COLS
        f.plan(pq.ParquetFile(pa.PythonFile(f, mode="r")).metadata, set(want))
        t = pq.ParquetFile(pa.PythonFile(f, mode="r")).read(columns=want, use_threads=False)
        ts.append(t.filter(pc.and_(pc.equal(t["object"], "PROCESS"), pc.equal(t["action"], "CREATE"))).select(COLS))
    tmp = dst.with_suffix(".tmp"); pq.write_table(pa.concat_tables(ts), tmp, compression="zstd"); tmp.rename(dst)
    return "ok"

if __name__ == "__main__":
    DEADLINE = time.time() + (float(sys.argv[1]) if len(sys.argv) > 1 else 1e9)
    PARTS.mkdir(parents=True, exist_ok=True); man = ROOT / "selection.json"
    if man.exists(): sel = json.loads(man.read_text())
    else:
        with ThreadPoolExecutor(5) as ex: L = dict(zip(DAYS, ex.map(listing, DAYS)))
        report = (ROOT / "ground_truth/redteam_report.txt").read_text()
        named = sorted(set(re.findall(r"(?i)sys\s*cli(?:ent|net)\s*(\d{4})", report)))
        # eligible comparison hosts: present on every day from Sep 19 (earlier days cover fewer hosts)
        full = sorted(set.intersection(*(set(L[d]) for d in DAYS if d >= 19)) - set(named))
        other = sorted(random.Random(SEED).sample(full, N_OTHER))
        sel = {"seed": SEED, "report_hosts": named, "other_hosts": other, "hosts_per_day": {d: len(L[d]) for d in DAYS},
               "files": {f"{d}_{h}": L[d][h] for d in DAYS for h in named + other if h in L[d]}}
        man.write_text(json.dumps(sel, indent=1))
    jobs = [(int(k[:2]), k[3:], v) for k, v in sel["files"].items()]
    t0, c = time.time(), {}
    def safe(j):
        try: return fetch(j)
        except Exception as e: return "ERR " + str(e)[:150]
    with ThreadPoolExecutor(WORKERS) as ex:
        for r in ex.map(safe, jobs): c[r] = c.get(r, 0) + 1
    print(len(jobs), "host-days;", c, f"; {NET[0]/1e9:.2f} GB in {time.time()-t0:.0f}s")
