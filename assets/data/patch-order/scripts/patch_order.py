#!/usr/bin/env python3
"""내 CVE 목록에 KEV와 EPSS를 붙여 고칠 순서를 다시 매긴다. Python 3.9 이상, 추가 설치 없음.

  python3 patch_order.py findings.csv      # Amazon Inspector CSV 보고서
  python3 patch_order.py cves.txt          # 한 줄에 CVE 하나. "CVE-2025-49706, 6.5"처럼 점수를 붙여도 된다

읽기만 한다. KEV와 EPSS는 파일을 통째로 받아 이 컴퓨터에서 맞추므로, 내 취약점 목록은 밖으로 나가지 않는다.
받지 못했거나 자료에 없는 것은 "확인 불가"로 남긴다.
끝날 때의 값: 0 모두 조회함, 1 입력 오류, 2 확인 불가가 있음
"""
import argparse, csv, gzip, io, json, re, sys, urllib.request
from datetime import datetime, timedelta, timezone

KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
EPSS_URL = "https://epss.empiricalsecurity.com/epss_scores-current.csv.gz"
csv.field_size_limit(10_000_000)
CVE = re.compile(r"(?<![A-Z0-9])CVE-\d{4}-\d{4,}(?!\d)", re.I)
UNKNOWN = "확인 불가"
SCORE_COLUMNS = ("inspector score", "nvd cvss3 score", "vendor cvss3 score")


def plain(text):
    """문서에서 복사할 때 섞이는 특수 하이픈을 보통 하이픈으로 바꾼다."""
    return re.sub("[\u2010-\u2015\u2212]", "-", text)


def number(text):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if 0 < value <= 10 else None


def read_list(text):
    """{CVE: CVSS 또는 None}과 CVE 번호를 찾지 못한 줄의 수를 돌려준다."""
    text = plain(text.lstrip("\ufeff").replace("\0", ""))
    found, skipped = {}, 0

    def add(cve, score):
        cve, old = cve.upper(), found.get(cve.upper())
        found[cve] = score if old is None else max(old, score or 0)

    rows = csv.DictReader(io.StringIO(text))
    names = {(n or "").strip().lower(): n for n in rows.fieldnames or []}
    if "vulnerability id" in names:
        for row in rows:
            ids = CVE.findall(row.get(names["vulnerability id"]) or "")
            scores = [number(row.get(names[c])) for c in SCORE_COLUMNS if c in names]
            for cve in ids:
                add(cve, next((s for s in scores if s is not None), None))
            skipped += not ids
        return found, skipped
    for line in filter(str.strip, text.splitlines()):
        ids = CVE.findall(line)
        pair = re.fullmatch(r"\s*CVE-\d+-\d+[\s,;]+(\d+(?:\.\d+)?)\s*", line, re.I)
        for cve in ids:
            add(cve, number(pair.group(1)) if pair else None)
        skipped += not ids
    return found, skipped


def fetch(source):
    if not source.startswith("https://"):
        with open(source, "rb") as f:
            return f.read()
    request = urllib.request.Request(source, headers={"User-Agent": "patch-order/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def load_kev(source):
    data = json.loads(fetch(source))
    entries = {v["cveID"].upper(): v for v in data["vulnerabilities"]}
    if not entries or len(data["vulnerabilities"]) != data["count"]:
        raise ValueError("KEV 파일이 온전하지 않습니다")
    return entries, data["catalogVersion"]


def load_epss(source):
    raw = fetch(source)
    lines = (gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw).decode().splitlines()
    day = re.search(r"score_date:(\d{4}-\d{2}-\d{2})", lines[0])
    scores = {r["cve"].upper(): float(r["epss"]) for r in csv.DictReader(lines[1:])}
    if not day or not scores:
        raise ValueError("EPSS 파일의 형식이 다릅니다")
    return scores, day.group(1)


def take_turns(items):
    """CVSS 높은 순과 EPSS 높은 순에서 번갈아 하나씩 고른다. CVSS가 하나도 없으면 EPSS 순서가 된다."""
    low = lambda x: -1 if x is None else x
    by_epss = sorted(items, key=lambda r: (-low(r["epss"]), -low(r["cvss"]), r["cve"]))
    if all(r["cvss"] is None for r in items):
        return by_epss
    by_cvss = sorted(items, key=lambda r: (-low(r["cvss"]), -low(r["epss"]), r["cve"]))
    order = {}
    for pair in zip(by_cvss, by_epss):
        for r in pair:
            order.setdefault(r["cve"], r)
    return list(order.values())


def rank(found, kev, epss):
    """kev나 epss가 None이면 그 자료를 받지 못한 것이다."""
    rows = []
    for cve, cvss in found.items():
        entry = (kev or {}).get(cve)
        mates = set(CVE.findall(plain(entry["shortDescription"]))) - {cve} if entry else set()
        rows.append({"cve": cve, "cvss": cvss, "epss": (epss or {}).get(cve), "mates": sorted(mates),
                     "kev": entry["dateAdded"] if entry else (UNKNOWN if kev is None else "")})
    first = sorted((r for r in rows if r["kev"] not in ("", UNKNOWN)), key=lambda r: r["cve"])
    first.sort(key=lambda r: r["kev"], reverse=True)
    # KEV를 받지 못했으면 악용이 확인된 것인지 모르므로 아무것도 순위를 매기지 않는다
    known = [r for r in rows if r["kev"] == "" and r["epss"] is not None]
    unknown = [r for r in rows if r["kev"] == UNKNOWN or (r["kev"] == "" and r["epss"] is None)]
    return [("KEV", first), ("다음", take_turns(known)), (UNKNOWN, take_turns(unknown))]


def main(argv=None):
    ap = argparse.ArgumentParser(description="CVE 목록에 KEV와 EPSS를 붙여 고칠 순서를 매깁니다.")
    ap.add_argument("findings", help="Inspector CSV 또는 CVE 번호가 든 텍스트")
    ap.add_argument("--kev", default=KEV_URL, help="미리 받아 둔 KEV JSON")
    ap.add_argument("--epss", default=EPSS_URL, help="미리 받아 둔 EPSS CSV(.gz)")
    args = ap.parse_args(argv)
    try:
        with open(args.findings, encoding="utf-8", errors="replace") as f:
            found, skipped = read_list(f.read())
    except OSError as e:
        print(f"입력 파일을 읽지 못했습니다: {e}", file=sys.stderr)
        return 1
    if not found:
        print("CVE 번호를 찾지 못했습니다.", file=sys.stderr)
        return 1

    data, notes = {}, []
    for name, load, source in (("KEV", load_kev, args.kev), ("EPSS", load_epss, args.epss)):
        try:
            data[name], version = load(source)
            notes.append(f"{name} {version}판 {len(data[name]):,}건")
            old = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%d")
            if name == "EPSS" and version < old:
                notes.append("주의: EPSS가 3일 넘게 지난 파일입니다")
        except Exception as e:  # 어떤 이유로든 받지 못하면 결과를 지어내지 않는다
            data[name] = None
            notes.append(f"{name} {UNKNOWN} ({type(e).__name__})")

    groups = rank(found, data["KEV"], data["EPSS"])
    print("# " + " / ".join(notes))
    print("순서\t묶음\tCVE\tKEV 등재일\tEPSS\tCVSS\tKEV 설명에 함께 나온 CVE")
    n = 0
    for name, rows in groups:
        for r in rows:
            n += 1
            mates = ", ".join(m + ("(내 목록에 있음)" if m in found else "") for m in r["mates"])
            print("\t".join([str(n) if name != UNKNOWN else "?", name, r["cve"], r["kev"] or "-",
                             UNKNOWN if r["epss"] is None else f"{r['epss']:.2%}",
                             "-" if r["cvss"] is None else str(r["cvss"]), mates or "-"]))
    missing = len(groups[2][1])
    print(f"# CVE {n}개: KEV {len(groups[0][1])}, 다음 {len(groups[1][1])}, {UNKNOWN} {missing}. CVE 번호가 없는 줄 {skipped}개는 직접 확인하세요.")
    return 2 if missing or skipped or None in data.values() else 0


if __name__ == "__main__":
    sys.exit(main())
