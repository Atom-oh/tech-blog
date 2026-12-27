#!/usr/bin/env python3
"""Copy the raw records to measured/, keeping only listed fields. Usage: EXPECTED_ACCOUNT=... publish.py <workdir> <measured_dir>
Findings carry source IPs, principal and key IDs, so nothing is copied unless it is named here. Finding IDs become F1, F2, ...
Findings about anything this run did not make are dropped. Files reach measured/ only after the identifier check passes."""
import ipaddress, json, os, re, shutil, sys, tempfile
from pathlib import Path

TEXTS = ["article-commands.txt", "check-gaps.txt", "cloudtrail-logoff.txt", "dns-control.txt", "teardown.txt"]
SAMPLES = {"Policy:S3/BucketBlockPublicAccessDisabled", "Stealth:S3/ServerAccessLoggingDisabled"}      # the types gdlab.py asks for
SECRET = re.compile(r"(?<!\d)\d{12}(?!\d)|\bA(KIA|SIA|ROA|IDA|GPA|NPA|CCA)[A-Z0-9]{8,}|[0-9a-f]{32}|[\w.+-]+@[\w-]+\.\w+|arn:aws:(iam|sts)::|\bi-0[0-9a-f]{8,}|/home/")
ALLOWED = [ipaddress.ip_network(n) for n in ("192.0.2.0/24", "127.0.0.0/8", "::1/128")]      # the lab's documentation address and loopback
def address(t):
    """True when an address outside ALLOWED is left. IPv4 is matched on its own, so a port or dots around it do not hide it."""
    def bad(w, unparsed):
        try: a = ipaddress.ip_address(w)
        except ValueError: return unparsed
        return not any(a in n for n in ALLOWED if n.version == a.version)
    v4 = r"\d{1,3}(?:\.\d{1,3}){3}(?!\d)"
    if any(bad(w, True) for w in re.findall(rf"(?<!\d)(?=({v4}))", t)): return True      # lookahead: every overlapping run of four numbers
    for w in re.findall(r"[0-9A-Fa-f:.]*:[0-9A-Fa-f:.]*", re.sub(v4, "0.0.0.0", t)):
        w = w.strip("."); forms = {w, w.rstrip(":"), w.lstrip(":"), w.strip(":"), w.rpartition(":")[0]}
        if any(bad(f, False) for f in forms if f.count(":") > 1 and f != "::"): return True
    return False
def foreign(name, t):
    """Lines of the text files that are about something this run did not make."""
    own = re.compile(r"re-15-gd-[a-z0-9-]+$"); out = []
    for l in t.splitlines():
        w = l.split()
        if name == "check-gaps.txt" and len(w) > 1 and ("알림 규칙" in l and w[3] not in st["rules"] or w[1] == "버킷" and not own.match(w[2])): out.append(l)
        if name == "cloudtrail-logoff.txt" and not (len(w) == 3 and own.match(w[1]) and own.match(w[2])): out.append(l)
        if name == "article-commands.txt" and " / severity " in l and not ("GeneratedFindingS3Bucket" in l and any(x in l for x in SAMPLES)): out.append(l)
    return out
W, DST = Path(sys.argv[1]), Path(sys.argv[2]); OUT = Path(tempfile.mkdtemp(dir=W)); st = json.loads((W / "state.json").read_text()); ids = {}
rows = lambda n: [json.loads(l) for l in (W / f"{n}.jsonl").read_text().splitlines()]
SUBS = [(st["run"] + "-", ""), (os.environ["EXPECTED_ACCOUNT"], "<ACCOUNT_ID>"), (st["detector"], "<DETECTOR_ID>"), (str(Path.home()), "~")]
def mask(t):
    for a, b in SUBS: t = t.replace(a, b)
    return t
def write(n, xs): (OUT / f"{n}.jsonl").write_text(mask("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in xs)))
short = lambda i: ids.setdefault(i, f"F{len(ids) + 1}")
def get(o, *ks):      # Capitalised from the API, camelCase from EventBridge
    for k in ks: o = (o or {}).get(k, (o or {}).get(k[:1].upper() + k[1:]))
    return o
def finding(f):
    b = (get(f, "resource", "s3BucketDetails") or [{}])[0]; sample = is_sample(f)
    r = {"finding": short(get(f, "id")), "type": get(f, "type"), "severity": get(f, "severity"), "createdAt": get(f, "createdAt"), "updatedAt": get(f, "updatedAt"), "count": get(f, "service", "count"), "source": get(f, "service", "featureName")}
    return {**r, "sample": True} if sample else {**r, "bucket": get(b, "name"), "object": [get(o, "key") for o in get(b, "s3ObjectDetails") or []]}
def is_sample(f): return get(f, "title").startswith("[SAMPLE]") or '"sample"' in json.dumps(f).replace("\\", "")
def ours(f):
    if is_sample(f): return get(f, "type") in SAMPLES
    t = json.dumps(get(f, "resource")); return f"-{st['run']}-" in t or any(f'"{n}"' in t for n in [*st["roles"], st.get("fn")])
seen, fs, skipped = set(), [], 0
for x in rows("findings"):
    if not ours(x["finding"]): skipped += 1; continue
    k = (x["finding"]["Id"], x["finding"]["UpdatedAt"])
    if k not in seen: seen.add(k); fs.append({"first_listed": x["at"], **finding(x["finding"])})
write("findings", fs); write("actions", rows("actions")); write("setup", [r for r in rows("setup")])
al = []
for x in rows("alerts"):
    d, r = x["event"]["detail"], {"queue": x["queue"], "arrived_ms": x["sent_ms"], "event_time": x["event"]["time"]}
    if not (d["s3ObjectDetails"]["bucketName"] in st["buckets"] if x["queue"] == "scan" else ours(d)): skipped += 1; continue
    al.append({**r, "bucket": d["s3ObjectDetails"]["bucketName"], "object": d["s3ObjectDetails"]["objectKey"], "status": d["scanStatus"], "result": (d.get("scanResultDetails") or {}).get("scanResultStatus")} if x["queue"] == "scan" else {**r, **finding(d)})
write("alerts", al)
for n in TEXTS:
    if (W / n).exists(): (OUT / n).write_text(mask((W / n).read_text()))
left = [p.name for p in OUT.iterdir() if SECRET.search(t := re.sub(r'"arrived_ms": \d+', "", p.read_text())) or address(t) or foreign(p.name, t)]
if left: shutil.rmtree(OUT); sys.exit(f"nothing published: an identifier or a line about someone else's resource is left in {left}")
DST.mkdir(exist_ok=True)
for p in OUT.iterdir(): shutil.copyfile(p, DST / p.name)
shutil.rmtree(OUT); print(f"skipped {skipped} rows that are not about this run")
