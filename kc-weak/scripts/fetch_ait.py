"""Fetch the subset of AIT-LDS V2 needed for the experiments, without downloading full archives.

Reads each testbed ZIP on Zenodo with HTTP range requests and extracts:
  * dataset.yaml and all label files
  * every log file that has labels, plus all of its logrotate siblings (base, .1, .2, ...)
From the metric logs only the intranet server's CPU log is kept: password cracking is labeled only there.
"""
import argparse, os, re
from remotezip import RemoteZip

TESTBEDS = ["fox", "harrison", "russellmitchell", "santos", "shaw", "wardbeck", "wheeler", "wilson"]
URL = "https://zenodo.org/records/5789064/files/{}.zip?download=1"

def rot_base(path):
    return re.sub(r"\.\d+$", "", path)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw")
    ap.add_argument("--testbeds", nargs="*", default=TESTBEDS)
    a = ap.parse_args()
    for tb in a.testbeds:
        dst = os.path.join(a.out, tb)
        with RemoteZip(URL.format(tb)) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            labels = [i.filename for i in infos if i.filename.startswith("labels/") and "monitoring/" not in i.filename]
            cpu = [i.filename for i in infos
                   if re.match(r"(gather|labels)/monitoring/logs/logstash/intranet-server/.*system\.cpu\.log$", i.filename)]
            bases = {rot_base(f[len("labels/"):]) for f in labels}
            want = ["dataset.yaml"] + labels + [
                i.filename for i in infos
                if i.filename.startswith("gather/")
                and rot_base(i.filename[len("gather/"):]) in bases] + cpu
            total = 0
            for f in want:
                if os.path.exists(os.path.join(dst, f)):
                    continue
                z.extract(f, dst)
                total += z.getinfo(f).file_size
            print(f"{tb}: {len(want)} files, {total/1e6:.1f} MB", flush=True)

if __name__ == "__main__":
    main()
