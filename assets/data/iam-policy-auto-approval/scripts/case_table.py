#!/usr/bin/env python3
"""본문의 사례별 결과 표를 summary.json에서 만든다. 출력을 본문의 접힌 표에 옮겼다."""
import json
import os
import sys

S = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "measured", "summary.json")))
M = ["조합", "ValidatePolicy만", "CheckNoNewAccess(저위험 목록)", "CheckNoNewAccess(현재 정책)"]
SHORT = {"자동 승인": "승인", "사람 검토": "검토", "거절": "거절"}
row = lambda tag, cells: "<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in cells) + "</tr>"
out = ["<table><thead>" + row("th", ["변경", "정답", "조합", "Validate<wbr>Policy", "저위험 기준", "현재 기준"]) + "</thead><tbody>"]
for i, c in S["cases"].items():
    cells = []
    for m in M:
        v = SHORT[c[m]["verdict"]]
        cells.append({"놓침": f"<strong>{v} (놓침)</strong>", "잘못 막음": f"{v} (잘못 막음)"}.get(c[m]["grade"], v))
    out.append(row("td", [f"{i} {c['title']}", SHORT[c["truth"]], *cells]))
sys.stdout.write("".join(out) + "</tbody></table>")
