#!/usr/bin/env python3
"""원자료에서 계정 ID, 자원 ID, 내부 IP, 경로를 가려 measured/에 쓰고 summary.json을 만든다. 저장소 루트에서 WORKDIR을 정하고 실행한다.
집계는 가리기 전의 원자료로 한다. 로그와 맞춰 보는 데 출발 IP와 포트가 필요하다. 조건은 cond 필드로 구분된다."""
import gzip, os, re, subprocess, sys
from pathlib import Path

W = Path(os.environ["WORKDIR"]); D = Path("assets/data/sni-spoofing-egress"); M = D / "measured"; M.mkdir(exist_ok=True)


def clean(s):
    s = re.sub(r"(?<![\d.])\d{12}(?!\d)", "111122223333", s)
    s = re.sub(r"\b(i|vpc|vpce|subnet|sg|eni|nat|rtb|igw|eipalloc|ami|vol)-[0-9a-f]{8,}\b", r"\1-EXAMPLE", s)
    s = re.sub(r"\b(rslvr-[a-z]+)-[0-9a-f]{8,}\b", r"\1-EXAMPLE", s)
    s = re.sub(r"\b10\.\d+\.\d+\.\d+\b", "10.0.x.x", s)
    s = re.sub(r"re-14-lab-[a-z0-9-]+", "re-14-lab-EXAMPLE", s)
    return re.sub(r"/home/\S+", "<경로>", s)


def main():
    for f in sorted((W / "raw").iterdir()):
        t = clean(f.read_text(encoding="utf-8"))
        if len(t) > 100_000:
            with open(M / (f.name + ".gz"), "wb") as o, gzip.GzipFile(fileobj=o, mode="wb", mtime=0, filename="") as g: g.write(t.encode())
        else: (M / f.name).write_text(t, encoding="utf-8")
    for n in ("article-commands.txt", "commands-recheck.txt", "teardown.txt", "clock.txt", "metrics.txt"):
        if (W / n).exists(): (M / n).write_text(clean((W / n).read_text(encoding="utf-8")), encoding="utf-8")
    s = subprocess.run([sys.executable, D / "scripts/summarize.py", W / "raw", W / "fwlogs"], capture_output=True, text=True, check=True).stdout
    (M / "summary.json").write_text(clean(s) + "\n", encoding="utf-8")


if __name__ == "__main__": main()
