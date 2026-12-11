"""Parse AIT-LDS V2 logs into a per-line event table with fine-grained tactic labels.

Output (one .npz/.parquet-like pickle per testbed) holds, for every log line:
  ts (float, unix seconds), source (int id), entity (str, e.g. client IP), template (str), and
  tactic multi-hot (fine labels, used ONLY for evaluation / seed experiments).
"""
from __future__ import annotations
import json, os, re, glob, datetime as dt
from dataclasses import dataclass
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMAP = yaml.safe_load(open(os.path.join(ROOT, "kb", "tactic_map.yaml")))
TACTICS: list[str] = TMAP["tactics"]
T_IDX = {t: i for i, t in enumerate(TACTICS)}

# (source name, path glob relative to gather/, parser)
SOURCES = [
    ("dns",        "inet-firewall/logs/dnsmasq.log*"),
    ("vpn",        "vpn/logs/openvpn.log*"),
    ("http_access", "intranet_server/logs/apache2/*-access.log*"),
    ("http_error", "intranet_server/logs/apache2/*-error.log*"),
    ("auth",       "intranet_server/logs/auth.log*"),
    ("audit_web",  "intranet_server/logs/audit/audit.log*"),
    ("audit_share", "internal_share/logs/audit/audit.log*"),
    ("cpu",        "monitoring/logs/logstash/intranet-server/*system.cpu.log"),
]
SRC_IDX = {s: i for i, (s, _) in enumerate(SOURCES)}

MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
UTC = dt.timezone.utc

RE_SYSLOG = re.compile(r"^(\w{3})\s+(\d+) (\d\d):(\d\d):(\d\d) ")
RE_VPN = re.compile(r"^(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d) (?:(\S+?)/)?(\d+\.\d+\.\d+\.\d+)?")
RE_ACCESS = re.compile(r"^(\S+) \S+ \S+ \[(\d+)/(\w{3})/(\d{4}):(\d\d):(\d\d):(\d\d) [^\]]*\] \"(\S+) (\S*)[^\"]*\" (\d{3})")
RE_ERROR = re.compile(r"^\[\w{3} (\w{3}) (\d+) (\d\d):(\d\d):(\d\d)\.\d+ (\d{4})\].*?(?:\[client (\d+\.\d+\.\d+\.\d+))?")
RE_AUDIT = re.compile(r"msg=audit\((\d+\.\d+):")
RE_DNS_FROM = re.compile(r" from (\d+\.\d+\.\d+\.\d+)")
RE_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")
RE_HEX = re.compile(r"\b(?:0x)?[0-9a-fA-F]{8,}\b")
RE_NUM = re.compile(r"\d+")


def _ts(y, mo, d, h, mi, s):
    return dt.datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), tzinfo=UTC).timestamp()


def template(line: str) -> str:
    """Cheap log templating: mask IPs, long hex ids and numbers."""
    line = RE_IP.sub("<ip>", line)
    line = RE_HEX.sub("<hex>", line)
    return RE_NUM.sub("0", line)


def parse_line(src: str, line: str, year: int):
    """Return (ts, entity, body) or None."""
    if src in ("dns", "auth"):
        m = RE_SYSLOG.match(line)
        if not m:
            return None
        ts = _ts(year, MONTHS[m.group(1)], m.group(2), m.group(3), m.group(4), m.group(5))
        body = line[m.end():]
        ent = ""
        if src == "dns":
            f = RE_DNS_FROM.search(body)
            ent = f.group(1) if f else ""
        return ts, ent, body
    if src == "vpn":
        m = RE_VPN.match(line)
        if not m:
            return None
        ts = _ts(*m.group(1, 2, 3, 4, 5, 6))
        return ts, (m.group(8) or ""), line[m.end():]
    if src == "http_access":
        m = RE_ACCESS.match(line)
        if not m:
            return None
        ts = _ts(m.group(4), MONTHS[m.group(3)], m.group(2), m.group(5), m.group(6), m.group(7))
        # body: method, path (query stripped), status, user agent tail
        path = m.group(9).split("?")[0]
        ua = line.rsplit('"', 2)[-2] if line.count('"') >= 4 else ""
        return ts, m.group(1), f"{m.group(8)} {path} {m.group(10)} ua:{ua[:60]}"
    if src == "http_error":
        m = RE_ERROR.match(line)
        if not m:
            return None
        ts = _ts(m.group(6), MONTHS[m.group(1)], m.group(2), m.group(3), m.group(4), m.group(5))
        return ts, (m.group(7) or ""), line[line.find("]", 30) + 1:]
    if src == "cpu":
        d = json.loads(line)
        ts = dt.datetime.fromisoformat(d["@timestamp"].replace("Z", "+00:00")).timestamp()
        c = d["system"]["cpu"]
        b = lambda x: int(min(x, 0.999) * 10)
        return ts, "", f"cpu total_b{b(c['total']['norm']['pct'])} user_b{b(c['user']['norm']['pct'])} system_b{b(c['system']['norm']['pct'])} iowait_b{b(c['iowait']['norm']['pct'])}"
    if src.startswith("audit"):
        m = RE_AUDIT.search(line)
        if not m:
            return None
        return float(m.group(1)), "", line
    raise ValueError(src)


@dataclass
class Event:
    ts: float
    source: int
    entity: str
    text: str
    tactics: int  # bitmask over TACTICS
    malicious: bool


def load_labels(path):
    """line number (1-based) -> (tactic bitmask, malicious flag)."""
    out = {}
    if not os.path.exists(path):
        return out
    for l in open(path):
        d = json.loads(l)
        mask = 0
        for lab in d["labels"]:
            info = TMAP["labels"].get(lab)
            if info:
                mask |= 1 << T_IDX[info["tactic"]]
        out[d["line"]] = (mask, True)
    return out


def parse_testbed(tb_dir: str) -> list[Event]:
    meta = yaml.safe_load(open(os.path.join(tb_dir, "dataset.yaml")))
    year = int(str(meta["start"])[:4])
    t0 = dt.datetime.fromisoformat(str(meta["start"])).replace(tzinfo=UTC).timestamp()
    t1 = dt.datetime.fromisoformat(str(meta["end"])).replace(tzinfo=UTC).timestamp()
    events: list[Event] = []
    for src, pat in SOURCES:
        for path in sorted(glob.glob(os.path.join(tb_dir, "gather", pat))):
            rel = os.path.relpath(path, os.path.join(tb_dir, "gather"))
            labels = load_labels(os.path.join(tb_dir, "labels", rel))
            with open(path, errors="replace") as fh:
                for ln, line in enumerate(fh, 1):
                    p = parse_line(src, line.rstrip("\n"), year)
                    if p is None:
                        continue
                    ts, ent, body = p
                    if not (t0 <= ts < t1):
                        continue
                    mask, mal = labels.get(ln, (0, False))
                    events.append(Event(ts, SRC_IDX[src], ent, body, mask, mal))
    events.sort(key=lambda e: e.ts)
    return events
