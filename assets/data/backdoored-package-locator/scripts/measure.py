#!/usr/bin/env python3
"""Run one search method once per repetition against the lab and write what it saw for every target. No judging here (summarize.py does that).
Usage: measure.py <run-command|inventory|sbom-export|syft|pods|finder> <repetitions> <out.jsonl>     Needs env.sh's variables; pods and finder need KUBECONFIG."""
import concurrent.futures, datetime, json, os, pathlib, re, subprocess, sys, time

E = os.environ; HERE = pathlib.Path(__file__).parent; WORK = pathlib.Path(E["WORKDIR"]); OUT = WORK / "out"
SERVERS = {f"S{n}": E[f"S{n}"] for n in range(1, 10)}
IMAGES = {f[0]: {"ref": f[1], "digest": f[2]} for f in (l.split("\t") for l in (OUT / "images.tsv").read_text().splitlines())}   # last push wins


def sh(*cmd, env=None):
    r = subprocess.run(cmd, capture_output=True, text=True, env={**E, **(env or {})}); return r.stdout, r.stderr.strip(), r.returncode


def aws(*a):
    o, e, rc = sh("aws", *a, "--output", "json"); return (json.loads(o or "{}"), None) if rc == 0 else (None, e[-200:])


def run_command():
    script = (HERE / "host/check-package.sh").read_text(); js = json.dumps({"commands": ["cat > /tmp/cp.$$ <<'PKGFIND_EOF'\n" + script + "\nPKGFIND_EOF\nbash /tmp/cp.$$ anacron; rm -f /tmp/cp.$$"]})
    d, err = aws("ssm", "send-command", "--targets", f"Key=tag:Project,Values={E['TAG']}", "--document-name", "AWS-RunShellScript", "--timeout-seconds", "30", "--parameters", js)
    if err: raise SystemExit(err)
    cid = d["Command"]["CommandId"]; end = time.time() + 90; got = {}
    while time.time() < end:      # done when every server that is running has answered; servers that cannot answer stay in the list with their status
        inv, _ = aws("ssm", "list-command-invocations", "--command-id", cid, "--details"); got = {i["InstanceId"]: i for i in (inv or {}).get("CommandInvocations", [])}
        if got and all(i["Status"] not in ("Pending", "InProgress", "Delayed") for k, i in got.items() if k not in (SERVERS["S7"], SERVERS["S8"])) and len(got) >= 6: break
        time.sleep(0.5)
    rows = {}
    for t, iid in {**SERVERS, **{f"node-{n}": k for n, k in enumerate(sorted(set(got) - set(SERVERS.values())), 1)}}.items():
        i = got.get(iid)
        if not i or i["Status"] != "Success": rows[t] = {"visible": False, "why": i["Status"] if i else "명령 대상에 없음"}; continue
        j = json.loads(i["CommandPlugins"][0]["Output"].strip().splitlines()[0]); rows[t] = {"visible": True, "raw": j, "packages": [["anacron", v, j["db"]] for v in j["version"].split(",") if v], "os": j["os"]}
    return rows


OS = {"S1": "ubuntu:26.10", "S2": "ubuntu:26.10"}


def inventory():
    def one(t):
        b = ("ssm", "list-inventory-entries", "--instance-id", SERVERS[t], "--type-name", "AWS:Application"); h, err = aws(*b, "--max-results", "1", "--no-paginate")
        if err or not h.get("Entries"): return t, {"visible": False, "why": err or "목록 없음"}
        d, err = aws(*b, "--filters", "Key=Name,Values=anacron,cronie-anacron,Type=Equal")
        return t, {"visible": not err, "captured": h["CaptureTime"], "packages": [[e["Name"], e["Version"], "dpkg" if e.get("PackageId", "").endswith(".deb") else "rpm"] for e in (d or {}).get("Entries", [])], "os": OS.get(t, "")}
    with concurrent.futures.ThreadPoolExecutor(4) as p: return dict(p.map(one, SERVERS))


def sbom_export():
    rows = {t: {"visible": False, "why": "보고서에 없음"} for t in [*SERVERS, *(t for t in IMAGES if "-" not in t)]}; parts = {}
    where = {**{v: k for k, v in SERVERS.items()}, **{v["digest"]: k for k, v in IMAGES.items()}}
    for kind in ("servers", "images"):
        d = WORK / "sbom-run" / f"{kind}-{time.time():.0f}"; o, e, rc = sh(sys.executable, str(HERE / "sbom-export.py"), kind, str(d))
        if rc: raise SystemExit(e)
        parts[kind] = json.loads(o)
        for f in d.rglob("*.json"):
            m = re.search(r"i-[0-9a-f]{17}|sha256:[0-9a-f]{64}", str(f)); t = where.get(m[0] if m else "")
            if not t: continue
            c = json.loads(f.read_text()); comp = c.get("components", []); purls = [re.fullmatch(r"pkg:(\w+)/(?:[^/@]+/)?([^@]+)@([^?]+).*", x.get("purl", "")) for x in comp if "anacron" in x.get("name", "")]
            rows[t] = {"visible": True, "listed": len(comp), "packages": [[m[2], m[3], m[1]] for m in purls if m], "os": OS.get(t, "ubuntu:26.10" if t in ("I2", "I3") else "")}
    rows["_parts"] = parts; return rows


def syft_one(t):
    ref = f"{E['REG']}/{IMAGES[t]['ref'].split(':')[0]}@{IMAGES[t]['digest']}"; o, e, rc = sh("syft", "-q", f"registry:{ref}", "-o", "syft-json", env={"SYFT_CHECK_FOR_APP_UPDATE": "false"})
    if rc: return t, {"visible": False, "why": e[-200:]}
    d = json.loads(o); (WORK / "sbom-syft").mkdir(exist_ok=True); (WORK / "sbom-syft" / f"{t}.json").write_text(o); s = d["source"]["metadata"]; a = d["artifacts"]
    osp = sum(x["type"] in ("deb", "rpm", "apk") for x in a); dist = d.get("distro") or {}
    return t, {"visible": osp > 0, "why": None if osp else "운영체제 패키지 기록 없음", "listed": len(a), "packages": [[x["name"], x["version"], {"deb": "dpkg"}.get(x["type"], x["type"])] for x in a if "anacron" in x["name"]],
               "os": f"{dist.get('id')}:{dist.get('versionID') or dist.get('versionCodename')}", "asked": IMAGES[t]["digest"], "manifest": s.get("manifestDigest")}


def syft():
    with concurrent.futures.ThreadPoolExecutor(4) as p: return dict(p.map(syft_one, [t for t in IMAGES if "-" not in t]))


def pods():
    """Join running Pods with the SBOMs that the syft method saved: once by imageID, once by the tag written in the Pod."""
    o, e, rc = sh("kubectl", "-n", "pkgfind", "get", "pods", "-o", "json")
    if rc: raise SystemExit(e)
    by_digest, by_tag, by_manifest = {}, {}, {}
    for t, i in IMAGES.items():
        f = WORK / "sbom-syft" / f"{t}.json"
        if not f.exists(): continue
        d = json.loads(f.read_text()); row = {"packages": [[x["name"], x["version"], {"deb": "dpkg"}.get(x["type"], x["type"])] for x in d["artifacts"] if "anacron" in x["name"]], "visible": any(x["type"] in ("deb", "rpm") for x in d["artifacts"]), "os": OS.get(t, "ubuntu:26.10" if t in ("I2", "I3") else "")}
        by_digest[i["digest"]] = row; by_tag[i["ref"]] = row; by_manifest[d["source"]["metadata"]["manifestDigest"]] = row       # by_tag: a tag that moved keeps only its newest image, as in the registry
    rows = {}
    for p in json.loads(o)["items"]:
        c = p["status"]["containerStatuses"][0]; dg = c["imageID"].split("@")[-1]; tag = c["image"].split("/", 1)[1]; t = p["metadata"]["name"].upper(); none = {"visible": False, "why": "맞는 SBOM 없음"}
        rows[t] = {**by_digest.get(dg, none), "tag_join": by_tag.get(tag, none), "manifest_join": dg in by_manifest, "imageID": dg, "node": p["spec"]["nodeName"]}
    for t in IMAGES:
        if "-" not in t: rows.setdefault(t, {"visible": False, "why": "실행 중이 아님", "not_running": True})
    return rows


def finder():
    o, e, _ = sh(sys.executable, str(HERE / "find-package.py"), "--name", "anacron", "--range", ">=2.3-46,<2.3-53.1", "--range-for", "ubuntu:26.10=>=2.3-46,<2.3-50ubuntu1.1", "--servers", ",".join(SERVERS.values()),
                 "--repos", E["P"] + "/", "--kube-context", "current", "--file", "anacron", "--json")
    if not o: raise SystemExit(e)
    where = {**{v: k for k, v in SERVERS.items()}, **{v["digest"]: k for k, v in IMAGES.items()}}; rows = {}
    for r in json.loads(o):
        t = where.get(r["target"].split("@")[-1]) or ("pod-" + r["target"].split("/")[1].upper() if r["target"].startswith("pkgfind/") else r["kind"] + ":" + r["target"]); rows[t] = {"verdict": r["verdict"], "why": r["why"]}
    return rows


if __name__ == "__main__":
    method, n, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    for k in range(1, n + 1):
        t0 = time.time(); start = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"); rows = globals()[method.replace("-", "_")](); s = round(time.time() - t0, 2)
        with open(out, "a") as f: f.write(json.dumps({"method": method, "rep": k, "start": start, "seconds": s, "rows": rows}, ensure_ascii=False) + "\n")
        print(method, k, s, flush=True)
