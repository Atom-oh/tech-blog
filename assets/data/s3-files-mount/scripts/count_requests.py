#!/usr/bin/env python3
"""S3 서버 액세스 로그에서 Lambda가 1GiB 파일을 읽을 때의 S3 요청을 센다. 사용법: count_requests.py <로그 폴더> <직접 읽기를 켠 시각(UTC, ISO)> > requests.json
로그에는 계정과 주소가 있어 싣지 않고 집계만 남긴다. 로그는 빠질 수 있으므로 합친 바이트를 함께 적는다."""
import json, re, sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median

FIELD = re.compile(r'\[[^\]]*\]|"[^"]*"|\S+')
turned_on = datetime.fromisoformat(sys.argv[2].replace("Z", "+00:00"))
got, check = defaultdict(list), defaultdict(int)
for f in Path(sys.argv[1]).iterdir():
    for line in f.read_text(errors="replace").splitlines():
        p = FIELD.findall(line)
        if len(p) < 17 or p[6] != "REST.GET.OBJECT":
            continue
        when = "after" if datetime.strptime(p[2], "[%d/%b/%Y:%H:%M:%S %z]") >= turned_on else "before"
        who = "function" if "FunctionRole" in p[4] else "s3files" if "SyncRole" in p[4] else "server"
        if p[7] == "/" and who == "function":
            check[f"{when} {p[9]}"] += 1            # 마운트 도우미의 점검: 없는 객체 "/"를 읽어 본다
        m = re.match(r"lambda/(full|eight)-\d+\.bin", p[7])
        if m and p[9] in ("200", "206") and "Boto3" not in p[16]:
            got[f"{when} {'mount8' if m[1] == 'eight' else 'mount'} by-{who}"].append((int(p[11]), int(p[13])))
print(json.dumps({"direct_read_check": check, "folder_reads": {k: {"requests": len(v), "GiB": round(sum(b for b, _ in v) / (1 << 30), 2), "requests_per_GiB": round(len(v) / (sum(b for b, _ in v) / (1 << 30))),
                  "total_time_ms_median": median(t for _, t in v)} for k, v in sorted(got.items())}}, indent=1))
