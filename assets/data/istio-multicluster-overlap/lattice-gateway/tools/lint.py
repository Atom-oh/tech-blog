#!/usr/bin/env python3
"""Cluster 사이의 불일치를 찾는다. Helm은 파일 하나만 보므로 이 검사를 대신할 수 없다."""
import collections, pathlib, sys
import yaml

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).parent.parent / "gitops")
env = sys.argv[2] if len(sys.argv) > 2 else "prd"
errors = []
clusters, apps = {}, {}
for f in sorted(root.glob("clusters/*.yaml")):
    d = yaml.safe_load(f.read_text())
    if d["clusterName"] in clusters:
        errors.append(f"{f}: clusterName {d['clusterName']} 중복 (SNI가 겹침)")
    if d["clusterName"] != f.stem:
        errors.append(f"{f}: 파일 이름과 clusterName이 다름")
    clusters[d["clusterName"]] = d
for f in sorted(root.glob(f"apps/*/{env}.yaml")):
    d = yaml.safe_load(f.read_text())
    if d["cluster"] not in clusters:
        errors.append(f"{f}: 없는 cluster {d['cluster']}"); continue
    # ApplicationSet은 namespace 값을 배포 위치로 쓴다. mesh-system 같은 곳에 앱이 배포되지 않게 막는다
    if d["namespace"] != f"{d['name']}-ns" or d["name"] != f.parent.name:
        errors.append(f"{f}: namespace는 <name>-ns, name은 디렉터리 이름이어야 함")
    key = (d["cluster"], d["namespace"], d["name"])
    if key in apps:
        errors.append(f"{f}: 같은 cluster와 namespace에 {d['name']} 중복")
    apps[key] = d
    if d["trustDomain"] != clusters[d["cluster"]]["trustDomain"]:
        errors.append(f"{f}: trustDomain이 cluster {d['cluster']}와 다름")
    if d.get("exposed") and not clusters[d["cluster"]].get("gateway", {}).get("enabled", True):
        errors.append(f"{f}: exposed인데 {d['cluster']}의 gateway가 꺼져 있음")

for td, n in collections.Counter(c["trustDomain"] for c in clusters.values()).items():
    if n > 1:
        errors.append(f"trustDomain {td}를 cluster {n}개가 공유 (신원을 구분할 수 없음)")

for name, c in clusters.items():
    links = {l["name"]: l for l in c.get("links", [])}
    for l in links.values():
        t = clusters.get(l["name"])
        if not t:
            errors.append(f"{name}: 없는 cluster로 link {l['name']}"); continue
        if l["trustDomain"] != t["trustDomain"]:
            errors.append(f"{name}: link {l['name']}의 trustDomain이 실제와 다름")
        if not t.get("gateway", {}).get("enabled", True):
            errors.append(f"{name}: link {l['name']}의 gateway가 꺼져 있음")
    seen = set()
    for i in c.get("imports", []):
        who = f"{name}: import {i['namespace']}/{i['name']}"
        if (i["namespace"], i["name"]) in seen:
            errors.append(f"{who} 중복")
        seen.add((i["namespace"], i["name"]))
        if i["cluster"] not in links:
            errors.append(f"{who}의 {i['cluster']}가 links에 없음")
        if (name, i["namespace"], i["name"]) in apps:
            errors.append(f"{who}가 같은 cluster의 실제 앱과 이름이 겹침")
        t = apps.get((i["cluster"], i["namespace"], i["name"]))
        if not t:
            errors.append(f"{who}가 {i['cluster']}에 없음"); continue
        if not t.get("exposed"):
            errors.append(f"{who}가 exposed가 아님")
        if t.get("servicePort", 8080) != i["port"]:
            errors.append(f"{who}의 port가 실제 서비스와 다름")
        if not any(p.startswith(c["trustDomain"] + "/") for p in t.get("allowFrom", [])):
            errors.append(f"{who}: 서버의 allowFrom에 {c['trustDomain']} 신원이 없음 (403)")

print("\n".join(f"ERROR {e}" for e in errors) or f"OK  cluster {len(clusters)}개, 앱 {len(apps)}개")
sys.exit(bool(errors))
