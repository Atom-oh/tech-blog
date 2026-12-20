import glob, json, re, statistics, sys
D = sys.argv[1]
def num(f, pat):
    m = re.findall(pat, open(f).read())
    return float(m[-1]) if m else None
def metric(pod, test):
    vals = []
    for f in sorted(glob.glob(f"{D}/{pod}-r*-{test}*")):
        try:
            if test == "cpu": v = num(f, r"metrc: \[\d+\] cpu\s+\d+\s+[\d.]+\s+[\d.]+\s+[\d.]+\s+([\d.]+)")
            elif test == "syscall": v = num(f, r"metrc: \[\d+\] get\s+\d+\s+[\d.]+\s+[\d.]+\s+[\d.]+\s+([\d.]+)")
            elif test == "stream": v = num(f, r"([\d.]+) memory read rate")
            elif test == "fio-randwrite": v = json.load(open(f))["jobs"][0]["write"]["iops"]
            elif test == "fio-randread": v = json.load(open(f))["jobs"][0]["read"]["iops"]
            elif test == "iperf": v = json.load(open(f))["end"]["sum_received"]["bits_per_second"] / 1e9
            elif test == "ping": v = num(f, r"= [\d.]+/([\d.]+)/")
        except Exception as e:
            v = None
        if v is not None: vals.append(v)
    return vals
pods = sorted({re.sub(r"-r\d+-.*", "", p.split("/")[-1]) for p in glob.glob(f"{D}/*")})
tests = [("cpu", "CPU matrixprod bogo ops/s (higher better)"), ("syscall", "get* syscalls bogo ops/s"),
         ("stream", "memory read MB/s"), ("fio-randwrite", "4k randwrite IOPS"), ("fio-randread", "4k randread IOPS"),
         ("iperf", "TCP to same-node pod Gbit/s"), ("ping", "ping RTT avg ms (lower better)")]
res = {}
for t, label in tests:
    row = {}
    for p in pods:
        v = metric(p, t)
        if v: row[p] = {"median": statistics.median(v), "min": min(v), "max": max(v), "n": len(v)}
    res[t] = row
    print(label)
    for p, s in row.items():
        print(f"   {p:22s} median {s['median']:10.3f}  [{s['min']:.3f} .. {s['max']:.3f}] n={s['n']}")
json.dump(res, open(sys.argv[2], "w"), indent=1) if len(sys.argv) > 2 else None
