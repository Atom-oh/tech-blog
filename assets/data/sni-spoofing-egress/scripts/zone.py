#!/usr/bin/env python3
"""시험용 이름의 레코드를 만든다: 조용한 IP를 하나씩 나눠 준다. 사용법: zone.py <targets.json> <zone>"""
import json, sys

t, zone = json.load(open(sys.argv[1])), sys.argv[2]
ips = iter(t["quiet_ips"])
rec = lambda n, typ, ttl, v: {"Action": "CREATE", "ResourceRecordSet": {"Name": f"{n}.{zone}", "Type": typ, "TTL": ttl, "ResourceRecords": [{"Value": v}]}}
out = [rec(f"t{ttl}-{i}.hold", "A", ttl, next(ips)) for ttl in (1, 60, 300, 3600) for i in (1, 2, 3)]
out += [rec(f"slow60-{i}.hold", "A", 60, next(ips)) for i in (1, 2, 3)]                      # 10분마다만 연결
out += [rec("target1", "A", 60, next(ips)), rec("alias", "CNAME", 60, f"target1.{zone}")]       # 규칙에 별명만 적음
out += [rec("target2", "A", 60, next(ips)), rec("alias2", "CNAME", 60, f"target2.{zone}")]      # 규칙에 가리키는 이름만 적음
out += [rec(f"far-{i}", "A", 60, next(ips)) for i in (1, 2, 3)] + [rec("near-1", "A", 60, next(ips))]
out += [rec(f"pre{c}-{i}", "A", 60, next(ips)) for c in (1, 2, 3) for i in range(1, 6)]         # 켜기 전에 조회해 둘 이름
out += [rec(f"spare-{i}", "A", 60, x) for i, x in enumerate(ips, 1)]
json.dump({"Changes": out}, sys.stdout, indent=1)
