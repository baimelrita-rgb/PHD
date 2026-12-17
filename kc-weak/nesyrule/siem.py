"""Convert the exported Sigma policies (base rules + correlation rules) to Splunk SPL and Elasticsearch ES|QL
with the official pySigma backends; reports per-file conversion success.
Usage: python -m nesyrule.siem policy/nesyrule_atlas2.yml [...] --outdir policy/siem"""
from __future__ import annotations
import argparse, os, sys
from sigma.collection import SigmaCollection


def backends():
    out = {}
    from sigma.backends.splunk import SplunkBackend
    out["splunk"] = (SplunkBackend, "spl")
    try:
        from sigma.backends.elasticsearch import ESQLBackend
        out["esql"] = (ESQLBackend, "esql")
    except ImportError:
        pass
    from sigma.backends.elasticsearch import EqlBackend
    out["eql"] = (EqlBackend, "eql")
    from sigma.backends.elasticsearch import LuceneBackend
    out["lucene"] = (LuceneBackend, "lucene")
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("files", nargs="+"); ap.add_argument("--outdir", default="policy/siem")
    a = ap.parse_args(); os.makedirs(a.outdir, exist_ok=True)
    for fn in a.files:
        col = SigmaCollection.from_yaml(open(fn).read())
        n = len(col.rules)
        for name, (B, ext) in backends().items():
            ok, bad, out = 0, [], []
            for r in col.rules:
                if type(r).__name__ == "SigmaCorrelationRule":   # correlation: convert with its referenced base rules
                    refs = {str(getattr(x, "reference", x)) for x in r.rules}
                    sub = [x for x in col.rules if type(x).__name__ == "SigmaRule" and (str(x.id) in refs or x.name in refs)]
                    one = SigmaCollection(sub + [r]); one.resolve_rule_references()
                else:
                    one = SigmaCollection([r])
                try:
                    q = B().convert(one)
                    out.append(f"// {r.title}\n" + "\n".join(map(str, q[-1:] if len(one.rules) > 1 else q)))
                    ok += 1
                except Exception as e:
                    bad.append(f"{r.title[:60]}: {type(e).__name__}: {str(e)[:90]}")
            base = os.path.join(a.outdir, os.path.basename(fn).rsplit(".", 1)[0] + "." + ext)
            open(base, "w").write("\n\n".join(out) + "\n")
            print(f"{os.path.basename(fn)} {name}: {ok}/{n} converted" + ("".join("\n   FAIL " + b for b in bad)))


if __name__ == "__main__":
    main()
