"""Merge host-day parts into one parquet per day, then report coverage and label quality."""
import hashlib, json, re
from pathlib import Path
import duckdb
R = Path(__file__).resolve().parents[1] / "data/optc"; out = R / "process_create"
sel = json.loads((R / "selection.json").read_text())
miss = [k for k in sel["files"] if not (R / ".parts" / f"{k}.parquet").exists()]
assert not miss, f"{len(miss)} host-days missing, e.g. {miss[:5]}"
c = duckdb.connect(); c.execute("set timezone='UTC'")
for d in sorted({k[:2] for k in sel["files"]}):
    c.execute(f"""copy (select strptime(regexp_replace(regexp_replace(timestamp,'(T\\d\\d:\\d\\d:\\d\\d)([+-]|Z)','\\1.0\\2'),'Z$','+00:00'),'%Y-%m-%dT%H:%M:%S.%g%z') ts,
      regexp_extract(hostname,'(\\d{{4}})',1) host, principal, pid, ppid, image_path, parent_image_path, command_line, is_malicious
      from '{R}/.parts/{d}_*.parquet' order by host, ts) to '{out}/2019-09-{d}.parquet' (format parquet, compression zstd, compression_level 12)""")
V = f"'{out}/*.parquet'"
q = lambda s: c.execute(s).fetchall()
rep = {"rows": q(f"select count(*) from {V}")[0][0], "null_ts_host_cmd": q(f"select count(*)-count(ts),count(*)-count(nullif(host,'')),count(*)-count(command_line) from {V}")[0],
 "exact_duplicate_rows": q(f"select count(*)-(select count(*) from (select distinct * from {V})) from {V}")[0][0],
 "distinct_command_lines": q(f"select count(distinct command_line) from {V}")[0][0],
 "per_day": [dict(zip(("day_file","hosts","rows","malicious_rows","malicious_hosts","first","last"), map(str, r))) for r in q(f"select right(filename,18),count(distinct host),count(*),sum(is_malicious),count(distinct host) filter(is_malicious=1),min(ts),max(ts) from read_parquet({V},filename=true) group by 1 order by 1")]}
named = set(sel["report_hosts"]); mal = {r[0]: r[1] for r in q(f"select host,count(*) from {V} where is_malicious=1 group by 1")}
rep["report_hosts_with_malicious_rows"] = {h: mal[h] for h in sorted(named & set(mal))}
rep["report_hosts_without_malicious_rows"] = sorted(named - set(mal)); rep["other_hosts_with_malicious_rows"] = {h: mal[h] for h in sorted(set(mal) - named)}
rep["first_malicious_per_host"] = {h: str(t) for h, t in q(f"select host,min(ts) from {V} where is_malicious=1 group by 1 order by 2")}
rep["sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.glob("*.parquet"))}
(R / "QUALITY.json").write_text(json.dumps(rep, indent=1)); rep.pop("sha256"); print(json.dumps(rep, indent=0))
