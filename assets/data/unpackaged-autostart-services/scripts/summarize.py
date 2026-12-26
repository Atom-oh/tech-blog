#!/usr/bin/env python3
"""Judge every method against targets.tsv. Usage: summarize.py <out_dir> <targets.tsv>   Reads m/{before,after}-*.jsonl, prints JSON."""
import csv, json, re, statistics, sys
from pathlib import Path

out, T = Path(sys.argv[1]), list(csv.DictReader(open(sys.argv[2]), delimiter="\t"))
SERVERS = [f"A{i}" for i in range(1, 6)]; NAMES = {"m1": "systemctl", "m2": "rpm -Va", "m3": "rpm -qf", "m4": "정상 서버와 비교", "m6": "점검 스크립트"}
def load(when, s): return {j["method"]: j for j in map(json.loads, open(out / "m" / f"{when}-{s}.jsonl"))}
base = load("before", "C1")
listed = {l.split()[1] for l in base["m4"]["output"].splitlines()}
def flagged(m, j):
    """The lines a reader would look at. For systemctl that is every line, because nothing in it marks an odd one."""
    if m == "m4": return [l for l in j["output"].splitlines() if l not in set(base["m4"]["output"].splitlines())]
    if m == "m6": return [f"{i['name']}\t{f['origin']}\t{f['path']}" for i in json.loads(j["output"])["items"] for f in i["settings"] + i["runs"] if f["origin"] != "패키지 소속"]
    return j["output"].splitlines()
def verdict(m, t, j):
    hits = [l for l in flagged(m, j) if re.search(t["match"], l)]
    if m == "m1":
        new = {l.split()[0] for l in j["output"].splitlines() if l.split()[0].endswith((".service", ".timer"))} - {l.split()[0] for l in base["m1"]["output"].splitlines() if l.strip()}
        shown = any(re.search(t["match"], n) for n in new) or (t["id"] == "N2" and hits)
        return "이름만 보임" if shown else ("놓침" if t["planted"] == "yes" else "의심 안 함")
    if t["planted"] == "yes": return "찾음" if hits else "놓침"
    return "잘못 의심함" if hits else "의심 안 함"
res = {"methods": {}, "items": {}}
for m, name in NAMES.items():
    js = {s: load("after", s)[m] for s in SERVERS}; sec = [j["seconds"] for j in js.values()]; v = {t["id"]: [verdict(m, t, js[s]) for s in SERVERS] for t in T}
    for i, x in v.items(): res["items"].setdefault(i, {})[name] = x[0] if len(set(x)) == 1 else x
    known = [t["match"] for t in T]
    res["methods"][name] = {"n": 5, "seconds": {"median": statistics.median(sec), "min": min(sec), "max": max(sec)}, "flagged_lines": [len(flagged(m, js[s])) for s in SERVERS],
                            "not_ours": sorted({re.sub(r"^[0-9a-f]{64}\s+", "", l) for s in SERVERS for l in flagged(m, js[s]) if not any(re.search(k, l) for k in known)}) if m != "m1" else None,
                            "normal_server_lines": len(flagged(m, base[m])) if m != "m4" else 0,
                            **{k: sum(v[t["id"]][0] == k for t in T) for k in ("찾음", "이름만 보임", "놓침", "잘못 의심함", "의심 안 함")}}
# ---- survival: "file" = still on disk, "ran" = wrote a line with the boot ID of that boot
def survive(pattern, names):
    rows = {}
    for n in names:
        last = {}
        for l in open(out / pattern.format(n)):
            m = re.match(r"([PN]\d+)\tfile=(\w+)\tran=(\d+)", l)
            if m: last[m[1]] = [m[2] == "present", int(m[3]) > 0]      # a file may hold several looks; the last one counts
        for k, v in last.items(): rows.setdefault(k, []).append(v)
    return {k: {"n": len(v), "file": sum(a for a, _ in v), "ran": sum(b for _, b in v)} for k, v in rows.items()}
def bottlerocket(pattern, names):
    r = {"n": len(names), "etc_unit": 0, "local_file": 0, "host_container_active": 0}
    for n in names:
        t = (out / pattern.format(n)).read_text(); t = t[t.rindex("boot="):]
        r["etc_unit"] += "lab-a.service: present" in t; r["local_file"] += "local/lab-c: present" in t; r["host_container_active"] += bool(re.search(r"lab-d\.service: loaded active", t))
    return r
five = "12345"
def session(pattern):
    r = {}
    for n in five:
        for l in open(out / pattern.format(n)):
            f = l.rstrip("\n").split("\t")
            if len(f) == 4 and "process=" in f[3]: r.setdefault(f"{f[2]} {f[1]}", []).append("process=running" in f[3])
    return {k: {"n": len(v), "running": sum(v)} for k, v in r.items()}
res["survival"] = {"logout": session("session-A{}.txt"), "logout_after_reboot": session("session-after-reboot-A{}.txt"), "reboot_before_login": survive("survive-reboot-A{}.txt", five), "reboot_after_login": survive("survive-reboot-login-A{}.txt", five),
                   "replaced": survive("survive-replaced-R{}.txt", five), "baked_ami": survive("survive-baked-G{}.txt", "12"),
                   "bottlerocket": {"planted": bottlerocket("bottlerocket-plant-B{}.txt", five), "rebooted": bottlerocket("bottlerocket-after-B{}.txt", five), "replaced": bottlerocket("bottlerocket-replaced-S{}.txt", five)}}
alerts = [l for l in open(out / "findings.txt") if l.startswith("{")]      # one JSON line per GuardDuty finding on this lab's own servers
for t in T: res["items"][t["id"]]["GuardDuty"] = "찾음" if any(re.search(t["match"], a) for a in alerts) else "보고 없음"
res["guardduty"] = {"looked": open(out / "findings.txt").readline().strip(), "findings": len(alerts)}
res["labels"] = {t["id"]: t["label"] for t in T}
print(json.dumps(res, ensure_ascii=False, indent=1))
